"""Async DB engine/session + seed with realistic Arabic clinic data."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import get_settings
from src.knowledge.models import (
    FAQ,
    Base,
    Booking,
    BookingStatus,
    Doctor,
    DoctorService,
    Service,
)

_engine = None
_session_factory = None


def get_engine():
    global _engine
    if _engine is None:
        s = get_settings()
        _engine = create_async_engine(s.database_url, echo=False)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


async def init_db() -> None:
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncIterator[AsyncSession]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def seed_fake_data() -> None:
    """Idempotent seed — only inserts if tables are empty. Prices are FAKE (as agreed)."""
    factory = get_session_factory()
    async with factory() as session:
        existing = (await session.execute(select(Doctor).limit(1))).first()
        if existing:
            return

        d1 = Doctor(
            name_ar="د. أحمد سمير",
            name_en="Dr. Ahmed Samir",
            specialty_ar="تقويم الأسنان",
            specialty_en="Orthodontics",
            bio_ar="15 سنة خبرة في تقويم الأسنان، زمالة جامعة القاهرة، متخصص في تقويم الأطفال والكبار.",
        )
        d2 = Doctor(
            name_ar="د. سارة محمود",
            name_en="Dr. Sara Mahmoud",
            specialty_ar="جراحة الفم والأسنان",
            specialty_en="Oral Surgery",
            bio_ar="12 سنة خبرة في الجراحة وخلع الأسنان المورّقة، دكتوراه جراحة الفم.",
        )
        d3 = Doctor(
            name_ar="د. خالد عادل",
            name_en="Dr. Khaled Adel",
            specialty_ar="طب الأسنان التجميلي",
            specialty_en="Cosmetic Dentistry",
            bio_ar="متخصص في التبييض والفينير والحواف، خبرة 10 سنوات.",
        )
        session.add_all([d1, d2, d3])
        await session.flush()

        s1 = Service(
            name_ar="كشف",
            name_en="Checkup",
            description_ar="فحص شامل للأسنان واللثة وتحديد الخطة العلاجية.",
            base_price_egp=300,
            duration_minutes=30,
        )
        s2 = Service(
            name_ar="تنظيف وتلميع",
            name_en="Scaling & Polishing",
            description_ar="إزالة الجير والتلميع الكامل.",
            base_price_egp=600,
            duration_minutes=45,
        )
        s3 = Service(
            name_ar="حشو",
            name_en="Filling",
            description_ar="حشو ضوئي تجميلي.",
            base_price_egp=800,
            duration_minutes=45,
        )
        s4 = Service(
            name_ar="خلع",
            name_en="Extraction",
            description_ar="خلع بسيط أو جراحي بالتخدير الموضعي.",
            base_price_egp=900,
            duration_minutes=45,
        )
        s5 = Service(
            name_ar="تقويم (قسط شهري)",
            name_en="Orthodontics (Monthly)",
            description_ar="تقويم معدني أو شفاف، متابعة شهرية.",
            base_price_egp=1500,
            duration_minutes=30,
        )
        s6 = Service(
            name_ar="تبييض",
            name_en="Whitening",
            description_ar="تبييض بالليزر في جلسة واحدة.",
            base_price_egp=3500,
            duration_minutes=60,
        )
        session.add_all([s1, s2, s3, s4, s5, s6])
        await session.flush()

        links = [
            DoctorService(doctor_id=d1.id, service_id=s1.id, price_egp=300),
            DoctorService(doctor_id=d1.id, service_id=s5.id, price_egp=1500),
            DoctorService(doctor_id=d1.id, service_id=s2.id, price_egp=600),
            DoctorService(doctor_id=d2.id, service_id=s1.id, price_egp=350),
            DoctorService(doctor_id=d2.id, service_id=s4.id, price_egp=900),
            DoctorService(doctor_id=d2.id, service_id=s2.id, price_egp=650),
            DoctorService(doctor_id=d3.id, service_id=s1.id, price_egp=400),
            DoctorService(doctor_id=d3.id, service_id=s6.id, price_egp=3500),
            DoctorService(doctor_id=d3.id, service_id=s3.id, price_egp=850),
        ]
        session.add_all(links)

        faqs = [
            FAQ(
                question_ar="هل الحشو مؤلم؟",
                answer_ar="نستخدم تخديرًا موضعيًا قبل الحشو، فتشعر بضغط بسيط فقط لا بألم أثناء الإجراء.",
                category="treatment",
            ),
            FAQ(
                question_ar="كم مدة جلسة التبييض؟",
                answer_ar="الجلسة تستغرق حوالي ساعة واحدة وتشمل تنظيفًا مسبقًا وتبييضًا بالليزر.",
                category="treatment",
            ),
            FAQ(
                question_ar="هل أحتاج صيام قبل الخلع؟",
                answer_ar="لا حاجة للصيام مع التخدير الموضعي. اما مع التخدير الكلي فيجب الصيام 6 ساعات.",
                category="prep",
            ),
            FAQ(
                question_ar="أين تقع العيادة؟",
                answer_ar="العيادة في القاهرة الجديدة، التجمع الخامس، ويمكنك رؤية الموقع على خرائط جوجل بعد تأكيد الحجز.",
                category="general",
            ),
            FAQ(
                question_ar="ما وسائل الدفع المتاحة؟",
                answer_ar="نقبل الكاش، فيزا، وماستركارد. التقويم يمكن سداده بالأقساط الشهرية.",
                category="payment",
            ),
            FAQ(
                question_ar="عندي ألم في السنان ماذا أفعل؟",
                answer_ar="اشطف بماء فاتر ملح، وخذ مسكنًا عامًا حسب العبوة (باراسيتامول)، وتجنب المشروبات ساخنة أو مثلجة. لا تضع أسبرين على اللثة أبدًا. الألم المستمر أيام = يحتاج كشف عاجل، نقدر نحجزلك أقرب موعد.",
                category="emergency",
            ),
            FAQ(
                question_ar="لثتي تنزف عند التفريش، هل هذا طبيعي؟",
                answer_ar="نزيف اللثة عند التفريش غالبًا علامة التهاب لثة أو تراكم جير — وليس طبيعيًا. التنظيف والتلميع عادة يحل المشكلة، ولو استمر نحيلك لفحص لثة متخصص.",
                category="symptoms",
            ),
            FAQ(
                question_ar="ظهر تورم في خدي من داخل، ماذا أفعل؟",
                answer_ar="ضع كمادة باردة من الخارج 10 دقائق، ولا تضع حرارة أبدًا. التورم مع ألم = التهاب يحتاج علاج سريع. ⚠️ لو وصل التورم للعين أو صعوبة في البلع أو التنفس → تواصل معنا فورًا كطوارئ.",
                category="emergency",
            ),
            FAQ(
                question_ar="سني حساس جدًا للبرد والسخونية",
                answer_ar="الحساسية شائعة ولها حلول: معجون مخصص للحساسية، تجنب الحمضيات والمشروبات شديدة الحرارة/البرودة مؤقتًا، وفحص لاستبعاد تسوس أو انكشاف عنق السن. لو استمرت أسبوعين، الكشف هو الأفضل.",
                category="symptoms",
            ),
            FAQ(
                question_ar="تكسر لي سن، ماذا أفعل؟",
                answer_ar="احفظ أي قطعة مكسورة في حليب أو محلول ملح، وتجنب الأكل بالجهة المكسورة، وتواصل معنا فورًا — الحالات الحديثة علاجها أسهل وأنجح.",
                category="emergency",
            ),
            FAQ(
                question_ar="كم تستغرق جلسة التنظيف؟ وهل تتأثر المينا؟",
                answer_ar="الجلسة 30-45 دقيقة تقريبًا، والتنظيف بالموجات فوق الصوتية آمن تمامًا على المينا — العكس: يحافظ عليها.",
                category="treatment",
            ),
            FAQ(
                question_ar="هل التبييض يضر المينا؟ وهل نتيجته تدوم؟",
                answer_ar="التبييض بالليزر تحت إشراف طبي آمن على المينا. النتيجة تدوم من سنة إلى سنتين حسب العادات (قهوة، شاي، تدخين). بعض حساسية مؤقتة يوم أو يومين طبيعية.",
                category="treatment",
            ),
            FAQ(
                question_ar="أنا أعاني من خوف من دكتور الأسنان، ماذا أفعل؟",
                answer_ar="خوف شائع جدًا وأنت لست وحدك! أخبر الدكتور بذلك في بداية الكشف — نأخذ الوقت ببطء، نشرح كل خطوة قبلها، ونستخدم تخديرًا فعّالًا. جلسة كشف أولى بدون أي إجراء علاجي تخفف التوتر كثيرًا.",
                category="general",
            ),
            FAQ(
                question_ar="هل تستقبلون أطفالًا؟",
                answer_ar="نعم! لدينا تعامل خاص مع الأطفال — أول زيارة تعريفية بدون علاج لتعويد الطفل، ثم المتابعة. التقويم للأطفال متاح مع د. أحمد.",
                category="general",
            ),
            FAQ(
                question_ar="ما هي ساعات عمل العيادة؟",
                answer_ar="العيادة تعمل يوميًا من 9 صباحًا حتى 9 مساءً ما عدا الجمعة إجازة. يمكنك حجز أي وقت متاح من أزرار الحجز.",
                category="general",
            ),
        ]
        session.add_all(faqs)
        await session.commit()


async def seed_demo_bookings() -> None:
    """A few demo bookings in different states for the dashboard."""
    factory = get_session_factory()
    async with factory() as session:
        existing = (await session.execute(select(Booking).limit(1))).first()
        if existing:
            return
        docs = (await session.execute(select(Doctor))).scalars().all()
        svcs = (await session.execute(select(Service))).scalars().all()
        if not docs or not svcs:
            return
        now = datetime.now(UTC)
        demo = [
            Booking(
                client_telegram_id=111,
                client_name="أحمد علي",
                client_email="ahmed@example.com",
                client_phone="+201000000001",
                doctor_id=docs[0].id,
                service_id=svcs[0].id,
                slot_start=now + timedelta(days=1, hours=2),
                slot_end=now + timedelta(days=1, hours=2, minutes=30),
                status=BookingStatus.PENDING_SECRETARY,
                notes="ودي اعرف سعر التقويم كمان",
            ),
            Booking(
                client_telegram_id=222,
                client_name="فاطمة أحمد",
                client_email="fatma@example.com",
                client_phone="+201000000002",
                doctor_id=docs[1].id if len(docs) > 1 else docs[0].id,
                service_id=svcs[1].id if len(svcs) > 1 else svcs[0].id,
                slot_start=now + timedelta(days=2, hours=3),
                slot_end=now + timedelta(days=2, hours=3, minutes=45),
                status=BookingStatus.APPROVED,
                decided_by="secretary@clinic.example",
                decided_at=now,
                confirmation_email_sent=True,
            ),
        ]
        session.add_all(demo)
        await session.commit()
