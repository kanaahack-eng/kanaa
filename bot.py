import os, re, json, time, uuid, asyncio, sqlite3, logging, html, io, random, math, hashlib, unicodedata
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx
from telegram import (Update, InlineKeyboardButton as _TGButton, InlineKeyboardMarkup, LabeledPrice,
                      BotCommand, BotCommandScopeChat, BotCommandScopeDefault, BotCommandScopeAllPrivateChats)
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, ContextTypes, filters, TypeHandler, ApplicationHandlerStop, PreCheckoutQueryHandler)


def _load_env():
    for p in (Path.cwd() / '.env', Path(__file__).resolve().parent / '.env'):
        try:
            if not p.is_file():
                continue
            for line in p.read_text(encoding='utf-8-sig').splitlines():
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k, v = k.strip(), v.strip()
                if v[:1] in ('"', "'") and v[-1:] == v[:1]:
                    v = v[1:-1]
                if k and k not in os.environ:
                    os.environ[k] = v
        except (OSError, UnicodeError):
            pass


_load_env()
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
TZ = ZoneInfo('Asia/Almaty')
BOT_TOKEN = (os.getenv('TELEGRAM_TOKEN') or os.getenv('BOT_TOKEN') or '').strip()
API_TOKEN = os.getenv('DRIP_API_KEY', '').strip()
API_BASE = os.getenv('DRIP_API_BASE', 'https://dripclientofficial.shop/api/v1').rstrip('/')
SHOP = os.getenv('SHOP_NAME', 'NONI SELLER')
ADMIN_ID = int(os.getenv('ADMIN_ID', '8292802484') or 6860658197)
REVIEW_CHANNEL_ID = int(os.getenv('REVIEW_CHANNEL_ID', '-1003941224947') or -1003949968192)
GIFT_CHANNEL_ID = int(os.getenv('GIFT_CHANNEL_ID', '-1003763196444') or 0)
GIFT_MIN_CENTS = int(os.getenv('GIFT_MIN_CENTS', '10'))
GIFT_MAX_CENTS = int(os.getenv('GIFT_MAX_CENTS', '30'))
GIFT_FROM_HOUR = int(os.getenv('GIFT_FROM_HOUR', '10'))
GIFT_TO_HOUR = int(os.getenv('GIFT_TO_HOUR', '22'))
GIFT_IMAGE = os.getenv('GIFT_IMAGE', str(Path(__file__).with_name('gift.jpg')))
KASPI_CARD = '4400430647021598'
KASPI_NAME = 'KANAT.B'
KZT_USD = float(os.getenv('KZT_PER_USD', '500'))
TRANSFER_CHAT_ID = int(os.getenv('TRANSFER_CHAT_ID', '-1004451186987') or 0)
STARS_USD_RATE = float(os.getenv('STARS_USD_RATE', '0.013'))   # сколько $ получает продавец за 1 звезду
STARS_MARKUP = int(os.getenv('STARS_MARKUP', '30'))             # наценка в %
DB_PATH = os.getenv('DB_PATH', 'shop.sqlite3')

# ───────────── второй поставщик: Vintage Lite ─────────────
VINTAGE_BASE = os.getenv('VINTAGE_BASE_URL', '').rstrip('/')
VINTAGE_KEY = os.getenv('VINTAGE_API_KEY', '')
VINTAGE_NAME = os.getenv('VINTAGE_PRODUCT_NAME', 'VINTAGE LITE')
VINTAGE_PLANS = os.getenv('VINTAGE_PLANS', '')
VINTAGE_PRICE_FACTOR = float(os.getenv('VINTAGE_PRICE_FACTOR', '0.65'))
VINTAGE_RESELLER_DISCOUNT = int(os.getenv('VINTAGE_RESELLER_DISCOUNT', '70'))
VINTAGE_BUY_PATH = os.getenv('VINTAGE_BUY_PATH', '/purchase')
VINTAGE_CATS = os.getenv('VINTAGE_CATS', 'ios')

# ───────────── третий поставщик: TMPanel ─────────────
TM_URL = os.getenv('TMPANEL_API_URL', 'https://tmpanel.shop/api.php').strip()
TM_KEY = os.getenv('TMPANEL_API_KEY', '').strip()
TM_CURRENCY = os.getenv('TMPANEL_PRICE_CURRENCY', 'usd').strip().lower()   # usd или kzt: валюта цен в API
TM_MARKUP = {}
for _r, _v in (('user', 75), ('seller', 50), ('reseller', 25)):
    try: TM_MARKUP[_r] = float(os.getenv(f'TMPANEL_MARKUP_{_r.upper()}', str(_v)))
    except ValueError: TM_MARKUP[_r] = float(_v)

def redact(text):
    text = str(text)
    for secret in (BOT_TOKEN, API_TOKEN, VINTAGE_KEY, TM_KEY):
        if secret and len(secret) >= 8:
            text = text.replace(secret, secret[:3] + '***')
    return text


async def _strip_token_cross_origin(request):
    from urllib.parse import urlparse
    if request.url.host != urlparse(API_BASE).hostname:
        request.headers.pop('X-API-Token', None)


class _RedactFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record))


for _h in logging.getLogger().handlers:
    _h.setFormatter(_RedactFormatter('%(asctime)s %(levelname)s %(message)s'))
for _n in ('httpx', 'httpcore'):
    logging.getLogger(_n).setLevel(logging.WARNING)

RESET_LIMIT_RESELLER = int(os.getenv('RESET_LIMIT_RESELLER', '5'))
RESET_LIMIT_GRANTED = int(os.getenv('RESET_LIMIT_GRANTED', '3'))
TIERS = [int(round(float(x) * 100)) for x in os.getenv('TOPUP_USD', '1,3,5,10,25,50').split(',') if x.strip()]


def _channels(s):
    out = []
    for part in filter(None, (x.strip() for x in s.split(';'))):
        cid, label, url = (part.split('|') + ['', '', ''])[:3]
        out.append((int(cid), label or cid, url))
    return out


CHANNELS = _channels(os.getenv('REQUIRED_CHANNELS', '-1003941224947|Канал|;-1003763196444|Чат|'))

E_STORE = "5983399041197675256"; E_SPARK = "5893321843149902412"; E_WAVE = "5458904472598095631"
E_KEY = "6005570495603282482"; E_SEND = "6143315044588326242"; E_SHOP_CART = "5312361253610475399"
E_DEVICE = "5406809207947142040"; E_BACK = "5942569381274850937"; E_ANDROID = "6199417621100629765"
E_PC = "5967816500415827773"; E_IOS = "6269378983335303174"; B_CART = "5431499171045581032"
B_DOLLAR = "6229028551568397202"; B_CROWN = "5942901773088857071"; B_GIFT = "5204076520963842994"
B_SUPPORT = "5240464278464515740"; B_ADMIN = "5470012829983580233"
ICON_RULES = (
    (('abcd',), '6073643326358167296'), (('drip apk',), '6176747430797647881'),
    (('pato regedit', 'pato green'), '6077695078246128827'), (('prime hook', 'prime apk'), '6176729559438728721'),
    (('pubg zolo',), '5204252919565657978'), (('silent proxy', 'silent cheat proxy'), '6107106382928944986'),
    (('silent apk', 'silent cheat', 'silent'), '6055528159325985815'),
    (('zrex',), '6160968734564426582'), (('aimhack', 'aim hack'), '6082561130163609059'),
    (('bala mod', 'balamod'), '6314573644290859187'), (('drip wire',), '6057466276203209621'),
    (('hg prime proxy',), '6179177403034640311'), (('hg proxy',), '6228867185352123002'),
    (('angry mod',), '6228673228924004021'), (('br mods pc',), '6057666181161032401'),
    (('br mods root',), '6176806052806271278'), (('drip root',), '6057459515924685127'),
    (('ghost elite',), '6183755318481135122'), (('hg brutal', 're:hg.*brutal'), '6179440109004267693'),
    (('hg safe normal', 're:hg.*safe.*normal'), '6179220679125115470'), (('hg safe', 're:hg.*safe'), '6179362937031892576'),
    (('pato blue',), '6176750480224427107'), (('pato orange',), '6176951059492118363'),
    (('rapid core',), '6273984287788245654'), (('reaper',), '6224384738438685347'),
    (('stricks',), '6176817279850782602'), (('troll',), '6197177009676757269'),
    (('drip proxy',), '6057514817923587887'), (('dustu',), '6179007906445272674'),
    (('certificate', 'сертификат', 'esign', 'esgin', 'gbox'), '6177239230322842849'),
    (('re:migul.*basic',), '6208287643394908534'), (('re:migul.*\\bpro\\b',), '6057680595071278635'),
    (('velora',), '6176786515000041742'), (('delta proxy',), '6179200110526735060'),
    (('guild glory',), '6176910592310256107'), (('phantom', 'phanthom'), '6249149038831084817'),
    (('админ', 'admin', 'статист'), B_ADMIN), (('каталог', 'shop', 'catalog'), B_CART),
    (('баланс', 'пополн', 'оплат'), B_DOLLAR), (('профиль', 'profile'), B_CROWN),
    (('ключ', 'key'), E_KEY), (('рассылка', 'реферал'), B_GIFT), (('поддерж', 'support'), B_SUPPORT),
    (('назад', 'back', 'в меню', 'home'), E_BACK), (('android', 'root', 'андроид'), E_ANDROID),
    (('iphone', 'ios', 'айфон'), E_IOS), (('пк', 'pc'), E_PC), (('купить', 'buy'), E_SHOP_CART),
    (('обновить', 'повторить'), E_WAVE), (('api',), E_SEND))

_MOD_RULES = ICON_RULES[:next(i for i, r in enumerate(ICON_RULES) if 'админ' in r[0])]

def mod_icon(name):
    t = str(name).lower()
    for words, cand in _MOD_RULES:
        if any((re.search(w[3:], t) if w.startswith('re:') else w in t) for w in words):
            return cand
    return None


def InlineKeyboardButton(text, *args, **kwargs):
    target = f"{str(text).lower()} {str(kwargs.get('callback_data', '')).lower()}"
    if any(w in target for w in ('отклон', 'отказ', 'отмен', 'назад', 'back', 'home', 'удалить')):
        style = 'danger'
    elif any(w in target for w in ('подтверд', 'купить', 'оплат', 'пополн', 'баланс', 'approve', 'buy')):
        style = 'success'
    else:
        style = 'primary'
    icon = kwargs.pop('icon_custom_emoji_id', None)
    if not icon:
        for words, cand in ICON_RULES:
            if any((re.search(w[3:], target) if w.startswith('re:') else w in target) for w in words):
                icon = cand
                break
    extra = dict(kwargs.pop('api_kwargs', {}) or {})
    extra['style'] = style
    if icon:
        extra['icon_custom_emoji_id'] = str(icon)
    kwargs['api_kwargs'] = extra
    clean = re.sub(r"[\U0001F1E6-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", '', str(text))
    clean = re.sub(r'\s{2,}', ' ', clean).strip()
    return _TGButton(clean, *args, **kwargs)


def keyboard(rows):
    return InlineKeyboardMarkup([[InlineKeyboardButton(b[0], callback_data=b[1], **({'icon_custom_emoji_id': b[2]} if len(b) > 2 and b[2] else {}))
                                  for b in row] for row in rows])


def te(eid, ch):
    return f'<tg-emoji emoji-id="{eid}">{ch}</tg-emoji>'


def home_text(nick):
    return (f'{te(E_STORE, "🏪")} — <b>{SHOP}</b> — {te(E_STORE, "🏪")}\n\n'
            f'{te(E_WAVE, "👋")} Привет, <b>{html.escape(nick)}</b>!\n\n'
            f'{te(E_KEY, "🔑")} Добро пожаловать в <b>{SHOP}</b>! {te(E_SPARK, "✨")}\n\n'
            f'— {te(E_STORE, "🏪")} Прямые сделки с поставщиками\n'
            f'— {te("6005553599201940235", "💧")} Мгновенная доставка после оплаты\n'
            f'— {te(E_SEND, "📤")} Гарантированные скидки\n'
            f'— {te(E_STORE, "🏪")} Поддержка 24/7\n\n'
            f'<b>Выберите нужный раздел ниже</b>{te(B_GIFT, "🔥")}')


def home_kb(uid):
    role = user_role(uid)
    allowed = reset_policy(uid)[0] if not is_admin(uid) else False
    if role == 'seller':
        rows = [[('🛍 Каталог · Seller −20%', 'catalog')], [('Профиль Seller', 'profile'), ('Баланс', 'balance')], [('Мои ключи', 'keys')]]
    elif role == 'reseller':
        rows = [[('🛍 Каталог · Reseller −35%', 'catalog')], [('Профиль Reseller', 'profile'), ('Баланс', 'balance')], [('Мои ключи', 'keys')]]
    else:
        rows = [[('Каталог', 'catalog')], [('Профиль', 'profile'), ('Баланс', 'balance')], [('Мои ключи', 'keys')]]
    if allowed:
        rows.append([('🔄 Сброс ключа', 'ureset')])
    if is_admin(uid):
        rows.append([('Админ-панель', 'admin')])
    return keyboard(rows)


def money(n): return f'${int(n) / 100:,.2f}'.replace(',', ' ')
def money_signed(n): return ('+' if int(n) >= 0 else '−') + money(abs(int(n)))
def money_kzt(n): return f'{int(n):,}'.replace(',', ' ')

def to_cents(text):
    from decimal import Decimal, InvalidOperation
    try:
        v = Decimal(str(text).replace(',', '.').replace('$', '').strip())
    except InvalidOperation:
        raise ValueError('bad amount')
    return int((v * 100).to_integral_value())

def now_txt(): return datetime.now(TZ).strftime('%d.%m.%Y %H:%M')
def now_iso(): return datetime.now(TZ).isoformat(timespec='seconds')
def is_admin(uid): return uid == ADMIN_ID


# ───────────── база данных ─────────────
def db():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('review_count','1106')")
        c.execute('CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, nick TEXT, username TEXT, balance INTEGER NOT NULL DEFAULT 0, joined TEXT, role TEXT NOT NULL DEFAULT \'user\')')
        cols = {r['name'] for r in c.execute('PRAGMA table_info(users)').fetchall()}
        if 'role' not in cols: c.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        if 'reset_only' not in cols: c.execute('ALTER TABLE users ADD COLUMN reset_only INTEGER NOT NULL DEFAULT 0')
        if 'reset_limit' not in cols: c.execute('ALTER TABLE users ADD COLUMN reset_limit INTEGER')
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS reset_log (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, api TEXT, key_mask TEXT, created TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS keys (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, product_id INTEGER, product_name TEXT, license_key TEXT, created TEXT, request_id TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS orders (request_id TEXT PRIMARY KEY, user_id INTEGER, product_id INTEGER, amount INTEGER, status TEXT, created TEXT)')
        ocols = {r['name'] for r in c.execute('PRAGMA table_info(orders)').fetchall()}
        if 'cost' not in ocols: c.execute('ALTER TABLE orders ADD COLUMN cost INTEGER')
        c.execute('CREATE TABLE IF NOT EXISTS topups (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, amount INTEGER, status TEXT, created TEXT, payment_kzt INTEGER NOT NULL DEFAULT 0, receipt_file_id TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS blocked_users (user_id INTEGER PRIMARY KEY, reason TEXT, created TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS admin_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER, action TEXT, details TEXT, created TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS gifts (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, message_id INTEGER, amount INTEGER, winner_id INTEGER, created TEXT, claimed TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS transfers (id INTEGER PRIMARY KEY AUTOINCREMENT, sender_id INTEGER, recipient_id INTEGER, amount INTEGER, created TEXT)')

def ensure_user(u):
    with db() as c:
        c.execute('INSERT OR IGNORE INTO users(id,nick,username,balance,joined) VALUES(?,?,?,0,?)', (u.id, u.full_name, u.username, now_iso()))
        c.execute('UPDATE users SET nick=?,username=? WHERE id=?', (u.full_name, u.username, u.id))

def is_blocked(uid):
    with db() as c: return bool(c.execute('SELECT 1 FROM blocked_users WHERE user_id=?', (uid,)).fetchone())

def get_setting(key, default):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        r = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    try: return int(r['value']) if r else default
    except (TypeError, ValueError): return default

def set_setting(key, value):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))

def limit_reseller(): return get_setting('reset_limit_reseller', RESET_LIMIT_RESELLER)
def limit_granted(): return get_setting('reset_limit_granted', RESET_LIMIT_GRANTED)

def reset_policy(uid):
    if is_admin(uid): return True, 10 ** 6, False
    with db() as c: r = c.execute('SELECT role,reset_only,reset_limit FROM users WHERE id=?', (uid,)).fetchone()
    if not r: return False, 0, False
    if r['reset_only']: return True, r['reset_limit'] or limit_granted(), True
    if r['role'] == 'reseller': return True, r['reset_limit'] or limit_reseller(), False
    return False, 0, False

def resets_today(uid):
    today = datetime.now(TZ).strftime('%Y-%m-%d')
    with db() as c: return c.execute('SELECT COUNT(*) FROM reset_log WHERE user_id=? AND substr(created,1,10)=?', (uid, today)).fetchone()[0]

def log_admin(action, details, actor=0):
    with db() as c: c.execute('INSERT INTO admin_logs(actor_id,action,details,created) VALUES(?,?,?,?)', (actor, action, details, now_iso()))

def balance_of(uid):
    with db() as c: r = c.execute('SELECT balance FROM users WHERE id=?', (uid,)).fetchone()
    return r['balance'] if r else 0


# ───────────── лимиты API ─────────────
API_MINUTE_LIMIT = int(os.getenv('API_MINUTE_LIMIT', '30'))
API_DAY_LIMIT = int(os.getenv('API_DAY_LIMIT', '1000'))
API_LIMIT_TZ = os.getenv('API_LIMIT_TZ', 'UTC')
_MIN_SAFE = max(1, API_MINUTE_LIMIT - 5)
_DAY_SOFT = int(API_DAY_LIMIT * 0.80)
_DAY_HARD = int(API_DAY_LIMIT * 0.98)
_CRITICAL = ('generate_key.php', 'reset_key.php')
_api_times = []
_api_lock = asyncio.Lock()

def _api_day(): return datetime.now(ZoneInfo(API_LIMIT_TZ)).strftime('%Y-%m-%d')

def api_usage_today():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS api_usage (day TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0)')
        r = c.execute('SELECT n FROM api_usage WHERE day=?', (_api_day(),)).fetchone()
    return r['n'] if r else 0

async def _api_slot(endpoint):
    used = api_usage_today()
    if used >= (_DAY_HARD if endpoint in _CRITICAL else _DAY_SOFT):
        raise RuntimeError(f'Дневной лимит запросов почти исчерпан ({used}/{API_DAY_LIMIT}). Попробуйте позже.')
    async with _api_lock:
        while True:
            now = time.monotonic()
            _api_times[:] = [t for t in _api_times if now - t < 60]
            if len(_api_times) < _MIN_SAFE:
                _api_times.append(now)
                break
            await asyncio.sleep(max(0.3, 60 - (now - _api_times[0]) + 0.1))
    with db() as c:
        c.execute('INSERT INTO api_usage(day,n) VALUES(?,1) ON CONFLICT(day) DO UPDATE SET n=n+1', (_api_day(),))

