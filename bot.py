"""
Telegram bot that blocks unwanted subscription auto-charges.
Telegram-бот «Блокировщик автосписаний».

- Keeps each user's subscriptions and asks before every charge whether it is still needed.
- Parses receipt e-mails that the user forwards/pastes into the chat or sends as .eml.
- One-off IMAP mailbox scan with an app password. The password is never stored; after the scan
  the bot sends a report and asks the user to revoke the app password.

Language and market are set per deployment: BOT_LANG (en | ru) and REGION (US | UK | CA | RU).
"""
import asyncio
import calendar
import datetime as dt
import html
import io
import json
import logging
import os
import re
import sqlite3
import warnings
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from telegram import (KeyboardButton, BotCommand, InlineKeyboardButton, InlineKeyboardMarkup,
                      ReplyKeyboardMarkup, Update)
from telegram.error import TelegramError
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler,
                          ContextTypes, ConversationHandler, MessageHandler,
                          filters)

import locales

try:  # часовой пояс по координатам, офлайн
    from timezonefinder import TimezoneFinder
    _TZ_FINDER = TimezoneFinder()
except Exception:  # библиотека не установлена — остаётся ввод времени вручную
    _TZ_FINDER = None
import mailscan

load_dotenv()
warnings.filterwarnings("ignore", message=".*per_message=False.*")

# ---------------------------------------------------------------- настройки развёртывания

BOT_LANG = os.getenv("BOT_LANG", "en").lower()
REGION = os.getenv("REGION", "RU" if BOT_LANG == "ru" else "US").upper()

REGIONS = {
    "US": dict(date_order="MDY", currency="USD", dollar="USD", amazon="amazon.com", tz=[
        ("Eastern", "America/New_York"), ("Central", "America/Chicago"), ("Mountain", "America/Denver"),
        ("Arizona", "America/Phoenix"), ("Pacific", "America/Los_Angeles"), ("Alaska", "America/Anchorage"),
        ("Hawaii", "Pacific/Honolulu")]),
    "CA": dict(date_order="MDY", currency="CAD", dollar="CAD", amazon="amazon.ca", tz=[
        ("Newfoundland", "America/St_Johns"), ("Atlantic", "America/Halifax"), ("Eastern", "America/Toronto"),
        ("Central", "America/Winnipeg"), ("Saskatchewan", "America/Regina"), ("Mountain", "America/Edmonton"),
        ("Pacific", "America/Vancouver")]),
    "UK": dict(date_order="DMY", currency="GBP", dollar="USD", amazon="amazon.co.uk",
               tz=[("UK", "Europe/London")]),
    "RU": dict(date_order="DMY", currency="RUB", dollar="USD", amazon="amazon.com",
               tz=[("Default", os.getenv("TZ_NAME", "Asia/Tbilisi"))]),
}
if REGION not in REGIONS:
    raise SystemExit(f"REGION={REGION!r}: US | UK | CA | RU")
R = REGIONS[REGION]
R["currency"] = os.getenv("DEFAULT_CURRENCY", R["currency"]).upper()
DEFAULT_TZ = os.getenv("TZ_NAME") or R["tz"][0][1]
ASK_TZ = len(R["tz"]) > 1          # в США и Канаде несколько часовых поясов — спрашиваем
mailscan.DOLLAR_CURRENCY = R["dollar"]
mailscan.DATE_ORDER = R["date_order"]

L = locales.load(BOT_LANG)


def T(key: str, **kw) -> str:
    s = L[key]
    return s.format(**kw) if kw else s


TOKEN = os.environ.get("BOT_TOKEN", "")
ALLOWED_USERS = {int(x) for x in re.findall(r"\d+", os.getenv("ALLOWED_USERS", ""))}
LEGACY_OWNER_ID = int(os.getenv("OWNER_ID", "0") or 0)
REMIND_HOUR = int(os.getenv("REMIND_HOUR", "10"))
REMIND_DAYS = int(os.getenv("REMIND_DAYS", "3"))
FOLLOWUP_MIN = int(os.getenv("FOLLOWUP_MIN", "10"))              # через сколько спросить «отписался?»
SAVINGS_HORIZON_MONTHS = int(os.getenv("SAVINGS_HORIZON_MONTHS", "12"))  # сколько месяцев считаем экономию
DB_PATH = os.getenv("DB_PATH", "subs.db")
MAIL_SINCE_DAYS = int(os.getenv("MAIL_SINCE_DAYS", "365"))
DOCS_BASE_URL = os.getenv("DOCS_BASE_URL", "").rstrip("/")
SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "")
CONSENT_VERSION = os.getenv("CONSENT_VERSION", "2026-11-21")

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("subs-bot")

PERIOD_LABELS: dict[str, str] = L["period_labels"]
BTN_ADD, BTN_LIST, BTN_CHECK, BTN_MAIL, BTN_HELP = (
    L["btn_add"], L["btn_list"], L["btn_check"], L["btn_mail"], L["btn_help"])
BTN_CANCEL, BTN_USE_KNOWN, BTN_NO_LINK = L["btn_cancel"], L["btn_use_known"], L["btn_no_link"]
BTN_SKIP, BTN_SEND_LOCATION = L["btn_skip"], L["btn_send_location"]
MENU_BUTTONS = [BTN_ADD, BTN_LIST, BTN_CHECK, BTN_MAIL, BTN_HELP]
MAIN_MENU = ReplyKeyboardMarkup([[BTN_ADD, BTN_LIST], [BTN_MAIL, BTN_CHECK], [BTN_HELP]],
                                resize_keyboard=True, is_persistent=True)
CANCEL_KB = ReplyKeyboardMarkup([[BTN_CANCEL]], resize_keyboard=True)


def esc(s) -> str:
    return html.escape(str(s or ""))


def exact(*labels: str) -> filters.MessageFilter:
    return filters.Regex("^(" + "|".join(re.escape(x) for x in labels) + ")$")


def email_check_url() -> str:
    return f"{DOCS_BASE_URL}/email-check.md"


async def paysupport_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    contact = esc(SUPPORT_CONTACT) if SUPPORT_CONTACT else L["no_contact"]
    await update.message.reply_text(T("paysupport", contact=contact), parse_mode="HTML",
                                    disable_web_page_preview=True)


async def terms_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    extra = T("terms_email_check", url=email_check_url()) if DOCS_BASE_URL else ""
    await update.message.reply_text(T("terms", email_check=extra), parse_mode="HTML",
                                    disable_web_page_preview=True)


def docs_links() -> str:
    if not DOCS_BASE_URL:
        return ""
    return " · ".join(f'<a href="{DOCS_BASE_URL}/{f}">{esc(t)}</a>' for f, t in L["docs"])


# ---------------------------------------------------------------- база

