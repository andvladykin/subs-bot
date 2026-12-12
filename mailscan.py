"""
Поиск подписок в почте по ключевым словам.

Работает по IMAP в режиме ТОЛЬКО ЧТЕНИЯ: папка открывается readonly,
письма читаются через BODY.PEEK (не помечаются прочитанными).
"""
import datetime as dt
import email
import email.message
import html
import imaplib
import re
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime


# ---------------------------------------------------------------- провайдеры

@dataclass
class Provider:
    id: str                    # ключ для текстов в locales (howto/revoke)
    name: str
    host: str | None           # None — IMAP по паролю приложения не поддерживается
    domains: tuple[str, ...]


PROVIDERS = [
    Provider("gmail", "Gmail", "imap.gmail.com", ("gmail.com", "googlemail.com")),
    Provider("yahoo", "Yahoo Mail", "imap.mail.yahoo.com",
             ("yahoo.com", "ymail.com", "rocketmail.com", "yahoo.co.uk", "yahoo.ca")),
    Provider("aol", "AOL Mail", "imap.aol.com", ("aol.com", "aim.com")),
    Provider("icloud", "iCloud Mail", "imap.mail.me.com", ("icloud.com", "me.com", "mac.com")),
    Provider("yandex", "Яндекс", "imap.yandex.ru",
             ("yandex.ru", "ya.ru", "yandex.com", "yandex.by", "yandex.kz", "yandex.ua")),
    Provider("mailru", "Mail.ru", "imap.mail.ru", ("mail.ru", "bk.ru", "inbox.ru", "list.ru", "internet.ru")),
    Provider("rambler", "Rambler", "imap.rambler.ru", ("rambler.ru", "lenta.ru", "autorambler.ru", "ro.ru")),
    Provider("outlook", "Outlook", None,
             ("outlook.com", "hotmail.com", "live.com", "msn.com", "outlook.co.uk", "hotmail.co.uk",
              "live.co.uk", "live.ca", "hotmail.ca")),
    Provider("proton", "Proton Mail", None, ("proton.me", "protonmail.com", "pm.me")),
]


def detect_provider(addr: str) -> Provider | None:
    domain = addr.rsplit("@", 1)[-1].lower().strip()
    for p in PROVIDERS:
        if domain in p.domains:
            return p
    return None


# ---------------------------------------------------------------- ключевые слова

SUBJECT_KW = re.compile(
    r"подписк|продлен|пробн|чек\b|квитанц|оплат|списан|сч[её]т\b|тариф|"
    r"subscription|subscribed|renew|trial|receipt|invoice|payment|billing|your plan|"
    r"membership|charged|order confirm|auto-?renew|payment confirm|billing statement|"
    r"your (?:new )?(?:subscription|membership)|thanks for subscribing|free trial", re.I)
SUBJECT_STOP = re.compile(r"скидк|распродаж|акци[яи]|% off|\bsale\b|newsletter|рассылк|webinar|вебинар|"
                          r"\bdeals?\b|\bpromo|black friday|cyber monday|limited time|last chance|"
                          r"don.t miss|exclusive offer", re.I)
RECURRING_KW = re.compile(
    r"подписк|автопродлен|автоплат|продлен|ежемесячн|ежегодн|в месяц|в год|/мес|тариф|пробн|"
    r"subscription|renew|recurring|membership|\bplan\b|trial|monthly|annual|yearly|"
    r"per month|per year|/mo\b|/month|/yr\b|/year|billed|auto-?renew|next billing|next payment", re.I)
TOTAL_KW = re.compile(r"total|итого|сумма|к оплате|amount|charged|списан|paid|оплачено|price|стоимость", re.I)

YEAR_KW = re.compile(r"annual|yearly|per year|/yr\b|/year|ежегодн|в год|годов|на год|12 мес", re.I)
MONTH_KW = re.compile(r"monthly|per month|/mo\b|/month|ежемесячн|в месяц|/мес|на месяц|месячн", re.I)
WEEK_KW = re.compile(r"weekly|per week|/wk\b|еженедельн|в неделю", re.I)
TRIAL_KW = re.compile(r"trial|пробн", re.I)

# Что означает голый «$» — задаёт бот по региону (в Канаде это CAD).
DOLLAR_CURRENCY = "USD"

