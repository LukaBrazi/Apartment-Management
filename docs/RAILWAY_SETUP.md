# Railway Setup — ApartmentOS

> Вмикаєш прод після паузи або викочуєш велику гілку? Іди по [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

> Покрокова інструкція як налаштувати/виправити Railway-деплой ApartmentOS.
> Якщо щось пішло не так — спочатку шукай свою помилку в розділі **Troubleshooting** у кінці.

ApartmentOS на Railway — це **3 окремих сервіси** з одного git-репо:

| # | Сервіс | Що робить | Має HTTP? |
|---|---|---|---|
| 1 | **Web** | Django + Gunicorn — обробляє API запити, virtual host = `apartmentos.org` | ✅ Так |
| 2 | **Celery Worker** | Виконує фонові задачі (email, Telegram нотифікації, seed_demo_reset) | ❌ Ні |
| 3 | **Celery Beat** | Планувальник — кладе задачі у чергу за розкладом | ❌ Ні |

PostgreSQL і Redis Railway надає як окремі **plugins** (managed services).

---

## 🚨 Найчастіша помилка — Healthcheck падає на Celery

**Симптом у Railway logs:**
```
==================== Starting Healthcheck ====================
Path: /api/v1/health/
Attempt #1 failed with service unavailable.
1/1 replicas never became healthy!
Healthcheck failed!
```

**Причина:** Celery Worker і Celery Beat **не мають HTTP сервера**. Якщо Railway спробує probe `/api/v1/health/` на них — нічого не отримає.

**Виправлення:** для Celery сервісів `Healthcheck Path` **має бути порожнім**.

Як налаштувати — нижче.

---

## Початкова настройка (тільки 1 раз для нового Railway проекту)

### Крок 1 — Створи проект і додай PostgreSQL + Redis

1. Railway dashboard → **New Project** → **Deploy from GitHub repo** → обери цей репо
2. Після першого деплою → **+ New** → **Database** → **PostgreSQL** → Add (потрібен PostgreSQL 14+, цього вимагає Django 5.2)
3. **+ New** → **Database** → **Redis** → Add
4. Railway автоматично створить env vars `DATABASE_URL` і `REDIS_URL` у твоєму web-сервісі. Перевір це в `Settings → Variables`.

### Крок 2 — Налаштуй Web сервіс (вже створений автоматично)

Відкрий web-сервіс у dashboard:

#### 2.1. Settings → Variables (env vars)

Скопіюй з шаблону. Обов'язкові:

```
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=<згенеруй: python -c "import secrets; print(secrets.token_urlsafe(64))">
DJANGO_ALLOWED_HOSTS=apartmentos.org,api.apartmentos.org,.up.railway.app
CORS_ALLOWED_ORIGINS=https://apartmentos.org,https://www.apartmentos.org
CSRF_TRUSTED_ORIGINS=https://apartmentos.org,https://www.apartmentos.org,https://api.apartmentos.org
R2_BUCKET_NAME=<bucket>
R2_ENDPOINT_URL=https://<ACCOUNT_ID>.r2.cloudflarestorage.com
R2_ACCESS_KEY_ID=<>
R2_SECRET_ACCESS_KEY=<>
R2_PUBLIC_URL=<https://pub-….r2.dev або власний домен>
ENVIRONMENT=production
DJANGO_ADMIN_URL=secret-admin-path/    # пройди генератор для шляху
DEMO_PASSWORD=<згенеруй пароль>
TELEGRAM_BOT_ENCRYPTION_KEY=<Fernet key — generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
# Email — Resend HTTP API (PR-12, рекомендовано).
# Без RESEND_API_KEY production падає на SMTP fallback, який таймаутить
# через Railway egress (smtp.resend.com:587 і :465 однаково висять).
RESEND_API_KEY=re_<API key з https://resend.com/api-keys>
DEFAULT_FROM_EMAIL=onboarding@resend.dev   # тимчасово, поки домен не верифіковано

# Старі SMTP env vars — тримаються як SMTP fallback (коли RESEND_API_KEY
# порожній). Якщо ставиш RESEND_API_KEY — їх можна не задавати взагалі.
# EMAIL_HOST=<твій SMTP>
# EMAIL_HOST_USER=<>
# EMAIL_HOST_PASSWORD=<>

# GDPR (PR-5) — за замовчуванням 1.0
TOS_VERSION=1.0
PRIVACY_VERSION=1.0

# Error alerts (PR-9) — опційно, без них handler no-op
# Покрокова інструкція — docs/ERROR_ALERTS_SETUP.md
ERROR_ALERTS_TG_BOT_TOKEN=<token from @BotFather>
ERROR_ALERTS_TG_CHAT_ID=<channel chat_id зі знаком -, напр. -1001234567890>

# Billing (PR-13a) — FOP реквізити, що знапшотяться у кожен Invoice.
# Можна лишити порожніми поки що — invoice створюватиметься без
# реквізитів у footer'i HTML (admin-side review only).
INVOICE_PAYER_LEGAL_NAME=ФОП Андрієнко Дмитро Володимирович
INVOICE_PAYER_TAX_ID=<ІПН або ЄДРПОУ>
INVOICE_PAYER_IBAN=UA000000000000000000000000
INVOICE_PAYER_BANK_NAME=
INVOICE_PAYER_TAX_NOTE=Без ПДВ. Спрощена система оподаткування, 3 група, 5%.
INVOICE_DUE_DAYS=10
```

⚠️ **Per-service env vars** — INVOICE_PAYER_* потрібні і на Web (admin
form preview), і на Celery Worker (snapshot під час async invoice
creation). Якщо PDF rendering у PR-13b піде через Worker — без env
vars на Worker'i invoice створиться без реквізитів.

#### 2.2. Settings → Deploy

```
Healthcheck Path:    /api/v1/health/
Healthcheck Timeout: 30
```

⚠️ Це **обов'язково** для Web. Без цього Railway не знатиме чи дошлюється деплой.

#### 2.3. Settings → Networking

- **Generate Domain** (Railway-роутер) — для тесту
- **Custom Domain** → `apartmentos.org` → Railway покаже DNS records
- У Cloudflare/іншому DNS постав ці records

### Крок 3 — Створи Celery Worker сервіс

1. У тому ж Railway проекті → **+ New** → **GitHub Repo** → **Empty Service** → обери **той самий репо**
2. Назви сервіс: `celery-worker`
3. Settings → Source → Branch: `main`
4. Settings → Variables → **скопіюй ВСІ env vars з Web сервісу** (можна через `Raw Editor` для масового вставлення).
   Особливо важливі для PR-9: `ERROR_ALERTS_TG_BOT_TOKEN` + `ERROR_ALERTS_TG_CHAT_ID`
   — Worker виконує `send_telegram_error_alert_task`, без них алерти не дійдуть.
5. Settings → Deploy:

```
Custom Start Command: celery -A config.celery_app worker --loglevel=info --concurrency=1
Healthcheck Path:     ⚠️ ЗАЛИШ ПОРОЖНІМ
Healthcheck Timeout:  ⚠️ ЗАЛИШ ПОРОЖНІМ
Replicas:             1
```

### Крок 4 — Створи Celery Beat сервіс

Те саме що Worker, але:
- Назва: `celery-beat`
- **Custom Start Command**:
  ```
  celery -A config.celery_app beat --loglevel=info --scheduler django_celery_beat.schedulers:DatabaseScheduler
  ```
- **Healthcheck Path: ⚠️ ЗАЛИШ ПОРОЖНІМ**
- **Healthcheck Timeout: ⚠️ ЗАЛИШ ПОРОЖНІМ**
- **Replicas: рівно 1** (більше — schedule дублюватиметься)

> **PR-10 — scheduled health monitoring через Beat**
>
> Після першого запуску Beat синхронізує `CELERY_BEAT_SCHEDULE` із settings
> у DB (`django_celery_beat.PeriodicTask`). Зокрема, ці запуски з PR-10:
> - `daily-health-status-morning` (09:00 Europe/Kyiv) — завжди шле статус
> - `daily-health-status-evening` (21:00 Europe/Kyiv) — завжди шле статус
> - `hourly-health-monitor` (щогодини у :00) — шле тільки у разі проблем
>
> Усі ходять через TG бот налаштований у `ERROR_ALERTS_TG_BOT_TOKEN` /
> `ERROR_ALERTS_TG_CHAT_ID` env vars (той самий канал що і error alerts
> з PR-9). Ops перевірка: чи приходить ранковий ping о 09:00 — якщо ні,
> моніторинг сам зламаний (а не "тиша = все ок").

### Крок 4.5 — Billing seed (PR-13a)

Після першого деплою з PR-13a, на Web сервісі через Railway shell:

```bash
python manage.py loaddata billing_initial
```

Ця команда створить 4 SubscriptionPlan (Starter / Business /
Professional / Enterprise) і 8 AddOn'ів. Без неї trial signal
не зможе підв'язати план до новоствореної організації — кожна
нова org опиниться без `subscription` і admin actions показуватимуть
"Пропущено: org без підписки".

### Крок 5 — Перший міграційний прогон

Після першого успішного деплою:

```
Web service → Settings → Deploy → Custom Start Command (тимчасово):
gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
```

Стандартна start command вже виконує `migrate` через `release` команду в `Dockerfile`. Якщо ні — зроби `Web service → Logs → Run Command → python manage.py migrate`.

### Крок 6 — Створи superuser

```
Web service → Logs → Run Command:
python manage.py createsuperuser
```

Введи email + password.

### Крок 7 — Завантаж demo дані (опційно)

```
Web service → Logs → Run Command:
python manage.py seed_demo --passwords-from-env
```

---

## Чеклист post-deploy після кожного push у main

1. **Web service deploy** — green ✅
2. `curl https://apartmentos.org/api/v1/health/` → `{"status":"healthy",...}`
3. **Celery worker deploy** — green ✅ (TCP probe, не HTTP)
4. **Celery beat deploy** — green ✅ (TCP probe)
5. Перевір що CELERY_BEAT_SCHEDULE задачі виконуються — Logs у worker сервісі мають показувати `Task ... succeeded`

---

## Troubleshooting

### "Attempt #N failed with service unavailable" на Celery worker/beat

**Причина:** хтось налаштував `Healthcheck Path` для цих сервісів.

**Виправлення:**
1. Railway dashboard → відкрий проблемний сервіс
2. Settings → Deploy → знайди **Healthcheck Path**
3. Очисти поле → **Save**
4. Settings → Deployments → **Redeploy**

### "Attempt #N failed with service unavailable" на Web

Декілька можливих причин:

**Причина 1 — DJANGO_ALLOWED_HOSTS не містить Railway internal hostname.**
Симптом у logs: `DisallowedHost: Invalid HTTP_HOST header`.
Fix: додай `.up.railway.app` до `DJANGO_ALLOWED_HOSTS` (саме з крапкою на початку:
`*.up.railway.app` Django не розуміє). `healthcheck.railway.app` settings додають самі.

**Причина 2 — SSL redirect зрізає probe.**
Перевір `server/config/settings/production.py` — там має бути:
```python
SECURE_REDIRECT_EXEMPT = [r"^api/v1/health/?$"]
```
Якщо нема — це регрес з PR-7 hotfix. Поверни цей рядок.

**Причина 3 — DB або Redis недоступні.**
Перевір що `DATABASE_URL` і `REDIS_URL` у Variables не порожні. Перевір що PostgreSQL і Redis services запущені у тому ж проекті.

### "ImproperlyConfigured: DJANGO_SECRET_KEY"

Не задано env var `DJANGO_SECRET_KEY`. Згенеруй і додай:
```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

### Celery worker запускається, але задачі не виконуються

1. Перевір що `CELERY_BROKER_URL` у Worker == `REDIS_URL` Web-сервіса
2. Перевір Beat сервіс — він має створити schedule. Logs у Beat показують `Sending due task ...`
3. Якщо Beat не запущений — задачі ніхто не кидатиме у чергу

### Migration не зробилась

```
Web service → Logs → Run Command → python manage.py migrate
```

Або переконайся що `Dockerfile` має `release` step з `python manage.py migrate`.

---

## Як НЕ зламати цей setup в майбутньому

🚫 **НЕ додавай `healthcheckPath` у root `railway.toml`** — він застосується до всіх сервісів і поламає Celery deploys. Налаштовуй per-service у dashboard.

🚫 **НЕ копіюй start command з `compose/` файлів** — там Docker-Compose specifics, які не працюють на Railway.

🚫 **НЕ роби Beat replicas > 1** — schedule буде дублюватись (одна задача виконається N разів).

✅ **Завжди тримай env vars synchronized** між Web і Celery сервісами — якщо додаєш нову env var у Web, додай у Worker і Beat.

✅ **Бекапи** — Railway managed Postgres робить snapshots автоматично (Hobby+ plan). Перевір **Settings → Database → Backups**.

✅ **Перед merge у main** — переглянь diff `railway.toml`. Якщо хтось додав `healthcheckPath` — виріж і обговори.

---

## Корисні команди в Railway Logs

```bash
# Django shell
python manage.py shell

# Перевірити що Telegram-бот працює
python manage.py shell -c "from apps.notifications.models import OrganizationBot; print([b.bot_username for b in OrganizationBot.objects.all()])"

# Чистка demo даних (тільки якщо ENVIRONMENT != production АБО ALLOW_DEMO_RESET=1)
python manage.py seed_demo --reset --passwords-from-env

# Trigger Celery task вручну
python manage.py shell -c "from apps.common.tasks import seed_demo_reset_task; seed_demo_reset_task.delay()"
```

---

## Production Logs — JSON (PR-8)

Починаючи з PR-8 production-логи Django у Railway пишуться як
структурований JSON (одне повідомлення = один рядок з полями
`timestamp`, `level`, `logger`, `message`, `module`, `funcName`,
`lineno`).

Це робиться через override LOGGING у `server/config/settings/production.py`
з форматтером `pythonjsonlogger.jsonlogger.JsonFormatter`. Dev / test
залишаються з plain-text формат — читати у термінал зручніше.

### Як читати ці логи

```bash
# Сирий JSON
railway logs

# Грепай по рівню
railway logs | jq 'select(.level == "ERROR")'

# Усі помилки за останню годину з конкретного логера
railway logs | jq 'select(.level == "ERROR" and .logger | startswith("apps."))'

# Тільки текст повідомлень (без JSON шуму)
railway logs | jq -r '.message'
```

`django.request` логер виставлений у `WARNING` — INFO-логи 4xx
запитів задушені, 5xx і unhandled exceptions залишаються видимими.

---

## Resend setup — email через HTTP API (PR-12)

ApartmentOS використовує Resend HTTP API для transactional emails замість SMTP.
Railway egress блокує / затримує outbound SMTP (`smtp.resend.com:587` і `:465`
однаково висять на TCP handshake), а HTTP API (`POST api.resend.com/emails`)
проходить без проблем.

Архітектура: `email.send()` → `djcelery_email` кладе на Celery queue → Worker
дістає task → `apps.common.email_backends.ResendEmailBackend` (PR-12, кастомний
backend на офіційному `resend` Python SDK) POST'ить у Resend. Тобто request
thread не блокується, а SMTP-шар повністю обходиться.

Чому власний backend замість `django-anymail`: один файл (~120 LOC) з повним
контролем над payload-мапінгом і нульовим зайвим depend-шаром. Деталі — у
docstring `server/apps/common/email_backends.py`.

### Швидкий setup (5 хв)

1. Зареєструйся на https://resend.com (free tier 3000 emails/міс, 100/день).
2. **API Keys** → **Create API Key** → ім'я: `ApartmentOS Production`.
   Скопіюй ключ — починається з `re_`. Покажуть тільки раз.
3. Railway → **Web** сервіс → **Settings → Variables** → **Raw Editor**:
   ```
   RESEND_API_KEY=re_xxxxxxxxxxxxx
   DEFAULT_FROM_EMAIL=onboarding@resend.dev
   ```
4. **Те саме на Celery Worker** (саме він шле email — без ключа на Worker
   нічого не зміниться, бо send-логіка живе у воркері, не у Web).
5. Save → Railway автоматично redeployne.
6. Smoke test: Django Admin → Organizations → action **Згенерувати звіт і
   надіслати на пошту**. За 1-2 хв лист має прийти. Worker logs — без
   `TimeoutError`, з `Org report sent` INFO рядком.

### Production: верифікація домену

Без верифікації from-адреса буде `onboarding@resend.dev` — це працює, але:
- Юзер бачить `From: onboarding@resend.dev` (не виглядає професійно)
- Gmail / Outlook частіше відправляють у спам

Щоб надсилати від `noreply@apartmentos.org`:

1. Resend → **Domains** → **Add Domain** → `apartmentos.org`
2. Resend покаже DNS записи: SPF (`TXT`), DKIM (3× `TXT`), DMARC (`TXT`)
3. Cloudflare DNS → додай ці records → wait ~10 хв до verify
4. Railway → змінити env: `DEFAULT_FROM_EMAIL=noreply@apartmentos.org`
5. Redeploy → готово

### SMTP fallback (як працює)

`production.py` має такий switch:

```python
if RESEND_API_KEY:
    CELERY_EMAIL_BACKEND = "apps.common.email_backends.ResendEmailBackend"
else:
    CELERY_EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    # ... решта SMTP env vars
```

Тобто якщо `RESEND_API_KEY` не задано — production вимагає `EMAIL_HOST` /
`EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` як раніше. Це для:
- **Migration window** — між merge PR-12 і додаванням ключа на Railway
  не падати з ImproperlyConfigured.
- **Local dev** — `local.py` не використовує цей switch (там console
  backend), тому це чисто prod-fallback.

Lock-down тести у `apps/common/tests/test_email_backend.py` стережуть
обидва шляхи, щоб ні один випадково не відрізали.

### Troubleshooting

**"Domain not verified"** при send → see "верифікація домену" вище.
Тимчасово використовуй `onboarding@resend.dev`.

**"Rate limit exceeded"** → Resend free tier 3000/міс, 100/день.
Дивись Resend dashboard → Usage.

**Все ще SMTP timeout** після ставлення `RESEND_API_KEY`:
1. Перевір що ключ дійсно встановлений на **Celery Worker** (не тільки
   Web — Worker виконує send).
2. Перевір що значення не порожнє (`echo $RESEND_API_KEY` у Railway shell).
3. Worker logs не повинні містити `smtp` рядків при send'і — натомість
   успішні виклики через `apps.common.email_backends.ResendEmailBackend`.

**`401 Unauthorized` у Worker logs** → API ключ некоректний або
прострочений. Згенеруй новий у Resend dashboard → API Keys.

**`422 Unprocessable Entity`** → from-адреса з не-верифікованого
домену. Тимчасово `DEFAULT_FROM_EMAIL=onboarding@resend.dev`.

---

## Контакти

Якщо setup впав — звертайся до DevOps. Помилку постав у `#deploy-issues` Slack або зроби issue з тегом `infra`.