def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            tz          TEXT NOT NULL,
            created_at  TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS subs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            name        TEXT NOT NULL,
            amount      REAL NOT NULL,
            currency    TEXT NOT NULL,
            next_date   TEXT NOT NULL,
            anchor_day  INTEGER NOT NULL,
            period      TEXT NOT NULL,
            cancel_url  TEXT,
            status      TEXT NOT NULL DEFAULT 'active',
            decision    TEXT,
            asked_date  TEXT,
            notified_date TEXT
        );
        CREATE TABLE IF NOT EXISTS proposals (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            key         TEXT NOT NULL,
            name        TEXT NOT NULL,
            amount      REAL NOT NULL,
            currency    TEXT NOT NULL,
            last_date   TEXT NOT NULL,
            period      TEXT NOT NULL,
            is_trial    INTEGER NOT NULL DEFAULT 0,
            subject     TEXT,
            status      TEXT NOT NULL DEFAULT 'new',
            UNIQUE(user_id, key)
        );
        CREATE TABLE IF NOT EXISTS mail_reports (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            email       TEXT NOT NULL,
            scanned_at  TEXT NOT NULL,
            since       TEXT NOT NULL,
            total       INTEGER NOT NULL,
            opened      INTEGER NOT NULL,
            found       INTEGER NOT NULL,
            proposed    INTEGER NOT NULL,
            revoked_at  TEXT
        );
        CREATE TABLE IF NOT EXISTS consents (
            user_id     INTEGER NOT NULL,
            kind        TEXT NOT NULL,
            version     TEXT NOT NULL,
            given_at    TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS savings (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER NOT NULL,
            sub_id      INTEGER,
            name        TEXT NOT NULL,
            amount      REAL NOT NULL,
            currency    TEXT NOT NULL,
            period      TEXT NOT NULL,
            anchor_day  INTEGER NOT NULL,
            first_date  TEXT NOT NULL,          -- первое списание, которого не было
            cancelled_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS monthly_sent (
            user_id     INTEGER NOT NULL,
            month       TEXT NOT NULL,          -- YYYY-MM, за который отправлен отчёт
            PRIMARY KEY (user_id, month)
        );
        DROP TABLE IF EXISTS mail_accounts;
    """)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(subs)")}
    if "user_id" not in cols:
        conn.execute("ALTER TABLE subs ADD COLUMN user_id INTEGER")
    if "purpose" not in cols:  # «для чего пользуюсь» — подсказка в напоминании
        conn.execute("ALTER TABLE subs ADD COLUMN purpose TEXT")
    if LEGACY_OWNER_ID:
        conn.execute("UPDATE subs SET user_id=? WHERE user_id IS NULL", (LEGACY_OWNER_ID,))
    conn.commit()
    return conn


USER_TABLES = ("subs", "proposals", "mail_reports", "consents", "users", "savings", "monthly_sent")


def delete_user_data(conn: sqlite3.Connection, user_id: int) -> dict[str, int]:
    counts = {t: conn.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,)).rowcount for t in USER_TABLES}
    conn.commit()
    return counts


def export_user_data(conn: sqlite3.Connection, user_id: int) -> dict:
    return {"exported_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "telegram_user_id": user_id,
            **{t: [dict(r) for r in conn.execute(f"SELECT * FROM {t} WHERE user_id=?", (user_id,))]
               for t in USER_TABLES}}


# ---------------------------------------------------------------- время пользователя

def user_tz(user_id: int, conn: sqlite3.Connection | None = None) -> ZoneInfo:
    c = conn or db()
    row = c.execute("SELECT tz FROM users WHERE user_id=?", (user_id,)).fetchone()
    if conn is None:
        c.close()
    try:
        return ZoneInfo(row["tz"] if row else DEFAULT_TZ)
    except Exception:
        return ZoneInfo(DEFAULT_TZ)


def has_tz(user_id: int) -> bool:
    with db() as conn:
        return conn.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,)).fetchone() is not None


def set_tz(user_id: int, tz: str) -> None:
    with db() as conn:
        conn.execute("INSERT INTO users (user_id, tz, created_at) VALUES (?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET tz=excluded.tz",
                     (user_id, tz, dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")))


def today_for(user_id: int) -> dt.date:
    return dt.datetime.now(user_tz(user_id)).date()


def now_iso(user_id: int | None = None) -> str:
    tz = user_tz(user_id) if user_id else ZoneInfo(DEFAULT_TZ)
    return dt.datetime.now(tz).isoformat(timespec="minutes")


# Зоны, которые выбираем первыми, когда пользователь пишет только своё время (смещение от UTC).
PREFERRED_ZONES = [
    "Europe/London", "Europe/Lisbon", "Europe/Berlin", "Europe/Kaliningrad", "Europe/Kyiv", "Europe/Moscow",
    "Europe/Istanbul", "Asia/Tbilisi", "Asia/Yerevan", "Asia/Baku", "Asia/Dubai", "Europe/Samara",
    "Asia/Tashkent", "Asia/Yekaterinburg", "Asia/Almaty", "Asia/Kolkata", "Asia/Kathmandu", "Asia/Omsk",
    "Asia/Novosibirsk", "Asia/Bangkok", "Asia/Krasnoyarsk", "Asia/Shanghai", "Asia/Irkutsk", "Asia/Tokyo",
    "Asia/Yakutsk", "Australia/Sydney", "Asia/Vladivostok", "Asia/Magadan", "Asia/Kamchatka",
    "Pacific/Auckland", "Atlantic/Azores", "America/Sao_Paulo", "America/St_Johns", "America/Halifax",
    "America/New_York", "America/Chicago", "America/Denver", "America/Phoenix", "America/Los_Angeles",
    "America/Anchorage", "Pacific/Honolulu", "UTC",
]


def tz_from_location(lat: float, lon: float) -> str | None:
    if _TZ_FINDER is None:
        return None
    try:
        return _TZ_FINDER.timezone_at(lat=lat, lng=lon)
    except Exception:
        return None


def offset_from_local_time(text: str, utc_now: dt.datetime) -> int | None:
    """«14:35», «14.35», «9», «2:35 pm» → смещение от UTC в минутах (кратно 15)."""
    m = re.fullmatch(r"\s*(\d{1,2})(?:[:.\s](\d{2}))?\s*([ap]\.?\s?m\.?)?\s*", text.strip().lower())
    if not m:
        return None
    h, mi = int(m[1]), int(m[2] or 0)
    if m[3]:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m[3].startswith("p") else 0)
    if h > 23 or mi > 59:
        return None
    if m[2] is None:  # написали только час — минуты считаем совпадающими
        mi = utc_now.minute
    diff = (h * 60 + mi) - (utc_now.hour * 60 + utc_now.minute)
    diff = (diff + 720) % 1440 - 720          # в диапазон −12:00…+12:00
    if diff < -12 * 60 + 15:                   # +12…+14 (Новая Зеландия, Кирибати)
        diff += 1440
    return round(diff / 15) * 15


def _zone_with_offset(minutes: int, utc_now: dt.datetime) -> str | None:
    import zoneinfo
    target = dt.timedelta(minutes=minutes)
    names = [z for _, z in R["tz"]] + PREFERRED_ZONES + sorted(
        n for n in zoneinfo.available_timezones()
        if "/" in n and not n.startswith(("Etc/", "SystemV/", "posix/", "right/")))
    for name in names:
        try:
            if utc_now.astimezone(ZoneInfo(name)).utcoffset() == target:
                return name
        except Exception:
            continue
    return None


def zone_for_offset(minutes: int, utc_now: dt.datetime) -> str:
    """Зона с таким смещением; если часы пользователя чуть врут — ближайшая по получасу, потом по часу."""
    for step in (15, 30, 60):
        name = _zone_with_offset(round(minutes / step) * step, utc_now)
        if name:
            return name
    return "UTC"


def tz_human(name: str) -> str:
    off = dt.datetime.now(ZoneInfo(name)).utcoffset() or dt.timedelta(0)
    total = int(off.total_seconds() // 60)
    sign, total = ("+" if total >= 0 else "−"), abs(total)
    h, m = divmod(total, 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "") + f" ({name})"


def tz_reply_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup([[KeyboardButton(BTN_SEND_LOCATION, request_location=True)], [BTN_SKIP]],
                               resize_keyboard=True, one_time_keyboard=True)


def tz_kb() -> InlineKeyboardMarkup:
    rows, row = [], []
    for i, (label, _) in enumerate(R["tz"]):
        row.append(InlineKeyboardButton(L["tz_labels"].get(label, label), callback_data=f"tz:{i}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    return InlineKeyboardMarkup(rows + ([row] if row else []))


# ---------------------------------------------------------------- даты

def add_period(d: dt.date, period: str, anchor_day: int) -> dt.date:
    n, unit = int(period[:-1]), period[-1]
    if unit == "d":
        return d + dt.timedelta(days=n)
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return dt.date(y, m, min(anchor_day, calendar.monthrange(y, m)[1]))


def next_after(last: dt.date, period: str, today: dt.date) -> dt.date:
    nd = last
    while nd <= today:
        nd = add_period(nd, period, last.day)
    return nd


_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"


def parse_date(text: str, today: dt.date) -> dt.date | None:
    """ISO 2026-12-05, «Dec 5», «5 Dec 2026», числа в порядке региона (US/CA 12/05, UK/RU 05.12)."""
    t = text.strip().lower()
    y = mo = d = None
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := re.fullmatch(rf"{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?(?:\s+(\d{{4}}))?", t):
        mo, d, y = mailscan.MONTHS_EN[m[1][:3]], int(m[2]), m[3] and int(m[3])
    elif m := re.fullmatch(rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON},?(?:\s+(\d{{4}}))?", t):
        d, mo, y = int(m[1]), mailscan.MONTHS_EN[m[2][:3]], m[3] and int(m[3])
    elif m := re.fullmatch(r"(\d{1,2})[./-](\d{1,2})(?:[./-](\d{2,4}))?", t):
        a, b = int(m[1]), int(m[2])
        d, mo = (a, b) if R["date_order"] == "DMY" else (b, a)
        if m[3]:
            y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
    else:
        return None
    try:
        if y:
            return dt.date(y, mo, d)
        cand = dt.date(today.year, mo, d)
        return cand if cand >= today else dt.date(today.year + 1, mo, d)
    except ValueError:
        return None


def parse_period(text: str) -> str | None:
    t = text.strip()
    if t in PERIOD_LABELS:
        return PERIOD_LABELS[t]
    m = re.fullmatch(r"(\d{1,3})\s*([dmдм])\w*", t.lower())
    return m[1] + ("d" if m[2] in "dд" else "m") if m else None


def period_human(p: str) -> str:
    n, u = int(p[:-1]), p[-1]
    names = L["period_names"]
    if u == "d":
        return names["week"] if n == 7 else T("period_days", n=n)
    return names.get(f"{n}m") or T("period_months", n=n)


MONTH_ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fmt(d) -> str:
    if isinstance(d, str):
        d = dt.date.fromisoformat(d[:10])
    if BOT_LANG == "ru":
        return d.strftime("%d.%m.%Y")
    if R["date_order"] == "MDY":
        return f"{MONTH_ABBR[d.month - 1]} {d.day}, {d.year}"
    return f"{d.day} {MONTH_ABBR[d.month - 1]} {d.year}"


def when_text(next_date: str, today: dt.date) -> str:
    days = (dt.date.fromisoformat(next_date) - today).days
    if days <= 0:
        return L["when_today"]
    if days == 1:
        return L["when_tomorrow"]
    return T("when_in_days", n=days, date=fmt(next_date))


def money(amount: float, currency: str) -> str:
    sym = {"USD": "$", "GBP": "£", "EUR": "€", "CAD": "C$"}.get(currency)
    if BOT_LANG == "en" and sym:
        if currency == "USD" and REGION == "CA":
            sym = "US$"
        return f"{sym}{amount:,.2f}"
    return f"{amount:g} {currency}"


def money_total(amount: float, currency: str) -> str:
    """Итог в месяц: всегда два знака после точки."""
    return money(amount, currency) if BOT_LANG == "en" and currency in ("USD", "GBP", "EUR", "CAD") \
        else f"{amount:,.2f} {currency}".replace(",", " ")


def parse_amount_input(text: str) -> tuple[float, str] | None:
    found = mailscan.find_amount(text)
    if found:
        return found
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d{1,2})?)\s*", text)
    if m:
        return float(m[1].replace(",", ".")), R["currency"]
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d{1,2})?)\s*([A-Za-z]{3})\s*", text)
    if m:
        return float(m[1].replace(",", ".")), m[2].upper()
    return None


# ---------------------------------------------------------------- ссылки

TRACKING_PARAMS = re.compile(r"^(utm_\w+|fbclid|gclid|yclid|mc_\w+|ref|ref_src)$", re.I)


def known_cancel_urls() -> dict[str, str]:
    a = R["amazon"]
    return {
        "claude": "https://claude.ai/settings/billing",
        "spotify": "https://www.spotify.com/account/subscription/",
        "netflix": "https://www.netflix.com/cancelplan",
        "youtube": "https://www.youtube.com/paid_memberships",
        "google play": "https://play.google.com/store/account/subscriptions",
        "app store": "https://apps.apple.com/account/subscriptions",
        "apple": "https://apps.apple.com/account/subscriptions",
        "icloud": "https://apps.apple.com/account/subscriptions",
        "amazon prime": f"https://www.{a}/gp/primecentral",
        "prime video": f"https://www.{a}/gp/primecentral",
        "hulu": "https://secure.hulu.com/account",
        "disney": "https://www.disneyplus.com/account",
        "adobe": "https://account.adobe.com/plans",
        "xbox": "https://account.microsoft.com/services",
        "microsoft 365": "https://account.microsoft.com/services",
    }


def known_cancel_url(name: str) -> str | None:
    n = name.lower()
    return next((url for key, url in known_cancel_urls().items() if key in n), None)


def normalize_url(text: str) -> str | None:
    """https://claude.ai/new#settings/billing -> https://claude.ai/settings/billing; drops utm_*."""
    m = re.search(r"(https?://\S+|(?:www\.)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?)", text.strip())
    if not m:
        return None
    raw = m[1].rstrip(").,;»\"'")
    if not raw.lower().startswith("http"):
        raw = "https://" + raw
    u = urlsplit(raw)
    if not u.netloc or "." not in u.netloc:
        return None
    path, query, frag = u.path, u.query, u.fragment
    if frag and not frag.startswith("/") and "/" in frag and " " not in frag:
        path, _, query = frag.partition("?")
        path, frag = "/" + path, ""
    query = urlencode([(k, v) for k, v in parse_qsl(query, keep_blank_values=True)
                       if not TRACKING_PARAMS.match(k)])
    return urlunsplit(("https", u.netloc.lower(), path or "/", query, frag))


# ---------------------------------------------------------------- напоминания

# ---------------------------------------------------------------- экономия

def monthly_equiv(amount: float, period: str) -> float:
    n, u = int(period[:-1]), period[-1]
    return amount * (30 / n if u == "d" else 1 / n)


def record_saving(conn: sqlite3.Connection, s, today: dt.date) -> None:
    """Подписка отменена: с её ближайшего списания считаем деньги сэкономленными."""
    if conn.execute("SELECT 1 FROM savings WHERE sub_id=?", (s["id"],)).fetchone():
        return
    conn.execute("INSERT INTO savings (user_id, sub_id, name, amount, currency, period, anchor_day, first_date, "
                 "cancelled_at) VALUES (?,?,?,?,?,?,?,?,?)",
                 (s["user_id"], s["id"], s["name"], s["amount"], s["currency"], s["period"], s["anchor_day"],
                  s["next_date"], today.isoformat()))


def savings_monthly_now(conn: sqlite3.Connection, user_id: int, today: dt.date) -> dict[str, float]:
    """Сколько в месяц экономят все отмены, которые ещё в горизонте подсчёта."""
    out: dict[str, float] = {}
    for r in conn.execute("SELECT * FROM savings WHERE user_id=?", (user_id,)):
        first = dt.date.fromisoformat(r["first_date"])
        if add_period(first, f"{SAVINGS_HORIZON_MONTHS}m", first.day) > today:
            out[r["currency"]] = out.get(r["currency"], 0) + monthly_equiv(r["amount"], r["period"])
    return out


def savings_between(conn: sqlite3.Connection, user_id: int, start: dt.date, end: dt.date):
    """Сумма списаний, которых не было в [start, end), по валютам + названия сервисов."""
    totals: dict[str, float] = {}
    names: list[str] = []
    for r in conn.execute("SELECT * FROM savings WHERE user_id=? ORDER BY first_date", (user_id,)):
        d = first = dt.date.fromisoformat(r["first_date"])
        limit = add_period(first, f"{SAVINGS_HORIZON_MONTHS}m", first.day)
        hit = False
        while d < end and d < limit:
            if d >= start:
                totals[r["currency"]] = totals.get(r["currency"], 0) + r["amount"]
                hit = True
            d = add_period(d, r["period"], r["anchor_day"])
        if hit and r["name"] not in names:
            names.append(r["name"])
    return totals, names


def money_column(totals: dict[str, float]) -> str:
    items = [esc(money_total(v, k)) for k, v in totals.items()]
    return " " + items[0] if len(items) == 1 else "\n" + "\n".join(items)


def saved_text(conn: sqlite3.Connection, s, today: dt.date) -> str:
    yearly = monthly_equiv(s["amount"], s["period"]) * 12
    key = "saved_now_year" if s["period"] == "12m" else "saved_now"
    text = T(key, name=esc(s["name"]), price=esc(money(s["amount"], s["currency"])),
             period=period_human(s["period"]), yearly=esc(money_total(yearly, s["currency"])))
    total = savings_monthly_now(conn, s["user_id"], today)
    if total:
        text += T("saved_total", total=money_column(total))
    return text


def cancel_and_save(conn: sqlite3.Connection, s, today: dt.date) -> str:
    conn.execute("UPDATE subs SET status='cancelled' WHERE id=?", (s["id"],))
    record_saving(conn, s, today)
    conn.commit()
    return saved_text(conn, s, today)


def plan_actions(conn: sqlite3.Connection, today: dt.date, user_id: int | None = None):
    q, args = "SELECT * FROM subs WHERE status='active'", ()
    if user_id is not None:
        q, args = q + " AND user_id=?", (user_id,)
    actions = []
    for s in conn.execute(q, args).fetchall():
        nd = dt.date.fromisoformat(s["next_date"])
        if nd < today:
            if s["decision"] == "cancel":
                # решили не продлевать, дата прошла — платёж не прошёл или подписку отменили
                conn.execute("UPDATE subs SET status='cancelled' WHERE id=?", (s["id"],))
                record_saving(conn, s, today)
                actions.append(("auto_cancelled", s))
                continue
            while nd < today:
                nd = add_period(nd, s["period"], s["anchor_day"])
            conn.execute("UPDATE subs SET next_date=?, decision=NULL, asked_date=NULL, notified_date=NULL "
                         "WHERE id=?", (nd.isoformat(), s["id"]))
            s = conn.execute("SELECT * FROM subs WHERE id=?", (s["id"],)).fetchone()
        days_left = (nd - today).days
        if s["decision"] is None and days_left <= REMIND_DAYS and s["asked_date"] != today.isoformat():
            conn.execute("UPDATE subs SET asked_date=? WHERE id=?", (today.isoformat(), s["id"]))
            actions.append(("ask", s))
        elif s["decision"] == "renew" and days_left <= 1 and s["notified_date"] is None:
            conn.execute("UPDATE subs SET notified_date=? WHERE id=?", (today.isoformat(), s["id"]))
            actions.append(("topup", s))
    conn.commit()
    return actions


def ask_keyboard(sid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(L["btn_renew"], callback_data=f"r:{sid}"),
        InlineKeyboardButton(L["btn_cancel_sub"], callback_data=f"c:{sid}"),
    ]])