CURRENCIES = {
    "$": "USD", "ca$": "CAD", "can$": "CAD", "c$": "CAD", "cad": "CAD", "usd": "USD", "us$": "USD", "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP",
    "₾": "GEL", "gel": "GEL", "лари": "GEL", "₽": "RUB", "rub": "RUB", "руб": "RUB", "руб.": "RUB",
    "р.": "RUB", "₸": "KZT", "kzt": "KZT", "тг": "KZT", "₺": "TRY", "try": "TRY", "tl": "TRY",
    "amd": "AMD", "֏": "AMD", "azn": "AZN", "₼": "AZN", "byn": "BYN", "uah": "UAH", "₴": "UAH",
}
_CUR = r"(?:US\$|CA\$|CAN\$|C\$|USD|CAD|EUR|GBP|GEL|RUB|KZT|TRY|AMD|AZN|BYN|UAH|TL|руб\.?|р\.|лари|тг|[$€£₾₽₸₺֏₼₴])"
_NUM = r"\d{1,3}(?:[   ,.]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
AMOUNT_RE = re.compile(
    rf"(?<![\w.,])(?:(?P<c1>{_CUR})\s?(?P<n1>{_NUM})|(?P<n2>{_NUM})\s?(?P<c2>{_CUR}))(?![A-Za-zА-Яа-я\d])",
    re.I)

GENERIC_SENDERS = re.compile(r"^(apple|app store|google( play)?|stripe|paddle|paypal|fastspring|"
                             r"chargebee|recurly|lemon ?squeezy|yookassa|юkassa|cloudpayments)$", re.I)
NAME_NOISE = re.compile(r"\b(via \w+|no-?reply|noreply|do-?not-?reply|team|billing|receipts?|payments?|"
                        r"support|notifications?|команда|служба поддержки|info)\b", re.I)


