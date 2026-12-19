# Security Policy — Dental Booking Agent

## الإصدارات المدعومة

| الإصدار | الحالة | الدعم الأمني |
|---------|--------|-------------|
| 0.1.0 (current) | MVP | إصلاحات حرجة فقط |
| 1.0.0 (coming) | Production | دعم أمني كامل |

## الإبلاغ عن ثغرة أمنية

إذا اكتشفت ثغرة أمنية، يرجى:
1. لا تنشرها علنًا.
2. أرسل تفاصيل الثغرة عبر [GitHub Security Advisories](https://github.com/<your-org>/dental-booking-agent/security/advisories/new).
3. انتظر الرد خلال 7 أيام عمل.

## الفحوصات الأمنية المطبقة

| الفحص | الأداة | التردد |
|-------|--------|--------|
| مسح الأسرار في الكود | `scripts/qa_static.py` + GitHub Secret Scanning | كل push |
| تحليل الكود الثابت | Bandit + Ruff (S rules) | كل push |
| فحص التبعيات | `pip-audit` أو `safety` | أسبوعيًا |
| اختبار prompt injection | سكريبتات يدوية | قبل كل إصدار كبير |

## أفضل الممارسات المطبقة

- لا أسرار في الكود (`.env` مIgnored، `.env.example` فقط)
- جميع المخرجات من النماذج تُverifier عبر JSON Schema قبل الاستخدام
- النصوص التي viene من المستخدم تُescaped في واجهة الويب (منع XSS)
- أدوات الحجز تتحقق من المدخلات عبر JSON Schema (`additionalProperties: false`)
- دعوات الكتابة (delete, send) تتطلب موافقة بشرية ورمز idempotency
- كل طلب يحمل `request-id` للتتبع والتدقيق

## حدود المسؤولية

هذا المشروع MVP. لا نضمن توافر 100% أو أمانًا للإنتاج التجاري دون استكمال قائمة الجاهزة للإنتاج (انظر `PRODUCTION_READINESS.md`).