async def safe_send(bot, chat_id: int, text: str, **kw):
    try:
        return await bot.send_message(chat_id, text, parse_mode="HTML", disable_web_page_preview=True, **kw)
    except TelegramError as e:
        log.warning("send to %s failed: %s", chat_id, e)


async def send_reminders_for(bot, user_id: int) -> int:
    today = today_for(user_id)
    with db() as conn:
        actions = plan_actions(conn, today, user_id)
    for kind, s in actions:
        args = dict(name=esc(s["name"]), when=when_text(s["next_date"], today),
                    price=esc(money(s["amount"], s["currency"])),
                    purpose=f"\n📝 <i>{esc(s['purpose'])}</i>" if s["purpose"] else "")
        if kind == "ask":
            await safe_send(bot, user_id, T("remind_ask", **args), reply_markup=ask_keyboard(s["id"]))
        elif kind == "topup":
            await safe_send(bot, user_id, T("remind_topup", **args))
        elif kind == "auto_cancelled":
            with db() as conn:
                await safe_send(bot, user_id, T("auto_cancelled", name=args["name"]) + "\n\n" +
                                saved_text(conn, s, today))
    return len(actions)


def users_due(conn: sqlite3.Connection, utc_now: dt.datetime) -> list[int]:
    """Пользователи, у которых сейчас REMIND_HOUR по их времени."""
    ids = [r[0] for r in conn.execute("SELECT DISTINCT user_id FROM subs WHERE status='active' "
                                      "AND user_id IS NOT NULL")]
    tzs = {r["user_id"]: r["tz"] for r in conn.execute("SELECT user_id, tz FROM users")}
    due = []
    for uid in ids:
        try:
            tz = ZoneInfo(tzs.get(uid, DEFAULT_TZ))
        except Exception:
            tz = ZoneInfo(DEFAULT_TZ)
        if utc_now.astimezone(tz).hour == REMIND_HOUR:
            due.append(uid)
    return due