@dataclass
class Candidate:
    uid: int
    name: str
    key: str
    amount: float
    currency: str
    date: dt.date
    period: str           # '1m', '12m', '7d'
    is_trial: bool
    subject: str


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def _to_number(s: str) -> float | None:
    s = s.replace(" ", " ").replace(" ", " ").replace(" ", "")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s = s.replace("." if dec == "," else ",", "").replace(dec, ".")
    elif "," in s:
        s = s.replace(",", ".") if re.search(r",\d{1,2}$", s) else s.replace(",", "")
    elif s.count(".") > 1 or re.search(r"\.\d{3}$", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def find_amount(text: str) -> tuple[float, str] | None:
    found = []
    for m in AMOUNT_RE.finditer(text):
        sym = (m["c1"] or m["c2"]).lower()
        cur = DOLLAR_CURRENCY if sym == "$" else CURRENCIES.get(sym)
        num = _to_number(m["n1"] or m["n2"])
        if cur and num and 0 < num < 1_000_000:
            found.append((m.start(), num, cur))
    if not found:
        return None
    for t in TOTAL_KW.finditer(text):  # сумма рядом со словом «итого/total»
        for pos, num, cur in found:
            if 0 <= pos - t.end() <= 80:
                return num, cur
    return found[0][1], found[0][2]


def find_period(text: str) -> str:
    hits = [(m.start(), p) for rx, p in ((YEAR_KW, "12m"), (MONTH_KW, "1m"), (WEEK_KW, "7d"))
            if (m := rx.search(text))]
    return min(hits)[1] if hits else "1m"


def html_to_text(s: str) -> str:
    s = re.sub(r"(?is)<(style|script|head)[^>]*>.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</tr>|</div>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"[ \t ]+", " ", html.unescape(s))


def message_text(msg: email.message.Message) -> str:
    plain, rich = [], []
    for part in msg.walk():
        if part.get_content_maintype() != "text" or part.get_filename():
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            txt = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        (plain if part.get_content_subtype() == "plain" else rich).append(txt)
    return "\n".join(plain) if plain else html_to_text("\n".join(rich))


APP_LINE = re.compile(r"([A-Za-zА-Яа-яЁё0-9][\w .+&'’-]{1,40}?)\s*\((?:monthly|yearly|annual|weekly|"
                      r"ежемесячн\w*|ежегодн\w*|еженедельн\w*|1 month|1 year|1 месяц|1 год)\)", re.I)


def service_name(from_header: str, subject: str, body: str = "") -> str:
    display, addr = parseaddr(from_header)
    display = _decode(display)
    name = NAME_NOISE.sub("", display).strip(" -–—|:,\"'")
    if not name:
        domain = addr.rsplit("@", 1)[-1].lower()
        parts = [p for p in domain.split(".") if p not in ("mail", "email", "e", "news", "info", "billing")]
        name = parts[-2].capitalize() if len(parts) >= 2 else domain
    if GENERIC_SENDERS.match(name):
        # Apple / Google Play / Stripe: настоящий сервис ищем в тексте чека, потом в теме
        product = product_from_body(body) or product_from_subject(subject)
        if product:
            name = f"{product} ({name})"
    return name[:60]


# «Подписка: YouTube Premium», «Item: Netflix Standard»
FIELD_LINE = re.compile(r"(?im)^[ \t]*(?:подписка|товар|продукт|приложение|позиция|subscription|item|product|app)"
                        r"[ \t]*[:–-][ \t]*([^\n\t]{2,60})$")
# «YouTube Premium (YouTube)   299,00 ₽/месяц» — строка товара в чеке Google Play
ITEM_LINE = re.compile(r"(?m)^[ \t]*([A-Za-zА-Яа-яЁё0-9][^\n\t()]{1,50}?)[ \t]*\(([^()\n]{2,40})\)"
                       r"[ \t]*(?:\t|[ \t]{2,}|$|[-–:][ \t]*|(?=[$€£₽₾\d]))")
GENERIC_PRODUCT = re.compile(r"^(подписка|ежемесячная подписка|месячная подписка|годовая подписка|"
                             r"subscription|monthly subscription|annual subscription|premium|membership|plan)$", re.I)
_DATEISH = re.compile(r"\d|\b(янв|фев|мар|апр|ма[йя]|июн|июл|авг|сен|окт|ноя|дек|jan|feb|mar|apr|may|jun|jul|aug|"
                      r"sep|oct|nov|dec)", re.I)


def _clean_product(s: str) -> str | None:
    s = re.sub(r"\s+", " ", s).strip(" -–—|:,.\"'«»#№")
    s = re.split(r"\s+(?:\$|€|£|₽|₾|US\$|\d+[.,]\d{2})", s)[0].strip()
    if len(s) < 2 or GENERIC_SENDERS.match(s) or re.search(r"google play|app store|apple", s, re.I):
        return None
    return s[:40]


def product_from_body(body: str) -> str | None:
    a = APP_LINE.search(body)
    if a and (p := _clean_product(a[1])):
        return p
    for m in FIELD_LINE.finditer(body):
        if p := _clean_product(m[1]):
            return p
    for m in ITEM_LINE.finditer(body):
        first, app = _clean_product(m[1]), _clean_product(m[2])
        if first and not GENERIC_PRODUCT.match(first):
            return first
        if app:
            return app
    return None


def product_from_subject(subject: str) -> str | None:
    m = re.search(r"\b(?:from|for|от|для|за)\s+([A-Za-zА-Яа-яЁё][^,.:!]{1,40})", subject, re.I)
    if not m:
        return None
    cand = m[1].strip()
    if _DATEISH.search(cand):
        cand = _DATEISH.split(cand)[0].strip()
    return _clean_product(cand)


def name_key(name: str) -> str:
    return re.sub(r"[^\wа-яё]+", "", name.lower())


def subject_matches(subject: str) -> bool:
    return bool(SUBJECT_KW.search(subject)) and not (
        SUBJECT_STOP.search(subject) and not re.search(r"receipt|чек|invoice|квитанц", subject, re.I))


def analyze(uid: int, subject: str, body: str, from_header: str, date: dt.date | None,
            require_subject: bool = True) -> Candidate | None:
    if require_subject and not subject_matches(subject):
        return None
    body = body[:50_000]
    text = subject + "\n" + body
    if not RECURRING_KW.search(text):
        return None  # разовая покупка — не подписка
    amount = find_amount(text)
    if not amount:
        return None
    name = service_name(from_header, subject, body) if from_header else ""
    if not name:
        name = known_service_in(text)
    return Candidate(uid=uid, name=name, key=name_key(name) if name else "", amount=amount[0],
                     currency=amount[1], date=date or dt.date.today(), period=find_period(text),
                     is_trial=bool(TRIAL_KW.search(text)), subject=subject[:120])


def _msg_date(msg) -> dt.date | None:
    try:
        return parsedate_to_datetime(msg.get("Date")).date()
    except Exception:
        return None


def parse_message(uid: int, raw: bytes, require_subject: bool = True) -> Candidate | None:
    msg = email.message_from_bytes(raw)
    return analyze(uid, _decode(msg.get("Subject")), message_text(msg), msg.get("From", ""),
                   _msg_date(msg), require_subject)


# Узнаваемые сервисы — для вставленного текста без строки «От кого»
KNOWN_SERVICES = [
    # глобальные
    "Claude", "ChatGPT", "OpenAI", "Midjourney", "Spotify", "Netflix", "YouTube Premium", "YouTube TV", "YouTube",
    "Apple Music", "Apple TV+", "Apple One", "iCloud+", "iCloud", "Google One", "Notion", "Figma", "Canva",
    "Adobe", "Dropbox", "1Password", "LastPass", "NordVPN", "ExpressVPN", "Surfshark", "GitHub", "JetBrains",
    "Microsoft 365", "Xbox Game Pass", "PlayStation Plus", "Nintendo Switch Online", "Duolingo", "Grammarly",
    "LinkedIn Premium", "Patreon", "Twitch", "Discord Nitro", "Telegram Premium", "Audible", "Kindle Unlimited",
    "Amazon Prime", "Prime Video", "Disney+", "Crunchyroll", "Calm", "Headspace", "Strava", "Peloton",
    # США
    "Hulu", "HBO Max", "Max", "Paramount+", "Peacock", "SiriusXM", "ESPN+", "Sling TV", "Fubo",
    "The New York Times", "Washington Post", "Wall Street Journal",
    # Великобритания
    "NOW TV", "BritBox", "Discovery+", "The Times", "The Telegraph",
    # Канада
    "Crave", "CBC Gem", "The Globe and Mail",
    # Россия
    "Яндекс Плюс", "Яндекс 360", "Кинопоиск", "Okko", "Иви", "IVI", "Wink", "Premier", "VK Музыка", "Boosty",
]
_KNOWN_RX = [(s, re.compile(r"(?<![\w])" + re.escape(s) + r"(?![\w+])", re.I)) for s in KNOWN_SERVICES]


def known_service_in(text: str) -> str:
    """Первый упомянутый сервис; при равной позиции — самое длинное название (YouTube Premium > YouTube)."""
    hits = [(m.start(), -len(s), s) for s, rx in _KNOWN_RX if (m := rx.search(text))]
    return min(hits)[2] if hits else ""


_HDR = re.compile(r"^\s*(from|от|от кого|отправитель|subject|тема|date|дата)\s*:\s*(.+)$", re.I | re.M)
DATE_ORDER = "DMY"   # бот задаёт по региону: US/CA — MDY
MONTHS_EN = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_MONTH_NAME = re.compile(rf"\b(?:{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})|"
                         rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MON},?\s+(\d{{4}}))\b", re.I)


def month_name_date(m) -> dt.date | None:
    try:
        if m[1]:
            return dt.date(int(m[3]), MONTHS_EN[m[1][:3].lower()], int(m[2]))
        return dt.date(int(m[6]), MONTHS_EN[m[5][:3].lower()], int(m[4]))
    except (ValueError, KeyError):
        return None


_DMY = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
_YMD = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")


def parse_text(text: str) -> Candidate | None:
    """Разбор письма, вставленного или пересланного в чат текстом."""
    hdr = {}
    for m in _HDR.finditer(text[:3000]):
        k = m[1].lower()
        k = "from" if k in ("from", "от", "от кого", "отправитель") else "subject" if k in ("subject", "тема") else "date"
        hdr.setdefault(k, m[2].strip())
    date = None
    if "date" in hdr:
        try:
            date = parsedate_to_datetime(hdr["date"]).date()
        except Exception:
            pass
    if not date:
        m = _MONTH_NAME.search(text)
        if m:
            date = month_name_date(m)
    if not date:
        for rx, order in ((_YMD, (1, 2, 3)), (_DMY, (3, 2, 1) if DATE_ORDER == "DMY" else (3, 1, 2))):
            m = rx.search(text)
            if m:
                try:
                    date = dt.date(int(m[order[0]]), int(m[order[1]]), int(m[order[2]]))
                    break
                except ValueError:
                    pass
    subject = hdr.get("subject") or text.strip().splitlines()[0][:120] if text.strip() else ""
    return analyze(0, subject, text, hdr.get("from", ""), date, require_subject=False)


# ---------------------------------------------------------------- IMAP

class AuthError(Exception):
    pass


_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _imap_date(d: dt.date) -> str:
    return f"{d.day:02d}-{_MONTHS[d.month - 1]}-{d.year}"


def _fetch_parts(data) -> dict[int, bytes]:
    out = {}
    for item in data or []:
        if isinstance(item, tuple) and len(item) == 2:
            m = re.search(rb"UID (\d+)", item[0])
            if m:
                out[int(m[1])] = item[1]
    return out


def check_login(host: str, user: str, password: str) -> None:
    try:
        m = imaplib.IMAP4_SSL(host, timeout=30)
    except OSError as e:
        raise ConnectionError(f"Не удалось подключиться к {host}: {e}") from e
    try:
        m.login(user, password)
    except imaplib.IMAP4.error as e:
        raise AuthError(str(e)) from e
    finally:
        try:
            m.logout()
        except Exception:
            pass


@dataclass
class ScanStats:
    since: dt.date
    total: int = 0          # писем за период (прочитаны только темы)
    opened: int = 0         # открыто по ключевым словам в теме
    found: int = 0          # писем с признаками подписки


def scan(host: str, user: str, password: str, *, since_days: int = 365, last_uid: int = 0,
         uidvalidity: int = 0, max_candidates: int = 300, imap_factory=None):
    """Возвращает (кандидаты, новый last_uid, uidvalidity, ScanStats)."""
    stats = ScanStats(since=dt.date.today() - dt.timedelta(days=since_days))
    factory = imap_factory or (lambda: imaplib.IMAP4_SSL(host, timeout=60))
    m = factory()
    try:
        try:
            m.login(user, password)
        except imaplib.IMAP4.error as e:
            raise AuthError(str(e)) from e
        m.select("INBOX", readonly=True)
        uv_resp = m.response("UIDVALIDITY")[1]
        uv = int(uv_resp[0]) if uv_resp and uv_resp[0] else 0

        incremental = bool(last_uid and uv == uidvalidity)
        crit = f"UID {last_uid + 1}:*" if incremental else f"SINCE {_imap_date(stats.since)}"
        _, data = m.uid("SEARCH", None, crit)
        uids = sorted(int(x) for x in (data[0] or b"").split())
        if incremental:
            uids = [u for u in uids if u > last_uid]
        stats.total = len(uids)
        if not uids:
            return [], max(last_uid, 0) if incremental else 0, uv, stats

        # 1) только заголовки — быстро отбираем письма по теме
        picked = []
        for i in range(0, len(uids), 300):
            batch = ",".join(map(str, uids[i:i + 300]))
            _, data = m.uid("FETCH", batch, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
            for uid, hdr in _fetch_parts(data).items():
                subj = _decode(email.message_from_bytes(hdr).get("Subject"))
                if subject_matches(subj):
                    picked.append(uid)
        picked = sorted(picked)[-max_candidates:]
        stats.opened = len(picked)

        # 2) тело только у отобранных (первые 300 КБ, без вложений целиком)
        cands = []
        for uid in picked:
            _, data = m.uid("FETCH", str(uid), "(BODY.PEEK[]<0.300000>)")
            raw = _fetch_parts(data).get(uid)
            if raw:
                c = parse_message(uid, raw)
                if c:
                    cands.append(c)
        stats.found = len(cands)
        return cands, max(uids), uv, stats
    finally:
        try:
            m.logout()
        except Exception:
            pass


def latest_per_service(cands: list[Candidate]) -> list[Candidate]:
    best: dict[str, Candidate] = {}
    for c in cands:
        if c.key and (c.key not in best or c.date >= best[c.key].date):
            best[c.key] = c
    return sorted(best.values(), key=lambda c: c.date, reverse=True)
