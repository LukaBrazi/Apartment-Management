# Чекліст релізу

Для гілки `fix/tenant-isolation` і будь-якого запуску проду після паузи.
Порядок важливий: спершу база, тоді змінні, тоді код.

## 1. До мержу

- [ ] CI на GitHub зелений: `Django Tests`, `Django Tests (PostgreSQL)`, `Frontend build`.
- [ ] Версія PostgreSQL на Railway 14 або новіша (`SELECT version();`). Django 5.2 зі старішою не працює.
- [ ] Зроблено бекап бази й перевірено, що він відкривається. Міграція профілів і
      `backfill_tenant_orgs` змінюють дані, автоматичного відкату в них нема.

## 2. Змінні

Без цих Django не стартує (потрібні на Web, Worker і Beat):

`DJANGO_SETTINGS_MODULE=config.settings.production`, `DJANGO_SECRET_KEY`,
`DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`,
`DATABASE_URL`, `REDIS_URL`, `TELEGRAM_BOT_ENCRYPTION_KEY`, `R2_BUCKET_NAME`,
`R2_ENDPOINT_URL`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_PUBLIC_URL`,
`RESEND_API_KEY` (без нього вимагатиме `EMAIL_HOST*`, а SMTP з Railway не ходить).

- [ ] `TELEGRAM_BOT_ENCRYPTION_KEY` **той самий, що був**. З новим ключем збережені токени ботів не розшифруються.
- [ ] У `DJANGO_ALLOWED_HOSTS` піддомени пишуться з крапкою: `.up.railway.app`, не `*.up.railway.app`.
- [ ] `ALLOW_DEMO_RESET` на проді **не заданий**. Інакше щоночі о 23:00 скидатимуться демо-дані.
- [ ] Фронт: `NEXT_PUBLIC_API_URL` заданий **до збірки**, бо він вшивається під час `npm run build`.
      Хост із нього має бути в `DJANGO_ALLOWED_HOSTS`: саме його Django бачить від проксі фронту.
- [ ] Healthcheck Path `/api/v1/health/` лише на Web. На Worker і Beat порожній.

## 3. Деплой

- [ ] Мерж у `main`. Міграції Web виконує сам на старті.
- [ ] Усі 4 сервіси (Web, Worker, Beat, фронт) на тому самому коміті.

## 4. Дані

Старі записи без ЖК персонал не бачить. На Web, спершу перегляд:

```bash
python manage.py backfill_tenant_orgs
```

- [ ] Список зі знаком `?` розібрано. Якщо ЖК **один**, додай `--default-org SLUG`.
      Якщо кілька, признач людей і будинки руками в Django Admin.

```bash
python manage.py backfill_tenant_orgs --apply
```

- [ ] Є плани білінгу. Якщо таблиця порожня: `python manage.py loaddata billing_initial`.

## 5. Перевірка наживо

- [ ] `curl https://<домен Web>/api/v1/health/` повертає `healthy`.
- [ ] Логи Worker: `ready`, а щогодини `hourly_health_monitor_task ... succeeded`.
- [ ] Логи Beat: `beat: Starting...`.
- [ ] Вхід диспетчером: видно мешканців, заявки, перепустки, пошук знаходить старі записи.
- [ ] Вхід мешканцем: видно лише свій ЖК, створюється заявка, вантажиться фото.
- [ ] Скидання пароля: лист приходить.
- [ ] О 09:00 або 21:00 прийшов звіт у Telegram.
- [ ] У Django Admin вимкнено `seed-demo-reset-nightly`. На проді він лише щоночі пише помилку в лог.

## Якщо пішло не так

Повертай попередній коміт **разом** із базою з бекапу. Сам код без бази відкочувати
ризиковано: стара версія Django не знає нових міграцій.

## Ліміти запитів

Підбір пароля стримує ліміт на акаунт (20 спроб на годину), скидання пароля 3 на годину
на адресу. Ліміти за IP навмисно широкі: за проксі Django може бачити всіх під однією
адресою. Цифри в `server/config/settings/base.py`, `DEFAULT_THROTTLE_RATES`.