def monthly_reports_due(conn: sqlite3.Connection, utc_now: dt.datetime) -> list[tuple[int, str]]:
    """1-е число, REMIND_HOUR по времени пользователя → (user_id, текст отчёта за прошлый месяц)."""
    out = []
    for (uid,) in conn.execute("SELECT DISTINCT user_id FROM savings").fetchall():
        local = utc_now.astimezone(user_tz(uid, conn))
        if local.day != 1 or local.hour != REMIND_HOUR:
            continue
        end = local.date()
        start = (end - dt.timedelta(days=1)).replace(day=1)
        key = start.strftime("%Y-%m")
        if conn.execute("SELECT 1 FROM monthly_sent WHERE user_id=? AND month=?", (uid, key)).fetchone():
            continue
        conn.execute("INSERT INTO monthly_sent (user_id, month) VALUES (?,?)", (uid, key))
        totals, names = savings_between(conn, uid, start, end)
        if totals:
            out.append((uid, T("monthly_report", month=L["month_names"][start.month - 1],
                               total=money_column(totals), names=esc(", ".join(names)))))
    conn.commit()
    return out


async def reminders_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    now = dt.datetime.now(dt.timezone.utc)
    with db() as conn:
        due = users_due(conn, now)
        reports = monthly_reports_due(conn, now)
    for uid, text in reports:
        await safe_send(context.bot, uid, text)
    for uid in due:
        await send_reminders_for(context.bot, uid)


async def cancel_followup_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    uid, sid = context.job.data
    with db() as conn:
        s = conn.execute("SELECT * FROM subs WHERE id=? AND user_id=?", (sid, uid)).fetchone()
    if s and s["status"] == "active" and s["decision"] == "cancel":
        await safe_send(context.bot, uid, T("followup_q", name=esc(s["name"])), reply_markup=followup_kb(sid))


def followup_kb(sid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(L["btn_fu_yes"], callback_data=f"x:{sid}")],
                                 [InlineKeyboardButton(L["btn_fu_later"], callback_data=f"l:{sid}")],
                                 [InlineKeyboardButton(L["btn_fu_keep"], callback_data=f"r:{sid}")]])


def schedule_followup(context: ContextTypes.DEFAULT_TYPE, uid: int, sid: int, minutes: int) -> None:
    if context.job_queue is None:
        return
    for j in context.job_queue.get_jobs_by_name(f"fu:{sid}"):
        j.schedule_removal()
    context.job_queue.run_once(cancel_followup_job, when=minutes * 60, data=(uid, sid), name=f"fu:{sid}")


# ---------------------------------------------------------------- находки

def active_keys(conn, user_id: int) -> set[str]:
    return {mailscan.name_key(r["name"]) for r in
            conn.execute("SELECT name FROM subs WHERE user_id=? AND status='active'", (user_id,))}


def already_subscribed(key: str, existing: set[str]) -> bool:
    return key in existing or any(len(k) >= 4 and (key in k or k in key) for k in existing)


def insert_proposal(conn, user_id: int, c) -> int:
    return conn.execute(
        "INSERT INTO proposals (user_id, key, name, amount, currency, last_date, period, is_trial, subject) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (user_id, c.key, c.name, c.amount, c.currency, c.date.isoformat(), c.period, int(c.is_trial),
         c.subject)).lastrowid


def store_candidates(conn: sqlite3.Connection, user_id: int, cands) -> list[sqlite3.Row]:
    existing = active_keys(conn, user_id)
    new_ids = []
    for c in mailscan.latest_per_service(cands):
        if already_subscribed(c.key, existing):
            continue
        row = conn.execute("SELECT * FROM proposals WHERE user_id=? AND key=?", (user_id, c.key)).fetchone()
        if row:
            if row["status"] == "new" and c.date.isoformat() > row["last_date"]:
                conn.execute("UPDATE proposals SET amount=?, currency=?, last_date=?, period=? WHERE id=?",
                             (c.amount, c.currency, c.date.isoformat(), c.period, row["id"]))
            continue
        new_ids.append(insert_proposal(conn, user_id, c))
    conn.commit()
    if not new_ids:
        return []
    marks = ",".join("?" * len(new_ids))
    return conn.execute(f"SELECT * FROM proposals WHERE id IN ({marks}) ORDER BY last_date DESC",
                        new_ids).fetchall()


def store_manual(conn: sqlite3.Connection, user_id: int, c) -> tuple[str, sqlite3.Row | None]:
    if already_subscribed(c.key, active_keys(conn, user_id)):
        return "exists", None
    row = conn.execute("SELECT id FROM proposals WHERE user_id=? AND key=?", (user_id, c.key)).fetchone()
    if row:
        conn.execute("UPDATE proposals SET name=?, amount=?, currency=?, last_date=?, period=?, is_trial=?, "
                     "subject=?, status='new' WHERE id=?",
                     (c.name, c.amount, c.currency, c.date.isoformat(), c.period, int(c.is_trial), c.subject,
                      row["id"]))
        pid = row["id"]
    else:
        pid = insert_proposal(conn, user_id, c)
    conn.commit()
    return "ok", conn.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()


def proposal_text(p: sqlite3.Row, source_key: str = "src_mail") -> str:
    return T("proposal", source=L[source_key], name=esc(p["name"]), price=esc(money(p["amount"], p["currency"])),
             period=period_human(p["period"]), date=fmt(p["last_date"]), subject=esc(p["subject"]),
             trial=L["proposal_trial"] if p["is_trial"] else "")


def proposal_kb(pid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(L["btn_prop_add"], callback_data=f"pa:{pid}"),
        InlineKeyboardButton(L["btn_prop_no"], callback_data=f"pn:{pid}"),
    ]])