async def api(endpoint, params=None, method='GET', _retry=False):
    if not API_TOKEN: raise RuntimeError('Не настроен DRIP_API_KEY')
    try: await asyncio.wait_for(_api_slot(endpoint), timeout=75)
    except asyncio.TimeoutError as e:
        logging.error('API %s: очередь лимита запросов не освободилась за 75 с; запрос НЕ отправлялся.', endpoint)
        raise RuntimeError('Лимит очереди запросов API: запрос не отправлялся, попробуйте позже.') from e
    headers = {'X-API-Token': API_TOKEN, 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'}
    timeout = httpx.Timeout(12.0, connect=5.0) if endpoint == 'products.php' else httpx.Timeout(30.0, connect=8.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, event_hooks={'request': [_strip_token_cross_origin]}) as h:
            if method == 'GET': r = await h.get(f'{API_BASE}/{endpoint}', params=params or {}, headers=headers)
            else: r = await h.post(f'{API_BASE}/{endpoint}', data=params or {}, headers=headers)
    except httpx.TimeoutException as e:
        logging.error('API %s: timeout (%s)', endpoint, type(e).__name__)
        raise RuntimeError('Истекло время ожидания ответа сервиса.') from e
    except httpx.HTTPError as e:
        logging.error('API %s: ошибка соединения: %s: %s', endpoint, type(e).__name__, redact(str(e))[:200])
        raise RuntimeError('Не удалось подключиться к сервису (connection error)') from e
    if r.status_code == 429 and not _retry:
        ra = r.headers.get('Retry-After', '')
        await asyncio.sleep(min(120, int(ra)) if ra.isdigit() else 30)
        return await api(endpoint, params, method, True)
    try: data = r.json()
    except ValueError:
        logging.error('API %s: HTTP %s, ответ не JSON: %s', endpoint, r.status_code, redact(r.text[:200]))
        raise RuntimeError(f'Ошибка API: HTTP {r.status_code}, не JSON')
    if r.status_code >= 400 or (isinstance(data, dict) and data.get('success') is False):
        err = data.get('error') if isinstance(data, dict) else None
        logging.error('API %s: HTTP %s, error=%s', endpoint, r.status_code, redact(str(err))[:300])
        raise RuntimeError(f'Ошибка API: HTTP {r.status_code} {err or ""}'.strip())
    return data

def admin_detail(uid, e): return f'\n\n🔧 {redact(str(e))[:350]}' if is_admin(uid) else ''
def public_error(e):
    low = str(e).lower()
    if any(x in low for x in ('timeout', 'timed out', 'долго отвечает', 'ожидания')): return 'Сервис временно не отвечает. Попробуйте позже.'
    if 'лимит' in low or '429' in low: return 'Сервис сейчас перегружен. Попробуйте через несколько минут.'
    return 'Не удалось выполнить запрос. Попробуйте позже.'

def find_list(d):
    if isinstance(d, list): return d
    if isinstance(d, dict):
        if isinstance(d.get('products'), list): return d['products']
        for v in d.values():
            if isinstance(v, (dict, list)):
                r = find_list(v)
                if r: return r
    return []

CATS = [('android', 'Android'), ('ios', 'iPhone'), ('root', 'Root'), ('pc', 'ПК'), ('other', 'Другое')]

def catalog_category_overrides():
    try: return json.loads(get_setting_text('catalog_category_overrides', '{}'))
    except Exception: return {}

def get_setting_text(key, default=''):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        r = c.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
    return r['value'] if r else default

def set_catalog_category(pid, category):
    overrides = catalog_category_overrides()
    overrides[str(pid)] = category
    set_setting('catalog_category_overrides', json.dumps(overrides, ensure_ascii=False))

def apply_catalog_category_overrides(items, overrides=None):
    """Apply admin category choices uniformly to every supplier's products."""
    if overrides is None:
        overrides = catalog_category_overrides()
    valid_categories = dict(CATS)
    for item in items:
        override = overrides.get(str(item.get('pid') or ''))
        if override in valid_categories:
            item['cats'] = [override]
    return items

_cache = {'t': 0, 'items': []}
_catalog_lock = asyncio.Lock()
STOCK_FRESH_SEC = int(os.getenv('STOCK_FRESH_SEC', '90'))
CATALOG_CACHE_TTL = 600

def cats_of(platform, name, bala):
    # Категорию определяем по обоим полям: поставщики могут указывать
    # platform='android', а слово root — только в названии товара.
    full = f"{platform or ''} {name or ''}".lower()
    if any(w in full for w in ('certificate', 'сертификат', 'esign', 'esgin', 'gbox')): return ['ios']
    if 'silent' in full and 'proxy' in full: return ['android']
    # Не путать ROOT с NON-ROOT / NON ROOT.
    is_root = bool(re.search(r'\broot\b', full)) and not bool(re.search(r'\bnon[\s-]*root\b', full))
    if is_root: return ['root']
    out = []
    if any(w in full for w in ('ios', 'iphone', 'esign', 'ipad')): out.append('ios')
    if bala or any(w in full for w in ('android', 'apk')): out.append('android')
    if re.search(r'\b(pc|windows|win|desktop)\b', full) or 'silent' in full: out.append('pc')
    return out or ['other']

async def _live_products_raw(force=False, max_age=None):
    ttl = CATALOG_CACHE_TTL if max_age is None else max_age
    if not force and _cache['items'] and time.time() - _cache['t'] < ttl: return _cache['items']
    async with _catalog_lock:
        if not force and _cache['items'] and time.time() - _cache['t'] < ttl: return _cache['items']
        try: data = await api('products.php')
        except Exception:
            if _cache['items']:
                logging.warning('Каталог не обновлён; используется старый кэш.', exc_info=True)
                return _cache['items']
            logging.warning('Каталог основного API не загружен.', exc_info=True)
            fallback = vintage_items() + await tm_items(0 if force else max_age)
            fallback = apply_catalog_category_overrides(fallback)
            if fallback:
                _cache.update(t=time.time(), items=fallback)
                return fallback
            raise
        out = []
        category_overrides = catalog_category_overrides()
        for v in find_list(data):
            if not isinstance(v, dict) or 'variant_id' not in v: continue
            try:
                unlimited = bool(v.get('unlimited'))
                count = int(v.get('in_stock') or 0) + int(v.get('local_stock') or 0)
                in_stock = unlimited or count > 0
                bala = bool(v.get('is_balamod'))
                mode = v.get('api_version_mode') or ''
                if not mode:
                    if v.get('supports_v1') and v.get('supports_v2'): mode = 'both'
                    elif v.get('requires_android_id') or v.get('supports_v1'): mode = 'v1'
                try: usd = float(str(v.get('price', 0)).replace('$', '').strip())
                except (ValueError, TypeError): usd = 0.0
                pid = str(v.get('product_id'))
                cats = cats_of(v.get('platform'), v.get('product_name'), bala)
                out.append({'id': int(v['variant_id']), 'pid': pid,
                            'name': str(v.get('product_name') or 'Товар'), 'vname': str(v.get('variant_name') or ''),
                            'usd': usd, 'mode': mode, 'days': v.get('validity_days') or 0, 'ok': in_stock,
                            'cats': cats})
            except (ValueError, TypeError, KeyError, OverflowError):
                logging.exception('Каталог: тариф пропущен из-за некорректных данных API: variant_id=%r, product=%r', v.get('variant_id'), v.get('product_name'))
        filtered = []
        for item in out:
            product_label = f"{item['name']} {item['vname']}".casefold()
            compact = re.sub(r'[^a-z0-9]+', ' ', product_label).strip()
            if 'fluorite' in compact and 'mod' in compact: continue
            if 'drip' in compact and 'global' in compact and re.search(r'\b(3|6) ?(hours?|hrs?|h)\b', compact): continue  # Drip Global 3/6 часов скрыты
            if 'migul' in compact:
                is_montie = 'montie' in compact
                is_allowed_tier = 'pro' in compact or 'basic' in compact or 'basik' in compact
                if not (is_montie and is_allowed_tier): continue
            filtered.append(item)
        out = filtered
        out += vintage_items()
        out += await tm_items(0 if force else max_age)
        out = tm_merge_main(out)
        # Apply manual admin assignments AFTER combining all suppliers.
        # Otherwise TMPanel/Vintage products could be selected as Root in the
        # admin panel but keep their old categories in the public catalog.
        apply_catalog_category_overrides(out, category_overrides)
        out.sort(key=lambda x: (x['name'], x['days']))
        _cache.update(t=time.time(), items=out)
        return out

# ───────────── скрытые (удалённые из каталога) товары ─────────────
def hidden_products():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        r = c.execute("SELECT value FROM settings WHERE key='hidden_products'").fetchone()
    try:
        d = json.loads(r['value']) if r else {}
        return d if isinstance(d, dict) else {}
    except (TypeError, ValueError): return {}

def set_hidden_products(d): set_setting('hidden_products', json.dumps(d, ensure_ascii=False))

async def live_products(force=False, max_age=None, include_hidden=False):
    items = await _live_products_raw(force, max_age)
    if include_hidden: return items
    hidden = hidden_products()
    return [p for p in items if p['pid'] not in hidden] if hidden else items

async def catalog_refresh_loop():
    while True:
        try:
            await live_products(force=True)
            logging.info('Каталог кэші жаңартылды: %s тариф.', len(_cache['items']))
        except Exception:
            logging.warning('Каталогты фондық жаңарту сәтсіз аяқталды.', exc_info=True)
        await asyncio.sleep(CATALOG_CACHE_TTL)

async def get_variant(vid, fresh=0):
    return next((p for p in await live_products(max_age=fresh or None) if p['id'] == vid), None)


# Барлық негізгі API тауарларына бірыңғай, API бағасынан есептелетін үстеме.
# API бағасы USD, KZT_PER_USD әдепкіде 500.
ROLE_DISCOUNTS = {'user': 0, 'seller': 0, 'reseller': 0}
ROLE_MARKUP_PERCENT = {'user': 75, 'seller': 50, 'reseller': 25}
ROLE_LABELS = {'user': 'User', 'seller': 'Seller', 'reseller': 'Reseller'}

# Ескі PRICE_LIST және ROLE_FIXED_KZT енді негізгі API тауарларының бағасына әсер етпейді.
# Ескі функциялар админнің диагностикасы үшін қалдырылған, бірақ сатып алу бағасында қолданылмайды.

def user_role(uid):
    if is_admin(uid): return 'admin'
    with db() as c: row = c.execute('SELECT role FROM users WHERE id=?', (uid,)).fetchone()
    role = row['role'] if row else 'user'
    return role if role in ROLE_LABELS else 'user'

def effective_role(uid):
    role = user_role(uid)
    if role == 'admin':
        with db() as c: row = c.execute('SELECT role FROM users WHERE id=?', (uid,)).fetchone()
        role = row['role'] if row and row['role'] in ROLE_LABELS else 'user'
    return role

def role_discount(uid):
    # Бұрын бұл функция скидканы көрсететін; енді профильде үстеме көрсетіледі.
    return _old_ROLE_DISCOUNTS.get(effective_role(uid), 0)

# ───────────── /pricenoni: тауарлық қосымша үстеме ─────────────
def _pl_norm(text):
    """Атауды салыстыру үшін қалыпқа келтіру: регистр, тыныс белгілері және артық бос орындар алынады."""
    t = re.sub(r'[\W_]+', ' ', str(text or '').casefold())
    return re.sub(r'\s+', ' ', t).strip()

def role_markups():
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        r = c.execute("SELECT value FROM settings WHERE key='role_markups'").fetchone()
    try:
        d = json.loads(r['value']) if r else {}
        return d if isinstance(d, dict) else {}
    except (TypeError, ValueError): return {}

def price_markups():
    """/pricenoni арқылы сақталған тауарлық үстемелер: {'атау': %, 'атау@роль': %}. Қате болса — {} және логқа себебі."""
    try:
        with db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
            r = c.execute("SELECT value FROM settings WHERE key='price_markups'").fetchone()
    except sqlite3.Error:
        logging.exception('price_markups: не удалось прочитать наценки из БД; наценки товаров временно не применяются')
        return {}
    if not r: return {}
    try: raw = json.loads(r['value'])
    except (TypeError, ValueError):
        logging.error('price_markups: повреждённый JSON в настройке price_markups, наценки игнорируются: %r', str(r['value'])[:200])
        return {}
    if not isinstance(raw, dict):
        logging.error('price_markups: ожидался объект JSON, получено %s; наценки игнорируются', type(raw).__name__)
        return {}
    out = {}
    for k, v in raw.items():
        try: pct = float(v)
        except (TypeError, ValueError):
            logging.warning('price_markups: пропущена запись %r с некорректным процентом %r', k, v)
            continue
        if not math.isfinite(pct) or not -90 <= pct <= 1000:
            logging.warning('price_markups: пропущена запись %r — процент %r вне диапазона -90..1000', k, v)
            continue
        out[str(k)] = pct
    return out

def markup_percent(p, role=None):
    """Тауарға /pricenoni арқылы қойылған ҚОСЫМША үстеме (%). Негізгі рольдік үстемені ауыстырмайды — оның үстінен қолданылады.
    Сәйкестік: сақталған атау тауар атауының ішінде болса (қалыпқа келтірілген). Бірнеше сәйкестікте ең ұзын (нақты) атау жеңеді,
    ұзындығы бірдей болса — рольге арналған жазба жалпы жазбадан басым. Vintage Lite-қа әсер етпейді. Үстеме жоқ болса 0.0."""
    if not isinstance(p, dict) or p.get('src') == 'vintage': return 0.0
    mk = price_markups()
    if not mk: return 0.0
    name = _pl_norm(p.get('name'))
    if not name: return 0.0
    role = role if role in ROLE_LABELS else 'user'
    best = None
    for key, pct in mk.items():
        needle, _, key_role = key.partition('@')
        needle = _pl_norm(needle)
        if not needle or needle not in name: continue
        if key_role and key_role != role: continue
        score = (len(needle), bool(key_role))
        if best is None or score > best[0]: best = (score, pct)
    return float(best[1]) if best else 0.0

# ───────────── ескі бағалар (минимум) ─────────────
_old_ROLE_DISCOUNTS = {'user': 0, 'seller': 20, 'reseller': 35}
PRICE_MARKUP = 1.00
PHANTOM_PRICE_FACTOR = float(os.getenv('PHANTOM_PRICE_FACTOR', '1.40'))
PHANTOM_RESELLER_FACTOR = float(os.getenv('PHANTOM_RESELLER_FACTOR', '1.20'))
MIGUL_PRICE_FACTOR = float(os.getenv('MIGUL_PRICE_FACTOR', '1.35'))
USER_PRICE_FACTOR = float(os.getenv('USER_PRICE_FACTOR', '1.092'))
PRICE_FACTOR = float(os.getenv('PRICE_FACTOR', '0.95'))

_AD = '1d:0.80,3d:1.60,7d:3.20'
PRICE_LIST = [
    ('drip apk', '1d:0.71,3d:1.20,7d:3.58,15d:8.95,30d:12.32'),
    ('drip wire', '3h:0.36,6h:0.62,12h:1.25,1d:2.14,7d:4.47,30d:8.95'),
    ('phantom', '1h:0.18,3h:0.36,6h:0.71,12h:1.07,1d:1.43,3d:2.59,7d:4.10,30d:6.31'),
    ('bala mod', '1h:0.27,3h:0.45,6h:0.81,12h:1.26,1d:1.79,2d:2.44,3d:3.68,7d:5.04'),
    ('gbox esign', 'nw:1500t,0d:1500t,w:2000t,30d:2000t,365d:2000t'),
    ('xreg', '1h:0.48,3h:0.71,6h:0.81,12h:1.20,1d:1.60,3d:2.40'),
    ('zrex', _AD),
    ('hg safe normal', _AD + ',10d:4.00,30d:5.60'),
    ('rapid core', '1d:0.80,7d:2.40,14d:4.00,30d:5.60'),
    ('pato orange', '3d:1.60,7d:3.20'),
    ('pubg zolo', '1d:1.20,7d:2.40,30d:4.80'),
    ('xyz', '1h:0.40,2h:0.64,4h:0.80,6h:0.96,12h:1.20,1d:1.60,3d:2.40'),
    ('prime hook', '1d:0.80,3d:1.60,7d:2.40,10d:3.20'),
    ('hg proxy', '2h:0.16,1d:0.40,3d:0.80,7d:2.40,10d:3.20,15d:4.80,30d:6.40'),
    ('silent proxy', '1h:0.16,3h:0.32,6h:0.48,12h:0.64,1d:0.80,3d:1.60,7d:3.20,14d:4.80,28d:6.40'),
    ('pato yellow', '31d:4.80'),
    ('aim hack', '1h:0.16,3h:0.40,6h:0.56,12h:0.80,1d:1.04,3d:1.60,7d:3.20,30d:4.80'),
    ('silent root', '1d:0.80,3d:1.60,7d:3.20,14d:4.80,28d:6.40'),
    ('skb', '1d:1.20,3d:2.00,7d:3.20'),
    ('drip root', '1d:0.80,7d:2.40,30d:4.80'),
    ('br mods pc', '1d:0.80,10d:3.20,30d:6.40'),
    ('dustu aimkill', '1d:0.80,7d:2.40,15d:4.00,30d:6.40'),
    ('velora', '1d:0.80,3d:1.60,7d:3.20,15d:4.80'),
    ('fluorite 8bp', '1d:2.40,7d:4.80,30d:12.00'),
    ('fluorite mlbb', '1d:2.40,7d:4.80,30d:12.00'),
    ('cloud codm', '1d:2.40,7d:4.80,30d:12.00'),
    ('delta proxy', '1d:1.60,7d:3.20,30d:6.40'),
    ('migul india', '1d:2.40,7d:4.80,30d:10.40'),
    ('migul montie basic', '1d:1.20,7d:2.40,30d:4.80'),
    ('migul montie pro', '1d:1.60,7d:3.20,30d:6.40'),
    ('sophia', '1d:0.80,7d:2.40,30d:4.80'),
    ('migul vietnam basic', '1d:1.20,7d:2.40,30d:4.00'),
    ('migul vietnam pro', '1d:2.40,7d:3.20,30d:5.60'),
    ('guild glory', 'basic:2.00'),
]
_UNIT_H = {'h': 1, 'd': 24, 'm': 720, 'y': 8760}

def _old_pl_norm(text):
    t = str(text).casefold()
    for a, b in (('apkmod', 'apk'), ('monite', 'montie'), ('esgin', 'esign'), ('flourite', 'fluorite'),
                 ('basik', 'basic'), ('balamod', 'bala mod'), ('cheats', 'cheat'), ('phanthom', 'phantom')):
        t = t.replace(a, b)
    return re.sub(r'[^a-z0-9а-яәғқңөұүһі]+', ' ', t).strip()

def _old_pl_duration(vname):
    t = str(vname).casefold()
    if 'warranty' in t: return 'nw' if re.search(r'\bno\b|без|0 month', t) else 'w'
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(hours?|hrs?|h\b|час\w*|сағ\w*|days?|d\b|день|дн\w*|күн\w*|months?|мес\w*|years?|жыл|год\w*)', t)
    if m:
        n = float(m.group(1).replace(',', '.'))
        u = m.group(2)
        key = 'h' if u[0] in 'hчс' else 'd' if u[0] in 'dдк' else 'm' if u[:3] in ('mon', 'мес') else 'y'
        return int(round(n * _UNIT_H[key]))
    if 'basic' in t: return 'basic'
    return None

def _old_pl_parse(spec):
    out = {}
    for part in spec.split(','):
        k, v = part.split(':')
        if k[-1:] in ('h', 'd') and k[:-1].isdigit(): k = int(k[:-1]) * _UNIT_H[k[-1]]
        if v.endswith('t'): out[k] = (int(round(float(v[:-1]) / KZT_USD * 100)), True)
        else: out[k] = (int(round(float(v) * 100)), False)
    return out

_old_PL = [(frozenset(k.split()), _old_pl_parse(v)) for k, v in PRICE_LIST]

def list_price_cents(p):
    label = set(_old_pl_norm(f"{p['name']} {p['vname']}").split())
    cands = [(len(k), sorted(k), d) for k, d in _old_PL if k <= label]
    if not cands: return None
    dur = _old_pl_duration(p['vname'])
    if dur is None and p.get('days'): dur = int(round(float(p['days']) * 24))
    for _, _, table in sorted(cands, key=lambda x: (-x[0], -sum(len(w) for w in x[1]))):
        if dur in table: return table[dur]
    return None

ROLE_FIXED_KZT = [
    ('fluorite duplicate', 24, {'user': 1699, 'reseller': 1199}),
    ('fluorite duplicate', 168, {'user': 4500, 'reseller': 3000}),
    ('fluorite duplicate', 720, {'user': 8500, 'reseller': 5999}),
    ('br mods', 24, {'seller': 270, 'reseller': 220}),
    ('drip wire', 3, {'user': 170, 'reseller': 105}),
    ('drip wire', 6, {'user': 290, 'reseller': 180}),
    ('drip wire', 12, {'user': 575, 'reseller': 355}),
    ('drip wire', 24, {'user': 975, 'reseller': 600}),
    ('drip wire', 168, {'user': 2045, 'reseller': 1265}),
    ('drip wire', 720, {'user': 4090, 'reseller': 2525}),
]

def role_fixed_kzt(p, role):
    if role is None: return None
    label = _old_pl_norm(f"{p['name']} {p['vname']}")
    compact = label.replace(' ', '')
    dur = _old_pl_duration(p['vname'])
    if dur is None and p.get('days'): dur = int(round(float(p['days']) * 24))
    for key, hours, table in ROLE_FIXED_KZT:
        if (key in label or key.replace(' ', '').replace('mods', 'mod') in compact) and dur == hours and role in table:
            return table[role]
    return None

def _old_price_base(p, uid=None, role=None):
    if role is None and uid is not None: role = effective_role(uid)
    if p.get('src') == 'tm': return tm_price(p, role)
    # Drip Wire нақты User/Reseller прайсы — Drip Store және TMPanel каталогтарында бірдей.
    _dw_label = _old_pl_norm(f"{p.get('name', '')} {p.get('vname', '')}")
    if 'drip wire' in _dw_label or 'dripwire' in _dw_label:
        _dw_dur = _old_pl_duration(p.get('vname', ''))
        if _dw_dur is None and p.get('days'): _dw_dur = int(round(float(p['days']) * 24))
        _dw_prices = {
            'user': {3: 0.34, 6: 0.58, 24: 1.95, 168: 4.09, 720: 8.18},
            'reseller': {3: 0.21, 6: 0.36, 12: 0.71, 24: 1.20, 168: 2.53, 720: 5.05},
        }
        _dw_hours = _dw_prices.get(role, _dw_prices['user']).get(_dw_dur)
        if _dw_hours is not None:
            _dw_cents = int(round(_dw_hours * 100))
            return _dw_cents, int(round(_dw_hours * KZT_USD))
    fixed = role_fixed_kzt(p, role)
    if fixed: return max(1, int(round(fixed / KZT_USD * 100))), fixed
    if p.get('src') == 'vintage':
        cents = max(1, int(round(p['usd'] * 100 * VINTAGE_PRICE_FACTOR)))
        d = _old_ROLE_DISCOUNTS.get(role, 0) if role else 0
        if role == 'reseller': d = VINTAGE_RESELLER_DISCOUNT
        if d: cents = max(1, int(round(cents * (100 - d) / 100)))
        return cents, int(round(cents / 100 * KZT_USD))
    listed = list_price_cents(p)
    if listed is not None: cents = max(1, listed[0] if listed[1] else int(round(listed[0] * PRICE_FACTOR)))
    else: cents = max(1, int(round(p['usd'] * 100 * PRICE_MARKUP)))
    _lbl = _old_pl_norm(f"{p['name']} {p['vname']}")
    if 'migul' in _lbl and not (listed is not None and listed[1]): cents = max(1, int(round(cents * MIGUL_PRICE_FACTOR)))
    if 'phantom' in _lbl and not (listed is not None and listed[1]): cents = max(1, int(round(cents * (PHANTOM_RESELLER_FACTOR if role == 'reseller' else PHANTOM_PRICE_FACTOR))))
    discount = _old_ROLE_DISCOUNTS.get(role, 0) if role else 0
    if discount: cents = max(1, int(round(cents * (100 - discount) / 100)))
    elif (role in (None, 'user')) and not (listed is not None and listed[1]): cents = max(1, int(round(cents * USER_PRICE_FACTOR)))
    return cents, int(round(cents / 100 * KZT_USD))

def custom_price_overrides():
    try:
        raw = json.loads(get_setting_text('custom_price_overrides', '{}'))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}

def save_custom_price(variant_id, role, cents):
    data = custom_price_overrides()
    data.setdefault(str(variant_id), {})[role] = int(cents)
    set_setting('custom_price_overrides', json.dumps(data, ensure_ascii=False))

def clear_custom_price(variant_id, role):
    data = custom_price_overrides()
    if str(variant_id) in data:
        data[str(variant_id)].pop(role, None)
        if not data[str(variant_id)]: data.pop(str(variant_id), None)
    set_setting('custom_price_overrides', json.dumps(data, ensure_ascii=False))

# Админский прайс TMPanel (USD) — привязан к исходному названию тарифа,
# tm_kind и длительности, а не к декоративному названию в каталоге.
BUILTIN_PRICE_TABLE = {
    'br mod root': {
        'reseller': {24: 0.30, 168: 1.00, 360: 1.30, 744: 2.10, 720: 2.10},
        'user':     {24: 0.50, 168: 2.00, 360: 2.30, 744: 4.00, 720: 4.00},
    },
    'on fire': {
        'reseller': {1: 0.07, 24: 0.35, 168: 1.00, 360: 1.30, 744: 2.10, 720: 2.10},
        'user':     {1: 0.13, 24: 0.50, 168: 2.00, 360: 3.00, 744: 4.00, 720: 4.00},
    },
    'dip client': {
        'reseller': {24: 0.25, 72: 0.60, 168: 1.20, 360: 2.00, 744: 3.00, 720: 3.00},
        'user':     {24: 0.50, 72: 1.20, 168: 1.90, 360: 3.00, 744: 4.00, 720: 4.00},
    },
    'hg cheats': {
        'reseller': {24: 0.40, 168: 1.40, 240: 1.70, 744: 2.00, 720: 2.00},
        'user':     {24: 0.70, 168: 2.30, 240: 3.00, 744: 4.00, 720: 4.00},
    },
    'zytron pro root': {
        'reseller': {24: 0.30, 168: 1.60, 360: 1.90, 744: 3.00, 720: 3.00},
        'user':     {24: 0.60, 168: 2.00, 360: 3.00, 744: 4.00, 720: 4.00},
    },
    'rezzx': {
        'reseller': {1: 0.12, 2: 0.17, 3: 0.25, 6: 0.35, 12: 0.60, 24: 1.00, 72: 2.00, 168: 3.50, 240: 4.50},
        'user':     {1: 0.25, 2: 0.30, 3: 0.45, 6: 0.75, 12: 1.25, 24: 2.00, 72: 3.00, 168: 4.00, 240: 5.60},
    },
    'flash ios ipa panel': {
        'reseller': {24: 1.50, 168: 3.50, 744: 4.50, 720: 4.50},
        'user':     {24: 2.00, 168: 4.20, 744: 8.00, 720: 8.00},
    },
    'aim hack': {
        'reseller': {1: 0.15, 3: 0.25, 6: 0.57, 12: 0.69, 24: 0.79, 72: 1.20, 168: 2.00, 360: 3.20, 720: 4.50},
        'user':     {1: 0.30, 3: 0.60, 6: 1.00, 12: 1.60, 24: 2.00, 72: 3.00, 168: 4.00, 360: 5.60, 720: 7.00},
    },
}


