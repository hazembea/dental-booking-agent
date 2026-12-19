# Rollback Plan — Dental Booking Agent

> إذا تعطل الإصدار الجديد في الإنتاج، اتبع هذه الخطوات للعودة للإصدار السابق خلال 5 دقائق.

## سيناريوهات التراجع

| السيناريو | الأعراض | الإجراء |
|----------|---------|--------|
| 배포 جديد معطل | `/healthz` يعيد 503، البوت لا يستجيب | 롤백 للصورة السابقة |
| خطأ في قاعدة البيانات |igrations فاشلة، الحجوزات لا تُحفظ |roll back migration + الصورة السابقة |
| تكلفة LLM مرتفعة فجأة | تكلفة يومية تتجاوز السقف | إيقاف البوت مؤقتًا + فحص التكلفة |

## خطوات التراجع (Docker Compose)

### 1. توقف الحاويات الحالية
```bash
cd E:\Default Project\dental-booking-agent
docker compose down
```

### 2. ارجع للصورة السابقة
```bash
# افترض أن العلامة السابقة كانت v1.0.0
docker compose pull dental-booking-agent:v1.0.0
# أو إذا كانت محلية:
docker tag dental-booking-agent:v1.0.0 dental-booking-agent:latest
```

### 3. شغل الإصدار السابق
```bash
docker compose up -d
```

### 4. تأكد من الصحة
```bash
curl http://localhost:8000/healthz
curl http://localhost:8000/readyz
```

## خطوات التراجع (GitHub Deploy)

إذا كنت تنشر عبر GitHub Actions إلى 서فر بعيد:

```bash
# على السيرفر
ssh user@server
cd /opt/dental-booking-agent
git checkout <previous-commit>
docker compose down
docker compose up -d
curl http://localhost:8000/healthz
```

## استعادة قاعدة البيانات

إذا تضررت البيانات أثناء النشر الفاشل:

```bash
# استعيد من نسخة احتياطية (إذا كانت مجدولة)
pg_dump -U clinic -d clinic > backup_$(date +%F).sql
# للاستعادة:
psql -U clinic -d clinic < backup_YYYY-MM-DD.sql
```

## قائمة فحص ما بعد التراجع

- [ ] `/healthz` يعيد `{"status":"ok"}`
- [ ] `/readyz` يعيد `{"status":"ready","db":"ok"}`
- [ ] البوتون يستجيبان للرسائل
- [ ] لا أخطاء في `logs/*.err.log`
- [ ] التكلفة اليومية ضمن السقف (`/metrics`)

## 연락

لأي مشكلة أثناء التراجع، راجع السجلات:
```bash
docker compose logs --tail=50 --follow
```