# ---------------------------------------------------------------- разовая проверка почты

MAX_PROPOSALS_SHOWN = 10
_scanning: set[int] = set()


def provider_text(p: mailscan.Provider | None, kind: str) -> str:
    texts = L["providers"].get(p.id, {}) if p else {}
    return texts.get(kind) or L["providers"]["_generic"][kind]


def report_text(email_addr: str, stats: mailscan.ScanStats, proposed: int, today: dt.date) -> str:
    return T("report", email=esc(email_addr), since=fmt(stats.since), until=fmt(today), total=stats.total,
             opened=stats.opened, found=stats.found, proposed=proposed)


def revoke_text(provider: mailscan.Provider | None) -> str:
    return T("revoke", how=esc(provider_text(provider, "revoke")))


async def scan_once(bot, user_id: int, email_addr: str, host: str, password: str,
                    provider: mailscan.Provider | None) -> None:
    """The password exists only as this argument; it is never written anywhere."""
    _scanning.add(user_id)
    try:
        try:
            cands, _, _, stats = await asyncio.to_thread(
                mailscan.scan, host, email_addr, password, since_days=MAIL_SINCE_DAYS)
        except mailscan.AuthError:
            await safe_send(bot, user_id, T("scan_auth_failed", mail=BTN_MAIL))
            return
        except Exception as e:
            log.warning("mail scan %s failed: %s", user_id, type(e).__name__)
            await safe_send(bot, user_id, T("scan_failed", err=esc(e)))
            return
        finally:
            password = None  # noqa: F841

        with db() as conn:
            new = store_candidates(conn, user_id, cands)
            report_id = conn.execute(
                "INSERT INTO mail_reports (user_id, email, scanned_at, since, total, opened, found, proposed) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (user_id, email_addr, now_iso(user_id), stats.since.isoformat(), stats.total, stats.opened,
                 stats.found, len(new))).lastrowid
        for p in new[:MAX_PROPOSALS_SHOWN]:
            await safe_send(bot, user_id, proposal_text(p), reply_markup=proposal_kb(p["id"]))
        if len(new) > MAX_PROPOSALS_SHOWN:
            await safe_send(bot, user_id, T("more_found", n=len(new) - MAX_PROPOSALS_SHOWN, mail=BTN_MAIL))
        if not new:
            await safe_send(bot, user_id, L["nothing_new"])
        await safe_send(bot, user_id, report_text(email_addr, stats, len(new), today_for(user_id)))
        await safe_send(bot, user_id, revoke_text(provider), reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton(L["btn_revoked"], callback_data=f"mr:{report_id}")]]))
    finally:
        _scanning.discard(user_id)


# ---------------------------------------------------------------- команды

def help_text() -> str:
    return T("help", add=BTN_ADD, list=BTN_LIST, mail=BTN_MAIL, check=BTN_CHECK, days=REMIND_DAYS,
             hour=hour_label(REMIND_HOUR))


def hour_label(h: int) -> str:
    if BOT_LANG == "en" and REGION in ("US", "CA"):
        return f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"
    return f"{h}:00"


def help_kb() -> InlineKeyboardMarkup:
    rows = []
    if DOCS_BASE_URL:
        rows.append([InlineKeyboardButton(L["btn_docs"], url=email_check_url())])
    rows.append([InlineKeyboardButton(L["btn_tz"], callback_data="h:tz")])
    rows.append([InlineKeyboardButton(L["btn_export"], callback_data="h:export")])
    rows.append([InlineKeyboardButton(L["btn_delete_all"], callback_data="h:delete")])
    return InlineKeyboardMarkup(rows)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    uid = update.effective_user.id
    await update.message.reply_text(help_text(), parse_mode="HTML", reply_markup=MAIN_MENU)
    extra = T("support", contact=esc(SUPPORT_CONTACT)) if SUPPORT_CONTACT else ""
    await update.message.reply_text(L["data_and_docs"] + extra, parse_mode="HTML", reply_markup=help_kb())
    if not has_tz(uid):
        return await ask_tz(update.effective_chat)
    return ConversationHandler.END


async def list_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    today = today_for(uid)
    with db() as conn:
        rows = conn.execute("SELECT * FROM subs WHERE status='active' AND user_id=? ORDER BY next_date",
                            (uid,)).fetchall()
    if not rows:
        await update.message.reply_text(T("list_empty", add=BTN_ADD, mail=BTN_MAIL), reply_markup=MAIN_MENU)
        return
    lines, buttons, totals = [], [], {}
    for s in rows:
        mark = {"renew": " ✅", "cancel": " ❌"}.get(s["decision"], "")
        lines.append(T("list_line", name=esc(s["name"]), mark=mark, price=esc(money(s["amount"], s["currency"])),
                       period=period_human(s["period"]), when=when_text(s["next_date"], today))
                     + (f"\n<i>📝 {esc(s['purpose'])}</i>" if s["purpose"] else ""))
        buttons.append([InlineKeyboardButton(f"📅 {s['name'][:22]}", callback_data=f"e:{s['id']}"),
                        InlineKeyboardButton("🔗", callback_data=f"u:{s['id']}"),
                        InlineKeyboardButton("✏️", callback_data=f"w:{s['id']}"),
                        InlineKeyboardButton("🗑", callback_data=f"d:{s['id']}")])
        n, u = int(s["period"][:-1]), s["period"][-1]
        totals[s["currency"]] = totals.get(s["currency"], 0) + s["amount"] * (30 / n if u == "d" else 1 / n)
    items = [esc(money_total(v, k)) for k, v in totals.items()]
    lines.append(T("list_total", total=" " + items[0] if len(items) == 1 else "\n" + "\n".join(items)))
    await update.message.reply_text("\n".join(lines), parse_mode="HTML",
                                    reply_markup=InlineKeyboardMarkup(buttons))


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    with db() as conn:
        conn.execute("UPDATE subs SET asked_date=NULL WHERE decision IS NULL AND user_id=?", (uid,))
    if not await send_reminders_for(context.bot, uid):
        await update.message.reply_text(T("check_none", days=REMIND_DAYS), reply_markup=MAIN_MENU)


async def mail_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    with db() as conn:
        last = conn.execute("SELECT * FROM mail_reports WHERE user_id=? ORDER BY id DESC LIMIT 1",
                            (uid,)).fetchone()
        pending = conn.execute("SELECT COUNT(*) FROM proposals WHERE user_id=? AND status='new'",
                               (uid,)).fetchone()[0]
    text = L["mail_intro"]
    if last:
        text += T("mail_last", date=fmt(last["scanned_at"]), email=esc(last["email"]), total=last["total"],
                  proposed=last["proposed"])
    rows = [[InlineKeyboardButton(L["btn_scan"], callback_data="m:connect")]]
    if pending:
        rows.append([InlineKeyboardButton(T("btn_found", n=pending), callback_data="m:found")])
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows))


# ---------------------------------------------------------------- кнопки

async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    uid = q.from_user.id
    action, sid = q.data.split(":")
    sid = int(sid)
    with db() as conn:
        s = conn.execute("SELECT * FROM subs WHERE id=? AND user_id=?", (sid, uid)).fetchone()
        if not s:
            await q.answer(L["sub_not_found"])
            return
        name = esc(s["name"])
        if action == "r":
            conn.execute("UPDATE subs SET decision='renew' WHERE id=?", (sid,))
            await q.answer(L["ans_renew"])
            await q.edit_message_text(T("renewed", name=name, date=fmt(s["next_date"])), parse_mode="HTML")
        elif action == "c":
            conn.execute("UPDATE subs SET decision='cancel' WHERE id=?", (sid,))
            await q.answer()
            link = s["cancel_url"]
            text = T("cancelling", name=name, how=L["cancel_link_btn"] if link else L["cancel_no_link"])
            rows = [[InlineKeyboardButton(L["btn_open_cancel"], url=link)]] if link else []
            rows.append([InlineKeyboardButton(L["btn_cancelled"], callback_data=f"x:{sid}"),
                         InlineKeyboardButton(L["btn_changed_mind"], callback_data=f"r:{sid}")])
            await q.edit_message_text(text, parse_mode="HTML", reply_markup=InlineKeyboardMarkup(rows),
                                      disable_web_page_preview=True)
            # Telegram не сообщает боту о переходе по ссылке — поэтому через FOLLOWUP_MIN минут спрашиваем сами
            schedule_followup(context, uid, sid, FOLLOWUP_MIN)
        elif action == "x":
            if s["status"] != "active":
                await q.answer(L["ans_done"])
                return
            saved = cancel_and_save(conn, s, today_for(uid))
            await q.answer(L["ans_done"])
            await q.edit_message_text(T("cancelled", name=name) + "\n\n" + saved, parse_mode="HTML")
        elif action == "l":
            await q.answer()
            schedule_followup(context, uid, sid, 24 * 60)
            await q.edit_message_text(T("fu_later_ok", name=name), parse_mode="HTML")
        elif action == "w":
            await q.answer()
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(L["btn_edit_name"], callback_data=f"wn:{sid}"),
                                        InlineKeyboardButton(L["btn_edit_purpose"], callback_data=f"wp:{sid}")]])
            await q.message.reply_text(T("edit_what", name=s["name"]), reply_markup=kb)
        elif action == "d":
            kb = InlineKeyboardMarkup([[InlineKeyboardButton(L["btn_yes_delete"], callback_data=f"D:{sid}"),
                                        InlineKeyboardButton(L["btn_no"], callback_data=f"n:{sid}")]])
            await q.answer()
            await q.message.reply_text(T("delete_q", name=s["name"]), reply_markup=kb)
        elif action == "D":
            conn.execute("DELETE FROM subs WHERE id=?", (sid,))
            await q.answer(L["ans_deleted"])
            await q.edit_message_text(T("deleted", name=s["name"]))
        elif action == "n":
            await q.answer()
            await q.message.delete()