def builtin_price(p, role):
    raw = _tm_norm(f"{p.get('tm_raw', '')} {p.get('name', '')} {p.get('tm_kind', '')}")
    kind = _tm_norm(str(p.get('tm_kind') or ''))
    # TMPanel raw product titles may differ from the bot's display title.
    if 'br mod root' in raw or 'brmod root' in raw or ('br mod' in raw and 'root' in raw and 'pc' not in raw):
        product = 'br mod root'
    elif 'on fire' in raw or 'onfire' in raw:
        product = 'on fire'
    elif 'dip client' in raw or 'drip client' in raw or 'dipclient' in raw or 'dripclient' in raw:
        product = 'dip client'
    elif 'hg cheat' in raw or 'hg chat' in raw or 'hgcheat' in raw or 'hgchat' in raw:
        product = 'hg cheats'
    elif 'zytron pro root' in raw or 'zytron root' in raw or 'zytron' in raw:
        product = 'zytron pro root'
    elif 'rezzx' in raw or 'rezx' in raw or 'rezz' in raw:
        product = 'rezzx'
    elif 'flash ios ipa panel' in raw or ('flash ios' in raw and 'ipa' in raw):
        product = 'flash ios ipa panel'
    elif 'aim hack' in raw or 'aimhack' in raw:
        product = 'aim hack'
    else:
        product = None
    if not product: return None
    duration = p.get('tm_hours')
    if duration in (None, ''):
        duration = _old_pl_duration(p.get('vname') or p.get('duration') or p.get('name') or '')
    try: duration = int(duration)
    except (TypeError, ValueError): return None
    amount = BUILTIN_PRICE_TABLE.get(product, {}).get(role, {}).get(duration)
    if amount is None: return None
    cents = int(round(amount * 100))
    return cents, int(round(cents / 100 * KZT_USD))

def price(p, uid=None, role=None):
    """(центы, тенге). Приоритет: ручная админская цена, заданный прайс, текущая формула."""
    if role is None and uid is not None:
        role = effective_role(uid)
    if role in ('admin', 'seller'): role = 'user'
    role = role if role in ROLE_LABELS else 'user'
    custom = custom_price_overrides().get(str(p.get('id')), {})
    if role in custom:
        cents = max(1, int(custom[role]))
        return cents, int(round(cents / 100 * KZT_USD))
    preset = builtin_price(p, role)
    if preset is not None:
        return preset
    return _old_price_base(p, uid, role)

def cost_cents(p):
    try:
        base = p.get('api_price', p['usd']) if p.get('src') == 'vintage' else p['usd']
        return max(0, int(round(float(base) * 100)))
    except (TypeError, ValueError, KeyError): return None

def find_keys(o):
    found = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k.lower() in ('key', 'keys', 'license', 'license_key', 'code', 'username') and v:
                found += [str(x) if not isinstance(x, dict) else json.dumps(x, ensure_ascii=False) for x in (v if isinstance(v, list) else [v])]
            elif isinstance(v, (dict, list)): found += find_keys(v)
    elif isinstance(o, list):
        for x in o: found += find_keys(x)
    return found

def vintage_keys(o):
    names = ('key', 'keys', 'license', 'license_key', 'licensekey', 'code', 'serial', 'activation_key', 'token')
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k.lower() in names and isinstance(v, str) and v.strip(): out.append(v.strip())
            elif k.lower() in names and isinstance(v, list): out += [x.strip() for x in v if isinstance(x, str) and x.strip()]
            elif isinstance(v, (dict, list)): out += vintage_keys(v)
    elif isinstance(o, list):
        for x in o: out += vintage_keys(x)
    return out

def vintage_plans():
    out = []
    for i, part in enumerate(x for x in VINTAGE_PLANS.split(',') if x.strip()):
        f = [t.strip() for t in part.split(':')]
        try: name, days, usd = f[0], int(f[1]), float(f[2].replace('$', ''))
        except (IndexError, ValueError): continue
        try: api_price = float(f[3].replace('$', '')) if len(f) > 3 and f[3] else usd
        except ValueError: api_price = usd
        out.append({'id': -(i + 1), 'name': name, 'days': days, 'usd': usd, 'api_price': api_price})
    return out

def vintage_items():
    if not (VINTAGE_BASE and VINTAGE_KEY): return []
    cats = [c.strip() for c in VINTAGE_CATS.split(',') if c.strip() in ('android', 'ios', 'root', 'pc', 'other')] or ['other']
    return [{'id': pl['id'], 'pid': 'vintage', 'name': VINTAGE_NAME, 'vname': pl['name'], 'usd': pl['usd'], 'mode': 'none',
             'days': pl['days'], 'ok': True, 'cats': cats, 'src': 'vintage', 'api_price': pl['api_price']} for pl in vintage_plans()]

async def vintage_request(method, path, body=None):
    if not (VINTAGE_BASE and VINTAGE_KEY): raise RuntimeError('Не настроен доступ ко второму сервису')
    headers = {'Authorization': f'Bearer {VINTAGE_KEY}', 'Accept': 'application/json', 'Content-Type': 'application/json'}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=8.0), follow_redirects=False) as h:
            r = await h.request(method.upper(), VINTAGE_BASE + '/' + path.lstrip('/'), json=body if body is not None else None, headers=headers)
        if 300 <= r.status_code < 400: raise RuntimeError(f'HTTP {r.status_code}: перенаправление заблокировано')
        return r
    except httpx.TimeoutException as e:
        logging.error('Vintage %s %s: timeout (%s)', method, path, type(e).__name__)
        raise RuntimeError('Истекло время ожидания ответа сервиса.') from e
    except httpx.HTTPError as e:
        logging.error('Vintage %s %s: ошибка соединения: %s: %s', method, path, type(e).__name__, redact(str(e))[:200])
        raise RuntimeError('Не удалось подключиться к сервису (connection error)') from e

async def vintage_buy(p, order_id=None):
    oid = str(order_id or uuid.uuid4())
    days = int(p['days'])
    if days not in (1, 3, 7, 15, 30): raise RuntimeError(f'Vintage Lite: недопустимое число дней: {days}')

    account_response = await vintage_request('GET', '/account')
    try: account_data = account_response.json()
    except ValueError: raise RuntimeError(f'Vintage Lite GET /account; HTTP {account_response.status_code}; response={redact(account_response.text[:1000]) or "<пусто>"}')
    
    prices = account_data.get('prices') if isinstance(account_data, dict) else None
    if not isinstance(prices, dict) and isinstance(account_data, dict):
        nested = account_data.get('data')
        prices = nested.get('prices') if isinstance(nested, dict) else None
    if not isinstance(prices, dict) or str(days) not in prices: raise RuntimeError(f'Vintage Lite: в GET /account отсутствует тариф prices["{days}"]')

    try: api_price_kzt = int(float(prices[str(days)]))
    except (TypeError, ValueError, OverflowError): raise RuntimeError(f'Vintage Lite: некорректная цена prices["{days}"] из /account')
    if api_price_kzt <= 0: raise RuntimeError(f'Vintage Lite: цена prices["{days}"] должна быть положительным целым числом в тенге')

    body = {'days': days, 'price': api_price_kzt, 'order_id': oid}
    r = await vintage_request('POST', VINTAGE_BUY_PATH, body)
    raw = redact(r.text[:1400])
    try: data = r.json()
    except ValueError: raise RuntimeError(f'Vintage Lite POST {VINTAGE_BUY_PATH}; HTTP {r.status_code}; request={json.dumps(body, ensure_ascii=False)[:500]}; response={raw or "<пусто>"}')
    if r.status_code >= 400 or (isinstance(data, dict) and (data.get('success') is False or data.get('ok') is False)):
        err = data.get('error') or data.get('message') if isinstance(data, dict) else None
        raise RuntimeError(f'Vintage Lite POST {VINTAGE_BUY_PATH}; HTTP {r.status_code}; error={str(err or "")[:300]}; response={raw or "<пусто>"}')
    return data


# ───────────── TMPanel: каталог, цены, покупка ─────────────
# (ключевые слова в нормализованном названии, красивое название в боте, платформы)
TM_PRODUCTS = [
    (('on fire', 'onfire'), '🔥𝗢𝗡 𝗙𝗜𝗥𝗘 𝗜𝗢𝗦 𝗣𝗟𝗨𝗦 𝗧𝗢𝗣 𝗘𝗫𝗧𝗘𝗥𝗡𝗔𝗟🍎', ['ios']),
    (('drip wire', 'dripwire'), '🔥𝗗𝗥𝗜𝗣 𝗪𝗜𝗥𝗘 𝗘𝗫𝗧𝗥𝗔𝗡𝗔𝗟 𝗡𝗢𝗡 𝗥𝗢𝗢𝗧 𝗦𝗔𝗙𝗘👀', ['android']),
    (('clint root', 'client root', 'clint android'), '🔥𝗗𝗥𝗜𝗣 𝗖𝗟𝗜𝗡𝗧 𝗥𝗢𝗢𝗧 𝗔𝗡𝗗𝗥𝗢𝗜𝗗🛡️', ['android']),
    (('legend wire',), '⭐𝗟𝗲𝗴𝗲𝗻𝗱 𝗪𝗶𝗿𝗲 𝗔𝗻𝗱𝗿𝗼𝗶𝗱 𝗶𝗢𝗦🩸', ['android', 'ios']),
    (('dolphin',), '🐬 𝗗𝗢𝗟𝗣𝗛𝗜𝗡 𝗣𝗟𝗨𝗦 𝗣𝗥𝗢 🔥', ['android', 'ios']),
    (('zytron',), '𝗭𝗬𝗧𝗥𝗢𝗡 𝗣𝗥𝗢 𝗥𝗢𝗢𝗧 𝗔𝗡𝗗𝗥𝗢𝗜𝗗', ['android']),
    (('br mod pc', 'brmod pc', 'br mods pc'), '✦ BR MOD PC Silent ✦', ['pc']),
    (('br mod root', 'brmod root'), '✦👀 𝗕𝗥 𝗠𝗢𝗗 𝗥𝗢𝗢𝗧 𝗔𝗡𝗗𝗥𝗢𝗜𝗗 ♨️✦', ['root']),
    (('br mod', 'brmod'), '✦👀 𝗕𝗥 𝗠𝗢𝗗 𝗥𝗢𝗢𝗧 𝗔𝗡𝗗𝗥𝗢𝗜𝗗 ♨️✦', ['root']),
    (('titan',), '𝗧𝗜𝗧𝗔𝗡 𝗠𝗢𝗗 𝗥𝗢𝗢𝗧🔥', ['android']),
    (('rapid core',), '⚡ 𝗥𝗔𝗣𝗜𝗗 𝗖𝗢𝗥𝗘 𝗥𝗢𝗢𝗧 💥', ['android']),
    (('hg chats', 'hgchats'), '👀 𝗛𝗚 𝗖𝗛𝗔𝗧𝗦 𝗔𝗣𝗞 𝗠𝗢𝗗♨️', ['android']),
    (('rezzx', 'rezx', 'rezz'), '👀𝗥𝗘𝗭𝗭𝗫 𝗔𝗡𝗗𝗥𝗢𝗜𝗗 𝗢𝗥 𝗜𝗢𝗦⚡', ['android', 'ios']),
    (('dip client', 'drip client', 'dipclient', 'dripclient'), '💥𝗗𝗜𝗣 𝗖𝗟𝗜𝗘𝗡𝗧 𝗔𝗣𝗞 𝗠𝗢𝗗♨️', ['android']),
    (('certificate', 'esign', 'esgin', 'gbox'), '♨️𝗔𝗽𝗽𝗹𝗲 𝗖𝗲𝗿𝘁𝗶𝗳𝗶𝗰𝗮𝘁𝗲✦𝗚𝗕𝗼𝘅 𝗲𝗦𝗶𝗴𝗻🍏', ['ios']),
    (('flash ios ipa panel', 'flash ios ipa', 'flash ipa panel'), '✦ 🍎𝗙𝗟𝗔𝗦𝗛 𝗜𝗢𝗦 𝗜𝗣𝗔 𝗣𝗔𝗡𝗘𝗟🍎 ✦', ['ios']),
]
_tm_cache = {'t': 0.0, 'items': []}
# цены этих товаров берутся из прайса магазина (как у основного API), а не из наценки на опт
TM_REF = {'dip client': 'drip apk', 'certificate': 'gbox esign', 'drip wire': 'drip wire', 'legend wire': 'drip wire', 'rapid core': 'rapid core', 'clint root': 'drip root'}

def _tm_norm(text): return unicodedata.normalize('NFKC', str(text or '')).casefold()

def _tm_num(x):
    if isinstance(x, (int, float)) and not isinstance(x, bool): return float(x)
    return float(str(x).replace('$', '').replace('₸', '').replace(' ', '').replace(',', '.'))

def tm_duration(text):
    """(дни, подпись на русском, часы) из строки вроде '1 Month', '7 day fire', '6 hour', '365 days validity warranty 31 days'."""
    raw = str(text or '').strip()
    t = _tm_norm(raw)
    m = re.search(r'(\d+(?:[.,]\d+)?)\s*(hours?|hrs?|h\b|час\w*|days?|d\b|дн\w*|день|сут\w*|weeks?|w\b|нед\w*|months?|mo\b|мес\w*|years?|yrs?|год\w*|лет)', t)
    if m:
        n = float(m.group(1).replace(',', '.'))
        u = m.group(2)
        if u[0] == 'h' or u.startswith('ч'):
            if n >= 24 and n % 24 == 0: days, label, hours = int(round(n / 24)), f'{n / 24:g} дн.', n
            else: days, label, hours = int(round(n / 24)), f'{n:g} ч.', n
        elif u[0] == 'd' or u.startswith(('дн', 'де', 'су')): days, label, hours = int(round(n)), f'{n:g} дн.', n * 24
        elif u[0] == 'w' or u.startswith('нед'): days, label, hours = int(round(n * 7)), f'{n:g} нед.', n * 168
        elif u.startswith(('mo', 'мес')): days, label, hours = int(round(n * 30)), f'{n:g} мес.', n * 720
        else: days, label, hours = int(round(n * 365)), f'{n:g} г.', n * 8760
        w = re.search(r'warranty\s*(\d+)\s*day', t)
        if w: label += f' · гарантия {w.group(1)} дн.'
        return days, label, int(round(hours))
    if re.search(r'lifetime|forever|навсегда|пожиз', t): return 0, 'Навсегда', 0
    for pat, d, lab in ((r'week|нед', 7, '1 нед.'), (r'month|мес', 30, '1 мес.'), (r'year|год', 365, '1 г.'), (r'day|день|сут', 1, '1 дн.')):
        if re.search(pat, t): return d, lab, d * 24
    return 0, raw or 'Тариф', 0

# Розничные цены (USD, для роли User) на товары без готового прайса; Seller −20%, Reseller −35%.
# Ключ — длительность в часах (31 день = 744 ч, на случай 30 дней добавлено 720 ч).
TM_RETAIL = {
    'on fire': {1: 0.15, 24: 0.60, 168: 1.60, 360: 2.40, 720: 3.20, 744: 3.20},
    'hg chats': {24: 0.80, 168: 2.40, 240: 3.20, 720: 4.80, 744: 4.80},
    'zytron': {24: 0.80, 168: 2.40, 360: 4.00, 720: 4.80, 744: 4.80},
    'titan': {24: 0.80, 168: 2.40, 360: 4.00, 720: 4.80, 744: 4.80},
    'br mod': {24: 0.80, 168: 2.40, 360: 4.00, 720: 4.80, 744: 4.80},
}

def tm_price(p, role):
    """TMPanel каталог/оплата үшін ортақ баға көзі: қолмен енгізілген баға → бекітілген прайс → ескі формула."""
    if role in ('admin', 'seller') or role not in ROLE_LABELS:
        role = 'user'
    # Админ панельде variant ID арқылы қойылған баға TMPanel тауарларына да қолданылсын.
    custom = custom_price_overrides().get(str(p.get('id')), {})
    if role in custom:
        cents = max(1, int(custom[role]))
        return cents, int(round(cents / 100 * KZT_USD))
    # Арнайы прайс каталогтың барлық жерінде бірдей көрсетілсін.
    preset = builtin_price(p, role)
    if preset is not None:
        return preset
    tbl = TM_RETAIL.get(p.get('tm_kind'))
    if tbl:
        usd = tbl.get(int(p.get('tm_hours') or 0))
        if usd is not None:
            cents = max(1, int(round(usd * 100)))
            d = _old_ROLE_DISCOUNTS.get(role, 0) if role else 0
            if d: cents = max(1, int(round(cents * (100 - d) / 100)))
            return cents, int(round(cents / 100 * KZT_USD))
    ref = TM_REF.get(p.get('tm_kind'))
    if ref:
        q = {'name': ref, 'vname': f"{p['tm_hours']} hours" if p.get('tm_hours') else p['vname'], 'days': p['days'], 'usd': p['usd']}
        if list_price_cents(q) is not None: return _old_price_base(q, None, role)
    pct = TM_MARKUP.get(role if role in TM_MARKUP else 'user', 75.0)
    cents = max(1, int(round(float(p['usd']) * 100 * (100 + pct) / 100)))
    return cents, int(round(cents / 100 * KZT_USD))

async def tm_call(method, params=None, body=None, name='request'):
    if not TM_KEY: raise RuntimeError('Не настроен TMPANEL_API_KEY')
    headers = {'Authorization': f'Bearer {TM_KEY}', 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'}
    if body is not None: headers['Content-Type'] = 'application/json'
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=8.0), follow_redirects=False) as h:
            r = await h.request(method.upper(), TM_URL, params=params, json=body, headers=headers)
    except httpx.TimeoutException as e:
        logging.error('TMPanel %s: timeout (%s)', name, type(e).__name__)
        raise RuntimeError('Истекло время ожидания ответа сервиса.') from e
    except httpx.HTTPError as e:
        logging.error('TMPanel %s: ошибка соединения: %s: %s', name, type(e).__name__, redact(str(e))[:200])
        raise RuntimeError('Не удалось подключиться к сервису (connection error)') from e
    if 300 <= r.status_code < 400: raise RuntimeError(f'TMPanel {name}: HTTP {r.status_code}, перенаправление заблокировано')
    raw = redact(r.text[:600])
    try: data = r.json()
    except ValueError:
        tag = ' (gateway)' if method.upper() == 'POST' and r.status_code < 400 else ''   # 200 без JSON: результат неизвестен
        raise RuntimeError(f'TMPanel {name}; HTTP {r.status_code}; ответ не JSON{tag}; response={raw or "<пусто>"}')
    failed = isinstance(data, dict) and (data.get('ok') is False or data.get('success') is False)
    if r.status_code >= 400 or failed:
        err = (data.get('error') or data.get('message')) if isinstance(data, dict) else None
        raise RuntimeError(f'TMPanel {name}; HTTP {r.status_code}; error={str(err or "")[:300]}; response={raw or "<пусто>"}')
    return data

async def tm_fetch_plans():
    data = await tm_call('GET', {'action': 'plans'}, name='plans')
    rows = data.get('data') if isinstance(data, dict) else data
    if not isinstance(rows, list): rows = find_list(data)
    parsed = []
    for r in rows:
        if not isinstance(r, dict): continue
        try:
            plan_id = int(r.get('plan_id') if r.get('plan_id') is not None else r.get('id'))
            raw_name = str(r.get('product_name') or r.get('product') or r.get('name') or 'Товар').strip()
            cost = r.get('price_reseller')
            if cost in (None, ''): cost = r.get('price')
            cost = _tm_num(cost)
            if not math.isfinite(cost) or cost <= 0: raise ValueError('цена')
            usd = cost / KZT_USD if TM_CURRENCY == 'kzt' else cost
            # TMPanel stock_available иногда показывает 0, хотя сайт/API реально продаёт ключ.
            # Не блокируем каталог по этому полю; доступность подтвердит generate_key при покупке.
            stock = r.get('stock_available')
            ok = True
            days, label, hours = tm_duration(r.get('duration') or r.get('plan_name') or r.get('duration_name') or r.get('name'))
        except (TypeError, ValueError, OverflowError):
            logging.warning('TMPanel: тариф пропущен из-за некорректных данных: %r', str(r)[:200])
            continue
        norm = _tm_norm(raw_name)
        display, cats, kind = raw_name, None, ''
        for words, shown, default_cats in TM_PRODUCTS:
            if any(w in norm for w in words):
                display, cats, kind = shown, list(default_cats), words[0]
                if len(cats) > 1:
                    has_a, has_i = 'android' in norm, bool(re.search(r'ios|iphone|apple', norm))
                    if has_a and not has_i: cats = ['android']
                    elif has_i and not has_a: cats = ['ios']
                break
        if cats is None: continue   # только нужные товары; остальные товары TMPanel не добавляются
        if days == 31: days, hours = 30, 720   # 31 день у TMPanel = 30 дней у Drip — для совпадения срока и цены
        parsed.append({'id': -(1_000_000 + plan_id), 'pid': 'tm_' + hashlib.md5(display.encode('utf-8')).hexdigest()[:10],
                       'name': display, 'vname': label, 'usd': usd, 'mode': 'none', 'days': days, 'ok': ok,
                       'cats': cats, 'src': 'tm', 'tm_plan': plan_id, 'tm_raw': raw_name, 'tm_kind': kind, 'tm_hours': hours})
    names = {}
    for it in parsed: names.setdefault(it['pid'], set()).add(it['tm_raw'])
    for it in parsed:
        if len(names[it['pid']]) > 1: it['vname'] = f"{it['tm_raw']} · {it['vname']}"
    return parsed

async def tm_items(max_age=None):
    if not TM_KEY: return []
    ttl = CATALOG_CACHE_TTL if max_age is None else max_age
    if _tm_cache['items'] and time.time() - _tm_cache['t'] < ttl: return _tm_cache['items']
    try: items = await asyncio.wait_for(tm_fetch_plans(), timeout=12)
    except Exception:
        logging.warning('Каталог TMPanel не загружен; используется прошлый кэш.', exc_info=True)
        return _tm_cache['items']
    _tm_cache.update(t=time.time(), items=items)
    return items

async def tm_buy(p, order_id=None, plan_id=None, max_usd=None):
    plan_id = int(plan_id if plan_id is not None else p['tm_plan'])
    cap = float(max_usd if max_usd is not None else p['usd'])
    live = next((i for i in await tm_fetch_plans() if i['tm_plan'] == plan_id), None)   # свежая проверка перед списанием у поставщика
    if not live: raise RuntimeError('TMPanel: тариф больше не продаётся')
    # Не полагаемся на stock_available: у TMPanel оно может быть рассинхронизировано с сайтом.
    # Пробуем выдать ключ через generate_key; фактическую ошибку обработаем дальше.
    if float(live['usd']) > cap + 1e-6: raise RuntimeError('TMPanel: цена у поставщика выросла, покупка отменена')
    return await tm_call('POST', body={'action': 'generate_key', 'plan_id': plan_id, 'quantity': 1}, name='generate_key')

def _main_hours(i):
    h = _old_pl_duration(i.get('vname'))
    if not isinstance(h, int):
        try: h = int(round(float(i.get('days') or 0) * 24))
        except (TypeError, ValueError): h = 0
    return 720 if h == 744 else h

# какой товар основного API (Drip store) соответствует товару TMPanel (по нормализованному названию)
TM_MAIN_MATCH = {
    'dip client': lambda t: {'drip', 'apk'} <= t,
    'drip wire': lambda t: {'drip', 'wire'} <= t,
    'clint root': lambda t: {'drip', 'root'} <= t and 'wire' not in t and 'apk' not in t,
    'rapid core': lambda t: {'rapid', 'core'} <= t,
    'br mod': lambda t: 'br' in t and bool(t & {'mod', 'mods'}) and 'root' in t,
}

def tm_merge_main(items):
    """Товар Drip store получает «двойника» из TMPanel (тот же товар и срок): покупка идёт сначала в TMPanel, при отсутствии ключа — в Drip.
    Совпавшие тарифы TMPanel отдельно не показываются; несовпавшие остаются самостоятельными."""
    used = set()
    for kind, match in TM_MAIN_MATCH.items():
        tms = sorted((i for i in items if i.get('src') == 'tm' and i.get('tm_kind') == kind), key=lambda x: x['ok'])   # в наличии — последними, чтобы перекрыть
        if not tms: continue
        by_h = {(720 if int(x.get('tm_hours') or 0) == 744 else int(x.get('tm_hours') or 0)): x for x in tms}
        for d in items:
            if d.get('src') in ('tm', 'vintage') or not match(set(_old_pl_norm(d.get('name')).split())): continue
            t = by_h.get(_main_hours(d))
            if not t: continue
            d['main_ok'] = bool(d['ok'])
            d['tm_plan'], d['tm_usd'], d['tm_ok'] = t['tm_plan'], t['usd'], bool(t['ok'])
            d['ok'] = d['main_ok'] or d['tm_ok']
            used.add(t['id'])
    return [i for i in items if i['id'] not in used or i.get('src') != 'tm']

