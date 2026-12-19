# Production Readiness Checklist

> هذا الملف يوثق ما تم إنجازه وما ينقص للوصول إلى حالة **Production-ready**.

## ✅ مكتمل (MVP)

| العنصر | الحالة | الدليل |
|--------|--------|--------|
| كود نظيف وبدون أسرار | ✅ | `scripts/qa_static.py` — secret scan 0 تسريبات |
| اختبارات وحدة | ✅ | 69 اختبار نجح |
| تقييمات (Evals) | ✅ | 23/23 = 100% |
| Dockerfile متعدد المراحل | ✅ | غير-root user، pinned base image، healthcheck |
| Docker Compose | ✅ | app + db + redis، env من `.env` |
| إعدادات موثقة عند البدء | ✅ | `pydantic-settings`، fail fast على مفاتيح مفقودة |
| فحص صحة (`/healthz`) | ✅ | يعيد 200 إذا العملية حية |
| فحص استعداد (`/readyz`) | ✅ | يتصل بقاعدة البيانات، يعيد 503 إذا غير جاهز |
| معرّفات طلبات (Request IDs) | ✅ |iddleware يضيف `x-request-id` לכל طلب |
| تحديد المعدل (Rate Limiting) | ✅ | 60req/min، 1000req/hour لكل IP |
| حد تكلفة يومي | ✅ | `CostCapMiddleware` يعيد 402 إذا تجاوز السقف |
| مقاييس (`/metrics`) | ✅ | JSONmetrics endpoint |
| معالجات أخطاءyped | ✅ | `LLMError` Typed، لا آثار مكدس لل usuário |
| شروط توقف الوكيل | ✅ | max_steps، التكرار، خطأ أداة مرتين، ميزانية توكنز |
| اختبارات حقن البيانات | ✅ | `test_qa_fixes.py` يغطي، 429، XSS، تكرار استدعاء |
| سجلات نظيفة | ✅ | لا آثار تتبع، لا أسرار |

## ⏳ ناقص للإنتاج الكامل

| العنصر | السبب | الحل المجاني |
|--------|--------|-------------|
| **CI/CD Pipeline** | لا يوجد gate يمنع النشر إذا فشل التقييم | GitHub Actions (مفعل الآن في `.github/workflows/ci.yml`) |
| **تخزين أسرار Production** | `.env` محلي فقط | GitHub Secrets / AWS Secrets Manager / HashiCorp Vault |
| **مراقبة وتنبيهات (Monitoring)** | Phoenix محلي فقط | Phoenix self-hosted على السيرفر + تنبيهات |
| **اختبار تحمل (Load Test)** | غير منفذ بعد | k6 (مفعل في `scripts/k6_load_test.js`) |
| **خطة تراجع موثقة** | غير موجودة | `ROLLBACK.md` (مفعل الآن) |
| **مراجعة أمنية مستقلة** | لم يُجرَ بعد | `ai-security` agent أو Bandit + Safety |
| **تسجيل دخول/تصريح (Auth)** | توكن تليجرام فقط | Magic Link أو JWT للمسؤولين |
| **احتفاظ بالبيانات (Backup)** | لا نسخ احتياطية مجدولة | cron job + pg_dump |

## خطوات النشر المجانية

```bash
# 1. على جهازك المحلي
git add .
git commit -m "Production ready: middleware, metrics, CI, rollback"

# 2. على GitHub
gh repo create dental-booking-agent --public --source=. --push

# 3. أضف الأسرار في GitHub Settings → Secrets and variables → Actions
#    DOCKERHUB_USERNAME, DOCKERHUB_TOKEN

# 4. على السيرفر (مجاناً على Oracle Cloud Free Tier أو Hetzner)
docker compose up -d
curl http://your-server/healthz
curl http://your-server/readyz
curl http://your-server/metrics
```

## تعريف "جاهز للإنتاج"

سيُعتبر المشروع **Production-ready** عندما يتم استيفاء كل البنود في الجدول أعلاه، و:
- [ ] CI Pipeline أخضر على main لمدة أسبوع
- [ ] إ eval لا ينخفض عن الأساس بأكثر من 2 نقطة
- [ ] `/healthz` و `/readyz` يعيدان 200/200 على السيرفر الحقيقي
- [ ] لا أسرار في git history (تم التحقق بـ `git log --all -p \| grep -i key`)
- [ ] اختبار تحمل k6 نجح بـ 30 مستخدم concurrent