async def on_proposal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    uid = q.from_user.id
    action, pid = q.data.split(":")
    with db() as conn:
        p = conn.execute("SELECT * FROM proposals WHERE id=? AND user_id=?", (int(pid), uid)).fetchone()
        if not p or p["status"] != "new":
            await q.answer(L["ans_already"])
            return
        if action == "pn":
            conn.execute("UPDATE proposals SET status='rejected' WHERE id=?", (p["id"],))
            await q.answer(L["ans_wont_suggest"])
            await q.edit_message_text(T("prop_rejected", name=esc(p["name"])), parse_mode="HTML")
            return
        last = dt.date.fromisoformat(p["last_date"])
        nd = next_after(last, p["period"], today_for(uid))
        conn.execute(
            "INSERT INTO subs (user_id, name, amount, currency, next_date, anchor_day, period, cancel_url) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (uid, p["name"], p["amount"], p["currency"], nd.isoformat(), last.day, p["period"],
             known_cancel_url(p["name"])))
        conn.execute("UPDATE proposals SET status='added' WHERE id=?", (p["id"],))
    await q.answer(L["ans_added"])
    await q.edit_message_text(T("prop_added", name=esc(p["name"]), price=esc(money(p["amount"], p["currency"])),
                                period=period_human(p["period"]), date=fmt(nd), list=BTN_LIST), parse_mode="HTML")


async def on_misc_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    q = update.callback_query
    uid = q.from_user.id
    kind, _, arg = q.data.partition(":")
    if q.data == "m:found":
        await q.answer()
        with db() as conn:
            rows = conn.execute("SELECT * FROM proposals WHERE user_id=? AND status='new' "
                                "ORDER BY last_date DESC LIMIT 10", (uid,)).fetchall()
        if not rows:
            await q.message.reply_text(L["found_none"])
        for p in rows:
            await q.message.reply_text(proposal_text(p), parse_mode="HTML", reply_markup=proposal_kb(p["id"]))
    elif kind == "mr":
        with db() as conn:
            conn.execute("UPDATE mail_reports SET revoked_at=? WHERE id=? AND user_id=?",
                         (now_iso(uid), int(arg), uid))
        await q.answer(L["ans_thanks"])
        await q.edit_message_text(L["revoked_ok"])
    elif q.data == "h:docs":
        await q.answer()
        await q.message.reply_text(docs_links(), parse_mode="HTML", disable_web_page_preview=True)
    elif q.data == "h:export":
        await q.answer()
        with db() as conn:
            data = export_user_data(conn, uid)
        buf = io.BytesIO(json.dumps(data, ensure_ascii=False, indent=2).encode())
        buf.name = "my-data.json"
        await q.message.reply_document(buf, caption=L["export_caption"])
    elif q.data == "h:delete":
        await q.answer()
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(L["btn_yes_delete_all"], callback_data="h:delete2"),
                                    InlineKeyboardButton(L["btn_no"], callback_data="h:keep")]])
        await q.message.reply_text(L["delete_all_q"], parse_mode="HTML", reply_markup=kb)
    elif q.data == "h:delete2":
        with db() as conn:
            c = delete_user_data(conn, uid)
        await q.answer(L["ans_deleted"])
        await q.edit_message_text(T("delete_all_done", subs=c["subs"], props=c["proposals"],
                                    reports=c["mail_reports"]))
    elif q.data == "h:keep":
        await q.answer()
        await q.message.delete()


# ---------------------------------------------------------------- диалоги

(NAME, AMOUNT, DATE, PERIOD, URL, EDIT_DATE, EDIT_URL,
 M_CONSENT, M_EMAIL, M_HOST, M_PASS, P_NAME, PURPOSE, TZ_ASK, EDIT_NAME, EDIT_PURPOSE) = range(16)


# --- часовой пояс: геолокация или «сколько у тебя сейчас времени»

async def ask_tz(chat) -> int:
    await chat.send_message(T("tz_ask", hour=hour_label(REMIND_HOUR)), reply_markup=tz_reply_kb())
    if ASK_TZ:  # США/Канада: ещё и кнопки с поясами
        await chat.send_message(L["tz_or_pick"], reply_markup=tz_kb())
    return TZ_ASK