def _purchase_ambiguous(e):
    low = str(e).lower()
    return bool(re.search(r'http\s*(5\d\d|408|409|425|429)', low)) or any(x in low for x in ('timeout', 'timed out', 'connection', 'unavailable', 'gateway', 'истекло время', 'ожидания', 'не удалось подключиться'))

async def drip_buy(p, vid, extra, rid, bot):
    """Сначала запрос в TMPanel; если там нет ключа (или он не выдан) — тот же товар у Drip store.
    При неясной ошибке (таймаут/5xx) во второй магазин НЕ идём, чтобы не купить дважды."""
    if p.get('tm_plan') and p.get('tm_ok', True):
        try:
            data = await tm_buy(p, rid, plan_id=p['tm_plan'], max_usd=p.get('tm_usd'))
        except Exception as e:
            if _purchase_ambiguous(e) or not p.get('main_ok', True): raise
            logging.warning('TMPanel: ключ не выдан (%s) — берём у Drip', redact(str(e))[:200])
            await notify_admin(bot, f"ℹ️ TMPanel не выдал ключ ({redact(str(e))[:150]}): {p['name']} {p['vname']} — покупка у Drip (заказ #{rid[-8:].upper()})")
        else:
            try:   # в статистике себестоимость этого заказа — цена TMPanel
                with db() as c: c.execute('UPDATE orders SET cost=? WHERE request_id=?', (max(0, int(round(float(p['tm_usd']) * 100))), rid))
            except Exception: logging.warning('Не удалось обновить себестоимость заказа %s', rid, exc_info=True)
            return data
    return await api('generate_key.php', {'variant_id': vid, 'quantity': 1, **extra}, 'POST')

async def tmtest_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    lines = [f'TMPanel — проверка', f'TMPANEL_API_KEY: {"✅" if TM_KEY else "❌"}', f'URL: {TM_URL}', f'Валюта цен API: {TM_CURRENCY}']
    if TM_KEY:
        try:
            items = await tm_fetch_plans()
            _tm_cache.update(t=time.time(), items=items)
            lines.append(f'Тарифов: {len(items)}')
            for it in items[:40]:
                lines.append(f"{'✅' if it['ok'] else '❌'} {it['tm_raw']} — {it['vname']} | API ${it['usd']:.2f} | user {money(tm_price(it, 'user')[0])} | {','.join(it['cats'])} | id {it['tm_plan']}")
        except Exception as e: lines.append(f'❌ plans: {redact(str(e))[:300]}')
        try:
            dash = await tm_call('GET', {'action': 'dashboard'}, name='dashboard')
            dd = dash.get('data') if isinstance(dash, dict) and isinstance(dash.get('data'), dict) else dash
            lines.append('Баланс/статистика: ' + json.dumps(dd, ensure_ascii=False)[:500])
        except Exception as e: lines.append(f'❌ dashboard: {redact(str(e))[:300]}')
    await update.effective_message.reply_text(redact('\n'.join(lines))[:4000])

# ───────────── подписка на каналы ─────────────
_SUB_WARNED = set()

async def missing_subs(bot, uid):
    miss = []
    for cid, label, _ in CHANNELS:
        try:
            m = await bot.get_chat_member(chat_id=cid, user_id=uid)
            if m.status not in ('creator', 'administrator', 'member') and not (m.status == 'restricted' and getattr(m, 'is_member', False)): miss.append(label)
        except Exception as e:
            # бот не может проверить (не админ, неверный ID) — доступ закрыт, админу уходит предупреждение
            logging.warning('sub check %s: %s', cid, str(e)[:150])
            miss.append(label)
            if cid not in _SUB_WARNED:
                _SUB_WARNED.add(cid)
                try: await bot.send_message(ADMIN_ID, f'⚠️ Бот не может проверить подписку на «{label}» ({cid}): {str(e)[:200]}\nСделайте бота админом там и проверьте ID — пока пользователи не пройдут проверку. Диагностика: /subs')
                except Exception: pass
    return miss

async def resolve_channel_links(bot):
    """Для каналов/чатов без ссылки берём публичную ссылку или создаём пригласительную (бот должен быть админом)."""
    for i, (cid, label, url) in enumerate(CHANNELS):
        if url: continue
        try:
            chat = await bot.get_chat(cid)
            url = f'https://t.me/{chat.username}' if chat.username else (chat.invite_link or await bot.export_chat_invite_link(cid))
            CHANNELS[i] = (cid, label, url)
        except Exception: logging.warning('Не удалось получить ссылку для %s — сделайте бота админом.', cid, exc_info=True)

def sub_kb():
    row = [InlineKeyboardButton(f'➕ {label}', url=u) for _, label, u in CHANNELS if u]
    return InlineKeyboardMarkup([row, [InlineKeyboardButton('Проверить подписку', callback_data='subcheck')]])

async def subs_ok(update, context):
    u = update.effective_user
    if not CHANNELS or not u or is_admin(u.id): return True
    if not await missing_subs(context.bot, u.id): return True
    if update.effective_message:
        await update.effective_message.reply_text(f'🔒 <b>Для использования {SHOP} подпишитесь на канал и вступите в чат</b>, затем нажмите «Проверить подписку».', parse_mode='HTML', reply_markup=sub_kb())
    return False

def masked(k): return (str(k or '').strip()[:4] + '*****') if str(k or '').strip() else '*****'

