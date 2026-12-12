# Subscription Guard — a Telegram bot that stops unwanted auto-renewals

*[Русская версия](README.ru.md)*

The bot keeps track of your subscriptions and **asks before every charge whether you still need it**.
If you didn't use a service this month, it gives you the cancellation link and reminds you not to top up your
subscriptions card, so the charge simply fails.

```
🔔 Netflix — renews in 3 days (Nov 24, 2026), $15.49.
Did you use it this period?
[✅ Used it — renew]  [❌ No — cancel]
```

Built for the **US, UK and Canada** (English), with a Russian version for Russian-speaking markets.

## Features

- **Reminders at 10 AM your time.** The bot asks N days before each charge and repeats daily until you answer. Each user sets their time zone by sending their location or simply typing what time it is for them (US/Canada can also pick from a list).
- **Cancellation links.** Paste a link straight from the address bar and the bot cleans it up (`claude.ai/new#settings/billing` → `claude.ai/settings/billing`). Links for popular services are built in, with region-specific Amazon links.
- **Savings.** The bot sends the cancellation link, checks back 10 minutes later whether you managed to cancel, and shows right away how much that saves per month and per year. On the 1st of each month you get a summary of last month's savings, per currency.
- **Forward a receipt.** Paste an email or send the `.eml` file. The bot finds the service, amount and billing period.
- **One-time inbox scan** (optional): scans a year of email, sends findings and a report, then asks you to revoke the app password. **The password is never stored.**
- **Your data, your control:** 📤 *Download my data* (JSON) and 🗑 *Delete all my data*, one tap each.
- **Local formats:** `Dec 5, 2026` / `5 Dec 2026`, `$` / `£` / `C$`. In Canada a bare `$` means CAD.
- Multi-user, buttons only, no commands to remember.

## How the inbox scan works

| | |
|---|---|
| Access | IMAP with an **app password**, Inbox only, `readonly` mode, messages read with `BODY.PEEK` (never marked as read) |
| What is read | subject lines of all emails in the period; full text only of emails whose subject looks like a receipt or renewal (≤300 KB, ≤300 emails) |
| Matching | receipt-like subject without promo signals → recurring-payment wording in the body → an amount with a currency |
| Saved | service name, amount, currency, period, email date and subject; email address and counts for the report |
| Never saved | the password (not in the DB, not in logs), email content |
| Afterwards | report + step-by-step instructions to revoke the app password for the user's provider |

Supported: **Gmail, Yahoo Mail, AOL, iCloud**, plus Yandex, Mail.ru, Rambler and any
IMAP server entered manually.
Not supported: **Outlook.com / Hotmail**, because Microsoft no longer allows password sign-in for mail apps, and
**Proton Mail**, which allows IMAP only through Bridge. These users can forward receipts instead.

All mailbox code is in [`mailscan.py`](mailscan.py), about 430 lines that anyone can audit.

## Setup

Python 3.10+ and a token from [@BotFather](https://t.me/BotFather).

```bash
git clone https://github.com/[you]/subs-bot.git && cd subs-bot
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # set BOT_TOKEN, BOT_LANG, REGION
python bot.py
```

Run **one bot per market**: a separate @BotFather token and `.env` for each, e.g. `REGION=US`, `REGION=UK`,
`REGION=CA`. Each can use its own database.

### Configuration (`.env`)

| Variable | Default | Description |
|---|---|---|
| `BOT_TOKEN` | — | bot token |
| `BOT_LANG` | `en` | `en` or `ru` |
| `REGION` | `US` (`RU` if `BOT_LANG=ru`) | `US`, `UK`, `CA`, `RU`: date format, default currency, time zones, Amazon domain |
| `DEFAULT_CURRENCY` | per region | currency for amounts typed without one |
| `TZ_NAME` | first zone of the region | default time zone |
| `REMIND_HOUR` | `10` | local hour for reminders |
| `REMIND_DAYS` | `3` | how many days before a charge to start asking |
| `MAIL_SINCE_DAYS` | `365` | how far back the inbox scan goes |
| `ALLOWED_USERS` | empty (everyone) | comma-separated Telegram IDs to restrict access |
| `DOCS_BASE_URL` | — | URL of the `docs/en` folder; the bot links to `email-check.md` there |
| `SUPPORT_CONTACT` | — | shown under Help |
| `CONSENT_VERSION` | `2026-11-21` | bump when the privacy policy changes |
| `DB_PATH` | `subs.db` | SQLite file |

| Region | Dates | Bare `$` | Default currency | Time zones offered |
|---|---|---|---|---|
| US | `Dec 5, 2026`, input `12/05` | USD | USD | ET, CT, MT, Arizona, PT, Alaska, Hawaii |
| CA | `Dec 5, 2026`, input `12/05` | CAD | CAD | NT, AT, ET, CT, Saskatchewan, MT, PT |
| UK | `5 Dec 2026`, input `05/12` | USD | GBP | UK |
| RU | `05.12.2026` | USD | RUB | `TZ_NAME` |

Month names (`Dec 5`) and ISO dates (`2026-12-05`) work everywhere.

### systemd

```ini
# /etc/systemd/system/subs-bot-us.service
[Unit]
Description=Subscription Guard (US)
After=network-online.target

[Service]
WorkingDirectory=/opt/subs-bot
EnvironmentFile=/opt/subs-bot/.env.us
ExecStart=/opt/subs-bot/venv/bin/python bot.py
Restart=always
User=subsbot

[Install]
WantedBy=multi-user.target
```

### Backups

```bash
sqlite3 subs.db ".backup backup/subs-$(date +%F).db"
```

## Data

SQLite with tables `users` (time zone), `subs`, `proposals` (findings), `mail_reports`, `consents`. Every
row is keyed by Telegram user ID and is removed by *Delete all my data*. What the email check reads and
stores: [How the email check works](docs/en/email-check.md).

## Project layout

```
bot.py            Telegram bot: menus, dialogs, reminders, database
mailscan.py       subscription detection in emails: read-only IMAP + keyword matching
locales/en.py     English UI texts
locales/ru.py     Russian UI texts
docs/en/          How the email check works (English)
docs/ru/          How the email check works (Russian)
SECURITY.md       security model and how to report a vulnerability
```

## Legal

The bot uses Telegram's [Standard Bot Privacy Policy](https://telegram.org/privacy-tpa). The email check is
described in [How the email check works](docs/en/email-check.md). In-bot commands: `/terms` (short terms),
`/paysupport` (payments and refunds — required for Telegram Stars).

## License

[MIT](LICENSE)