async def tz_prompt_cb(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    return await ask_tz(update.effective_chat)


async def _tz_done(update: Update, tzname: str) -> int:
    set_tz(update.effective_user.id, tzname)
    local = dt.datetime.now(ZoneInfo(tzname)).strftime("%H:%M")
    await update.effective_chat.send_message(T("tz_set", tz=tz_human(tzname), now=local,
                                               hour=hour_label(REMIND_HOUR)), reply_markup=MAIN_MENU)
    return ConversationHandler.END


async def tz_location(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    loc = update.message.location
    tzname = tz_from_location(loc.latitude, loc.longitude)
    if not tzname:
        await update.message.reply_text(L["tz_geo_failed"], reply_markup=tz_reply_kb())
        return TZ_ASK
    return await _tz_done(update, tzname)


async def tz_time(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    t = update.message.text.strip()
    if t == BTN_SKIP:
        if not has_tz(update.effective_user.id):
            set_tz(update.effective_user.id, DEFAULT_TZ)
        await update.message.reply_text(T("tz_skipped", tz=tz_human(DEFAULT_TZ)), reply_markup=MAIN_MENU)
        return ConversationHandler.END
    now = dt.datetime.now(dt.timezone.utc)
    off = offset_from_local_time(t, now)
    if off is None:
        await update.message.reply_text(L["tz_bad_time"], reply_markup=tz_reply_kb())
        return TZ_ASK
    return await _tz_done(update, zone_for_offset(off, now))


async def tz_pick(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    i = int(q.data.split(":")[1])
    if not 0 <= i < len(R["tz"]):
        return ConversationHandler.END
    await q.edit_message_reply_markup(None)
    return await _tz_done(update, R["tz"][i][1])


async def add_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(L["ask_name"], reply_markup=CANCEL_KB)
    return NAME


async def add_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data["name"] = update.message.text.strip()[:60]
    await update.message.reply_text(T("ask_purpose", name=context.user_data["name"]),
                                    reply_markup=ReplyKeyboardMarkup([[BTN_SKIP], [BTN_CANCEL]], resize_keyboard=True))
    return PURPOSE


async def add_purpose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    t = update.message.text.strip()
    context.user_data["purpose"] = None if t == BTN_SKIP else t[:120]
    await update.message.reply_text(L["ask_amount"], reply_markup=CANCEL_KB)
    return AMOUNT


async def add_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    parsed = parse_amount_input(update.message.text)
    if not parsed:
        await update.message.reply_text(L["bad_amount"])
        return AMOUNT
    context.user_data["amount"], context.user_data["currency"] = parsed
    await update.message.reply_text(L["ask_date"])
    return DATE


async def add_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    d = parse_date(update.message.text, today_for(update.effective_user.id))
    if not d:
        await update.message.reply_text(L["bad_date"])
        return DATE
    context.user_data["date"] = d
    labels = list(PERIOD_LABELS)
    kb = ReplyKeyboardMarkup([labels[:2], labels[2:], [BTN_CANCEL]], resize_keyboard=True)
    await update.message.reply_text(L["ask_period"], reply_markup=kb)
    return PERIOD


def url_prompt(name: str, current: str | None = None, editing: bool = False):
    known = known_cancel_url(name)
    if known and known == current:
        known = None  # уже сохранена известная ссылка — не предлагаем её повторно
    rows = ([[BTN_USE_KNOWN]] if known else []) + [[BTN_NO_LINK], [BTN_CANCEL]]
    if editing:
        text = (T("url_edit_current", name=name, url=current) if current
                else T("url_edit_none", name=name))
        text += L["url_hint"] + (T("url_edit_known", url=known) if known else "")
    else:
        text = T("url_known", url=known) if known else L["url_ask"] + L["url_hint"]
    return text, ReplyKeyboardMarkup(rows, resize_keyboard=True), known


def read_url_answer(t: str, known: str | None) -> tuple[bool, str | None]:
    if t == BTN_USE_KNOWN and known:
        return True, known
    if t == BTN_NO_LINK:
        return True, None
    url = normalize_url(t)
    return (True, url) if url else (False, None)


async def add_period_step(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    p = parse_period(update.message.text)
    if not p or int(p[:-1]) == 0:
        await update.message.reply_text(L["bad_period"])
        return PERIOD
    context.user_data["period"] = p
    text, kb, known = url_prompt(context.user_data["name"])
    context.user_data["known_url"] = known
    await update.message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)
    return URL


async def add_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    u = context.user_data
    ok, url = read_url_answer(update.message.text.strip(), u.get("known_url"))
    if not ok:
        await update.message.reply_text(T("bad_url", no_link=BTN_NO_LINK))
        return URL
    uid = update.effective_user.id
    with db() as conn:
        conn.execute("INSERT INTO subs (user_id, name, amount, currency, next_date, anchor_day, period, cancel_url, "
                     "purpose) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uid, u["name"], u["amount"], u["currency"], u["date"].isoformat(), u["date"].day,
                      u["period"], url, u.get("purpose")))
    await update.message.reply_text(
        T("added", name=u["name"], price=money(u["amount"], u["currency"]), period=period_human(u["period"]),
          date=fmt(u["date"]), days=REMIND_DAYS) + (T("added_link", url=url) if url else ""),
        reply_markup=MAIN_MENU, disable_web_page_preview=True)
    context.user_data.clear()
    if not has_tz(uid):
        return await ask_tz(update.effective_chat)
    return ConversationHandler.END


async def restart(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """/start посреди диалога — бросаем диалог и показываем меню."""
    context.user_data.clear()
    return await start(update, context)


async def conv_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text(L["cancelled_dialog"], reply_markup=MAIN_MENU)
    return ConversationHandler.END


async def menu_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    t = update.message.text
    if t == BTN_ADD:
        return await add_start(update, context)
    state = await {BTN_LIST: list_cmd, BTN_CHECK: check_cmd, BTN_HELP: start, BTN_MAIL: mail_cmd}[t](update, context)
    return state if isinstance(state, int) else ConversationHandler.END


def own_sub(update: Update) -> sqlite3.Row | None:
    sid = int(update.callback_query.data.split(":")[1])
    with db() as conn:
        return conn.execute("SELECT * FROM subs WHERE id=? AND user_id=?",
                            (sid, update.effective_user.id)).fetchone()


async def edit_url_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    s = own_sub(update)
    if not s:
        return ConversationHandler.END
    text, kb, known = url_prompt(s["name"], s["cancel_url"], editing=True)
    context.user_data.update(edit_id=s["id"], known_url=known)
    await update.callback_query.message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)
    return EDIT_URL


async def edit_url(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    ok, url = read_url_answer(update.message.text.strip(), context.user_data.get("known_url"))
    if not ok:
        await update.message.reply_text(T("bad_url", no_link=BTN_NO_LINK))
        return EDIT_URL
    with db() as conn:
        conn.execute("UPDATE subs SET cancel_url=? WHERE id=? AND user_id=?",
                     (url, context.user_data.pop("edit_id", None), update.effective_user.id))
    await update.message.reply_text(T("url_saved", url=url or L["no_link_yet"]), reply_markup=MAIN_MENU,
                                    disable_web_page_preview=True)
    return ConversationHandler.END


async def edit_name_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    s = own_sub(update)
    if not s:
        return ConversationHandler.END
    context.user_data["edit_id"] = s["id"]
    await update.callback_query.edit_message_reply_markup(None)
    await update.callback_query.message.reply_text(T("ask_new_name", name=s["name"]), reply_markup=CANCEL_KB)
    return EDIT_NAME


async def edit_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.message.text.strip()[:60]
    with db() as conn:
        conn.execute("UPDATE subs SET name=? WHERE id=? AND user_id=?",
                     (name, context.user_data.pop("edit_id", None), update.effective_user.id))
    await update.message.reply_text(T("name_saved", name=name), reply_markup=MAIN_MENU)
    return ConversationHandler.END


async def edit_purpose_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    s = own_sub(update)
    if not s:
        return ConversationHandler.END
    context.user_data["edit_id"] = s["id"]
    await update.callback_query.edit_message_reply_markup(None)
    text = (T("ask_new_purpose_cur", name=s["name"], purpose=s["purpose"]) if s["purpose"]
            else T("ask_purpose", name=s["name"]))
    rows = ([[L["btn_clear"]]] if s["purpose"] else []) + [[BTN_CANCEL]]
    await update.callback_query.message.reply_text(text, reply_markup=ReplyKeyboardMarkup(rows, resize_keyboard=True))
    return EDIT_PURPOSE


async def edit_purpose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    t = update.message.text.strip()
    purpose = None if t == L["btn_clear"] else t[:120]
    with db() as conn:
        conn.execute("UPDATE subs SET purpose=? WHERE id=? AND user_id=?",
                     (purpose, context.user_data.pop("edit_id", None), update.effective_user.id))
    await update.message.reply_text(T("purpose_saved", purpose=purpose) if purpose else L["purpose_cleared"],
                                    reply_markup=MAIN_MENU)
    return ConversationHandler.END


async def edit_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.callback_query.answer()
    s = own_sub(update)
    if not s:
        return ConversationHandler.END
    context.user_data["edit_id"] = s["id"]
    await update.callback_query.message.reply_text(T("ask_new_date", name=s["name"], date=fmt(s["next_date"])),
                                                   reply_markup=CANCEL_KB)
    return EDIT_DATE


async def edit_date(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    d = parse_date(update.message.text, today_for(update.effective_user.id))
    if not d:
        await update.message.reply_text(L["bad_date"])
        return EDIT_DATE
    with db() as conn:
        conn.execute("UPDATE subs SET next_date=?, anchor_day=?, decision=NULL, asked_date=NULL, notified_date=NULL "
                     "WHERE id=? AND user_id=?",
                     (d.isoformat(), d.day, context.user_data.pop("edit_id", None), update.effective_user.id))
    await update.message.reply_text(T("date_saved", date=fmt(d)), reply_markup=MAIN_MENU)
    return ConversationHandler.END


# --- письмо, присланное в чат

async def _offer_manual(update: Update, c) -> None:
    with db() as conn:
        status, p = store_manual(conn, update.effective_user.id, c)
    if status == "exists":
        await update.effective_chat.send_message(T("already_have", name=c.name), reply_markup=MAIN_MENU)
        return
    await update.effective_chat.send_message(proposal_text(p, "src_paste"), parse_mode="HTML",
                                             reply_markup=proposal_kb(p["id"]))


async def _handle_candidate(update: Update, context: ContextTypes.DEFAULT_TYPE, c) -> int:
    if not c:
        await update.effective_message.reply_text(T("paste_not_found", add=BTN_ADD), reply_markup=MAIN_MENU)
        return ConversationHandler.END
    if not c.name:
        context.user_data["pending_cand"] = c
        await update.effective_message.reply_text(
            T("paste_ask_name", price=money(c.amount, c.currency), period=period_human(c.period)),
            reply_markup=CANCEL_KB)
        return P_NAME
    await _offer_manual(update, c)
    return ConversationHandler.END


async def paste_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    return await _handle_candidate(update, context, mailscan.parse_text(update.message.text or ""))


async def paste_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    doc = update.message.document
    if doc.file_size and doc.file_size > 5_000_000:
        await update.message.reply_text(L["file_too_big"])
        return ConversationHandler.END
    data = bytes(await (await doc.get_file()).download_as_bytearray())
    name = (doc.file_name or "").lower()
    if name.endswith(".eml"):
        c = mailscan.parse_message(0, data, require_subject=False)
    else:
        text = data.decode("utf-8", errors="replace")
        c = mailscan.parse_text(mailscan.html_to_text(text) if name.endswith((".html", ".htm")) else text)
    return await _handle_candidate(update, context, c)


async def paste_name(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    c = context.user_data.pop("pending_cand", None)
    if not c:
        return ConversationHandler.END
    c.name = update.message.text.strip()[:60]
    c.key = mailscan.name_key(c.name)
    await _offer_manual(update, c)
    await update.message.reply_text("👆", reply_markup=MAIN_MENU)
    return ConversationHandler.END


# --- разовая проверка почты

async def mail_connect_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.from_user.id in _scanning:
        await q.message.reply_text(L["scan_in_progress"])
        return ConversationHandler.END
    context.user_data.clear()
    links = docs_links()
    await q.message.reply_text(
        T("consent", days=MAIL_SINCE_DAYS) + (T("consent_links", links=links) if links else ""),
        parse_mode="HTML", disable_web_page_preview=True,
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(L["btn_agree"], callback_data="mc:yes"),
                                            InlineKeyboardButton(L["btn_not_now"], callback_data="mc:no")]]))
    return M_CONSENT


async def mail_consent(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    q = update.callback_query
    await q.answer()
    if q.data == "mc:no":
        await q.edit_message_text(L["consent_declined"])
        return ConversationHandler.END
    with db() as conn:
        conn.execute("INSERT INTO consents (user_id, kind, version, given_at) VALUES (?,?,?,?)",
                     (q.from_user.id, "mail_scan", CONSENT_VERSION, now_iso(q.from_user.id)))
    await q.edit_message_text(L["consent_ok"])
    await q.message.reply_text(L["ask_email"], reply_markup=CANCEL_KB)
    return M_EMAIL


async def mail_email(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    addr = update.message.text.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", addr):
        await update.message.reply_text(L["bad_email"])
        return M_EMAIL
    context.user_data["email"] = addr
    p = mailscan.detect_provider(addr)
    context.user_data["provider"] = p
    if p and not p.host:
        await update.message.reply_text(T("provider_unsupported", why=provider_text(p, "howto")),
                                        reply_markup=MAIN_MENU)
        context.user_data.clear()
        return ConversationHandler.END
    if not p:
        await update.message.reply_text(L["ask_host"])
        return M_HOST
    context.user_data["host"] = p.host
    return await ask_password(update, provider_text(p, "howto"))


async def mail_host(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    host = update.message.text.strip().lower().removeprefix("imaps://").split(":")[0].strip("/")
    if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host):
        await update.message.reply_text(L["bad_host"])
        return M_HOST
    context.user_data["host"] = host
    return await ask_password(update, provider_text(None, "howto"))


async def ask_password(update: Update, howto: str) -> int:
    await update.message.reply_text(T("ask_password", howto=howto), reply_markup=CANCEL_KB,
                                    disable_web_page_preview=True)
    return M_PASS


async def mail_password(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    password = update.message.text.strip().replace(" ", "")
    try:
        await update.message.delete()
    except TelegramError:
        pass
    u, uid = context.user_data, update.effective_user.id
    wait = await update.effective_chat.send_message(L["checking_login"])
    try:
        await asyncio.to_thread(mailscan.check_login, u["host"], u["email"], password)
    except mailscan.AuthError:
        await wait.edit_text(L["login_rejected"])
        return M_PASS
    except Exception as e:
        await wait.edit_text(T("login_failed", err=e))
        return M_PASS
    await wait.edit_text(L["login_ok"])
    await update.effective_chat.send_message(T("scanning", days=MAIL_SINCE_DAYS), reply_markup=MAIN_MENU)
    context.application.create_task(scan_once(context.bot, uid, u["email"], u["host"], password, u.get("provider")))
    context.user_data.clear()
    return ConversationHandler.END


# ---------------------------------------------------------------- запуск

async def set_commands(app: Application) -> None:
    await app.bot.set_my_commands([BotCommand(c, d) for c, d in L["commands"]])


def build_app() -> Application:
    db().close()
    app = Application.builder().token(TOKEN).post_init(set_commands).build()

    allowed = filters.User(user_id=ALLOWED_USERS) if ALLOWED_USERS else filters.ALL
    special = exact(*MENU_BUTTONS, BTN_CANCEL)
    text = filters.TEXT & ~filters.COMMAND & ~special & allowed
    email_files = (filters.Document.FileExtension("eml") | filters.Document.FileExtension("txt")
                   | filters.Document.FileExtension("html") | filters.Document.FileExtension("htm"))

    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler(["start", "help", "privacy"], start, filters=allowed),
                      MessageHandler(exact(BTN_HELP) & allowed, start),
                      CallbackQueryHandler(tz_prompt_cb, pattern=r"^h:tz$"),
                      CallbackQueryHandler(tz_pick, pattern=r"^tz:\d+$"),
                      MessageHandler(filters.LOCATION & allowed, tz_location),
                      CommandHandler("add", add_start, filters=allowed),
                      MessageHandler(exact(BTN_ADD) & allowed, add_start),
                      CallbackQueryHandler(edit_start, pattern=r"^e:\d+$"),
                      CallbackQueryHandler(edit_url_start, pattern=r"^u:\d+$"),
                      CallbackQueryHandler(edit_name_start, pattern=r"^wn:\d+$"),
                      CallbackQueryHandler(edit_purpose_start, pattern=r"^wp:\d+$"),
                      CallbackQueryHandler(mail_connect_start, pattern=r"^m:connect$"),
                      MessageHandler(email_files & allowed, paste_file),
                      MessageHandler(text, paste_text)],
        states={
            NAME: [MessageHandler(text, add_name)],
            PURPOSE: [MessageHandler(text, add_purpose)],
            EDIT_NAME: [MessageHandler(text, edit_name)],
            EDIT_PURPOSE: [MessageHandler(text, edit_purpose)],
            TZ_ASK: [MessageHandler(filters.LOCATION & allowed, tz_location),
                     CallbackQueryHandler(tz_pick, pattern=r"^tz:\d+$"),
                     MessageHandler(text, tz_time)],
            AMOUNT: [MessageHandler(text, add_amount)],
            DATE: [MessageHandler(text, add_date)],
            PERIOD: [MessageHandler(text, add_period_step)],
            URL: [MessageHandler(text, add_url)],
            EDIT_DATE: [MessageHandler(text, edit_date)],
            EDIT_URL: [MessageHandler(text, edit_url)],
            M_CONSENT: [CallbackQueryHandler(mail_consent, pattern=r"^mc:(yes|no)$")],
            M_EMAIL: [MessageHandler(text, mail_email)],
            M_HOST: [MessageHandler(text, mail_host)],
            M_PASS: [MessageHandler(text, mail_password)],
            P_NAME: [MessageHandler(text, paste_name)],
        },
        fallbacks=[CommandHandler(["start", "help", "privacy"], restart, filters=allowed),
                   CallbackQueryHandler(tz_prompt_cb, pattern=r"^h:tz$"),
                   CommandHandler("cancel", conv_cancel, filters=allowed),
                   MessageHandler(exact(BTN_CANCEL) & allowed, conv_cancel),
                   MessageHandler(exact(*MENU_BUTTONS) & allowed, menu_fallback)],
    ))
    app.add_handler(CommandHandler("paysupport", paysupport_cmd, filters=allowed))
    app.add_handler(CommandHandler("terms", terms_cmd, filters=allowed))
    for cmd, label, fn in (("list", BTN_LIST, list_cmd), ("check", BTN_CHECK, check_cmd),
                           ("mail", BTN_MAIL, mail_cmd)):
        app.add_handler(CommandHandler(cmd, fn, filters=allowed))
        app.add_handler(MessageHandler(exact(label) & allowed, fn))
    app.add_handler(CallbackQueryHandler(on_button, pattern=r"^[rcxdDnlw]:\d+$"))
    app.add_handler(CallbackQueryHandler(on_proposal, pattern=r"^p[an]:\d+$"))
    app.add_handler(CallbackQueryHandler(
        on_misc_button, pattern=r"^(m:found|mr:\d+|h:(docs|export|delete|delete2|keep))$"))

    # каждый час в :00 — тем, у кого сейчас REMIND_HOUR по их часовому поясу
    now = dt.datetime.now(dt.timezone.utc)
    first = (now.replace(minute=0, second=5, microsecond=0) + dt.timedelta(hours=1))
    app.job_queue.run_repeating(reminders_job, interval=3600, first=first)
    return app


def main() -> None:
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is not set (.env)")
    app = build_app()
    log.info("Bot started: lang=%s region=%s (%s)", BOT_LANG, REGION,
             "open for everyone" if not ALLOWED_USERS else f"{len(ALLOWED_USERS)} users")
    app.run_polling()


if __name__ == "__main__":
    main()