async def send_review(bot, *, kind, buyer, amount_text, product=None, key=None, credited=None, op=None):
    if not REVIEW_CHANNEL_ID: raise RuntimeError('REVIEW_CHANNEL_ID не настроен')
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('review_count','1106')")
        current = int(c.execute("SELECT value FROM settings WHERE key='review_count'").fetchone()['value'])
        # Исторический стартовый счётчик: 453 фото + 653 текстовых отзыва = 1106.
        if current < 1106:
            current = 1106
        review_no = current + 1
        c.execute("UPDATE settings SET value=? WHERE key='review_count'", (str(review_no),))
    topup = kind == 'topup'
    rows = [('ПОКУПАТЕЛЬ', buyer), ('ДАТА И ВРЕМЯ', now_txt())]
    rows += ([('СУММА', amount_text), ('ЗАЧИСЛЕНО', credited or '—')] if topup else [('ТОВАР', product or 'Товар'), ('КЛЮЧ', masked(key)), ('СУММА', amount_text)])
    rows.append(('ОПЕРАЦИЯ', f'#{op or "—"}'))
    cap = '\n'.join([f'✦ {SHOP} · ОТЗЫВ №{review_no}', '━━━━━━━━━━━━━━━━━━━━'] + [f'{a.capitalize()}: {b}' for a, b in rows])
    try:
        from PIL import Image, ImageDraw, ImageFont
        W, H = 1100, 1100
        im = Image.new('RGB', (W, H), (8, 7, 17))
        d = ImageDraw.Draw(im)
        # Серверде шрифттің әртүрлі жолдары болуы мүмкін; кириллицаны қолдайтын DejaVu/Noto іздейміз.
        font_candidates = [
            '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
            '/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf',
            '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
        ]
        fb = next((fp for fp in font_candidates if os.path.isfile(fp)), None)
        if not fb:
            raise RuntimeError('Кириллицаны қолдайтын TTF шрифті табылмады')
        f1 = ImageFont.truetype(fb, 64)
        f2 = ImageFont.truetype(fb, 34)
        f3 = ImageFont.truetype(fb, 26)
        purple, white, muted = (165, 102, 255), (246, 244, 255), (166, 158, 198)
        d.text((W // 2, 60), SHOP, font=f1, fill=white, anchor='mt')
        d.text((W // 2, 150), f'ОТЗЫВ №{review_no} · ' + ('ПОПОЛНЕНИЕ' if topup else 'ПОКУПКА'), font=f2, fill=purple, anchor='mt')
        d.rounded_rectangle((65, 230, W - 65, H - 70), radius=40, fill=(14, 12, 27), outline=purple, width=3)
        y = 280
        step = min(120, (H - 380) // len(rows))
        for a, b in rows:
            d.text((115, y), a, font=f3, fill=muted)
            d.text((W - 115, y + 34), str(b)[:42], font=f2, fill=white, anchor='rt')
            d.line((110, y + 86, W - 110, y + 86), fill=(54, 45, 77), width=2)
            y += step
        buf = io.BytesIO()
        im.save(buf, format='PNG')
        buf.seek(0)
        await bot.send_photo(chat_id=REVIEW_CHANNEL_ID, photo=buf, caption=cap[:1000])
    except Exception:
        logging.exception('review image failed')
        await bot.send_message(chat_id=REVIEW_CHANNEL_ID, text=cap)

# ───────────── пользовательские экраны ─────────────
def plain_telegram_text(value):
    value = re.sub(r'<tg-emoji\b[^>]*>(.*?)</tg-emoji>', r'\1', str(value), flags=re.I | re.S)
    value = re.sub(r'<[^>]+>', '', value)
    return html.unescape(value)


async def safe_edit(q, text, reply_markup=None, parse_mode=None):
    try:
        await q.edit_message_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return
    except Exception as e:
        if 'not modified' in str(e).lower():
            return
        logging.warning('Не удалось изменить экран Telegram: %s', str(e)[:250])
    try:
        await q.message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        return
    except Exception as e:
        logging.warning('HTML-экран не отправился, пробую обычный текст: %s', str(e)[:250])
    try:
        await q.message.reply_text(plain_telegram_text(text), reply_markup=reply_markup)
    except Exception:
        logging.exception('safe_edit: не удалось отправить даже обычный текст')

def _recent_ids(uid):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        r = c.execute('SELECT value FROM settings WHERE key=?', (f'recent_msgs:{uid}',)).fetchone()
    try:
        d = json.loads(r['value']) if r else []
        return [int(x) for x in d] if isinstance(d, list) else []
    except (TypeError, ValueError): return []

def remember_msg(uid, message):
    if not message: return
    ids = (_recent_ids(uid) + [message.message_id])[-20:]
    set_setting(f'recent_msgs:{uid}', json.dumps(ids))

async def clear_old_screens(bot, chat_id, uid, keep=()):
    for mid in _recent_ids(uid):
        if mid in keep: continue
        try: await bot.delete_message(chat_id, mid)
        except Exception: pass
    set_setting(f'recent_msgs:{uid}', '[]')

async def start(update, context):
    u = update.effective_user
    msg = update.effective_message
    if not u or not msg:
        return
    if is_blocked(u.id):
        return await msg.reply_text('Ваш доступ к боту ограничен.')
    if not await subs_ok(update, context):
        return
    ensure_user(u)
    chat_id = update.effective_chat.id
    await clear_old_screens(context.bot, chat_id, u.id)

    # Сначала отправляем меню; при ошибке premium emoji/HTML используем обычный текст.
    try:
        sent = await context.bot.send_message(
            chat_id, home_text(u.full_name or 'Покупатель'),
            reply_markup=home_kb(u.id), parse_mode='HTML'
        )
    except Exception:
        logging.exception('Не удалось отправить премиум-меню; включаю совместимый режим.')
        try:
            sent = await context.bot.send_message(
                chat_id, plain_telegram_text(home_text(u.full_name or 'Покупатель')),
                reply_markup=home_kb(u.id)
            )
        except Exception:
            logging.exception('Не удалось отправить даже обычное главное меню.')
            return await msg.reply_text('Меню временно не открылось. Нажмите /start ещё раз через несколько секунд.')
    remember_msg(u.id, sent)
    try:
        await msg.delete()
    except Exception:
        pass

async def help_cmd(update, context):
    if not await subs_ok(update, context): return
    await update.effective_message.reply_text('Как пользоваться ботом:\n1. Откройте «Каталог».\n2. Выберите платформу и товар.\n3. Выберите срок действия.\n4. Проверьте цену и подтвердите покупку.\n5. Ключ появится в «Мои ключи».\n\nДля пополнения откройте «Баланс». Перевод: /transfer ID сумма.')

def profile_text(uid):
    with db() as c:
        row = c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
        n = c.execute('SELECT COUNT(*) n FROM keys WHERE user_id=?', (uid,)).fetchone()['n']
    role = user_role(uid)
    role_name = 'Admin' if role == 'admin' else ROLE_LABELS[role]
    discount = role_discount(uid)
    return (f'{te(B_CROWN, "👤")} <b>Профиль</b>\nID: <code>{uid}</code>\nНик: {html.escape(row["nick"] or "—") if row else "—"}\n'
            f'Роль: <b>{role_name}</b> · Скидка: <b>{discount}%</b>\n'
            + (lambda pol: f'Сброс ключей сегодня: <b>{resets_today(uid)}/{pol[1]}</b>\n' if pol[0] and not is_admin(uid) else '')(reset_policy(uid)) +
            f'Баланс: <b>{money(row["balance"] if row else 0)}</b>\nПолучено ключей: {n}')

def balance_screen(uid):
    rows = [[(f'{money(c)} — {money_kzt(round(c / 100 * KZT_USD))} ₸', f'topup:{c}')] for c in TIERS] + [[('⭐ Пополнить через Telegram Stars', 'stars')], [('В меню', 'home')]]
    text = (f'{te(B_DOLLAR, "💰")} <b>ПОПОЛНЕНИЕ БАЛАНСА</b>\n\nВаш баланс: <b>{money(balance_of(uid))}</b>\n\n'
            f'<b>Реквизиты для перевода</b>\nПолучатель: <b>{html.escape(KASPI_NAME)}</b>\nКарта Kaspi: <code>{KASPI_CARD}</code>\n\n'
            '① Выберите сумму ниже.\n② Переведите <b>точную сумму</b> на карту.\n③ Отправьте фото чека или PDF в этот чат.\n'
            '④ Создатель проверит оплату и подтвердит или отклонит заявку.')
    return text, keyboard(rows)

def keys_text(uid):
    with db() as c: ks = c.execute('SELECT * FROM keys WHERE user_id=? ORDER BY id DESC LIMIT 15', (uid,)).fetchall()
    if not ks: return '🔑 У вас пока нет полученных ключей.'
    parts = ['🔑 <b>МОИ КЛЮЧИ</b> (последние 15)']
    for k in ks: parts.append(f'\n{html.escape(k["product_name"])}\nДата: {k["created"][:16].replace("T", " ")}\n<code>{html.escape(k["license_key"])}</code>')
    return '\n'.join(parts)[:3900]

async def catalog_cmd(update, context):
    if not await subs_ok(update, context): return
    ensure_user(update.effective_user)
    remember_msg(update.effective_user.id, await update.effective_message.reply_text('Открыть каталог:', reply_markup=keyboard([[('Открыть каталог', 'catalog')], [('В меню', 'home')]])))

async def profile_cmd(update, context):
    if not await subs_ok(update, context): return
    ensure_user(update.effective_user)
    remember_msg(update.effective_user.id, await update.effective_message.reply_text(profile_text(update.effective_user.id), parse_mode='HTML', reply_markup=home_kb(update.effective_user.id)))

async def balance_cmd(update, context):
    if not await subs_ok(update, context): return
    ensure_user(update.effective_user)
    t, k = balance_screen(update.effective_user.id)
    remember_msg(update.effective_user.id, await update.effective_message.reply_text(t, parse_mode='HTML', reply_markup=k))

async def keys_cmd(update, context):
    if not await subs_ok(update, context): return
    u = update.effective_user
    ensure_user(u)
    with db() as c: ks = c.execute('SELECT * FROM keys WHERE user_id=? ORDER BY id DESC LIMIT 500', (u.id,)).fetchall()
    if not ks: return await update.effective_message.reply_text('У вас пока нет ключей.', reply_markup=home_kb(u.id))
    body = '\n'.join(f'{k["created"][:16].replace("T", " ")} | {k["product_name"]} | {k["license_key"]}' for k in ks)
    f = io.BytesIO(body.encode('utf-8'))
    f.name = 'my_keys.txt'
    await update.effective_message.reply_document(document=f, caption='Ваши ключи. Храните файл в безопасности.', reply_markup=home_kb(u.id))

async def transfer_cmd(update, context):
    if not await subs_ok(update, context): return
    u = update.effective_user
    ensure_user(u)
    a = context.args or []
    msg = update.effective_message
    try: target, amount = int(a[0]), to_cents(a[1])
    except (ValueError, IndexError): return await msg.reply_text('Формат: /transfer ID сумма_в_$\nПример: /transfer 123456789 2.5')
    if len(a) != 2 or target <= 0 or amount <= 0 or target == u.id: return await msg.reply_text('Укажите ID другого пользователя и сумму больше нуля.')
    with db() as c:
        if not c.execute('SELECT 1 FROM users WHERE id=?', (target,)).fetchone(): return await msg.reply_text('Получатель не найден.')
        ok = c.execute('UPDATE users SET balance=balance-? WHERE id=? AND balance>=?', (amount, u.id, amount)).rowcount
        if not ok: return await msg.reply_text(f'Недостаточно средств. Баланс: {money(balance_of(u.id))}.')
        c.execute('UPDATE users SET balance=balance+? WHERE id=?', (amount, target))
        c.execute('INSERT INTO transfers(sender_id,recipient_id,amount,created) VALUES(?,?,?,?)', (u.id, target, amount, now_iso()))
    log_admin('transfer', f'sender={u.id}; recipient={target}; amount={amount}', actor=u.id)
    await msg.reply_text(f'✅ Перевод выполнен.\nПолучатель: {target}\nСумма: {money(amount)}\nБаланс: {money(balance_of(u.id))}')
    try: await context.bot.send_message(target, f'Вам поступил перевод: {money(amount)}.')
    except Exception: pass

# ───────────── /перевод в чате ─────────────
async def perevod_cmd(update, context):
    msg, chat, u = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not u: return
    private = chat.type == 'private'
    if not private and chat.id != TRANSFER_CHAT_ID:
        if is_admin(u.id): await msg.reply_text(f'Команда /перевод работает только в чате {TRANSFER_CHAT_ID}.\nID этого чата: {chat.id}')
        return
    if is_blocked(u.id): return
    ensure_user(u)
    a = (msg.text or '').split()[1:]
    async def say(text):
        if private: return await msg.reply_text(text)
        return await context.bot.send_message(chat.id, text, reply_to_message_id=msg.message_id, allow_sending_without_reply=True)
    try:
        if len(a) != 2: raise ValueError
        target, amount = int(a[0]), to_cents(a[1])
    except (ValueError, IndexError): return await say('Формат: /перевод ID сумма_в_$\nПример: /перевод 123456789 2.5')
    if target <= 0 or amount <= 0 or target == u.id: return await say('Укажите ID другого пользователя и сумму больше нуля.')
    with db() as c:
        trow = c.execute('SELECT nick FROM users WHERE id=?', (target,)).fetchone()
        if not trow: return await say('Получатель не найден (он должен хотя бы раз запустить бота).')
        if not c.execute('UPDATE users SET balance=balance-? WHERE id=? AND balance>=?', (amount, u.id, amount)).rowcount:
            return await say('Недостаточно средств на балансе.')
        c.execute('UPDATE users SET balance=balance+? WHERE id=?', (amount, target))
        c.execute('INSERT INTO transfers(sender_id,recipient_id,amount,created) VALUES(?,?,?,?)', (u.id, target, amount, now_iso()))
    log_admin('transfer', f'sender={u.id}; recipient={target}; amount={amount}; chat={chat.id}', actor=u.id)
    sender_text = (f'✅ <b>Перевод выполнен</b>\nПолучатель: <code>{target}</code> ({html.escape(trow["nick"] or "—")})\n'
                   f'Сумма перевода: <b>{money(amount)}</b>\nВаш баланс: <b>{money(balance_of(u.id))}</b>')
    sent_ok = True
    try: await context.bot.send_message(u.id, sender_text, parse_mode='HTML')
    except Exception: sent_ok = False
    try: await context.bot.send_message(target, f'💸 Вам поступил перевод <b>{money(amount)}</b> от <b>{html.escape(u.full_name or str(u.id))}</b>\nВаш баланс: <b>{money(balance_of(target))}</b>', parse_mode='HTML')
    except Exception: pass
    if private: return
    try: await msg.delete()
    except Exception: pass
    note = '✅ Перевод выполнен. Данные отправлены в личные сообщения.' if sent_ok else '✅ Перевод выполнен. Не удалось написать вам в личные сообщения — откройте бота и нажмите /start.'
    await context.bot.send_message(chat.id, f'{html.escape(u.full_name or str(u.id))}: {note}', parse_mode='HTML')

# ───────────── пополнение через Telegram Stars ─────────────
def stars_rate(): return get_setting('stars_rate_e5', int(round(STARS_USD_RATE * 100000))) / 100000
def stars_markup(): return get_setting('stars_markup', STARS_MARKUP)

def stars_for(coins):
    """Сколько звёзд нужно за пополнение на coins центов: $ / курс звезды * (1 + наценка)."""
    return max(1, math.ceil(coins / 100 / stars_rate() * (1 + stars_markup() / 100) - 1e-9))

def stars_screen(uid):
    rows = [[(f'{money(c)} — {stars_for(c)} ⭐', f'starpay:{c}')] for c in TIERS] + [[('Назад', 'balance')]]
    text = (f'⭐ <b>ПОПОЛНЕНИЕ ЧЕРЕЗ TELEGRAM STARS</b>\n\nВаш баланс: <b>{money(balance_of(uid))}</b>\n\n'
            'Выберите сумму. Бот выставит счёт в звёздах — после оплаты деньги зачислятся на баланс автоматически.')
    return text, keyboard(rows)

async def stars_invoice(q, context, coins):
    if coins not in TIERS: return await q.answer('Неверная сумма', show_alert=True)
    uid, stars = q.from_user.id, stars_for(coins)
    await context.bot.send_invoice(chat_id=uid, title=f'Пополнение баланса {money(coins)}', description=f'{SHOP}: зачисление {money(coins)} на баланс бота.',
                                   payload=f'stars:{uid}:{coins}', provider_token='', currency='XTR', prices=[LabeledPrice(f'Баланс {money(coins)}', stars)])
    await q.answer('Счёт отправлен ниже ⬇️')

async def pre_checkout(update, context):
    q = update.pre_checkout_query
    parts = (q.invoice_payload or '').split(':')
    try: valid = len(parts) == 3 and parts[0] == 'stars' and int(parts[1]) == q.from_user.id and int(parts[2]) in TIERS and q.currency == 'XTR' and q.total_amount > 0
    except ValueError: valid = False
    if valid and is_blocked(q.from_user.id): return await q.answer(ok=False, error_message='Доступ ограничен.')
    await q.answer(ok=valid, error_message=None if valid else 'Счёт недействителен, создайте новый в боте.')

async def successful_payment(update, context):
    msg, u = update.effective_message, update.effective_user
    p = msg.successful_payment
    parts = (p.invoice_payload or '').split(':')
    try:
        if len(parts) != 3 or parts[0] != 'stars' or int(parts[1]) != u.id or p.currency != 'XTR': raise ValueError
        coins = int(parts[2])
    except ValueError: return logging.warning('Неизвестный платёж: %s', p.invoice_payload)
    ensure_user(u)
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS stars_payments (charge_id TEXT PRIMARY KEY, user_id INTEGER, stars INTEGER, coins INTEGER, created TEXT)')
        new = c.execute('INSERT OR IGNORE INTO stars_payments(charge_id,user_id,stars,coins,created) VALUES(?,?,?,?,?)',
                        (p.telegram_payment_charge_id, u.id, p.total_amount, coins, now_iso())).rowcount
        if new: c.execute('UPDATE users SET balance=balance+? WHERE id=?', (coins, u.id))
    if not new: return
    log_admin('stars_topup', f'user={u.id}; stars={p.total_amount}; coins={coins}; charge={p.telegram_payment_charge_id}', actor=u.id)
    await msg.reply_text(f'✅ Оплата получена: {p.total_amount} ⭐\nЗачислено: {money(coins)}\nВаш баланс: {money(balance_of(u.id))}', reply_markup=home_kb(u.id))
    try: await send_review(context.bot, kind='topup', buyer=(u.full_name or f'ID {u.id}')[:80], amount_text=f'{p.total_amount} ⭐', credited=f'+{money(coins)}', op=p.telegram_payment_charge_id[-8:].upper())
    except Exception: logging.exception('stars review failed')
    try: await context.bot.send_message(ADMIN_ID, f'⭐ Пополнение Stars: {u.full_name} ({u.id}) — {p.total_amount} ⭐ → {money(coins)}')
    except Exception: pass

async def subs_cmd(update, context):
    msg = update.effective_message
    if not is_admin(update.effective_user.id): return await msg.reply_text('Доступ запрещён.')
    lines = []
    for cid, label, url in CHANNELS:
        try:
            chat = await context.bot.get_chat(cid)
            me = await context.bot.get_chat_member(cid, context.bot.id)
            await context.bot.get_chat_member(cid, update.effective_user.id)
            lines.append(f'✅ {label} «{chat.title}» ({cid}): бот — {me.status}, проверка работает, ссылка: {"есть" if url else "нет"}')
        except Exception as e: lines.append(f'❌ {label} ({cid}): {str(e)[:150]}\nДобавьте бота в чат/канал админом и проверьте ID.')
    await msg.reply_text('\n\n'.join(lines) or 'REQUIRED_CHANNELS пуст.')

_LAST_RESOLVE = [0.0]

async def subscription_gate(update, context):
    """Единый шлюз: без подписки на канал и вступления в чат бот не работает (кроме админа и оплаты)."""
    if not CHANNELS: return
    u, chat, q, m = update.effective_user, update.effective_chat, update.callback_query, update.message
    if not u or not chat or chat.type != 'private' or is_admin(u.id): return
    if q is None and (m is None or m.successful_payment): return
    if q is not None and q.data == 'subcheck': return
    miss = await missing_subs(context.bot, u.id)
    if not miss: return
    if any(not url for _, _, url in CHANNELS) and time.time() - _LAST_RESOLVE[0] > 300:
        _LAST_RESOLVE[0] = time.time()
        await resolve_channel_links(context.bot)
    text = f'🔒 <b>Для использования {SHOP} нужно:</b>\n' + '\n'.join(f'• {x}' for x in miss) + '\n\nПодпишитесь/вступите и нажмите «Проверить подписку».'
    try:
        if q is not None:
            await q.answer()
            await safe_edit(q, text, sub_kb(), 'HTML')
        else: await m.reply_text(text, parse_mode='HTML', reply_markup=sub_kb())
    except Exception: logging.exception('subscription_gate')
    raise ApplicationHandlerStop

async def stars_cmd(update, context):
    msg = update.effective_message
    if not is_admin(update.effective_user.id): return await msg.reply_text('Доступ запрещён.')
    a = [x.lower() for x in (context.args or [])]
    try:
        if len(a) == 2 and a[0] == 'markup':
            v = int(a[1].replace('%', ''))
            if not 0 <= v <= 300: raise ValueError
            set_setting('stars_markup', v)
        elif len(a) == 2 and a[0] == 'rate':
            v = float(a[1].replace(',', '.'))
            if not 0.001 <= v <= 0.1: raise ValueError
            set_setting('stars_rate_e5', int(round(v * 100000)))
        elif a: raise ValueError
    except ValueError: return await msg.reply_text('Формат:\n/stars markup 30 — наценка в %\n/stars rate 0.013 — сколько $ вы получаете за 1 звезду')
    table = '\n'.join(f'{money(c)} → {stars_for(c)} ⭐' for c in TIERS)
    await msg.reply_text(f'⭐ Stars\nКурс: 1 ⭐ = ${stars_rate():g} (ваш доход)\nНаценка: {stars_markup()}%\n\n{table}\n\n/stars markup 30 · /stars rate 0.013')

# ───────────── каталог ─────────────
async def show_catalog(q, context):
    try:
        prods = await asyncio.wait_for(live_products(), timeout=22)
    except Exception as e:
        logging.exception('show_catalog failed')
        return await safe_edit(
            q, f'Не удалось загрузить каталог.\n{public_error(e)}{admin_detail(q.from_user.id, e)}',
            keyboard([[('↻ Повторить', 'catalog')], [('↩ В меню', 'home')]])
        )
    have = {c for p in prods for c in p['cats']}
    # Root раздел показываем в основном каталоге всегда, даже если товары ещё не назначены.
    rows = [[(t, f'cat:{k}')] for k, t in CATS if k in have or k == 'root']
    if not rows:
        return await safe_edit(q, 'Сейчас нет доступных товаров.', keyboard([[('↻ Обновить', 'catalog')], [('↩ В меню', 'home')]]))
    await safe_edit(q, f'{te(E_SHOP_CART, "🛒")} <b>КАТАЛОГ</b>\n\nВыберите платформу:', keyboard(rows + [[('В меню', 'home')]]), 'HTML')

async def show_category(q, context, key):
    try:
        prods = await asyncio.wait_for(live_products(), timeout=22)
    except Exception as e:
        logging.exception('show_category failed')
        return await safe_edit(q, f'Каталог не ответил. {public_error(e)}', keyboard([[('↻ Повторить', f'cat:{key}')], [('↩ Каталог', 'catalog')], [('🏠 В меню', 'home')]]))
    try:
        groups, avail = {}, {}
        for p in prods:
            if key in (p.get('cats') or []):
                pid = str(p.get('pid') or '')
                if not pid: continue
                groups.setdefault(pid, str(p.get('name') or 'Товар'))
                avail[pid] = avail.get(pid, False) or bool(p.get('ok'))
        items = [((n if avail.get(pid) else '❌ ' + n)[:60], f'group:{pid}:{key}') for pid, n in groups.items()][:90]
        grid = [items[i:i + 2] for i in range(0, len(items), 2)] + [[('Назад', 'catalog'), ('В меню', 'home')]]
        title = html.escape(dict(CATS).get(key, key))
        await safe_edit(q, f'{te(E_DEVICE, "📱")} <b>{title}</b>\n\nВыберите товар:', keyboard(grid), 'HTML')
    except Exception:
        logging.exception('show_category render failed: category=%r', key)
        raise

async def show_group(q, context, pid, key):
    try:
        all_products = await asyncio.wait_for(live_products(max_age=STOCK_FRESH_SEC), timeout=22)
    except Exception as e:
        logging.exception('show_group failed')
        return await safe_edit(q, f'Не удалось открыть товар. {public_error(e)}', keyboard([[('↻ Повторить', f'group:{pid}:{key}')], [('↩ Назад', f'cat:{key}')], [('🏠 В меню', 'home')]]))
    prods = [p for p in all_products if p['pid'] == pid and key in p['cats']]
    if not prods:
        return await safe_edit(q, 'Этот товар временно недоступен.', keyboard([[('↩ Каталог', 'catalog')]]))
    items = []
    for p in prods[:90]:
        pc, kzt = price(p, q.from_user.id)
        label = f'{p["vname"] or "Тариф"} — {money(pc)} / {money_kzt(kzt)} ₸'
        items.append((('✅ ' + label) if p['ok'] else (f'❌ {p["vname"] or "Тариф"} — нет в наличии'), f'product:{p["id"]}', mod_icon(p['name'])))
    grid = [items[i:i + 2] for i in range(0, len(items), 2)] + [[('↩ Назад', f'cat:{key}')], [('🏠 В меню', 'home')]]
    gi = mod_icon(prods[0]['name'])
    await safe_edit(q, (te(gi, '👻') + ' ' if gi else '') + f'<b>{html.escape(prods[0]["name"])}</b>\n\n✅ в наличии · ❌ нет в наличии\nВыберите срок / тариф:', keyboard(grid), 'HTML')

def confirm_screen(p, uid, extra=None):
    """Сатып алуды растау экраны. Баға каталогтағы/есептегі бірдей price() функциясынан алынады."""
    extra = extra or {}
    amount, kzt = price(p, uid)
    balance = balance_of(uid)
    lines = [f'{te(E_SHOP_CART, "🛒")} <b>ПОДТВЕРЖДЕНИЕ ПОКУПКИ</b>', '', f'Товар: <b>{html.escape(str(p.get("name") or "Товар"))}</b>']
    if p.get('vname'): lines.append(f'Тариф: <b>{html.escape(str(p["vname"]))}</b>')
    if p.get('days'): lines.append(f'Срок: <b>{html.escape(str(p["days"]))} дн.</b>')
    ver = extra.get('api_version')
    if ver: lines.append('Тип ключа: <b>' + ('v1 — привязка к устройству' if ver == 'v1' else 'v2 — без Android ID') + '</b>')
    if extra.get('android_id'): lines.append(f'Android ID: <code>{html.escape(str(extra["android_id"]))}</code>')
    lines += ['', f'Цена: <b>{money(amount)}</b> / {money_kzt(kzt)} ₸', f'Ваш баланс: <b>{money(balance)}</b>']
    rows = []
    if balance >= amount:
        rows.append([(f'Купить за {money(amount)}', f'buy:{p["id"]}:{amount}')])
    else:
        lines += ['', f'❌ Не хватает: <b>{money(amount - balance)}</b>']
        rows.append([('Пополнить баланс', 'balance')])
    rows += [[('Отмена', 'catalog')], [('В меню', 'home')]]
    return '\n'.join(lines), keyboard(rows)

async def product_details(q, context, vid):
    p = await get_variant(vid, fresh=STOCK_FRESH_SEC)
    if not p: return await safe_edit(q, 'Товар отсутствует в актуальном каталоге.', keyboard([[('↩ Каталог', 'catalog')]]))
    if not p['ok']: return await safe_edit(q, f'❌ <b>{html.escape(p["name"])} — {html.escape(p["vname"])}</b>\n\nСейчас нет ключей в наличии.', keyboard([[('↩ Каталог', 'catalog')], [('🏠 В меню', 'home')]]), 'HTML')
    context.user_data.pop('await_aid', None)
    context.user_data['buy_extra'] = {}
    if p['mode'] == 'both':
        return await safe_edit(q, 'Выберите тип ключа:', InlineKeyboardMarkup([
            [InlineKeyboardButton('v2 — без Android ID', callback_data=f'ver:{vid}:2')],
            [InlineKeyboardButton('v1 — привязка к устройству', callback_data=f'ver:{vid}:1')],
            [InlineKeyboardButton('↩ Назад', callback_data='catalog')]]))
    if p['mode'] == 'v1':
        context.user_data['await_aid'] = vid
        return await safe_edit(q, 'Отправьте ваш <b>Android ID</b> (6–64 символа: буквы/цифры) сообщением в чат.', keyboard([[('Отмена', 'catalog')]]), 'HTML')
    t, k = confirm_screen(p, q.from_user.id, {})
    await safe_edit(q, t, k, 'HTML')

AID_RE = re.compile(r'^[A-Za-z0-9:_\-\.]{6,64}$')

_BUYING = set()

async def notify_admin(bot, text):
    try: await bot.send_message(ADMIN_ID, text[:4000])
    except Exception: logging.exception('Не удалось отправить уведомление админу: %s', redact(text[:200]))

async def purchase(q, context, vid, expected=None):
    uid = q.from_user.id
    if uid in _BUYING:
        try: await q.answer('Предыдущая покупка ещё обрабатывается.', show_alert=True)
        except Exception: pass
        return
    _BUYING.add(uid)
    try: await _purchase_impl(q, context, vid, expected)
    finally: _BUYING.discard(uid)

async def _purchase_impl(q, context, vid, expected=None):
    uid = q.from_user.id
    ensure_user(q.from_user)
    p = await get_variant(vid, fresh=20)
    if not p or not p['ok']: return await safe_edit(q, '❌ Ключи закончились. Деньги не списаны.', keyboard([[('↩ Каталог', 'catalog')], [('🏠 В меню', 'home')]]))
    extra = context.user_data.get('buy_extra') or {}
    mode = p.get('mode')
    if (mode == 'v1' and not extra.get('android_id')) or (mode == 'both' and (not extra.get('api_version') or (extra.get('api_version') == 'v1' and not extra.get('android_id')))):
        return await product_details(q, context, vid)   # данные для ключа потеряны (например, после перезапуска) — спросим заново, деньги не списываем
    amount, _ = price(p, uid)
    if expected is not None and expected != amount:
        logging.info('purchase: цена изменилась user=%s vid=%s было=%s стало=%s', uid, vid, expected, amount)
        t, k = confirm_screen(p, uid, extra)
        return await safe_edit(q, '⚠️ Цена изменилась. Проверьте новую цену и подтвердите заново.\n\n' + t, k, 'HTML')
    rid = str(uuid.uuid4())
    key_issued = False
    with db() as c:
        ok = c.execute('UPDATE users SET balance=balance-? WHERE id=? AND balance>=?', (amount, uid, amount)).rowcount
        if not ok: return await safe_edit(q, f'Недостаточно средств.\nЦена: {money(amount)}\nБаланс: {money(balance_of(uid))}', keyboard([[('💰 Баланс', 'balance')], [('↩ Каталог', 'catalog')], [('🏠 В меню', 'home')]]))
        c.execute('INSERT INTO orders(request_id,user_id,product_id,amount,status,created,cost) VALUES(?,?,?,?,?,?,?)', (rid, uid, vid, amount, 'processing', now_iso(), cost_cents(p)))
    await safe_edit(q, '⏳ Готовим ключ. Не нажимайте повторно.')
    pname = f'{p["name"]} {p["vname"]}'.strip()
    try:
        if p.get('src') == 'vintage':
            data = await vintage_buy(p, rid)
            keys = vintage_keys(data)
        elif p.get('src') == 'tm':
            data = await tm_buy(p, rid)
            keys = vintage_keys(data) or find_keys(data)
        else:
            data = await drip_buy(p, vid, extra, rid, context.bot)
            keys = find_keys(data)
        if not keys:
            with db() as c: c.execute('UPDATE orders SET status=? WHERE request_id=?', ('manual_check', rid))
            log_admin('purchase_manual', f'user={uid}; {pname}; {amount}; заказ={rid[-8:].upper()}; ключ не найден', actor=uid)
            logging.error('purchase: ключ не найден в ответе API: order=%s user=%s product=%s', rid, uid, pname)
            await notify_admin(context.bot, f'⚠️ Заказ #{rid[-8:].upper()} — ключ не найден в ответе API:\n{redact(json.dumps(data, ensure_ascii=False))[:1200]}')
            return await safe_edit(q, f'Ключ пока не получен. Заказ передан администратору. Не покупайте повторно.', keyboard([[('🏠 В меню', 'home')]]))
        key = '\n'.join(keys)
        key_issued = True   # с этого момента ключ выдан поставщиком: при любых сбоях ниже деньги НЕ возвращаем
        with db() as c:
            c.execute('INSERT INTO keys(user_id,product_id,product_name,license_key,created,request_id) VALUES(?,?,?,?,?,?)', (uid, vid, pname, key, now_iso(), rid))
            c.execute('UPDATE orders SET status=? WHERE request_id=?', ('completed', rid))
        log_admin('purchase', f'user={uid}; {pname}; {amount}; заказ={rid[-8:].upper()}', actor=uid)
        context.user_data['buy_extra'] = {}
        text = f'✅ <b>Покупка успешна!</b>\n\nТовар: {html.escape(pname)}\nКлюч:\n<code>{html.escape(key[:3000])}</code>\n\nЗаказ: #{rid[-8:].upper()}'
        kb = keyboard([[('🔑 Мои ключи', 'keys')], [('🛍 Каталог', 'catalog')], [('🏠 В меню', 'home')]])
        try: await q.edit_message_text(text, parse_mode='HTML', reply_markup=kb)
        except Exception: await context.bot.send_message(uid, text, parse_mode='HTML', reply_markup=kb)
        try: await send_review(context.bot, kind='purchase', buyer=(q.from_user.full_name or f'ID {uid}')[:80], amount_text=money(amount), product=pname, key=key, op=rid[-8:].upper())
        except Exception as e:
            logging.exception('review failed')
            try: await context.bot.send_message(ADMIN_ID, f'⚠️ Не удалось отправить отзыв в канал: {str(e)[:500]}')
            except Exception: pass
    except Exception as e:
        msg = str(e)
        low = msg.lower()
        if key_issued:
            logging.exception('purchase: ключ выдан, но произошёл сбой при сохранении/показе: order=%s user=%s product=%s', rid, uid, pname)
            await notify_admin(context.bot, f'🚨 Ключ выдан, но сбой после выдачи (деньги НЕ возвращены).\nЗаказ: {rid}\nUser: {uid}\nТовар: {pname}\nОшибка: {redact(msg)[:300]}\nКлюч: {key}')
            try: await context.bot.send_message(uid, f'✅ Ключ выдан. Сохраните его:\n<code>{html.escape(key[:3000])}</code>', parse_mode='HTML')
            except Exception: logging.exception('purchase: не удалось отправить выданный ключ пользователю order=%s', rid)
            return
        ambiguous = bool(re.search(r'http\s*(5\d\d|408|409|425|429)', low)) or any(x in low for x in ('timeout', 'timed out', 'connection', 'unavailable', 'gateway', 'истекло время', 'ожидания', 'не удалось подключиться'))
        logging.error('purchase failed: order=%s user=%s product=%s ambiguous=%s reason=%s', rid, uid, pname, ambiguous, redact(msg)[:400], exc_info=True)
        with db() as c:
            c.execute('UPDATE orders SET status=? WHERE request_id=?', ('manual_check' if ambiguous else 'failed', rid))
            if not ambiguous: c.execute('UPDATE users SET balance=balance+? WHERE id=?', (amount, uid))
        log_admin('purchase_manual' if ambiguous else 'purchase_failed', f'user={uid}; {pname}; {amount}; заказ={rid[-8:].upper()}; {msg[:150]}', actor=uid)
        if ambiguous:
            await notify_admin(context.bot, f'⚠️ Заказ требует проверки.\nЗаказ: {rid}\nUser: {uid}\nТовар: {pname}\nОшибка: {redact(msg)[:500]}')
            await safe_edit(q, f'⚠️ Выдача ключа не подтверждена. Заказ передан администратору. Средства удержаны.', keyboard([[('🏠 В меню', 'home')], [('🔑 Мои ключи', 'keys')]]))
        else:
            await safe_edit(q, f'❌ Заказ не выполнен, {money(amount)} возвращены на баланс.\n{public_error(e)}{admin_detail(uid, e)}', keyboard([[('↩ Попробовать позже', 'catalog')], [('🏠 В меню', 'home')]]))


# ───────────── callback роутер ─────────────
ADMIN_RESET_APIS = {'fluorite': ('Fluorite', 'key'), 'drip': ('Drip', 'key'), 'velora': ('Velora (iOS)', 'username'), 'brmod': ('BR MOD', 'username'),
                    'legendwire': ('Legend Wire', 'username'), 'rezzx': ('Rezzx', 'username'), 'aimhack': ('AIMHACK', 'username'), 'phantom': ('Phantom', 'username')}

RESET_APIS = {'brmod': ('BR MODS', 'username'), 'drip': ('DRIP', 'key'), 'velora': ('VELORA (iOS)', 'username'), 'phantom': ('PHANTOM', 'username')}

def user_reset_kb(): return keyboard([[(label, f'ureset:{name}')] for name, (label, _) in RESET_APIS.items()] + [[('В меню', 'home')]])
def user_reset_status(uid):
    allowed, limit, _ = reset_policy(uid)
    return allowed, limit, max(0, limit - resets_today(uid))

async def user_reset_menu(q, context):
    allowed, limit, left = user_reset_status(q.from_user.id)
    if not allowed: return await q.answer('Сброс ключей недоступен.', show_alert=True)
    context.user_data.pop('user_reset_api', None)
    await safe_edit(q, f'🔄 <b>Сброс ключа</b>\n\nСбросов сегодня осталось: <b>{left}/{limit}</b>\n\nВыберите мод:', user_reset_kb(), 'HTML')

async def user_reset_pick(q, context, name):
    allowed, limit, left = user_reset_status(q.from_user.id)
    if not allowed or name not in RESET_APIS: return await q.answer('Сброс ключей недоступен.', show_alert=True)
    if left <= 0: return await q.answer(f'Дневной лимит сбросов исчерпан ({limit}).', show_alert=True)
    context.user_data['user_reset_api'] = name
    await safe_edit(q, f'🔄 <b>{RESET_APIS[name][0]}</b>\n\nОтправьте лицензионный ключ одним сообщением.\nСбросов осталось сегодня: <b>{left}/{limit}</b>', keyboard([[('Отмена', 'ureset')]]), 'HTML')

async def reset_cmd(update, context):
    if not await subs_ok(update, context): return
    u = update.effective_user
    ensure_user(u)
    allowed, limit, left = user_reset_status(u.id)
    if not allowed: return await update.effective_message.reply_text('Сброс ключей недоступен.')
    context.user_data.pop('user_reset_api', None)
    await update.effective_message.reply_text(f'🔄 <b>Сброс ключа</b>\n\nСбросов сегодня осталось: <b>{left}/{limit}</b>\n\nВыберите мод:', parse_mode='HTML', reply_markup=user_reset_kb())

async def pricecheck_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    needle = ' '.join(context.args or []).strip().lower()
    try: prods = await live_products(force=True, include_hidden=True)
    except Exception as e: return await update.effective_message.reply_text(f'Каталог не загружен: {str(e)[:200]}')
    rows = [p for p in prods if not needle or _pl_norm(needle) in _pl_norm(f"{p['name']} {p['vname']}")]
    if not rows: return await update.effective_message.reply_text(f'По запросу «{needle}» в каталоге ничего нет.')
    lines = [f'Проверка цен: API → бот | Тарифов: {len(rows)}', 'Seller −20% · Reseller −35% · Курс: 1$ = ' + str(KZT_USD) + ' ₸']
    for p in rows:
        if p.get('src') == 'vintage':
            source = 'Vintage Lite (отдельный прайс)'
        elif p.get('src') == 'tm':
            source = f"TMPanel (оптовая цена ${float(p.get('usd') or 0):.2f}, наценка User {TM_MARKUP['user']:g}% / Seller {TM_MARKUP['seller']:g}% / Reseller {TM_MARKUP['reseller']:g}%)"
        else:
            source = f"API ${float(p.get('usd') or 0):.2f}"
        extras = {r: markup_percent(p, r) for r in ('user', 'seller', 'reseller')}
        if any(extras.values()): source += ' | доп. наценка: ' + ', '.join(f'{r} {v:+g}%' for r, v in extras.items() if v)
        lines.append(f"\n{p['name']} — {p['vname'] or 'Тариф'} | {source} | {'В наличии' if p['ok'] else 'Нет в наличии'}")
        for r in ('user', 'seller', 'reseller'):
            c, k = price(p, role=r)
            lines.append(f'  {r}: {money(c)} / {money_kzt(k)} ₸')
    # Telegram message size limit: split full catalog report into safe chunks.
    chunk = ''
    for line in lines:
        addition = line + '\n'
        if len(chunk) + len(addition) > 3800:
            await update.effective_message.reply_text(chunk.rstrip())
            chunk = ''
        chunk += addition
    if chunk.strip(): await update.effective_message.reply_text(chunk.rstrip())

async def vintagetest_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    a = list(context.args or [])
    if a and a[0].lower() == 'status':
        plans = vintage_plans()
        cached = [i for i in _cache['items'] if i.get('src') == 'vintage']
        return await update.effective_message.reply_text(
            f'Vintage — проверка настроек\nVINTAGE_BASE_URL: {"✅" if VINTAGE_BASE else "❌"}\nVINTAGE_API_KEY: {"✅" if VINTAGE_KEY else "❌"}\nVINTAGE_PLANS: {"✅ тарифов: " + str(len(plans)) if plans else "❌ пусто"}\nРаздел: {VINTAGE_CATS}\nВ каталоге: {len(cached)}')
    method = 'GET'
    if a and a[0].upper() in ('GET', 'POST', 'PUT', 'DELETE'): method = a.pop(0).upper()
    path = a.pop(0) if a else '/'
    body = None
    if a:
        try: body = json.loads(' '.join(a))
        except ValueError: return await update.effective_message.reply_text('JSON неверный.')
    try: r = await vintage_request(method, path, body)
    except Exception as e: return await update.effective_message.reply_text(redact(f'❌ {str(e)[:300]}'))
    await update.effective_message.reply_text(redact(f'{method} {path}\nHTTP {r.status_code}\n\n{r.text[:3200]}'))


# ───────────── режим обновления ─────────────
MAINT_TEXT = os.getenv('MAINT_TEXT', '🔧 Бот на обновлении. Скоро вернёмся — попробуйте чуть позже.')
_maint_cache = {'t': 0.0, 'on': False}

def maintenance_on():
    if time.time() - _maint_cache['t'] > 3:
        _maint_cache.update(t=time.time(), on=bool(get_setting('maintenance', 0)))
    return _maint_cache['on']

def set_maintenance(on):
    set_setting('maintenance', 1 if on else 0)
    _maint_cache.update(t=time.time(), on=bool(on))

def maint_allowed(uid):
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS maint_allow (user_id INTEGER PRIMARY KEY)')
        return c.execute('SELECT 1 FROM maint_allow WHERE user_id=?', (uid,)).fetchone() is not None

def find_user_id(who):
    who = who.lstrip('@')
    with db() as c:
        row = (c.execute('SELECT id FROM users WHERE id=?', (int(who),)).fetchone() if who.isdigit() else c.execute('SELECT id FROM users WHERE lower(username)=lower(?)', (who,)).fetchone())
    return row['id'] if row else None

async def maintenance_gate(update, context):
    user = update.effective_user
    if user is None or not maintenance_on(): return
    if is_admin(user.id) or maint_allowed(user.id): return
    try:
        if update.callback_query: await update.callback_query.answer(MAINT_TEXT[:190], show_alert=True)
        elif update.effective_message: await update.effective_message.reply_text(MAINT_TEXT)
    except Exception: pass
    raise ApplicationHandlerStop

async def maintenance_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    a = [x.lower() for x in (context.args or [])]
    if a and a[0] in ('on', 'off'):
        set_maintenance(a[0] == 'on')
        log_admin('maintenance', a[0], actor=update.effective_user.id)
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS maint_allow (user_id INTEGER PRIMARY KEY)')
        n = c.execute('SELECT COUNT(*) FROM maint_allow').fetchone()[0]
    await update.effective_message.reply_text(f'🔧 Режим обновления: {"ВКЛ" if maintenance_on() else "ВЫКЛ"}\nРазрешённых пользователей: {n}\n/maintenance on\n/maintenance off\n/allow USERNAME\n/disallow USERNAME\n/allowed')

async def allow_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    if not context.args: return await update.effective_message.reply_text('Формат: /allow USERNAME (или ID)')
    uid = find_user_id(context.args[0])
    if not uid: return await update.effective_message.reply_text('Пользователь не найден.')
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS maint_allow (user_id INTEGER PRIMARY KEY)')
        c.execute('INSERT OR IGNORE INTO maint_allow(user_id) VALUES(?)', (uid,))
    log_admin('maint_allow', f'user={uid}', actor=update.effective_user.id)
    await update.effective_message.reply_text(f'✅ {context.args[0]} может пользоваться ботом.')

async def disallow_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    if not context.args: return await update.effective_message.reply_text('Формат: /disallow USERNAME (или ID)')
    uid = find_user_id(context.args[0])
    if not uid: return await update.effective_message.reply_text('Пользователь не найден.')
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS maint_allow (user_id INTEGER PRIMARY KEY)')
        c.execute('DELETE FROM maint_allow WHERE user_id=?', (uid,))
    log_admin('maint_disallow', f'user={uid}', actor=update.effective_user.id)
    await update.effective_message.reply_text(f'✅ Разрешение для {context.args[0]} снято.')

async def allowed_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    with db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS maint_allow (user_id INTEGER PRIMARY KEY)')
        rows = c.execute('SELECT m.user_id, u.username, u.nick FROM maint_allow m LEFT JOIN users u ON u.id=m.user_id').fetchall()
    if not rows: return await update.effective_message.reply_text('Список разрешённых пуст.')
    await update.effective_message.reply_text('Разрешённые во время обновления:\n' + '\n'.join(f'• {r["user_id"]} @{r["username"] or "—"} {r["nick"] or ""}'.strip() for r in rows))

async def resett_cmd(update, context):
    if not is_admin(update.effective_user.id): return await update.effective_message.reply_text('Доступ запрещён.')
    a = context.args or []
    if not a or len(a) > 2: return await update.effective_message.reply_text('Формат: /resett USERNAME [лимит_в_сутки]\nОтключить: /resett USERNAME off')
    who = a[0].lstrip('@')
    with db() as c:
        row = (c.execute('SELECT id,username FROM users WHERE id=?', (int(who),)).fetchone() if who.isdigit() else c.execute('SELECT id,username FROM users WHERE lower(username)=lower(?)', (who,)).fetchone())
        if not row: return await update.effective_message.reply_text('Пользователь не найден.')
        target = row['id']
        if len(a) == 2 and a[1].lower() in ('off', '0', 'stop'):
            c.execute('UPDATE users SET reset_only=0, reset_limit=NULL WHERE id=?', (target,))
            log_line = ('reset_access_off', f'user={target}')
            msg_admin, msg_user = f'✅ Доступ к сбросу для {who} отключён.', 'Ваш доступ к сбросу ключей отключён.'
        else:
            limit = None
            if len(a) == 2:
                if not a[1].isdigit() or int(a[1]) < 1: return await update.effective_message.reply_text('Лимит должен быть числом от 1.')
                limit = int(a[1])
            c.execute('UPDATE users SET reset_only=1, reset_limit=? WHERE id=?', (limit, target))
            log_line = ('reset_access_on', f'user={target}; limit={limit or limit_granted()}')
            msg_admin = f'✅ {who}: добавлена кнопка «Сброс ключа», лимит {limit or limit_granted()}.'
            msg_user = f'Вам добавлена кнопка «Сброс ключа» в меню.\nЛимит: {limit or limit_granted()} сброса(ов) в сутки.'
    log_admin(*log_line, actor=update.effective_user.id)
    await update.effective_message.reply_text(msg_admin)
    try: await context.bot.send_message(target, msg_user)
    except Exception: pass


async def callback(update, context):
    q = update.callback_query
    if not q: return
    d = q.data or ''
    deferred = d.startswith(('topup', 'adm', 'orderrefund'))
    if not deferred:
        try: await q.answer()
        except Exception: pass
    try: await route(update, context)
    finally:
        if deferred:
            try: await q.answer()
            except Exception: pass

async def route(update, context):
    q = update.callback_query
    uid = q.from_user.id
    d = q.data or ''
    if d == 'subcheck':
        miss = await missing_subs(context.bot, uid)
        if miss: return await safe_edit(q, f'❌ Подписка пока не подтверждена: {", ".join(miss)}.', sub_kb())
        return await safe_edit(q, '✅ Подписка подтверждена! Теперь можете пользоваться ботом.', home_kb(uid))
    if is_blocked(uid) and not is_admin(uid): return await safe_edit(q, 'Ваш доступ к боту ограничен.')
    if CHANNELS and not is_admin(uid) and await missing_subs(context.bot, uid): return await safe_edit(q, '🔒 Для доступа подпишитесь на канал и вступите в чат.', sub_kb())
    ensure_user(q.from_user)
    try:
        if d == 'ureset': await user_reset_menu(q, context)
        elif d.startswith('ureset:'): await user_reset_pick(q, context, d.split(':', 1)[1])
        elif d == 'home':
            context.user_data.pop('await_aid', None)
            await safe_edit(q, home_text(q.from_user.full_name or 'Покупатель'), home_kb(uid), 'HTML')
        elif d == 'catalog': await show_catalog(q, context)
        elif d == 'profile': await safe_edit(q, profile_text(uid), keyboard([[('💰 Баланс', 'balance'), ('🔑 Мои ключи', 'keys')], [('🏠 В меню', 'home')]]), 'HTML')
        elif d == 'balance':
            t, k = balance_screen(uid)
            await safe_edit(q, t, k, 'HTML')
        elif d == 'stars':
            t, k = stars_screen(uid)
            await safe_edit(q, t, k, 'HTML')
        elif d.startswith('starpay:'): await stars_invoice(q, context, int(d.split(':')[1]))
        elif d == 'keys': await safe_edit(q, keys_text(uid), keyboard([[('🛍 Каталог', 'catalog')], [('🏠 В меню', 'home')]]), 'HTML')
        elif d.startswith('cat:'): await show_category(q, context, d[4:])
        elif d.startswith('group:'):
            _, pid, key = d.split(':', 2)
            await show_group(q, context, pid, key)
        elif d.startswith('product:'): await product_details(q, context, int(d.split(':')[1]))
        elif d.startswith('ver:'):
            _, vid, ver = d.split(':')
            vid = int(vid)
            p = await get_variant(vid, fresh=STOCK_FRESH_SEC)
            if not p or not p['ok']: return await safe_edit(q, '❌ Товар недоступен.', keyboard([[('↩ Каталог', 'catalog')]]))
            if ver == '1':
                context.user_data['await_aid'] = vid
                context.user_data['buy_extra'] = {'api_version': 'v1'}
                await safe_edit(q, 'Отправьте ваш <b>Android ID</b> (6–64 символа: буквы/цифры) сообщением в чат.', keyboard([[('Отмена', 'catalog')]]), 'HTML')
            else:
                context.user_data['buy_extra'] = {'api_version': 'v2'}
                t, k = confirm_screen(p, uid, {})
                await safe_edit(q, t, k, 'HTML')
        elif d.startswith('buy:'):
            bp = d.split(':')
            await purchase(q, context, int(bp[1]), int(bp[2]) if len(bp) > 2 and bp[2].isdigit() else None)
        elif d.startswith('topup:'):
            parts = d.split(':')
            coins = int(parts[1])
            if coins not in TIERS: return await q.answer('Неверная сумма', show_alert=True)
            kzt = int(round(coins / 100 * KZT_USD))
            with db() as c: tid = c.execute('INSERT INTO topups(user_id,amount,status,created,payment_kzt) VALUES(?,?,?,?,?)', (uid, coins, 'awaiting_receipt', now_iso(), kzt)).lastrowid
            context.user_data['pending_topup_id'] = tid
            context.user_data['awaiting_receipt'] = True
            text = (f'<b>ПОПОЛНЕНИЕ №{tid}</b>\n\nСумма перевода: <b>{money_kzt(kzt)} ₸</b>\nЗачисление: <b>{money(coins)}</b>\n\n'
                    f'<b>Реквизиты Kaspi:</b>\nКарта: <code>{KASPI_CARD}</code>\nПолучатель: <b>{html.escape(KASPI_NAME)}</b>\n\n'
                    '1. Переведите точную сумму.\n2. Отправьте сюда фото чека или PDF.\n3. Заявка уйдёт создателю на проверку.')
            await safe_edit(q, text, keyboard([[('Отменить заявку', f'topupcancel:{tid}')], [('Назад', 'balance')]]), 'HTML')
        elif d.startswith('topupcancel:'):
            tid = int(d.split(':')[1])
            with db() as c:
                row = c.execute('SELECT user_id,status FROM topups WHERE id=?', (tid,)).fetchone()
                if not row or row['user_id'] != uid: return await q.answer('Заявка не найдена', show_alert=True)
                if row['status'] not in ('awaiting_receipt', 'pending'): return await q.answer('Эту заявку уже обработали', show_alert=True)
                c.execute("UPDATE topups SET status='cancelled' WHERE id=?", (tid,))
            context.user_data.pop('pending_topup_id', None)
            context.user_data.pop('awaiting_receipt', None)
            await safe_edit(q, 'Заявка отменена.', keyboard([[('Баланс', 'balance')], [('В меню', 'home')]]))
        elif d.startswith(('topupapprove:', 'topupreject:')):
            if not is_admin(uid): return await q.answer('Доступ запрещён', show_alert=True)
            await topup_decision(q, context, d)
        elif d.startswith('orderrefund:'):
            if not is_admin(uid): return await q.answer('Доступ запрещён', show_alert=True)
            await order_refund(q, context, d.split(':', 1)[1])
        elif d == 'admin' or d.startswith('adm:'):
            if not is_admin(uid): return await q.answer('Доступ запрещён', show_alert=True)
            await admin_router(q, context, d)
    except Exception as e:
        logging.exception('callback failed: data=%r user=%s', d, uid)
        msg = 'Произошла ошибка. Вернитесь в меню.'
        if is_admin(uid):
            detail = html.escape(f'{type(e).__name__}: {e}')[:900]
            msg += f'\n\n<b>Диагностика:</b> <code>{detail}</code>'
        try:
            await safe_edit(q, msg, keyboard([[('🏠 В меню', 'home')]]), 'HTML' if is_admin(uid) else None)
        except Exception:
            logging.exception('callback error screen failed')

# ───────────── пополнение: чек и решение ─────────────
async def receipt_handler(update, context):
    msg, user = update.effective_message, update.effective_user
    if not user or not msg or update.effective_chat.type != 'private': return
    if is_blocked(user.id): return await msg.reply_text('Ваш доступ к боту ограничен.')
    ensure_user(user)
    tid = context.user_data.get('pending_topup_id')
    if not context.user_data.get('awaiting_receipt') or not tid: return
    with db() as c: row = c.execute('SELECT user_id,amount,payment_kzt,status FROM topups WHERE id=?', (tid,)).fetchone()
    if not row or row['user_id'] != user.id or row['status'] != 'awaiting_receipt':
        context.user_data.pop('pending_topup_id', None)
        context.user_data.pop('awaiting_receipt', None)
        return await msg.reply_text('Эта заявка уже обработана.')
    is_photo = bool(msg.photo)
    is_pdf = bool(msg.document and (msg.document.mime_type == 'application/pdf' or (msg.document.file_name or '').lower().endswith('.pdf')))
    if not is_photo and not is_pdf: return await msg.reply_text('Отправьте фото чека или PDF-файл.')
    fid = msg.photo[-1].file_id if is_photo else msg.document.file_id
    with db() as c: c.execute("UPDATE topups SET status='pending',receipt_file_id=? WHERE id=? AND status='awaiting_receipt'", (fid, tid))
    context.user_data['awaiting_receipt'] = False
    caption = (f'💳 <b>ЧЕК НА ПОПОЛНЕНИЕ №{tid}</b>\nПокупатель: {html.escape(user.full_name or "")}\nНик: @{user.username or "не указан"}\n'
               f'Telegram ID: <code>{user.id}</code>\nПеревод: <b>{money_kzt(row["payment_kzt"])} ₸</b>\nНачислить: <b>{money(row["amount"])}</b>')
    kb = keyboard([[('Подтвердить', f'topupapprove:{tid}'), ('Отказать', f'topupreject:{tid}')]])
    try:
        if is_photo: await context.bot.send_photo(ADMIN_ID, fid, caption=caption, parse_mode='HTML', reply_markup=kb)
        else: await context.bot.send_document(ADMIN_ID, fid, caption=caption, parse_mode='HTML', reply_markup=kb)
    except Exception:
        logging.exception('receipt forward failed')
        with db() as c: c.execute("UPDATE topups SET status='awaiting_receipt' WHERE id=? AND status='pending'", (tid,))
        context.user_data['awaiting_receipt'] = True
        return await msg.reply_text('Не удалось доставить чек. Попробуйте ещё раз чуть позже.')
    log_admin('topup_request', f'#{tid}; {row["payment_kzt"]} тг; {row["amount"]} cents', actor=user.id)
    await msg.reply_text(f'Чек по заявке №{tid} отправлен на проверку.', reply_markup=keyboard([[('В меню', 'home')]]))

async def topup_decision(q, context, d):
    approve = d.startswith('topupapprove:')
    tid = int(d.split(':')[1])
    with db() as c:
        row = c.execute('SELECT user_id,amount,status,payment_kzt FROM topups WHERE id=?', (tid,)).fetchone()
        if not row or row['status'] != 'pending': return await q.answer('Заявка уже обработана', show_alert=True)
        new = 'approved' if approve else 'rejected'
        if c.execute('UPDATE topups SET status=? WHERE id=? AND status=?', (new, tid, 'pending')).rowcount != 1: return await q.answer('Заявка уже обработана', show_alert=True)
        if approve: c.execute('UPDATE users SET balance=balance+? WHERE id=?', (row['amount'], row['user_id']))
    log_admin('topup_approve' if approve else 'topup_reject', f'#{tid}; user={row["user_id"]}; {row["amount"]} PC; {row["payment_kzt"]} тг', actor=q.from_user.id)
    label = f'Заявка №{tid}: ' + (f'ЗАЧИСЛЕНО {money(row["amount"])}' if approve else 'ОТКЛОНЕНА')
    try: await q.edit_message_caption(caption=label, reply_markup=None)
    except Exception:
        try: await q.edit_message_text(label, reply_markup=None)
        except Exception: pass
    if approve:
        try:
            with db() as c: ur = c.execute('SELECT nick FROM users WHERE id=?', (row['user_id'],)).fetchone()
            await send_review(context.bot, kind='topup', buyer=(ur['nick'] if ur and ur['nick'] else f'ID {row["user_id"]}')[:80], amount_text=f'{money_kzt(row["payment_kzt"])} ₸', credited=f'+{money(row["amount"])}', op=tid)
        except Exception: pass
    try: await context.bot.send_message(row['user_id'], f'Пополнение №{tid}: ' + (f'оплата подтверждена, зачислено {money(row["amount"])}' if approve else 'заявка отклонена') + '.')
    except Exception: pass

async def order_refund(q, context, rid):
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        o = c.execute('SELECT user_id,amount,status FROM orders WHERE request_id=?', (rid,)).fetchone()
        if not o:
            c.rollback()
            return await q.answer('Заказ не найден.', show_alert=True)
        if o['status'] not in ('processing', 'manual_check'):
            c.rollback()
            return await q.answer('Заказ уже обработан.', show_alert=True)
        c.execute('UPDATE users SET balance=balance+? WHERE id=?', (o['amount'], o['user_id']))
        c.execute("UPDATE orders SET status='cancelled_refunded' WHERE request_id=?", (rid,))
    log_admin('order_refund', f'{rid}; user={o["user_id"]}; {o["amount"]}', actor=q.from_user.id)
    try: await context.bot.send_message(o['user_id'], f'Заказ отменён. На баланс возвращено {money(o["amount"])}.')
    except Exception: pass
    await q.answer('Заказ отменён, деньги возвращены.')
    await show_pending_orders(q)

async def show_pending_orders(q):
    with db() as c: rows = c.execute("SELECT o.request_id,o.user_id,o.product_id,o.amount,o.status,o.created,u.username FROM orders o LEFT JOIN users u ON u.id=o.user_id WHERE o.status IN ('processing','manual_check') ORDER BY o.created DESC LIMIT 30").fetchall()
    if not rows: return await safe_edit(q, '✅ Заказов на проверке нет.', keyboard([[('Обновить', 'adm:orders')], [('Назад', 'admin')]]))
    lines, kb = ['🕓 ЗАКАЗЫ НА ПРОВЕРКЕ'], []
    for r in rows:
        nick = '@' + r['username'] if r['username'] else f'ID {r["user_id"]}'
        lines.append(f'{nick} | {money(r["amount"])} | {r["status"]}\nВариант: {r["product_id"]} | {r["created"][:16].replace("T", " ")}\n{r["request_id"]}')
        kb.append([(f'Отменить и вернуть {money(r["amount"])}', f'orderrefund:{r["request_id"]}')])
    kb += [[('Обновить', 'adm:orders')], [('Назад', 'admin')]]
    await safe_edit(q, '\n\n'.join(lines)[:3900], keyboard(kb))

# ───────────── админ-панель ─────────────
def admin_menu_kb():
    return keyboard([[('Статистика', 'adm:stats'), ('Баланс API', 'adm:api')],
                     [('Заказы на проверке', 'adm:orders'), ('Журнал', 'adm:logs')],
                     [('Выдать/списать баланс ($)', 'adm:give'), ('Рассылка', 'adm:bc')],
                     [('Роли пользователей', 'adm:roles'), ('Сброс ключа', 'adm:reset')],
                     [('Лимит сбросов', 'adm:rlimit'), ('🔧 Обновление', 'adm:maint')],
                     [('🗂 Разделить моды по платформам', 'adm:cats')],
                     [('💲 Изменить цены товаров', 'adm:prices')],
                     [('🗑 Удалить товар из каталога', 'adm:del')],
                     [('В меню', 'home')]])

def admin_text(): return f'{te(B_ADMIN, "🛠")} <b>АДМИН-ПАНЕЛЬ {SHOP}</b>\n\nКоманды: /fullinfo ID, /ban ID, /unban ID, /setrole ID ROLE'

def stats_text():
    today = datetime.now(TZ).strftime('%Y-%m-%d')
    with db() as c:
        one = lambda s, a=(): c.execute(s, a).fetchone()[0]
        u, ut = one('SELECT COUNT(*) FROM users'), one('SELECT COUNT(*) FROM users WHERE substr(joined,1,10)=?', (today,))
        bal = one('SELECT COALESCE(SUM(balance),0) FROM users')
        tn, tk, tp = c.execute("SELECT COUNT(*),COALESCE(SUM(payment_kzt),0),COALESCE(SUM(amount),0) FROM topups WHERE status='approved'").fetchone()
        sn, sp = c.execute("SELECT COUNT(*),COALESCE(SUM(amount),0) FROM orders WHERE status='completed'").fetchone()
        stn, stp = c.execute("SELECT COUNT(*),COALESCE(SUM(amount),0) FROM orders WHERE status='completed' AND substr(created,1,10)=?", (today,)).fetchone()
        pn, pc_, pr = c.execute("SELECT COUNT(*),COALESCE(SUM(cost),0),COALESCE(SUM(amount-cost),0) FROM orders WHERE status='completed' AND cost IS NOT NULL").fetchone()
        ptn, ptr = c.execute("SELECT COUNT(*),COALESCE(SUM(amount-cost),0) FROM orders WHERE status='completed' AND cost IS NOT NULL AND substr(created,1,10)=?", (today,)).fetchone()
        nocost = one("SELECT COUNT(*) FROM orders WHERE status='completed' AND cost IS NULL")
        chk = one("SELECT COUNT(*) FROM orders WHERE status IN ('processing','manual_check')")
        tpend = one("SELECT COUNT(*) FROM topups WHERE status='pending'")
        blk = one('SELECT COUNT(*) FROM blocked_users')
    return (f'📊 СТАТИСТИКА · {now_txt()}\n\n👥 Пользователи: {u} (сегодня +{ut}), заблокировано {blk}\n'
            f'💰 Баланс пользователей: {money(bal)}\nПополнений: {tn} на {money_kzt(tk)} ₸ ({money(tp)})\n'
            f'🛒 Продаж: {sn} на {money(sp)} · сегодня {stn} ({money(stp)})\n'
            f'💵 Чистая прибыль: {money_signed(pr)} (≈ {money_kzt(round(pr / 100 * KZT_USD))} ₸) · сегодня {money_signed(ptr)}\n'
            f'   Закупка: {money(pc_)} · заказов в расчёте: {pn}'
            + (f' · без закупки: {nocost}' if nocost else '') + '\n\n'
            f'⚠️ На проверке: заказов {chk}, пополнений {tpend}')

PER_PAGE_DEL = 10

async def admin_del_list(q, page=0):
    try: prods = await live_products()
    except Exception as e: return await safe_edit(q, f'Не удалось загрузить каталог.\n{str(e)[:300]}', keyboard([[('Назад', 'admin')]]))
    groups = {}
    for p in prods: groups.setdefault(p['pid'], p['name'])
    items = list(groups.items())
    pages = max(1, -(-len(items) // PER_PAGE_DEL))
    page = max(0, min(page, pages - 1))
    rows = [[(('🗑 ' + n)[:55], f'adm:dp:{pid}')] for pid, n in items[page * PER_PAGE_DEL:(page + 1) * PER_PAGE_DEL]]
    if pages > 1:
        rows.append([('⏮', 'adm:del:0'), ('◀️', f'adm:del:{max(page - 1, 0)}'), (f'{page + 1}/{pages}', f'adm:del:{page}'),
                     ('▶️', f'adm:del:{min(page + 1, pages - 1)}'), ('⏭', f'adm:del:{pages - 1}')])
    hidden = hidden_products()
    if hidden: rows.append([(f'♻️ Скрытые товары ({len(hidden)})', 'adm:hid')])
    rows.append([('Назад', 'admin')])
    text = f'🗑 <b>УДАЛИТЬ ТОВАР ИЗ КАТАЛОГА</b>\n\nВыберите товар (стр. {page + 1}/{pages}). Он пропадёт из каталога для всех пользователей, его можно вернуть через «Скрытые товары».'
    if not items: text = '🗑 <b>УДАЛИТЬ ТОВАР ИЗ КАТАЛОГА</b>\n\nВ каталоге нет товаров.'
    await safe_edit(q, text, keyboard(rows), 'HTML')

async def admin_del_confirm(q, pid):
    prods = [p for p in await live_products(include_hidden=True) if p['pid'] == pid]
    if not prods: return await safe_edit(q, 'Товар не найден в каталоге.', keyboard([[('К списку', 'adm:del')]]))
    await safe_edit(q, f'Удалить из каталога <b>{html.escape(prods[0]["name"])}</b>?\nТарифов: {len(prods)}\n\nТовар исчезнет у всех пользователей.',
                    keyboard([[('✅ Да, удалить', f'adm:dy:{pid}')], [('Отмена', 'adm:del')]]), 'HTML')

async def admin_del_do(q, pid):
    prods = [p for p in await live_products(include_hidden=True) if p['pid'] == pid]
    name = prods[0]['name'] if prods else pid
    hidden = hidden_products()
    hidden[pid] = name
    set_hidden_products(hidden)
    log_admin('catalog_hide', f'pid={pid}; name={name}', actor=q.from_user.id)
    await safe_edit(q, f'✅ <b>{html.escape(name)}</b> удалён из каталога.', keyboard([[('🗑 Удалить ещё', 'adm:del')], [('Назад', 'admin')]]), 'HTML')

async def admin_hidden_list(q):
    hidden = hidden_products()
    if not hidden: return await safe_edit(q, 'Скрытых товаров нет.', keyboard([[('К списку', 'adm:del')]]))
    rows = [[(('♻️ ' + n)[:55], f'adm:rs:{pid}')] for pid, n in list(hidden.items())[:40]]
    rows.append([('Назад', 'adm:del')])
    await safe_edit(q, '♻️ <b>СКРЫТЫЕ ТОВАРЫ</b>\n\nНажмите на товар, чтобы вернуть его в каталог.', keyboard(rows), 'HTML')

async def admin_restore(q, pid):
    hidden = hidden_products()
    name = hidden.pop(pid, None)
    set_hidden_products(hidden)
    if name is not None: log_admin('catalog_restore', f'pid={pid}; name={name}', actor=q.from_user.id)
    await admin_hidden_list(q)

async def admin_category_list(q):
    try: prods = await live_products(force=True, include_hidden=True)
    except Exception as e: return await safe_edit(q, f'Не удалось загрузить моды: {public_error(e)}', keyboard([[('Назад', 'admin')]]))
    groups = {}
    for p in prods: groups.setdefault(str(p.get('pid') or ''), str(p.get('name') or 'Мод'))
    overrides = catalog_category_overrides()
    rows = []
    for pid, name in list(groups.items())[:80]:
        current = overrides.get(pid)
        rows.append([(((dict(CATS).get(current, 'Авто')) + ' · ' + name)[:55], f'adm:catset:{pid}')])
    rows.append([('Назад', 'admin')])
    await safe_edit(q, '🗂 <b>РАЗДЕЛЫ МОДОВ</b>\n\nНажми на мод и выбери, куда показывать его в каталоге. Выбранный раздел сохранится для всех пользователей.', keyboard(rows), 'HTML')

async def admin_category_choose(q, pid):
    try: prods = [p for p in await live_products(force=True, include_hidden=True) if str(p.get('pid')) == pid]
    except Exception: prods = []
    name = prods[0]['name'] if prods else pid
    rows = [[(label, f'adm:catdo:{pid}:{key}')] for key, label in CATS]
    rows.append([('🤖 Автоматически', f'adm:catdo:{pid}:auto')])
    rows.append([('Назад к модам', 'adm:cats')])
    await safe_edit(q, f'📂 <b>{html.escape(name)}</b>\n\nҚай бөлімге орналастыру керек?', keyboard(rows), 'HTML')

async def admin_price_roles_from_message(context, vid, msg, role):
    p = await get_variant(int(vid))
    if not p: return
    custom = custom_price_overrides().get(str(p['id']), {})
    lines = [f'💲 {p["name"]} · {p.get("vname") or "тариф"}']
    for role in ('user', 'reseller'):
        lines.append(f'{role.title()}: {money(price(p, role=role)[0])}' + (' · ручная' if role in custom else ' · авто'))
    await msg.reply_text('\n'.join(lines), reply_markup=keyboard([[('Изменить ещё', f'adm:pricevid:{role}:{vid}')], [('Админ-панель', 'admin')]]))

async def admin_price_list(q, role=None):
    if role is None:
        rows = [[('👤 User', 'adm:pricechoose:user')], [('👑 Reseller', 'adm:pricechoose:reseller')], [('Назад', 'admin')]]
        return await safe_edit(q, '💲 <b>УПРАВЛЕНИЕ ЦЕНАМИ</b>\n\nВыбери роль — изменится только её цена.\n\n1) Роль\n2) Товар\n3) Тариф\n4) Новая цена в USD\n\nОстальные роли останутся без изменений:', keyboard(rows), 'HTML')
    if role not in ('user', 'reseller'): return await safe_edit(q, 'Роль не найдена.', keyboard([[('Назад', 'adm:prices')]]))
    try: prods = await live_products(force=True, include_hidden=True)
    except Exception as e: return await safe_edit(q, f'Каталог не загрузился: {public_error(e)}', keyboard([[('Назад', 'adm:prices')]]))
    groups = {}
    for p in prods: groups.setdefault(str(p.get('pid') or ''), str(p.get('name') or 'Товар'))
    rows = [[(name[:48], f'adm:pricepid:{role}:{pid}')] for pid, name in groups.items()]
    rows.append([('⬅️ Выбрать другую роль', 'adm:prices')])
    await safe_edit(q, f'💲 <b>{ROLE_LABELS[role]} · УПРАВЛЕНИЕ ЦЕНАМИ</b>\n\nВыбери товар:', keyboard(rows), 'HTML')

async def admin_price_variants(q, role, pid):
    try: prods = [p for p in await live_products(force=True, include_hidden=True) if str(p.get('pid')) == pid]
    except Exception: prods = []
    rows = []
    for p in prods:
        title = f'{p.get("vname") or p.get("days") or "Тариф"} · {money(price(p, role=role)[0])}'
        rows.append([(title[:55], f'adm:pricevid:{role}:{p["id"]}')])
    rows.append([('Назад к товарам', f'adm:pricechoose:{role}')])
    await safe_edit(q, f'💲 <b>{html.escape(prods[0]["name"] if prods else pid)}</b> · {ROLE_LABELS[role]}\n\nВыбери тариф для изменения цены:', keyboard(rows), 'HTML')

async def admin_price_roles(q, vid, role=None):
    try: p = await get_variant(int(vid), fresh=0)
    except Exception: p = None
    if not p: return await safe_edit(q, 'Тариф не найден.', keyboard([[('К товарам', 'adm:prices')]]))
    if role not in ROLE_LABELS: role = 'user'
    custom = custom_price_overrides().get(str(p['id']), {})
    val = money(price(p, role=role)[0])
    mark = '✏️' if role in custom else '⚙️'
    lines = [f'<b>{html.escape(p["name"])}</b> · {html.escape(p.get("vname") or "тариф")}', '', f'Роль: {ROLE_LABELS[role]}', f'Текущая цена: {val}' + (' (ручная)' if role in custom else ' (авто)')]
    rows = [[(f'{mark} Изменить цену · {ROLE_LABELS[role]}', f'adm:pricerole:{vid}:{role}')]]
    if role in custom: rows.append([(f'♻️ Сбросить {ROLE_LABELS[role]} на авто', f'adm:priceauto:{vid}:{role}')])
    rows.append([('⬅️ Назад к тарифам', f'adm:pricechoose:{role}')])
    await safe_edit(q, '\n'.join(lines), keyboard(rows), 'HTML')

async def admin_router(q, context, d):
    # If admin leaves price-edit flow, discard pending text input to prevent accidental price changes.
    if context.user_data.get('await_admin_price') and not d.startswith('adm:price'):
        context.user_data.pop('await_admin_price', None)
    for k in ('admin_action', 'admin_reset_api'): context.user_data.pop(k, None)
    if d == 'admin': return await safe_edit(q, admin_text(), admin_menu_kb(), 'HTML')
    back = keyboard([[('Назад', 'admin')]])
    if d == 'adm:stats':
        await safe_edit(q, stats_text(), keyboard([[('Обновить', 'adm:stats')], [('Назад', 'admin')]]))
    elif d == 'adm:api':
        txt = ''
        try:
            data = await api('balance.php')
            txt = f'Запросов к API сегодня: {api_usage_today()}/{API_DAY_LIMIT}\n\nБаланс у поставщика:\n' + json.dumps(data, indent=1, ensure_ascii=False)[:2500]
        except Exception as e: txt = f'Ошибка: {str(e)[:300]}'
        if TM_KEY:
            try:
                dash = await tm_call('GET', {'action': 'dashboard'}, name='dashboard')
                dd = dash.get('data') if isinstance(dash, dict) and isinstance(dash.get('data'), dict) else dash
                txt += '\n\nTMPanel:\n' + json.dumps(dd, indent=1, ensure_ascii=False)[:900]
            except Exception as e: txt += f'\n\nTMPanel ошибка: {redact(str(e))[:300]}'
        await safe_edit(q, txt[:4000], back)
    elif d == 'adm:orders': await show_pending_orders(q)
    elif d == 'adm:logs':
        with db() as c: rows = c.execute('SELECT created,actor_id,action,details FROM admin_logs ORDER BY id DESC LIMIT 25').fetchall()
        text = '\n'.join(f'{r["created"][5:16].replace("T", " ")} | {r["actor_id"]} | {r["action"]} | {r["details"][:80]}' for r in rows) or 'Журнал пуст.'
        await safe_edit(q, ('📜 ЖУРНАЛ\n\n' + text)[:3900], back)
    elif d == 'adm:give':
        context.user_data['admin_action'] = 'give'
        await safe_edit(q, 'Отправьте сообщением: ID сумма\nПример: 123456789 5.5', back)
    elif d == 'adm:bc':
        context.user_data['admin_action'] = 'bc'
        await safe_edit(q, 'Отправьте текст для рассылки всем пользователям.', back)
    elif d == 'adm:maint' or d in ('adm:maint:on', 'adm:maint:off'):
        if d.endswith(':on') or d.endswith(':off'):
            set_maintenance(d.endswith(':on'))
            log_admin('maintenance', 'on' if d.endswith(':on') else 'off', actor=q.from_user.id)
        on = maintenance_on()
        await safe_edit(q, f'🔧 Режим обновления: {"ВКЛЮЧЁН" if on else "выключен"}\n\n' + ('Бот закрыт для всех, кроме админа.' if on else 'Бот открыт для всех.'), keyboard([[('Включить', 'adm:maint:on')], [('Выключить', 'adm:maint:off')], [('Назад', 'admin')]]))
    elif d == 'adm:roles':
        await safe_edit(q, 'Используйте команду:\n/setrole ID РОЛЬ (user, seller, reseller)\nПример: /setrole 123456789 seller', back)
    elif d == 'adm:reset':
        names = list(ADMIN_RESET_APIS)
        rows = [[(ADMIN_RESET_APIS[n][0], f'adm:rk:{n}') for n in names[i:i + 2]] for i in range(0, len(names), 2)] + [[('Назад', 'admin')]]
        await safe_edit(q, '🔄 <b>СБРОС КЛЮЧА</b>\n\nВыберите мод:', keyboard(rows), 'HTML')
    elif d.startswith('adm:rk:'):
        name = d.split(':', 2)[2]
        if name not in ADMIN_RESET_APIS: return await q.answer('Неизвестный мод', show_alert=True)
        context.user_data['admin_reset_api'] = name
        await safe_edit(q, f'🔄 <b>{ADMIN_RESET_APIS[name][0]}</b>\n\nОтправьте ключ одним сообщением.', keyboard([[('Отмена', 'adm:reset')]]), 'HTML')
    elif d == 'adm:rlimit':
        await safe_edit(q, 'Используйте команду:\n/setlimit ID ЧИСЛО', back)
    elif d == 'adm:del' or d.startswith('adm:del:'):
        page = int(d.split(':')[2]) if d.count(':') == 2 and d.split(':')[2].isdigit() else 0
        await admin_del_list(q, page)
    elif d.startswith('adm:dp:'): await admin_del_confirm(q, d.split(':', 2)[2])
    elif d.startswith('adm:dy:'): await admin_del_do(q, d.split(':', 2)[2])
    elif d == 'adm:hid': await admin_hidden_list(q)
    elif d == 'adm:prices': await admin_price_list(q)
    elif d.startswith('adm:pricechoose:'): await admin_price_list(q, d.split(':', 2)[2])
    elif d.startswith('adm:pricepid:'):
        _, _, role, pid = d.split(':', 3)
        if role not in ('user', 'reseller'): return await q.answer('Роль не найдена', show_alert=True)
        await admin_price_variants(q, role, pid)
    elif d.startswith('adm:pricevid:'):
        _, _, role, vid = d.split(':', 3)
        if role not in ('user', 'reseller'): return await q.answer('Роль не найдена', show_alert=True)
        await admin_price_roles(q, vid, role)
    elif d.startswith('adm:pricecancel:'):
        _, _, vid, role = d.split(':', 3)
        context.user_data.pop('await_admin_price', None)
        await admin_price_roles(q, vid, role)
    elif d.startswith('adm:pricerole:'):
        _, _, vid, role = d.split(':', 3)
        if role not in ('user', 'reseller'): return await q.answer('Роль не найдена', show_alert=True)
        p = await get_variant(int(vid))
        if not p: return await q.answer('Тариф не найден', show_alert=True)
        context.user_data['await_admin_price'] = {'vid': int(vid), 'role': role}
        await safe_edit(q, f'💲 <b>{html.escape(p["name"])}</b> · {html.escape(p.get("vname") or "тариф")}\nРоль: {role.title()}\n\nОтправь цену в долларах, например <code>0.75</code>. Отправь <code>0</code>, чтобы вернуть автоматическую цену.', keyboard([[('✖️ Отмена', f'adm:pricecancel:{vid}:{role}')]]), 'HTML')
    elif d.startswith('adm:priceauto:'):
        _, _, vid, role = d.split(':', 3)
        clear_custom_price(int(vid), role)
        log_admin('price_auto', f'variant={vid}; role={role}', actor=q.from_user.id)
        await admin_price_roles(q, vid, role)
    elif d == 'adm:cats': await admin_category_list(q)
    elif d.startswith('adm:catset:'): await admin_category_choose(q, d.split(':', 2)[2])
    elif d.startswith('adm:catdo:'):
        _, _, pid, category = d.split(':', 3)
        overrides = catalog_category_overrides()
        if category == 'auto': overrides.pop(pid, None); set_setting('catalog_category_overrides', json.dumps(overrides, ensure_ascii=False))
        elif category in dict(CATS): set_catalog_category(pid, category)
        log_admin('catalog_category', f'pid={pid}; category={category}', actor=q.from_user.id)
        _cache.update(t=0, items=[])
        await admin_category_list(q)
    elif d.startswith('adm:rs:'): await admin_restore(q, d.split(':', 2)[2])


# ───────────── обработчики текста и админ-команд ─────────────
async def text_handler(update, context):
    msg, u = update.effective_message, update.effective_user
    text = msg.text or ''
    if is_blocked(u.id) and not is_admin(u.id): return await msg.reply_text('Ваш доступ ограничен.')
    
    if context.user_data.get('await_aid'):
        if AID_RE.match(text):
            vid = context.user_data.pop('await_aid')
            context.user_data['buy_extra'] = {'android_id': text}
            p = await get_variant(vid)
            if p:
                t, k = confirm_screen(p, u.id, context.user_data['buy_extra'])
                await msg.reply_text(t, reply_markup=k, parse_mode='HTML')
            else: await msg.reply_text('Товар недоступен.')
        else: await msg.reply_text('Неверный формат Android ID. Отправьте 6–64 символа (буквы/цифры).')
        return

    if context.user_data.get('user_reset_api'):
        name = context.user_data.pop('user_reset_api')
        key = text.strip()
        allowed, limit, left = user_reset_status(u.id)
        if not allowed or left <= 0: return await msg.reply_text('Лимит сбросов исчерпан.')
        api_name, field = RESET_APIS[name]
        await msg.reply_text(f'⏳ Отправляем запрос на сброс {api_name}...')
        try:
            res = await api('reset_key.php', {'api': name, field: key}, 'POST')
            with db() as c: c.execute('INSERT INTO reset_log(user_id,api,key_mask,created) VALUES(?,?,?,?)', (u.id, name, masked(key), now_iso()))
            await msg.reply_text('✅ Ключ успешно сброшен!')
        except Exception as e: await msg.reply_text(f'❌ Ошибка сброса: {public_error(e)}')
        return

    if is_admin(u.id) and context.user_data.get('admin_reset_api'):
        name = context.user_data.pop('admin_reset_api')
        label, field = ADMIN_RESET_APIS[name]
        key = text.strip()
        again = keyboard([[(f'🔄 Сбросить ещё ({label})', f'adm:rk:{name}')], [('К списку модов', 'adm:reset'), ('Назад', 'admin')]])
        if not 3 <= len(key) <= 200: return await msg.reply_text('Ключ должен быть от 3 до 200 символов.', reply_markup=again)
        await msg.reply_text(f'⏳ Сбрасываем {label}...')
        try:
            res = await api('reset_key.php', {'api': name, field: key}, 'POST')
            log_admin('admin_reset_key', f'{name}; {masked(key)}', actor=u.id)
            info = (res.get('message') or res.get('msg') or '') if isinstance(res, dict) else ''
            await msg.reply_text(f'✅ {label}: ключ {masked(key)} сброшен.' + (f'\n{redact(info)[:200]}' if info else ''), reply_markup=again)
        except Exception as e: await msg.reply_text(f'❌ {label}: {redact(str(e))[:300]}', reply_markup=again)
        return

    if is_admin(u.id) and context.user_data.get('await_admin_price'):
        state = context.user_data.pop('await_admin_price')
        try: cents = to_cents(text)
        except (ValueError, TypeError):
            context.user_data['await_admin_price'] = state
            return await msg.reply_text('❌ Цена не распознана. Введи число, например 0.75 или 1,25 USD.\n\nОтправь 0, чтобы вернуть автоматическую цену, или нажми «Отмена» в меню.')
        if cents < 0 or cents > 1000000:
            context.user_data['await_admin_price'] = state
            return await msg.reply_text('❌ Цена должна быть от 0 до 10 000 USD. Попробуй ещё раз.')
        if cents == 0:
            clear_custom_price(state['vid'], state['role'])
            log_admin('price_auto', f'variant={state["vid"]}; role={state["role"]}', actor=u.id)
            await msg.reply_text('♻️ Возвращена автоматическая цена.')
        else:
            save_custom_price(state['vid'], state['role'], cents)
            log_admin('price_set', f'variant={state["vid"]}; role={state["role"]}; cents={cents}', actor=u.id)
            await msg.reply_text(f'✅ Цена сохранена: {money(cents)} для {state["role"].title()}.')
        try: await admin_price_roles_from_message(context, state['vid'], msg, state['role'])
        except Exception: pass
        return

    if is_admin(u.id) and context.user_data.get('admin_action'):
        action = context.user_data.pop('admin_action')
        if action == 'give':
            parts = text.split()
            if len(parts) != 2: return await msg.reply_text('Формат: ID сумма')
            try: target, amount = int(parts[0]), to_cents(parts[1])
            except (ValueError, IndexError): return await msg.reply_text('Неверный ID или сумма.')
            with db() as c: c.execute('UPDATE users SET balance=balance+? WHERE id=?', (amount, target))
            log_admin('admin_give', f'target={target}; amount={amount}', actor=u.id)
            await msg.reply_text(f'✅ Начислено {money_signed(amount)} пользователю {target}.')
            try: await context.bot.send_message(target, f'Вам начислено: {money_signed(amount)}.')
            except Exception: pass
        elif action == 'bc':
            await msg.reply_text('⏳ Отправка рассылки...')
            with db() as c: users = [r[0] for r in c.execute('SELECT id FROM users').fetchall()]
            ok, fail = 0, 0
            for target in users:
                try:
                    await context.bot.send_message(target, text)
                    ok += 1
                    await asyncio.sleep(0.05)
                except Exception: fail += 1
            await msg.reply_text(f'✅ Рассылка завершена. Успешно: {ok}, Ошибок: {fail}')
        return

async def testreview_cmd(update, context):
    msg = update.effective_message
    if not is_admin(update.effective_user.id):
        return await msg.reply_text('Доступ запрещён.')
    try:
        await send_review(context.bot, kind='purchase', buyer='TEST · NONI SHOP',
                          amount_text='$0.30', product='ТЕСТОВЫЙ ОТЗЫВ',
                          key='TEST-KEY', op='TEST')
    except Exception as e:
        logging.exception('test review failed')
        return await msg.reply_text(f'❌ Тест не отправлен: {redact(str(e))[:300]}\nБот должен быть админом канала с правом публикации сообщений и фото.')
    with db() as c:
        n = int(c.execute("SELECT value FROM settings WHERE key='review_count'").fetchone()['value'])
    await msg.reply_text(f'✅ Тестовый отзыв отправлен в канал.\nПорядковый номер: №{n}')

async def _reply_html(msg, text):
    """HTML жіберу; сәтсіз болса — қарапайым мәтінмен (себебі логқа жазылады)."""
    try: return await msg.reply_text(text, parse_mode='HTML')
    except Exception as e:
        logging.warning('HTML-ответ не отправился (%s), отправляю обычным текстом', str(e)[:200])
        return await msg.reply_text(plain_telegram_text(text))

async def fullinfo_cmd(update, context):
    if not is_admin(update.effective_user.id):
        return
    msg = update.effective_message
    try:
        who = context.args[0]
    except (IndexError, TypeError):
        return await msg.reply_text('Формат: /fullinfo ID (или @username)')
    tid = find_user_id(who)
    if tid is None:
        return await msg.reply_text('Пользователь не найден.')
    try:
        with db() as c:
            r = c.execute('SELECT * FROM users WHERE id=?', (tid,)).fetchone()
            if not r:
                return await msg.reply_text('Пользователь не найден.')
            orders = c.execute("SELECT COUNT(*), SUM(amount) FROM orders WHERE user_id=? AND status='completed'", (tid,)).fetchone()
            topups = c.execute("SELECT COUNT(*), SUM(amount) FROM topups WHERE user_id=? AND status='approved'", (tid,)).fetchone()
            purchased_keys = c.execute('SELECT product_name, license_key, created, product_id FROM keys WHERE user_id=? ORDER BY id DESC', (tid,)).fetchall()
    except Exception:
        logging.exception('fullinfo: ошибка чтения данных пользователя %s', tid)
        return await msg.reply_text('Не удалось прочитать данные пользователя. Подробности в логе.')

    header = (
        f'👤 <b>ИНФОРМАЦИЯ О ПОЛЬЗОВАТЕЛЕ</b>\n'
        f'Имя: <b>{html.escape(str(r["nick"] or "—"))}</b>\nUsername: @{html.escape(str(r["username"] or "—"))}\nID: <code>{tid}</code>\n'
        f'Баланс: <b>{money(r["balance"])}</b>\nРоль: <b>{html.escape(str(r["role"] or "user"))}</b>\n'
        f'Заказов: {orders[0]} на {money(orders[1] or 0)}\n'
        f'Пополнений: {topups[0]} на {money(topups[1] or 0)}\n'
        f'🔑 <b>ПОЛУЧЕННЫЕ КЛЮЧИ: {len(purchased_keys)}</b>'
    )
    await _reply_html(msg, header)
    if not purchased_keys:
        return await msg.reply_text('Ключей пока нет.')
    # Telegram лимиті 4096 таңба: кілттерді бөліктерге бөлеміз.
    title = '🔑 <b>КЛЮЧИ ПОЛЬЗОВАТЕЛЯ</b>'
    current = title
    for i, k in enumerate(purchased_keys, 1):
        created = str(k['created'] or '—').replace('T', ' ')[:16]
        entry = (f'\n\n<b>{i}. {html.escape(str(k["product_name"] or "Товар"))}</b>\nДата: {created}\n'
                 f'Ключ: <code>{html.escape(str(k["license_key"] or "—")[:1500])}</code>')
        if len(current) + len(entry) > 3800:
            await _reply_html(msg, current)
            current = '🔑 <b>КЛЮЧИ (ПРОДОЛЖЕНИЕ)</b>'
        current += entry
    await _reply_html(msg, current)

async def ban_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    try: tid = int(context.args[0])
    except (ValueError, IndexError, TypeError): return await update.effective_message.reply_text('Формат: /ban ID')
    with db() as c: c.execute('INSERT OR IGNORE INTO blocked_users(user_id,reason,created) VALUES(?,?,?)', (tid, 'Banned by admin', now_iso()))
    await update.effective_message.reply_text(f'✅ ID {tid} заблокирован.')

async def unban_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    try: tid = int(context.args[0])
    except (ValueError, IndexError, TypeError): return await update.effective_message.reply_text('Формат: /unban ID')
    with db() as c: c.execute('DELETE FROM blocked_users WHERE user_id=?', (tid,))
    await update.effective_message.reply_text(f'✅ ID {tid} разблокирован.')

PRICENONI_HELP = ('/pricenoni — список активных наценок\n'
                  '/pricenoni НАЗВАНИЕ — посмотреть наценку товара\n'
                  '/pricenoni НАЗВАНИЕ 50% — установить доп. наценку на товар (для всех ролей)\n'
                  '/pricenoni НАЗВАНИЕ 50% seller — только для роли (user / seller / reseller)\n'
                  '/pricenoni НАЗВАНИЕ 0% — снять наценку (также: off)\n\n'
                  'Скидки ролей: Seller −20%, Reseller −35%. Доп. наценка считается сверху от цены роли. '
                  'Vintage Lite имеет отдельный прайс — наценка к нему не применяется.')

def _parse_pct(tok):
    t = str(tok).strip().lower()
    if t in ('off', 'reset', 'remove', 'del', 'снять', 'удалить'): return 0.0
    try: v = float(t.replace('%', '').replace(',', '.'))
    except ValueError: return None
    return v if math.isfinite(v) else None

async def pricenoni_cmd(update, context):
    msg = update.effective_message
    if not is_admin(update.effective_user.id): return await msg.reply_text('Доступ запрещён.')
    args = list(context.args or [])
    mk = price_markups()
    role_markups()   # базалық рольдік үстемелер тек оқуға арналған, өзгертілмейді
    if not args or args[0].lower() == 'list':
        if not mk: return await msg.reply_text('Доп. наценок на товары нет.\n\n' + PRICENONI_HELP)
        lines = [f'• {k.split("@")[0]}' + (f' ({k.split("@")[1]})' if '@' in k else '') + f': {v:+g}%' for k, v in sorted(mk.items())]
        return await msg.reply_text('Активные наценки на товары:\n' + '\n'.join(lines) + '\n\nСкидки: Seller −20%, Reseller −35%.')
    prole = None
    if len(args) >= 3 and args[-1].lower() in ROLE_MARKUP_PERCENT: prole = args.pop().lower()
    pct = _parse_pct(args[-1]) if len(args) >= 2 or prole else None
    if pct is None and not prole:
        # проценті жоқ — тауардың ағымдағы үстемесін көрсету
        needle = _pl_norm(' '.join(args))
        if not needle: return await msg.reply_text(PRICENONI_HELP)
        try: prods = await asyncio.wait_for(live_products(include_hidden=True), timeout=22)
        except Exception as e:
            logging.exception('pricenoni: каталог не загружен')
            return await msg.reply_text(f'Каталог не загружен: {redact(str(e))[:200]}')
        found = [p for p in prods if p.get('src') != 'vintage' and needle in _pl_norm(p['name'])]
        if not found:
            return await msg.reply_text(f'Товар «{needle}» в каталоге не найден (Vintage Lite наценке не подлежит).')
        out = []
        for n in sorted({p['name'] for p in found})[:10]:
            sample = next(p for p in found if p['name'] == n)
            ex = {r: markup_percent(sample, r) for r in ROLE_MARKUP_PERCENT}
            prices = ' · '.join(f'{r} {money(price(sample, role=r)[0])}' for r in ROLE_MARKUP_PERCENT)
            out.append(f'• {n}\n  доп. наценка: ' + ', '.join(f'{r} {v:+g}%' for r, v in ex.items()) + f'\n  пример ({sample["vname"] or "тариф"}): {prices}')
        return await msg.reply_text('\n'.join(out))
    if pct is None:
        return await msg.reply_text('Неверный процент.\n\n' + PRICENONI_HELP)
    if len(args) == 2 and not prole and args[0].lower() in ROLE_MARKUP_PERCENT:
        return await msg.reply_text('Скидки ролей: Seller −20%, Reseller −35%. Чтобы изменить наценку, укажите товар: /pricenoni НАЗВАНИЕ 10%')
    needle = _pl_norm(' '.join(args[:-1]))
    if not needle: return await msg.reply_text('Укажите название товара: /pricenoni НАЗВАНИЕ 50%')
    if not -90 <= pct <= 1000: return await msg.reply_text('Процент должен быть от -90 до 1000.')
    key = needle + ('@' + prole if prole else '')
    if pct == 0:
        # алып тастау каталогта тауар болмаса да жұмыс істеуі керек
        removed = mk.pop(key, None) is not None
        set_setting('price_markups', json.dumps(mk, ensure_ascii=False))
        log_admin('price_markup', f'{key}=removed' if removed else f'{key}=0 (не было)', actor=update.effective_user.id)
        return await msg.reply_text('✅ Наценка снята.' if removed else f'Наценки «{key}» не было — снимать нечего.')
    try: prods = await asyncio.wait_for(live_products(include_hidden=True), timeout=22)
    except Exception as e:
        logging.exception('pricenoni: каталог не загружен')
        return await msg.reply_text(f'Каталог не загружен: {redact(str(e))[:200]}')
    names = sorted({p['name'] for p in prods if p.get('src') != 'vintage' and needle in _pl_norm(p['name'])})
    if not names:
        vint = any(p.get('src') == 'vintage' and needle in _pl_norm(p['name']) for p in prods)
        return await msg.reply_text('Vintage Lite имеет отдельный прайс — наценка к нему не применяется.' if vint else f'Товар «{needle}» в каталоге не найден.')
    mk[key] = pct   # әрқашан қатты мән (қайталағанда жинақталмайды)
    set_setting('price_markups', json.dumps(mk, ensure_ascii=False))
    log_admin('price_markup', f'{key}={pct}', actor=update.effective_user.id)
    shown = '\n'.join('• ' + n for n in names[:15])
    await msg.reply_text(f'✅ Наценка {pct:+g}% установлена' + (f' для роли {prole}.' if prole else ' для всех ролей.') + f'\nТовары:\n{shown}\n\nПроцент считается сверху от цены роли (при повторе не накапливается).')

async def setrole_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    try: tid, role = int(context.args[0]), context.args[1]
    except (ValueError, IndexError, TypeError): return await update.effective_message.reply_text('Формат: /setrole ID ROLE (user, seller, reseller)')
    if role not in ('user', 'seller', 'reseller'): return await update.effective_message.reply_text('Неверная роль.')
    with db() as c: c.execute('UPDATE users SET role=? WHERE id=?', (role, tid))
    await update.effective_message.reply_text(f'✅ Роль ID {tid} изменена на {role}.')

async def resetkey_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    try: tid, key = int(context.args[0]), context.args[1]
    except (ValueError, IndexError, TypeError): return await update.effective_message.reply_text('Формат: /resetkey ID КЛЮЧ')
    try:
        res = await api('reset_key.php', {'key': key}, 'POST')
        await update.effective_message.reply_text(f'✅ Запрос на сброс отправлен.\n{res}')
    except Exception as e: await update.effective_message.reply_text(f'❌ Ошибка: {public_error(e)}')

async def setlimit_cmd(update, context):
    if not is_admin(update.effective_user.id): return
    try: tid, limit = int(context.args[0]), int(context.args[1])
    except (ValueError, IndexError, TypeError): return await update.effective_message.reply_text('Формат: /setlimit ID ЛИМИТ')
    with db() as c: c.execute('UPDATE users SET reset_limit=? WHERE id=?', (limit, tid))
    await update.effective_message.reply_text(f'✅ Лимит сбросов для ID {tid} установлен на {limit}.')


# ───────────── ТОЛЫҚ ЖҮЙЕ (MAIN) ─────────────
# ───────────── ежедневный подарок в канале ─────────────
def gift_range():
    lo, hi = get_setting('gift_min', GIFT_MIN_CENTS), get_setting('gift_max', GIFT_MAX_CENTS)
    return (lo, hi) if lo <= hi else (hi, lo)

def gift_text(lo, hi):
    return (f'🎁 <b>Ежедневный подарок!</b> 💰\n\n🔥 Первый нажавший получит бесплатные коины!\n\n'
            f'💎 <b>Награда:</b> от {money(lo)} до {money(hi)} на баланс бота')

async def post_gift(bot):
    if not GIFT_CHANNEL_ID: raise RuntimeError('GIFT_CHANNEL_ID не задан')
    lo, hi = gift_range()
    amount = random.randint(lo, hi)
    with db() as c: gid = c.execute('INSERT INTO gifts(chat_id,amount,created) VALUES(?,?,?)', (GIFT_CHANNEL_ID, amount, now_iso())).lastrowid
    kb = InlineKeyboardMarkup([[_TGButton('👉 Забрать коины 💰', callback_data=f'gift:{gid}')]])
    try:
        if Path(GIFT_IMAGE).exists():
            with open(GIFT_IMAGE, 'rb') as f: m = await bot.send_photo(GIFT_CHANNEL_ID, f, caption=gift_text(lo, hi), parse_mode='HTML', reply_markup=kb)
        else: m = await bot.send_message(GIFT_CHANNEL_ID, gift_text(lo, hi), parse_mode='HTML', reply_markup=kb)
    except Exception:
        with db() as c: c.execute('DELETE FROM gifts WHERE id=?', (gid,))
        raise
    with db() as c: c.execute('UPDATE gifts SET message_id=? WHERE id=?', (m.message_id, gid))
    return gid, amount

async def gift_claim(update, context):
    q = update.callback_query
    u = q.from_user
    try: gid = int((q.data or '').split(':')[1])
    except (IndexError, ValueError): return await q.answer()
    if is_blocked(u.id) and not is_admin(u.id): return await q.answer('Ваш доступ ограничен.', show_alert=True)
    ensure_user(u)
    with db() as c:
        row = c.execute('SELECT amount,winner_id FROM gifts WHERE id=?', (gid,)).fetchone()
        if not row: return await q.answer('Подарок не найден.', show_alert=True)
        cur = c.execute('UPDATE gifts SET winner_id=?, claimed=? WHERE id=? AND winner_id IS NULL', (u.id, now_iso(), gid))
        won = cur.rowcount == 1
        if won: c.execute('UPDATE users SET balance=balance+? WHERE id=?', (row['amount'], u.id))
    if not won: return await q.answer('😔 Подарок уже забрали.', show_alert=True)
    log_admin('gift_claim', f'gift={gid}; user={u.id}; amount={row["amount"]}', actor=u.id)
    await q.answer(f'🎉 Вы забрали {money(row["amount"])}! Они на вашем балансе в боте.', show_alert=True)
    who = f'@{u.username}' if u.username else html.escape(u.full_name or str(u.id))
    text = f'🎁 <b>Ежедневный подарок забрали!</b>\n\n🏆 Победитель: {who}\n💰 Награда: <b>{money(row["amount"])}</b>\n\nСледующий подарок — завтра в случайное время.'
    try:
        if q.message and q.message.photo: await q.edit_message_caption(caption=text, parse_mode='HTML', reply_markup=None)
        else: await q.edit_message_text(text, parse_mode='HTML', reply_markup=None)
    except Exception: logging.warning('Не удалось обновить пост подарка.', exc_info=True)

def _gift_day(): return int(datetime.now(TZ).strftime('%Y%m%d'))

def _gift_plan_time():
    now = datetime.now(TZ)
    start = now.replace(hour=GIFT_FROM_HOUR, minute=0, second=0, microsecond=0)
    end = now.replace(hour=GIFT_TO_HOUR, minute=0, second=0, microsecond=0)
    lo = max(start, now + timedelta(seconds=30))
    if lo >= end: return None
    return int(lo.timestamp() + random.random() * (end - lo).total_seconds())

async def gift_loop(bot):
    await asyncio.sleep(10)
    while True:
        try:
            if get_setting('gift_on', 1) and GIFT_CHANNEL_ID:
                today = _gift_day()
                if get_setting('gift_posted_day', 0) != today:
                    if get_setting('gift_plan_day', 0) != today:
                        plan = _gift_plan_time()
                        set_setting('gift_plan_day', today)
                        set_setting('gift_plan_ts', plan or 0)
                        if plan is None: set_setting('gift_posted_day', today)
                        else: logging.info('Подарок запланирован на %s', datetime.fromtimestamp(plan, TZ).strftime('%H:%M'))
                    plan = get_setting('gift_plan_ts', 0)
                    if plan and time.time() >= plan:
                        try:
                            await post_gift(bot)
                            set_setting('gift_posted_day', today)
                        except Exception:
                            logging.exception('Не удалось отправить подарок в канал.')
                            set_setting('gift_plan_ts', int(time.time()) + 600)
        except Exception: logging.exception('gift_loop')
        await asyncio.sleep(30)

async def gift_cmd(update, context):
    msg = update.effective_message
    if not is_admin(update.effective_user.id): return await msg.reply_text('Доступ запрещён.')
    a = [x.lower() for x in (context.args or [])]
    if a and a[0] == 'now':
        try: gid, amount = await post_gift(context.bot)
        except Exception as e: return await msg.reply_text(f'❌ Не отправлено: {str(e)[:300]}\nБот должен быть админом канала {GIFT_CHANNEL_ID} с правом публикации.')
        return await msg.reply_text(f'✅ Подарок №{gid} отправлен в канал ({money(amount)}).')
    if a and a[0] in ('on', 'off'):
        set_setting('gift_on', 1 if a[0] == 'on' else 0)
        return await msg.reply_text('✅ Ежедневные подарки ' + ('включены.' if a[0] == 'on' else 'выключены.'))
    if len(a) == 2:
        try: lo, hi = to_cents(a[0]), to_cents(a[1])
        except ValueError: return await msg.reply_text('Формат: /gift 0.1 0.5')
        if not 0 < lo <= hi: return await msg.reply_text('Минимум должен быть больше 0 и не больше максимума.')
        set_setting('gift_min', lo); set_setting('gift_max', hi)
        log_admin('gift_range', f'{lo}-{hi}', actor=update.effective_user.id)
        return await msg.reply_text(f'✅ Награда: от {money(lo)} до {money(hi)}.')
    lo, hi = gift_range()
    plan = get_setting('gift_plan_ts', 0)
    planned = datetime.fromtimestamp(plan, TZ).strftime('%d.%m %H:%M') if plan and get_setting('gift_plan_day', 0) == _gift_day() else 'не запланирован'
    posted = 'да' if get_setting('gift_posted_day', 0) == _gift_day() else 'нет'
    await msg.reply_text(f'🎁 Ежедневный подарок: {"ВКЛ" if get_setting("gift_on", 1) else "ВЫКЛ"}\nКанал: {GIFT_CHANNEL_ID}\nНаграда: {money(lo)} – {money(hi)}\nОкно: {GIFT_FROM_HOUR}:00–{GIFT_TO_HOUR}:00 (Алматы)\nСегодня отправлен: {posted} · план: {planned}\n\n/gift now — отправить сейчас\n/gift 0.1 0.5 — диапазон награды ($)\n/gift on | off')

USER_COMMANDS = [BotCommand('start', 'Главное меню')]
ADMIN_COMMANDS = USER_COMMANDS + [
    BotCommand('catalog', 'Каталог'), BotCommand('profile', 'Профиль'), BotCommand('balance', 'Баланс'),
    BotCommand('keys', 'Мои ключи'), BotCommand('reset', 'Сброс ключа'), BotCommand('transfer', 'Перевод баланса'),
    BotCommand('pricenoni', 'Наценка: товар/роль'), BotCommand('gift', 'Ежедневный подарок'), BotCommand('stars', 'Цена и наценка Stars'), BotCommand('subs', 'Диагностика подписки'), BotCommand('pricecheck', 'Проверка цен'),
    BotCommand('fullinfo', 'Инфо о пользователе'), BotCommand('ban', 'Забанить'), BotCommand('unban', 'Разбанить'),
    BotCommand('setrole', 'Выдать роль'), BotCommand('setlimit', 'Лимит сбросов'), BotCommand('resetkey', 'Сброс ключа юзера'),
    BotCommand('maintenance', 'Режим обновления'), BotCommand('allow', 'Допуск в режиме обновления'),
    BotCommand('disallow', 'Убрать допуск'), BotCommand('allowed', 'Список допущенных'),
    BotCommand('resett', 'Доступ к сбросу ключей'), BotCommand('vintagetest', 'Тест Vintage'), BotCommand('tmtest', 'Тест TMPanel'), BotCommand('testreview', 'Тест отзыва в канал'),
]

_ERR_NOTIFIED = [0.0]

async def on_error(update, context):
    err = context.error
    name = type(err).__name__
    logging.error('Необработанная ошибка: %s: %s | update=%s', name, redact(str(err))[:500], redact(str(update))[:300],
                  exc_info=(type(err), err, err.__traceback__) if err else None)
    if name in ('NetworkError', 'TimedOut', 'RetryAfter'): return   # уақытша желі қателері: тек лог
    if time.time() - _ERR_NOTIFIED[0] > 60:
        _ERR_NOTIFIED[0] = time.time()
        await notify_admin(context.bot, f'⚠️ Ошибка в боте: {name}: {redact(str(err))[:500]}')
    try:
        if isinstance(update, Update) and update.effective_message and update.effective_chat and update.effective_chat.type == 'private':
            await update.effective_message.reply_text('Произошла ошибка. Нажмите /start, чтобы вернуться в меню.')
    except Exception:
        logging.exception('on_error: не удалось сообщить пользователю об ошибке')

_BG_TASKS = set()

def _spawn(coro):
    t = asyncio.create_task(coro)
    _BG_TASKS.add(t)
    t.add_done_callback(_BG_TASKS.discard)
    return t

async def post_init(application: Application):
    bot = application.bot
    try:
        await asyncio.wait_for(resolve_channel_links(bot), timeout=12)
    except Exception:
        logging.warning('Не удалось заранее получить ссылки подписки; бот продолжает запуск.', exc_info=True)
    try:
        await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
        await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    except Exception: logging.warning('Не удалось задать меню команд для пользователей.', exc_info=True)
    try: await bot.set_my_commands(ADMIN_COMMANDS[:100], scope=BotCommandScopeChat(chat_id=ADMIN_ID))
    except Exception: logging.warning('Не удалось задать меню команд для админа.', exc_info=True)
    _spawn(catalog_refresh_loop())
    _spawn(gift_loop(application.bot))

def main():
    init_db()
    if not BOT_TOKEN:
        logging.error('TELEGRAM_TOKEN не задан в .env!')
        return

    builder = Application.builder().token(BOT_TOKEN).post_init(post_init)
    for _name, _val in (('connect_timeout', 10), ('read_timeout', 30), ('write_timeout', 30), ('pool_timeout', 10)):
        _fn = getattr(builder, _name, None)   # Telegram сұрауларына timeout (PTB нұсқасында болса)
        if _fn: builder = _fn(_val)
    app = builder.build()
    app.add_error_handler(on_error)

    # Барлық хабарламаларды тежейтін тексеру (Maintenance)
    app.add_handler(TypeHandler(Update, subscription_gate), group=-2)
    app.add_handler(TypeHandler(Update, maintenance_gate), group=-1)

    # Командалар
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CommandHandler('help', help_cmd))
    app.add_handler(CommandHandler('catalog', catalog_cmd))
    app.add_handler(CommandHandler('profile', profile_cmd))
    app.add_handler(CommandHandler('balance', balance_cmd))
    app.add_handler(CommandHandler('keys', keys_cmd))
    app.add_handler(CommandHandler('transfer', transfer_cmd))
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(r'^/перевод(@\w+)?(\s|$)'), perevod_cmd))
    app.add_handler(CommandHandler('stars', stars_cmd))
    app.add_handler(CommandHandler('subs', subs_cmd))
    app.add_handler(PreCheckoutQueryHandler(pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CommandHandler('reset', reset_cmd))
    
    # Админ командалары
    app.add_handler(CommandHandler('maintenance', maintenance_cmd))
    app.add_handler(CommandHandler('allow', allow_cmd))
    app.add_handler(CommandHandler('disallow', disallow_cmd))
    app.add_handler(CommandHandler('allowed', allowed_cmd))
    app.add_handler(CommandHandler('resett', resett_cmd))
    app.add_handler(CommandHandler('pricecheck', pricecheck_cmd))
    app.add_handler(CommandHandler('pricenoni', pricenoni_cmd))
    app.add_handler(CommandHandler('gift', gift_cmd))
    app.add_handler(CommandHandler('vintagetest', vintagetest_cmd))
    app.add_handler(CommandHandler('tmtest', tmtest_cmd))
    app.add_handler(CommandHandler('testreview', testreview_cmd))
    app.add_handler(CommandHandler('fullinfo', fullinfo_cmd))
    app.add_handler(CommandHandler('ban', ban_cmd))
    app.add_handler(CommandHandler('unban', unban_cmd))
    app.add_handler(CommandHandler('setrole', setrole_cmd))
    app.add_handler(CommandHandler('resetkey', resetkey_cmd))
    app.add_handler(CommandHandler('setlimit', setlimit_cmd))

    # Медиа және мәтін өңдеушілер
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.PDF, receipt_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    
    # Батырмаларды өңдеу
    app.add_handler(CallbackQueryHandler(gift_claim, pattern=r'^gift:'))
    app.add_handler(CallbackQueryHandler(callback))

    logging.info('Бот запущен...')
    app.run_polling(drop_pending_updates=True)

if __name__ == '__main__':
    main()