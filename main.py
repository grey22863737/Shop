import asyncio
import base64
import io
import json
import logging
import os
import re
from datetime import datetime
from html import escape
from urllib.parse import quote, urlparse

import asyncpg
from aiohttp import web, ClientSession
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, InputFile

try:
    from curl_cffi.requests import AsyncSession as CffiSession
except Exception:
    CffiSession = None

# ==================== НАСТРОЙКИ ИЗ ENV ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "Gtey65").lstrip("@").lower()

WEBAPP_URL = (os.getenv("WEBAPP_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip()
PORT = int(os.getenv("PORT", "10000"))

PAYMENT_DETAILS = os.getenv("PAYMENT_DETAILS", "Перевод на карту: 2200 0000 0000 0000 (Сбербанк)")
REVIEWS_URL = os.getenv("REVIEWS_URL", "https://t.me/random_channel")
SUPPORT_URL = os.getenv("SUPPORT_URL", "https://t.me/support_username")
CONTACTS_URL = os.getenv("CONTACTS_URL", "https://t.me/Gtey65")
ETA_TEXT = os.getenv("ETA_TEXT", "7–14 дней")
ALBUMS_FILE = os.getenv("ALBUMS_FILE", "albums.txt")

YUPOO_FIXED_CNY = float(os.getenv("YUPOO_FIXED_CNY", "200"))

VISION_API_KEY = (
    os.getenv("VISION_API_KEY")
    or os.getenv("OPENAI_API_KEY")
    or os.getenv("OPENROUTER_API_KEY")
    or os.getenv("GEMINI_API_KEY")
    or ""
).strip()
VISION_BASE_URL = os.getenv("VISION_BASE_URL", "https://api.openai.com/v1").rstrip("/")
VISION_MODEL = os.getenv("VISION_MODEL", "gpt-4o-mini")

DEFAULT_ALBUMS_LINKS = [
    "https://vx798134596.x.yupoo.com/83234182?uid=1",
    "https://yolo66.x.yupoo.com/albums/",
    "https://huskyreps.x.yupoo.com/albums/",
    "https://dragonreps.x.yupoo.com/albums/",
    "https://mvt-shop01.x.yupoo.com/albums/",
    "https://swaggymade.x.yupoo.com/albums/",
    "https://angelking47.x.yupoo.com/albums/",
    "https://loganhere.x.yupoo.com/albums/",
]

DEFAULT_PHOTO_ID = os.getenv(
    "DEFAULT_PHOTO_ID",
    "AgACAgIAAxkBAAIEHWsj9329GUqMdb7OmZrGeQEuf5ZUAAIiLGsbEYAgSScXgeEwGRKpAQADAgADeAADPQQ"
).strip()
# =========================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("shop_bot")

bot = Bot(token=BOT_TOKEN, parse_mode=types.ParseMode.HTML)
dp = Dispatcher(bot, storage=MemoryStorage())

CATEGORIES = ["Куртки", "Кроссовки", "Кофты", "Футболки", "Джинсы", "Аксессуары"]
STATUSES = ["Новый", "В работе", "Отправлен", "Едет в ПВЗ", "Доставлен", "Отменён"]

pool: asyncpg.Pool = None
img_cache: dict = {}
sync_lock = asyncio.Lock()
MAX_YUPOO_PRODUCTS = 1000
LAST_DIAG = ""

FX = {"CNY": 1.0, "RUB": 11.9, "EUR": 0.128, "USD": 0.138}

DEMO_PRODUCTS = [
    ("Куртки", "Зимняя куртка Oversize", "Тёплая куртка на синтепоне, водоотталкивающая ткань, свободный крой.", 6490, "S,M,L,XL", "Чёрный,Хаки,Графит"),
    ("Куртки", "Пуховик Arctic Pro", "Утеплённый пуховик до -25°C, лёгкий и непродуваемый.", 11900, "M,L,XL,XXL", "Чёрный,Тёмно-синий"),
    ("Куртки", "Бомбер Tech Nylon", "Матовый нейлон, трикотажные манжеты, минималистичный крой.", 5490, "S,M,L,XL", "Чёрный,Олива"),
    ("Куртки", "Джинсовая куртка Vintage", "Плотный деним, классический воротник, аккуратные потёртости.", 4890, "S,M,L,XL", "Синий,Чёрный"),
    ("Куртки", "Ветровка Windbreaker", "Лёгкая ветрозащитная куртка с регулируемым капюшоном.", 3990, "S,M,L,XL", "Чёрный,Серый,Красный"),
    ("Куртки", "Кожаная куртка Biker", "Эко-кожа премиум-качества, металлическая фурнитура.", 8990, "M,L,XL", "Чёрный,Тёмно-коричневый"),
    ("Куртки", "Парка Winter Long", "Удлинённая парка с меховой отделкой капюшона.", 10490, "M,L,XL", "Хаки,Чёрный"),
    ("Кроссовки", "Nike Air Basic", "Универсальные кроссовки на каждый день, амортизация Air.", 7990, "40,41,42,43,44", "Белый,Чёрный"),
    ("Кроссовки", "New Balance 530", "Ретро-силуэт, дышащий верх, мягкая подошва.", 9290, "40,41,42,43,44,45", "Серебристый,Белый"),
    ("Кроссовки", "Adidas Samba OG", "Классика с замшевым мысом, низкий профиль.", 10990, "40,41,42,43,44", "Чёрный,Белый"),
    ("Кроссовки", "Puma Suede Classic", "Замшевые кеды, резиновая подошва, прочная посадка.", 6490, "40,41,42,43,44", "Чёрный,Синий"),
    ("Кроссовки", "Asics Gel-Kayano", "Беговые кроссовки с гелевой амортизацией.", 12490, "41,42,43,44,45", "Чёрный,Графит"),
    ("Кроссовки", "Runner Mesh Light", "Лёгкие сетчатые кроссовки для города и спорта.", 4490, "40,41,42,43,44", "Серый,Чёрный,Белый"),
    ("Кроссовки", "High Top Classic", "Высокие кеды на шнуровке, плотный канвас.", 5290, "40,41,42,43,44", "Чёрный,Красный"),
    ("Кофты", "Худи Fleece Premium", "Плотное худи 340 гр, мягкий флис внутри, глубокий капюшон.", 3490, "S,M,L,XL,XXL", "Серый,Чёрный,Бежевый"),
    ("Кофты", "Зипка Soft Cotton", "Худи на молнии из плотного хлопка, карманы-кенгуру.", 3290, "S,M,L,XL", "Чёрный,Тёмно-серый"),
    ("Кофты", "Свитшот Heavyweight", "Футер 400 гр, держит форму, минималистичный логотип.", 3890, "M,L,XL,XXL", "Чёрный,Кремовый"),
    ("Кофты", "Кардиган Oversize Knit", "Объёмная вязка, глубокие рукава, унисекс.", 4290, "S,M,L", "Графит,Бежевый"),
    ("Кофты", "Лонгслив Base Layer", "Базовый лонгслив для повседневной носки.", 2190, "S,M,L,XL", "Белый,Чёрный,Хаки"),
    ("Кофты", "Джемпер Wool Blend", "Мягкий джемпер с добавлением шерсти.", 4590, "M,L,XL", "Тёмно-синий,Серый"),
    ("Кофты", "Худи Zip Hoodie Black", "Чёрное худи на молнии с капюшоном и карманами.", 3690, "S,M,L,XL", "Чёрный,Красный"),
    ("Футболки", "Basic Tee Cotton", "100% хлопок, плотная посадка, универсальная база.", 1990, "S,M,L,XL", "Белый,Чёрный,Олива"),
    ("Футболки", "Oversize Tee Heavy 240g", "Плотный футер 240 гр, спущенное плечо.", 2490, "M,L,XL,XXL", "Чёрный,Графит,Белый"),
    ("Футболки", "Футболка Graphic Line", "Принт на груди, устойчивая печать.", 2290, "S,M,L,XL", "Чёрный,Белый"),
    ("Футболки", "Поло Pique Classic", "Пике-поло с аккуратным воротником.", 2790, "S,M,L,XL", "Чёрный,Белый,Тёмно-синий"),
    ("Футболки", "Лонгслив Striped", "Тонкая полоска, мягкий трикотаж.", 2690, "S,M,L,XL", "Чёрно-белый,Серый"),
    ("Футболки", "Футболка V-Neck Soft", "Лёгкая футболка с V-образным вырезом.", 1890, "S,M,L,XL", "Белый,Чёрный,Серый"),
    ("Футболки", "Тенниска Sport Dry", "Дышащая спортивная футболка, быстросохнущая ткань.", 2190, "S,M,L,XL", "Чёрный,Красный,Белый"),
    ("Джинсы", "Wide Leg Denim", "Широкие джинсы прямого кроя, высокая посадка.", 4290, "S,M,L,XL", "Синий,Чёрный"),
    ("Джинсы", "Straight Fit Classic", "Классические прямые джинсы на каждый день.", 3990, "S,M,L,XL,XXL", "Синий,Тёмно-синий"),
    ("Джинсы", "Slim Tapered Black", "Чёрные зауженные джинсы с эластаном.", 4190, "S,M,L,XL", "Чёрный"),
    ("Джинсы", "Cargo Jeans Utility", "Джинсы-карго с накладными карманами.", 4690, "M,L,XL", "Чёрный,Серый,Хаки"),
    ("Джинсы", "Mom Jeans High Waist", "Высокая талия, укороченный крой.", 3890, "S,M,L", "Голубой,Чёрный"),
    ("Джинсы", "Relaxed Fit Vintage Wash", "Свободный крой, винтажная варка.", 4490, "M,L,XL,XXL", "Синий,Серый"),
    ("Джинсы", "Чёрные джинсы Straight", "Плотный деним, классическая прямая посадка.", 4090, "S,M,L,XL", "Чёрный,Графит"),
    ("Аксессуары", "Кепка Classic Cap", "Регулируемый ремешок, плотный хлопок, вышивка.", 1290, "One Size", "Чёрный,Белый,Красный"),
    ("Аксессуары", "Бейсболка NY Style", "Классическая бейсболка с изогнутым козырьком.", 1490, "One Size", "Тёмно-синий,Чёрный"),
    ("Аксессуары", "Шапка Beanie Knit", "Тёплая вязаная шапка с отворотом.", 1190, "One Size", "Чёрный,Серый,Бордовый"),
    ("Аксессуары", "Шарф Cashmere Soft", "Мягкий шарф, приятный к телу.", 1890, "One Size", "Графит,Чёрный,Бежевый"),
    ("Аксессуары", "Рюкзак Urban 20L", "Городской рюкзак с отделением для ноутбука.", 3490, "One Size", "Чёрный,Серый"),
    ("Аксессуары", "Сумка Crossbody Sling", "Компактная сумка через плечо.", 2290, "One Size", "Чёрный,Хаки"),
    ("Аксессуары", "Носки (набор 3 пары)", "Плотные хлопковые носки, базовая расцветка.", 690, "One Size", "Чёрный,Белый,Серый"),
    ("Аксессуары", "Ремень Leather Classic", "Классический ремень с металлической пряжкой.", 1690, "One Size", "Чёрный,Коричневый"),
]

FALLBACK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600" viewBox="0 0 600 600">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="#1a0a0c"/><stop offset="100%" stop-color="#0a0a0c"/></linearGradient></defs>
<rect width="600" height="600" fill="url(#g)"/>
<circle cx="300" cy="260" r="95" fill="#e11d2e" opacity="0.14"/>
<text x="300" y="275" text-anchor="middle" fill="#e11d2e" font-family="Arial" font-size="44" font-weight="bold">SHOP</text>
</svg>"""


def webapp_full_url() -> str:
    if not WEBAPP_URL:
        return ""
    sep = "&" if "?" in WEBAPP_URL else "?"
    return f"{WEBAPP_URL}{sep}v=28"


def price_bundle(price_rub: int, price_cny: float = 0):
    if price_cny and price_cny > 0:
        cny = round(price_cny, 1)
        rub = int(round(cny * FX["RUB"]))
        eur = round(cny * FX["EUR"], 1)
        usd = round(cny * FX["USD"], 1)
    else:
        rub = int(price_rub)
        cny = round(rub / FX["RUB"], 1)
        eur = round(rub / (FX["RUB"] / FX["EUR"]), 1)
        usd = round(rub / (FX["RUB"] / FX["USD"]), 1)
    return {"price": rub, "price_rub": rub, "price_cny": cny, "price_eur": eur, "price_usd": usd}


async def fetch_fx_rates():
    global FX
    try:
        async with ClientSession() as session:
            async with session.get("https://open.er-api.com/v6/latest/CNY", timeout=10) as resp:
                data = await resp.json()
                r = data.get("rates") or {}
                if r.get("RUB") and r.get("EUR") and r.get("USD"):
                    FX = {"CNY": 1.0, "RUB": float(r["RUB"]), "EUR": float(r["EUR"]), "USD": float(r["USD"])}
    except Exception as e:
        log.warning(f"FX: {e}")


async def init_db():
    async with pool.acquire() as con:
        await con.execute("""
        CREATE TABLE IF NOT EXISTS users(user_id BIGINT PRIMARY KEY, username TEXT, first_name TEXT);
        CREATE TABLE IF NOT EXISTS products(
            id BIGSERIAL PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL,
            description TEXT NOT NULL, price INTEGER NOT NULL, photo_id TEXT,
            sizes TEXT NOT NULL, colors TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS cart_items(
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            size TEXT NOT NULL, color TEXT NOT NULL, selected INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS orders(
            id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(user_id),
            items TEXT NOT NULL, total INTEGER NOT NULL, full_name TEXT NOT NULL,
            phone TEXT NOT NULL, address TEXT NOT NULL, comment TEXT,
            receipt_file_id TEXT NOT NULL, receipt_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Новый', created_at TEXT NOT NULL
        );
        """)
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS photo_url TEXT;")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS price_cny DOUBLE PRECISION DEFAULT 0;")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'local';")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS album_id TEXT;")
        await con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_products_album_id ON products(album_id) WHERE album_id IS NOT NULL;")

        existing = {r["name"] for r in await con.fetch("SELECT name FROM products WHERE source='local' OR source IS NULL")}
        for item in DEMO_PRODUCTS:
            if item[1] not in existing:
                cny = round(item[3] / FX["RUB"], 1)
                await con.execute(
                    "INSERT INTO products(category,name,description,price,price_cny,sizes,colors,source) VALUES($1,$2,$3,$4,$5,$6,$7,'local')",
                    item[0], item[1], item[2], item[3], cny, item[4], item[5]
                )


def guess_category(title: str) -> str:
    t = (title or "").lower()
    if any(w in t for w in ["курт", "jacket", "пуховик", "парка", "бомбер", "ветров", "coat", "down", "moncler", "canada", "gilet"]):
        return "Куртки"
    if any(w in t for w in ["кросс", "sneaker", "shoe", "jordan", "dunk", "yeezy", "air max", "nb", "samba", "balenciaga", "mcqueen", "slide", "foam"]):
        return "Кроссовки"
    if any(w in t for w in ["джинс", "jeans", "denim", "pants", "брюк", "shorts", "cargo", "trouser"]):
        return "Джинсы"
    if any(w in t for w in ["футбол", "t-shirt", "tee", "shirt", "поло", "майк"]):
        return "Футболки"
    if any(w in t for w in ["кепк", "шапк", "шарф", "ремень", "сумк", "рюкзак", "нос", "аксесс", "cap", "hat", "bag", "belt", "wallet", "glasses"]):
        return "Аксессуары"
    return "Кофты"


def clean_urls(txt: str) -> str:
    if not txt:
        return ""
    return (
        txt.replace("\\/", "/")
           .replace("\\u002f", "/")
           .replace("\\u002F", "/")
           .replace("&amp;", "&")
    )


def normalize_img(u: str) -> str:
    if not u:
        return ""
    u = clean_urls(u.strip().strip('"\''))
    if "translate.goog" in u:
        u = re.sub(r"^https?://[^/]+", "https://photo.yupoo.com", u)
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("photo."):
        u = "https://" + u
    m = re.search(r"^(https?://photo\.yupoo\.com/[^\?\"'\s<>\\\)]+?\.(?:jpg|jpeg|png|webp))", u, re.I)
    if m:
        u = m.group(1)
    u = re.sub(r"/(?:small|square)\.(jpg|jpeg|png|webp)$", r"/medium.\1", u, flags=re.I)
    return u


def make_gt_url(url: str) -> str:
    try:
        p = urlparse(url)
        enc_host = "-".join(part.replace("-", "--") for part in p.netloc.split(".")) + ".translate.goog"
        q = p.query
        sep = "&" if q else ""
        return f"https://{enc_host}{p.path or '/'}{('?' + q) if q else ''}{sep}_x_tr_sl=auto&_x_tr_tl=en&_x_tr_hl=en"
    except Exception:
        return ""


def is_bad_page(txt: str) -> bool:
    if not txt or len(txt) < 200:
        return True
    low = txt.lower()
    bad = ("just a moment", "cf-challenge", "captcha", "access denied", "403 forbidden", "enable javascript")
    if any(b in low for b in bad) and "photo.yupoo" not in low and "photo-yupoo" not in low and "/albums/" not in low:
        return True
    return False


async def _http_get(url: str, headers: dict = None, timeout: int = 6) -> str:
    try:
        async with ClientSession(headers=headers or {}) as s:
            async with s.get(url, timeout=timeout, allow_redirects=True) as r:
                if r.status == 200:
                    return await r.text(errors="ignore")
    except Exception:
        pass
    return ""


async def fetch_text_parallel(url: str):
    m = re.search(r"https?://([a-zA-Z0-9\-]+)\.x\.yupoo\.com", url)
    store = m.group(1) if m else "unknown"
    referer = f"https://{store}.x.yupoo.com/" if store != "unknown" else "https://yupoo.com/"

    async def try_curl():
        if not CffiSession:
            return "nocffi", ""
        try:
            async with CffiSession() as s:
                r = await asyncio.wait_for(
                    s.get(url, headers={"Referer": referer, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}, impersonate="chrome", timeout=6),
                    timeout=7
                )
                return f"curl:{r.status_code}/{len(r.text)}", r.text if r.status_code == 200 else ""
        except Exception:
            return "curl:err", ""

    async def try_gt():
        gu = make_gt_url(url)
        if not gu:
            return "gt:bad", ""
        txt = await _http_get(gu, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}, timeout=7)
        return f"gt:{len(txt)}", txt

    async def try_jina():
        txt = await _http_get(f"https://r.jina.ai/{url}", headers={"Accept": "text/plain", "X-Return-Format": "markdown"}, timeout=8)
        return f"jina:{len(txt)}", txt

    async def try_ao():
        txt = await _http_get(f"https://api.allorigins.win/raw?url={quote(url, safe='')}", timeout=6)
        return f"ao:{len(txt)}", txt

    async def try_ct():
        txt = await _http_get(f"https://api.codetabs.com/v1/proxy?quest={quote(url, safe='')}", timeout=6)
        return f"ct:{len(txt)}", txt

    def valid(txt):
        t = clean_urls(txt)
        return bool(t and not is_bad_page(t) and ("/albums/" in t or "photo.yupoo" in t or "photo-yupoo" in t or "album__main" in t or "translate.goog" in t or "IMG_" in t))

    tasks = [asyncio.create_task(x()) for x in (try_curl, try_gt, try_ao, try_ct, try_jina)]
    diags = []
    found = ("", "")
    try:
        for fut in asyncio.as_completed(tasks, timeout=9):
            name, txt = await fut
            diags.append(name)
            if valid(txt) and not found[0]:
                found = (txt, name)
                break
    except Exception:
        pass
    finally:
        for t in tasks:
            if not t.done():
                t.cancel()
    return found[0], found[1], ",".join(diags)


async def vision_name_photo(img_url: str, fallback: str, store: str) -> str:
    if not VISION_API_KEY or not img_url:
        return fallback
    try:
        payload = {
            "model": VISION_MODEL,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "Определи товар на фото для магазина одежды/обуви/аксессуаров. Ответь ТОЛЬКО коротким названием на русском языке: бренд (если виден) + тип вещи + цвет/модель. Максимум 6 слов, без кавычек и точки."
                        },
                        {"type": "image_url", "image_url": {"url": img_url}},
                    ],
                }
            ],
            "max_tokens": 30,
        }
        headers = {"Authorization": f"Bearer {VISION_API_KEY}", "Content-Type": "application/json"}
        async with ClientSession() as session:
            async with session.post(f"{VISION_BASE_URL}/chat/completions", json=payload, headers=headers, timeout=25) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    txt = data["choices"][0]["message"]["content"].strip()
                    txt = re.sub(r'["«»\.]+', '', txt).strip()
                    if txt and len(txt) > 2:
                        return txt[:120]
    except Exception as e:
        log.warning(f"vision_name_photo: {e}")
    return fallback


def extract_all_album_photos(html: str, store: str):
    html = clean_urls(html)
    imgs = re.findall(r'(?:https?:)?//(?:photo\.yupoo\.com|photo-yupoo-com\.translate\.goog)/[^\s"\'<>\\\)]+', html, re.I)
    norm, seen = [], set()
    for i in imgs:
        ni = normalize_img(i)
        if ni and ni not in seen and "/thumb" not in ni:
            seen.add(ni)
            norm.append(ni)
    return norm


def parse_cards(text: str, store: str):
    text = clean_urls(text)
    items = []
    seen = set()

    blocks = re.findall(r'<a[^>]+album__main[^>]*>.*?</a>', text, re.DOTALL | re.IGNORECASE)
    for b in blocks:
        hm = re.search(r'href=["\']([^"\']+)["\']', b, re.IGNORECASE)
        if not hm:
            continue
        idm = re.search(r'/albums/(\d+)|/(\d+)\?', hm.group(1))
        if not idm:
            continue
        aid = idm.group(1) or idm.group(2)
        if aid in seen:
            continue
        tm = re.search(r'title=["\']([^"\']+)["\']', b, re.IGNORECASE) or re.search(r'alt=["\']([^"\']+)["\']', b, re.IGNORECASE)
        title = re.sub(r"<[^>]+>", "", tm.group(1)).strip() if tm else ""
        im = re.search(r'(?:data-src|data-origin-src|src)=["\']([^"\']*(?:photo\.yupoo\.com|photo-yupoo-com)[^"\']+)["\']', b, re.IGNORECASE)
        img = normalize_img(im.group(1)) if im else ""
        seen.add(aid)
        items.append({"album_id": aid, "name": title, "photo_url": img})

    if items:
        return items

    album_matches = list(re.finditer(r'(?:/albums/|translate\.goog/albums/|x\.yupoo\.com/)(\d{5,})', text))
    img_matches = list(re.finditer(r'(?:https?:)?//(?:photo\.yupoo\.com|photo-yupoo-com\.translate\.goog)/[^\s\)"\']+\.(?:jpg|jpeg|png|webp)', text, re.IGNORECASE))

    for am in album_matches:
        aid = am.group(1)
        if aid in seen:
            continue
        pos = am.start()
        best_img = ""
        best_dist = 10**9
        for im in img_matches:
            dist = abs(im.start() - pos)
            if dist < best_dist and dist < 1200:
                best_dist = dist
                best_img = normalize_img(im.group(0))

        win = text[max(0, pos - 500):min(len(text), pos + 500)]
        title = ""
        tm = re.search(r'title=["\']([^"\']{2,180})["\']', win, re.IGNORECASE) or re.search(r'alt=["\']([^"\']{2,180})["\']', win, re.IGNORECASE)
        if tm:
            title = tm.group(1)
        else:
            for t in re.findall(r'\[([^\]!][^\]]{2,180})\]\([^)]+\)', win):
                if "photo" not in t.lower() and "album" not in t.lower():
                    title = t
                    break
        title = re.sub(r"<[^>]+>", "", title).strip()
        if not title or title.lower() in ("image", "photo", "yupoo"):
            title = f"Товар {store} 200¥ #{aid}"
        seen.add(aid)
        items.append({"album_id": aid, "name": title[:200], "photo_url": best_img})

    return items


def extract_album_page_info(html: str, aid: str, store: str):
    html = clean_urls(html)
    title = ""
    tm = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    if tm:
        title = re.sub(r"<[^>]+>", "", tm.group(1)).strip()
    title = re.sub(r"\s*\|\s*.*yupoo.*$", "", title, flags=re.IGNORECASE).strip()
    if not title or title.lower() in ("yupoo", "album", "albums") or title.upper().startswith("IMG_"):
        title = f"Товар {store} 200¥ #{aid}"

    img_url = ""
    og = (
        re.search(r'(?:property|name)=["\']og:image["\'][^>]*content=["\']([^"\']+)', html, re.I)
        or re.search(r'content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']og:image["\']', html, re.I)
    )
    if og:
        img_url = normalize_img(og.group(1))
    if not img_url:
        imgs = extract_all_album_photos(html, store)
        if imgs:
            img_url = imgs[0]
    return title, img_url


def load_album_links() -> list[str]:
    if os.path.exists(ALBUMS_FILE):
        with open(ALBUMS_FILE, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
        if lines:
            return lines
    return list(DEFAULT_ALBUMS_LINKS)


async def insert_yupoo_product(store: str, aid: str, title: str, img_url: str, forced_cat=None, auto_vision=True) -> bool:
    key = f"{store}:{aid}"
    cny = YUPOO_FIXED_CNY
    rub = int(round(cny * FX["RUB"]))

    clean_title = (title or "").strip()
    if auto_vision and (not clean_title or clean_title.upper().startswith("IMG_") or "Товар" in clean_title):
        clean_title = await vision_name_photo(img_url, clean_title or f"Товар Yupoo 200¥ #{aid}", store)

    cat = forced_cat or guess_category(clean_title)
    sizes = "40,41,42,43,44,45" if cat == "Кроссовки" else "S,M,L,XL,XXL"
    colors = "Чёрный,Белый,Серый,Бежевый,Синий,Хаки"
    try:
        async with pool.acquire() as con:
            res = await con.execute(
                """INSERT INTO products(category,name,description,price,price_cny,photo_url,sizes,colors,source,album_id)
                   VALUES($1,$2,$3,$4,$5,$6,$7,$8,'yupoo',$9)
                   ON CONFLICT (album_id) DO NOTHING""",
                cat, (clean_title or f"Товар 200¥ #{aid}")[:250], "",
                rub, cny, img_url or "", sizes, colors, key
            )
        return "INSERT 0 1" in res
    except Exception as e:
        log.warning(f"DB insert error {key}: {e}")
        return False


async def sync_albums_from_file(limit_per_run=150):
    global LAST_DIAG
    if sync_lock.locked():
        LAST_DIAG = "идёт синхронизация"
        return 0
    async with sync_lock:
        lines = load_album_links()
        if not lines:
            LAST_DIAG = "нет ссылок"
            return 0

        async with pool.acquire() as con:
            existing = {r["album_id"] for r in await con.fetch("SELECT album_id FROM products WHERE album_id IS NOT NULL")}

        if len(existing) >= MAX_YUPOO_PRODUCTS:
            LAST_DIAG = f"лимит {MAX_YUPOO_PRODUCTS}"
            return 0

        added = 0
        diags = []

        for raw in lines:
            if len(existing) + added >= MAX_YUPOO_PRODUCTS or added >= limit_per_run:
                break
            parts = [p.strip() for p in raw.split("|")]
            url = parts[0]
            forced_cat = parts[1] if len(parts) > 1 and parts[1] in CATEGORIES else None

            # 1) Прямая ссылка на альбом
            m_album = re.search(r"([a-zA-Z0-9\-]+)\.x\.yupoo\.com/(?:albums/)?(\d+)", url)
            if m_album:
                sub, aid = m_album.group(1), m_album.group(2)
                html, src, d = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/{aid}?uid=1")
                if not html:
                    html, src, d = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/albums/{aid}")
                diags.append(f"{sub}/{aid}:{d}")
                if not html:
                    continue
                title, img_url = extract_album_page_info(html, aid, sub)
                photos = extract_all_album_photos(html, sub)
                if not img_url and photos:
                    img_url = photos[0]
                key = f"{sub}:{aid}"
                if key in existing:
                    continue
                if await insert_yupoo_product(sub, aid, title, img_url, forced_cat, auto_vision=True):
                    added += 1
                    existing.add(key)
                continue

            # 2) Магазин
            m_store = re.search(r"https?://([a-zA-Z0-9\-]+)\.x\.yupoo\.com", url)
            if m_store:
                sub = m_store.group(1)
                for page in range(1, 15):
                    if len(existing) + added >= limit_per_run or len(existing) + added >= MAX_YUPOO_PRODUCTS:
                        break
                    page_url = f"https://{sub}.x.yupoo.com/albums?page={page}" if page > 1 else f"https://{sub}.x.yupoo.com/albums/"
                    html, src, d = await fetch_text_parallel(page_url)
                    if not html and page == 1:
                        html, src, d = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/")
                    if page == 1:
                        diags.append(f"{sub}:{d}")
                    if not html:
                        break
                    cards = parse_cards(html, sub)
                    if not cards:
                        break
                    added_on_page = 0
                    for c in cards:
                        if len(existing) + added >= limit_per_run or len(existing) + added >= MAX_YUPOO_PRODUCTS:
                            break
                        aid = c["album_id"]
                        key = f"{sub}:{aid}"
                        if key in existing:
                            continue
                        title = c["name"]
                        img_url = c["photo_url"]
                        if not img_url:
                            h2, _, _ = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/albums/{aid}")
                            if not h2:
                                h2, _, _ = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/{aid}?uid=1")
                            if h2:
                                t2, i2 = extract_album_page_info(h2, aid, sub)
                                title = title or t2
                                img_url = img_url or i2
                                if not img_url:
                                    photos = extract_all_album_photos(h2, sub)
                                    if photos:
                                        img_url = photos[0]
                        clean_t = title if title and not title.upper().startswith("IMG_") and "Товар" not in title else ""
                        if img_url and not clean_t:
                            clean_t = await vision_name_photo(img_url, title or f"Товар {sub} 200¥ #{aid}", sub)
                        if await insert_yupoo_product(sub, aid, clean_t or title, img_url, None, auto_vision=False):
                            added += 1
                            existing.add(key)
                            added_on_page += 1
                    if added_on_page == 0 and page >= 2:
                        break

        LAST_DIAG = " | ".join(diags[:4]) or "ok"
        log.info(f"Yupoo sync: +{added}, {LAST_DIAG}")
        return added


async def save_user(user: types.User):
    async with pool.acquire() as con:
        await con.execute(
            "INSERT INTO users(user_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name",
            user.id, user.username or "", user.first_name or ""
        )


def is_admin(user: types.User) -> bool:
    if ADMIN_ID and user.id == ADMIN_ID:
        return True
    uname = (user.username or "").lstrip("@").lower()
    return bool(ADMIN_USERNAME and uname == ADMIN_USERNAME)


def money(amount) -> str:
    return f"{int(amount):,}".replace(",", " ") + " ₽"


def main_kb(user: types.User):
    rows = []
    full_url = webapp_full_url()
    if full_url.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🛍 Открыть магазин", web_app=WebAppInfo(url=full_url))])
    rows.append([
        InlineKeyboardButton(text="⭐ Отзывы", url=REVIEWS_URL),
        InlineKeyboardButton(text="🆘 Техподдержка", url=SUPPORT_URL),
    ])
    if is_admin(user):
        rows.append([
            InlineKeyboardButton(text="📦 Заказы", callback_data="admin_orders"),
            InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add"),
        ])
        rows.append([
            InlineKeyboardButton(text="🔄 Синхр. альбомы", callback_data="sync_albums"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_status_kb(order_id: int, current_status: str):
    btns = []
    for i, s in enumerate(STATUSES):
        prefix = "● " if s == current_status else ""
        btns.append(InlineKeyboardButton(text=f"{prefix}{s}", callback_data=f"status:{order_id}:{i}"))
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([InlineKeyboardButton(text="🔄 Обновить карточку", callback_data=f"order:{order_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_order_text(row, items):
    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in items]
    return (
        f"📦 <b>Заказ #{row['id']}</b>\nДата: {row['created_at']}\nСтатус: <b>{escape(row['status'])}</b>\n"
        f"ФИО: {escape(row['full_name'])}\nТелефон: {escape(row['phone'])}\nАдрес: {escape(row['address'])}\n"
        f"Комментарий: {escape(row['comment'] or '—')}\nСрок доставки: {ETA_TEXT}\n\n"
        + "\n".join(lines) + f"\n\n<b>Итого: {money(row['total'])}</b>"
    )


class AddProduct(StatesGroup):
    details = State()
    photo = State()


class AdminFindOrder(StatesGroup):
    order_id = State()


async def process_yupoo_message(message: types.Message):
    text = message.text or ""
    url = ""
    if message.web_page and message.web_page.url:
        url = message.web_page.url
    elif message.entities:
        for ent in message.entities:
            if ent.type in ("url", "text_link"):
                url = ent.url or text[ent.offset:ent.offset + ent.length]
                break
    if "yupoo.com" not in url or not is_admin(message.from_user):
        return False

    title = ""
    img = ""
    if message.web_page:
        title = message.web_page.title or ""
        if message.web_page.photo:
            img = message.web_page.photo.url
        elif message.web_page.thumbnail:
            img = message.web_page.thumbnail.url

    m_sub = re.search(r"https?://([a-zA-Z0-9\-]+)\.x\.yupoo\.com", url)
    sub = m_sub.group(1) if m_sub else "tg"
    m_aid = re.search(r"(\d{5,})", url)
    aid = m_aid.group(1) if m_aid else str(abs(hash(url)) % 10**9)

    if not img:
        html, _, _ = await fetch_text_parallel(url)
        if html:
            photos = extract_all_album_photos(html, sub)
            t2, i2 = extract_album_page_info(html, aid, sub)
            title = title or t2
            img = img or i2 or (photos[0] if photos else "")

    clean_t = title if title and "IMG_" not in title.upper() and "Catalog" not in title else ""
    if img:
        if not clean_t:
            clean_t = await vision_name_photo(normalize_img(img), clean_t or f"Товар Yupoo 200¥ #{aid}", sub)
        ok = await insert_yupoo_product(sub, aid, clean_t, normalize_img(img), None, auto_vision=False)
        await message.reply(f"✅ Добавлен товар (200¥): <b>{escape((clean_t or 'Товар')[:80])}</b>" if ok else "⚠️ Товар уже есть в базе.")
    else:
        ok = await insert_yupoo_product(sub, aid, clean_t or title or f"Товар Yupoo 200¥ #{aid}", "", None, auto_vision=False)
        await message.reply("✅ Добавлен товар (200¥) с заглушкой фото." if ok else "⚠️ Уже в базе.")
    return True


@dp.message_handler(commands=["start"], state="*")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.finish()
    await save_user(message.from_user)
    await message.answer("Добро пожаловать в SHOP.", reply_markup=main_kb(message.from_user))


@dp.message_handler(commands=["id"])
async def cmd_id(message: types.Message):
    await message.answer(f"Ваш ID: <code>{message.from_user.id}</code>")


@dp.message_handler(commands=["sync_albums"])
async def cmd_sync_albums(message: types.Message):
    if not is_admin(message.from_user):
        return
    await message.answer("⏳ Синхронизирую Yupoo (200¥)...")
    total_added = 0
    for _ in range(8):
        added = await sync_albums_from_file(limit_per_run=150)
        total_added += added
        if added == 0:
            break
    await message.answer(f"✅ Готово. Добавлено: <b>{total_added}</b>\nДиагностика: <code>{escape(LAST_DIAG[:300])}</code>")


@dp.callback_query_handler(lambda c: c.data == "sync_albums")
async def cb_sync_albums(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    await call.answer("Запускаю...")
    total_added = 0
    for _ in range(8):
        added = await sync_albums_from_file(limit_per_run=150)
        total_added += added
        if added == 0:
            break
    await call.message.answer(f"✅ Yupoo: добавлено <b>{total_added}</b>\nДиагностика: <code>{escape(LAST_DIAG[:300])}</code>")


@dp.message_handler(commands=["cancel"], state="*")
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.finish()
    await message.answer("Отменено.", reply_markup=main_kb(message.from_user))


@dp.callback_query_handler(lambda c: c.data == "home", state="*")
async def cb_home(call: types.CallbackQuery, state: FSMContext):
    await state.finish()
    await call.answer()
    await call.message.answer("Меню:", reply_markup=main_kb(call.from_user))


@dp.message_handler(content_types=types.ContentType.DOCUMENT)
async def admin_import_file(message: types.Message):
    if not is_admin(message.from_user):
        return
    fname = (message.document.file_name or "").lower()
    if not fname.endswith((".json", ".txt", ".html", ".htm")):
        await message.reply("Поддерживаются файлы .html (страница Yupoo), .json, .txt")
        return
    await message.answer("⏳ Читаю файл...")
    file = await bot.get_file(message.document.file_id)
    content = await bot.download_file(file.file_path)
    raw = content.read().decode("utf-8", errors="ignore")
    added = 0

    async with pool.acquire() as con:
        existing = {r["album_id"] for r in await con.fetch("SELECT album_id FROM products WHERE album_id IS NOT NULL")}

    if fname.endswith((".html", ".htm")):
        photos = extract_all_album_photos(raw, "html")
        for idx, p_url in enumerate(photos[:1000]):
            key = f"html:{abs(hash(p_url)) % 10**10}"
            if key in existing:
                continue
            title = await vision_name_photo(p_url, f"Товар Yupoo 200¥ #{idx+1}", "html")
            if await insert_yupoo_product("html", key.split(":")[-1], title, p_url, None, auto_vision=False):
                added += 1

    if added == 0 and fname.endswith(".json"):
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                for i, it in enumerate(data[:1000]):
                    if not isinstance(it, dict):
                        continue
                    img = normalize_img(str(it.get("photo_url") or it.get("img") or ""))
                    name = str(it.get("name") or f"Товар Yupoo 200¥ #{i+1}")[:250]
                    if not it.get("name") and img:
                        name = await vision_name_photo(img, name, "json")
                    cat = it.get("category") if it.get("category") in CATEGORIES else guess_category(name)
                    cny = YUPOO_FIXED_CNY
                    rub = int(round(cny * FX["RUB"]))
                    sizes = str(it.get("sizes") or ("40,41,42,43,44,45" if cat == "Кроссовки" else "S,M,L,XL,XXL"))
                    colors = str(it.get("colors") or "Чёрный,Белый,Серый")
                    key = str(it.get("album_id") or f"json:{i}:{abs(hash(img or name))%10**8}")
                    if key in existing:
                        continue
                    async with pool.acquire() as con:
                        res = await con.execute(
                            """INSERT INTO products(category,name,description,price,price_cny,photo_url,sizes,colors,source,album_id)
                               VALUES($1,$2,$3,$4,$5,$6,$7,$8,'yupoo',$9)
                               ON CONFLICT (album_id) DO NOTHING""",
                            cat, name, "", rub, cny, img, sizes, colors, key
                        )
                    if "INSERT 0 1" in res:
                        added += 1
        except Exception as e:
            log.warning(f"JSON import error: {e}")

    if added == 0 and fname.endswith(".txt"):
        for i, line in enumerate(raw.splitlines()):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = [x.strip() for x in line.split("|")]
            img = normalize_img(parts[0]) if ("photo.yupoo" in parts[0] or any(parts[0].endswith(ext) for ext in (".jpg",".jpeg",".png",".webp"))) else ""
            if not img:
                continue
            name = parts[1] if len(parts) > 1 and parts[1] else await vision_name_photo(img, f"Товар Yupoo 200¥ #{i+1}", "txt")
            key = f"txt:{abs(hash(img))%10**10}"
            if key in existing:
                continue
            if await insert_yupoo_product("txt", key.split(":")[-1], name, img, None, auto_vision=False):
                added += 1

    await message.answer(f"✅ Импорт завершён. Добавлено: <b>{added}</b> (цена: {YUPOO_FIXED_CNY:g}¥)")


async def send_admin_orders_menu(message: types.Message):
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,total,status,full_name FROM orders ORDER BY id DESC LIMIT 8")
    if not rows:
        await message.answer("Заказов пока нет.")
        return
    btns = [[InlineKeyboardButton(text=f"#{r['id']} · {money(r['total'])} · {r['status']} — {r['full_name'][:18]}", callback_data=f"order:{r['id']}")] for r in rows]
    btns.append([InlineKeyboardButton(text="🔎 Ввести номер заказа", callback_data="admin_find_order")])
    btns.append([InlineKeyboardButton(text="🔄 Обновить список", callback_data="admin_orders")])
    await message.answer("📦 <b>Последние заказы</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=btns))


@dp.message_handler(commands=["orders"])
async def cmd_orders(message: types.Message):
    if is_admin(message.from_user):
        await send_admin_orders_menu(message)


@dp.callback_query_handler(lambda c: c.data == "admin_orders")
async def cb_admin_orders(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    await call.answer()
    await send_admin_orders_menu(call.message)


@dp.callback_query_handler(lambda c: c.data == "admin_find_order")
async def cb_admin_find_order(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        return
    await state.set_state(AdminFindOrder.order_id)
    await call.answer()
    await call.message.answer("Введите номер заказа:")


@dp.message_handler(state=AdminFindOrder.order_id)
async def step_find_order(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    if await process_yupoo_message(message):
        await state.finish()
        return
    text = (message.text or "").strip().lstrip("#")
    if not text.isdigit():
        await message.answer("Нужно число.")
        return
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", int(text))
    if not row:
        await message.answer("Не найден.")
        return
    await state.finish()
    await send_order_card(message.chat.id, row)


async def send_order_card(chat_id: int, row):
    items = json.loads(row["items"])
    text = format_order_text(row, items)
    kb = order_status_kb(row["id"], row["status"])
    if row["receipt_file_id"]:
        try:
            if row["receipt_type"] == "photo":
                await bot.send_photo(chat_id, row["receipt_file_id"], caption=text, reply_markup=kb)
            else:
                await bot.send_document(chat_id, row["receipt_file_id"], caption=text, reply_markup=kb)
            return
        except Exception:
            pass
    await bot.send_message(chat_id, text, reply_markup=kb)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("order:"))
async def cb_order_detail(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        return
    oid = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    await call.answer()
    if row:
        await send_order_card(call.from_user.id, row)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("status:"))
async def cb_change_status(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        return
    _, oid_txt, idx_txt = call.data.split(":")
    oid, idx = int(oid_txt), int(idx_txt)
    if not 0 <= idx < len(STATUSES):
        return
    status = STATUSES[idx]
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
        if not row:
            return
        await con.execute("UPDATE orders SET status=$1 WHERE id=$2", status, oid)
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    await call.answer(f"Статус: {status}")
    text = format_order_text(row, json.loads(row["items"]))
    kb = order_status_kb(oid, status)
    try:
        if call.message.caption is not None:
            await call.message.edit_caption(caption=text, reply_markup=kb)
        else:
            await call.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass
    try:
        await bot.send_message(row["user_id"], f"🔔 Заказ #{oid}: статус изменён на <b>{status}</b>.")
    except Exception:
        pass


@dp.callback_query_handler(lambda c: c.data == "admin_add")
async def cb_admin_add(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        return
    await state.set_state(AddProduct.details)
    await call.answer()
    await call.message.answer("Отправьте: <code>Категория | Название | Описание | Цена ₽ | Размеры | Цвета</code>")


@dp.message_handler(state=AddProduct.details)
async def step_add_details(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    if await process_yupoo_message(message):
        await state.finish()
        return
    parts = [x.strip() for x in (message.text or "").split("|")]
    if len(parts) != 6:
        await message.answer("Нужно ровно 6 полей через |.")
        return
    category, name, desc, price, sizes, colors = parts
    if category not in CATEGORIES or not price.isdigit() or int(price) <= 0:
        await message.answer("Проверьте категорию и цену.")
        return
    await state.update_data(category=category, name=name, description=desc, price=int(price), sizes=sizes, colors=colors)
    await state.set_state(AddProduct.photo)
    await message.answer("Отправьте фото или /skipphoto.")


@dp.message_handler(commands=["skipphoto"], state=AddProduct.photo)
async def step_skip_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, None)


@dp.message_handler(state=AddProduct.photo, content_types=types.ContentType.PHOTO)
async def step_product_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, message.photo[-1].file_id)


async def save_new_product(message: types.Message, state: FSMContext, photo_id):
    data = await state.get_data()
    cny = round(data["price"] / FX["RUB"], 1)
    async with pool.acquire() as con:
        pid = await con.fetchval(
            "INSERT INTO products(category,name,description,price,price_cny,photo_id,sizes,colors,source) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'local') RETURNING id",
            data["category"], data["name"], data["description"], data["price"], cny, photo_id, data["sizes"], data["colors"]
        )
    await state.finish()
    await message.answer(f"✅ Товар добавлен (ID: {pid})")


@dp.message_handler(content_types=types.ContentType.TEXT, state="*")
async def handle_yupoo_links(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state:
        return
    await process_yupoo_message(message)


# ==================== MINI APP HTML ====================
MINI_APP_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>SHOP</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root { --bg:#0b0b0e; --surface:#141418; --surface-2:#1c1c22; --border:#272730; --text:#f5f5f7; --muted:#8e8e98; --red:#e11d2e; --red-soft:rgba(225,29,46,0.14); }
  * { box-sizing:border-box; margin:0; padding:0; -webkit-tap-highlight-color:transparent; }
  body { background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; padding-bottom:30px; min-height:100vh; }
  button,input,textarea { font-family:inherit; }
  .top { position:sticky; top:0; z-index:30; background:rgba(11,11,14,0.94); backdrop-filter:blur(14px); border-bottom:1px solid var(--border); padding:10px 14px; display:flex; align-items:center; justify-content:space-between; height:56px; }
  .top-left { display:flex; align-items:center; gap:12px; }
  .burger { width:38px; height:38px; border-radius:10px; border:1px solid var(--border); background:var(--surface); display:flex; flex-direction:column; align-items:center; justify-content:center; gap:4px; cursor:pointer; }
  .burger span { display:block; width:17px; height:2px; border-radius:2px; background:#e6e6eb; }
  .brand { font-weight:800; letter-spacing:2px; font-size:17px; }
  .brand span { color:var(--red); }
  .cart-btn { background:var(--red); border:none; color:#fff; font-weight:700; padding:8px 12px; border-radius:10px; font-size:13px; cursor:pointer; display:flex; align-items:center; gap:7px; }
  .cart-count { background:#000; color:#fff; font-size:11px; font-weight:800; min-width:19px; height:19px; border-radius:999px; display:inline-flex; align-items:center; justify-content:center; padding:0 5px; }
  .drawer-overlay { position:fixed; inset:0; background:rgba(0,0,0,0.65); z-index:70; opacity:0; pointer-events:none; transition:opacity .2s; }
  .drawer-overlay.open { opacity:1; pointer-events:auto; }
  .drawer { position:fixed; top:0; left:0; bottom:0; width:80%; max-width:320px; background:#121216; border-right:1px solid var(--border); z-index:80; transform:translateX(-100%); transition:transform .22s; display:flex; flex-direction:column; }
  .drawer.open { transform:translateX(0); }
  .drawer-head { padding:18px 16px 14px; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; }
  .drawer-brand { font-weight:800; letter-spacing:1.8px; font-size:17px; }
  .drawer-brand span { color:var(--red); }
  .drawer-close { background:var(--surface-2); border:1px solid var(--border); color:var(--muted); width:30px; height:30px; border-radius:8px; cursor:pointer; }
  .drawer-menu { padding:10px; display:flex; flex-direction:column; gap:4px; }
  .drawer-item { display:flex; align-items:center; gap:12px; width:100%; background:transparent; border:none; color:var(--text); padding:12px; border-radius:11px; font-size:14.5px; font-weight:600; text-align:left; cursor:pointer; }
  .drawer-badge { margin-left:auto; background:var(--red); color:#fff; font-size:11px; font-weight:800; padding:2px 7px; border-radius:99px; }
  .view { display:none; padding:14px 14px 30px; max-width:720px; margin:0 auto; }
  .view.active { display:block; }
  .cats { display:flex; gap:8px; overflow-x:auto; padding:2px 0 12px; scrollbar-width:none; }
  .cats::-webkit-scrollbar { display:none; }
  .cat-pill { white-space:nowrap; background:var(--surface); color:var(--muted); border:1px solid var(--border); padding:8px 14px; border-radius:999px; font-size:13px; font-weight:600; cursor:pointer; }
  .cat-pill.active { background:var(--red); color:#fff; border-color:var(--red); }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:16px; overflow:hidden; display:flex; flex-direction:column; cursor:pointer; }
  .card-img-wrap { position:relative; width:100%; aspect-ratio:1/1.08; background:#17171c; overflow:hidden; }
  .card-img { width:100%; height:100%; object-fit:cover; display:block; }
  .card-cat { position:absolute; left:8px; top:8px; background:rgba(0,0,0,0.68); color:#ddd; font-size:10px; font-weight:700; text-transform:uppercase; padding:4px 7px; border-radius:6px; }
  .card-body { padding:10px 11px 12px; display:flex; flex-direction:column; gap:6px; flex:1; }
  .card-title { font-size:13.5px; font-weight:650; line-height:1.3; }
  .card-foot { display:flex; align-items:center; justify-content:space-between; margin-top:auto; }
  .card-price { font-size:14.5px; font-weight:800; }
  .card-alt { font-size:11px; color:var(--muted); margin-top:2px; }
  .sheet-bg { position:fixed; inset:0; background:rgba(0,0,0,0.78); display:none; align-items:flex-end; z-index:60; }
  .sheet-bg.open { display:flex; }
  .sheet { background:var(--surface); width:100%; max-width:720px; margin:0 auto; max-height:92vh; overflow-y:auto; border-radius:22px 22px 0 0; border-top:1px solid var(--border); padding:14px 16px 22px; display:flex; flex-direction:column; gap:13px; }
  .sheet-handle { width:40px; height:4px; border-radius:99px; background:#3a3a44; margin:0 auto 2px; }
  .sheet-img { width:100%; height:240px; object-fit:cover; border-radius:14px; background:#1b1b20; }
  .sheet-title { font-size:19px; font-weight:750; }
  .sheet-desc { color:var(--muted); font-size:13.5px; line-height:1.45; }
  .price-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
  .price-box { background:var(--surface-2); border:1px solid var(--border); border-radius:10px; padding:8px 10px; font-size:13px; font-weight:700; text-align:center; }
  .price-box small { display:block; font-size:10px; color:var(--muted); font-weight:600; margin-bottom:2px; }
  .label { font-size:11.5px; font-weight:700; color:var(--muted); text-transform:uppercase; margin-bottom:7px; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; }
  .chip { padding:8px 14px; border-radius:10px; border:1px solid var(--border); background:var(--surface-2); color:var(--text); font-size:13.5px; font-weight:600; cursor:pointer; }
  .chip.active { background:var(--red); border-color:var(--red); color:#fff; }
  .btn-primary { width:100%; padding:14px; border-radius:13px; border:none; background:var(--red); color:#fff; font-size:15px; font-weight:750; cursor:pointer; }
  .btn-primary:disabled { opacity:.55; }
  .btn-ghost { background:var(--surface-2); border:1px solid var(--border); color:var(--text); padding:10px 13px; border-radius:11px; font-weight:600; font-size:13px; cursor:pointer; }
  .view-head { display:flex; align-items:center; justify-content:space-between; margin-bottom:14px; }
  .view-title { font-size:20px; font-weight:800; }
  .cart-row { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:10px; display:flex; gap:11px; align-items:center; margin-bottom:10px; }
  .cart-thumb { width:66px; height:74px; border-radius:10px; object-fit:cover; background:#1b1b20; flex-shrink:0; }
  .cart-mid { flex:1; min-width:0; }
  .cart-name { font-size:14px; font-weight:650; }
  .cart-meta { font-size:12px; color:var(--muted); }
  .cart-price { font-size:14px; font-weight:750; margin-top:5px; }
  .cart-controls { display:flex; flex-direction:column; align-items:flex-end; gap:8px; }
  .check { width:22px; height:22px; accent-color:var(--red); }
  .del-x { background:transparent; border:1px solid var(--border); color:var(--muted); width:28px; height:28px; border-radius:8px; cursor:pointer; }
  .summary-card { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:14px; margin:14px 0; }
  .summary-line { display:flex; justify-content:space-between; gap:10px; font-size:13.5px; margin-bottom:7px; }
  .summary-total { display:flex; justify-content:space-between; font-size:17px; font-weight:800; padding-top:9px; border-top:1px solid var(--border); }
  .eta-line { margin-top:10px; padding-top:10px; border-top:1px dashed var(--border); font-size:12.5px; color:var(--muted); }
  .steps { display:flex; gap:8px; margin-bottom:16px; }
  .step-pill { flex:1; padding:9px; border-radius:10px; background:var(--surface); border:1px solid var(--border); font-size:12.5px; font-weight:650; color:var(--muted); text-align:center; }
  .step-pill.active { background:var(--red-soft); border-color:rgba(225,29,46,0.5); color:#fff; }
  .form-card { background:var(--surface); border:1px solid var(--border); border-radius:16px; padding:14px; margin-bottom:14px; }
  .field { margin-bottom:12px; }
  .field label { display:block; font-size:12px; color:var(--muted); font-weight:600; margin-bottom:6px; }
  .input { width:100%; background:var(--surface-2); border:1px solid var(--border); border-radius:11px; padding:12px 13px; color:#fff; font-size:14.5px; outline:none; }
  .pay-box { background:linear-gradient(145deg,#1b0d10,#141417); border:1px solid rgba(225,29,46,0.45); border-radius:14px; padding:14px; margin-bottom:14px; }
  .pay-title { font-size:11.5px; color:var(--red); font-weight:800; margin-bottom:6px; }
  .pay-text { font-size:14px; line-height:1.45; white-space:pre-wrap; margin-bottom:11px; }
  .copy-btn { background:rgba(225,29,46,0.18); border:1px solid var(--red); color:#fff; padding:8px 13px; border-radius:9px; font-size:12.5px; font-weight:650; cursor:pointer; }
  .upload-box { border:1.5px dashed #3a3a44; border-radius:14px; padding:16px; text-align:center; background:var(--surface); margin-bottom:14px; }
  .upload-box input { display:none; }
  .upload-label { display:inline-block; background:var(--surface-2); border:1px solid var(--border); padding:10px 16px; border-radius:10px; font-size:13.5px; font-weight:650; cursor:pointer; }
  .receipt-preview { margin-top:12px; display:none; align-items:center; gap:10px; background:var(--surface-2); border:1px solid var(--border); border-radius:10px; padding:8px 10px; }
  .receipt-preview img { width:42px; height:42px; border-radius:6px; object-fit:cover; }
  .checkout-actions { display:flex; gap:10px; margin-top:14px; }
  .success-box { background:var(--surface); border:1px solid var(--border); border-radius:18px; padding:28px 18px; text-align:center; margin-top:20px; }
  .success-icon { width:64px; height:64px; border-radius:50%; background:rgba(46,204,113,0.14); color:#2ecc71; font-size:32px; display:flex; align-items:center; justify-content:center; margin:0 auto 14px; }
  .empty { text-align:center; color:var(--muted); padding:40px 20px; font-size:14px; }
  .order-card { background:var(--surface); border:1px solid var(--border); border-radius:16px; padding:13px; margin-bottom:12px; }
  .order-head { display:flex; justify-content:space-between; margin-bottom:4px; }
  .status-badge { padding:4px 9px; border-radius:99px; font-size:11px; font-weight:800; color:#fff; }
  .contact-row { display:flex; align-items:center; justify-content:space-between; background:var(--surface-2); border:1px solid var(--border); padding:12px 13px; border-radius:12px; margin-bottom:10px; }
  .load-more { display:block; width:100%; margin:14px auto 0; padding:12px; border-radius:12px; border:1px solid var(--border); background:var(--surface); color:var(--text); font-weight:650; cursor:pointer; }
</style>
</head>
<body>
<header class="top">
  <div class="top-left">
    <button class="burger" onclick="openMenu()"><span></span><span></span><span></span></button>
    <div class="brand">SHO<span>P</span></div>
  </div>
  <button class="cart-btn" onclick="showView('cartView')">🛒 <span class="cart-count" id="cartCount">0</span></button>
</header>
<div class="drawer-overlay" id="drawerOverlay" onclick="closeMenu()"></div>
<aside class="drawer" id="drawer">
  <div class="drawer-head"><div class="drawer-brand">SHO<span>P</span></div><button class="drawer-close" onclick="closeMenu()">✕</button></div>
  <div class="drawer-menu">
    <button class="drawer-item" onclick="goFromMenu('catalogView')">🛍 Каталог</button>
    <button class="drawer-item" onclick="goFromMenu('cartView')">🛒 Корзина <span class="drawer-badge" id="drawerCartCount">0</span></button>
    <button class="drawer-item" onclick="goFromMenu('ordersView')">📦 Мои заказы</button>
    <button class="drawer-item" onclick="openLink('__REVIEWS_URL__')">⭐ Отзывы</button>
    <button class="drawer-item" onclick="openLink('__SUPPORT_URL__')">🆘 Техподдержка</button>
    <button class="drawer-item" onclick="goFromMenu('contacts')">👤 Контакты</button>
  </div>
</aside>
<div id="catalogView" class="view active">
  <div class="cats" id="catsBar"></div>
  <div class="grid" id="productsGrid"></div>
  <button class="load-more" id="loadMoreBtn" onclick="loadMore()" style="display:none;">Показать ещё</button>
</div>
<div id="cartView" class="view">
  <div class="view-head"><div class="view-title">Корзина</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div>
  <div id="cartList"></div>
  <div class="summary-card" id="cartSummary" style="display:none;">
    <div class="summary-total"><span>Итого</span><span id="cartTotal">0 ₽</span></div>
    <div class="eta-line">Срок доставки: <b>__ETA_TEXT__</b></div>
  </div>
  <button class="btn-primary" id="toCheckoutBtn" onclick="goCheckout()" style="display:none;">Перейти к оформлению</button>
</div>
<div id="checkoutView" class="view">
  <div class="view-head"><div class="view-title">Оформление</div><button class="btn-ghost" id="checkoutBackBtn" onclick="checkoutBack()">← Назад</button></div>
  <div class="steps"><div class="step-pill active" id="stepPill1">1. Данные</div><div class="step-pill" id="stepPill2">2. Оплата</div></div>
  <div id="checkoutStep1">
    <div class="form-card">
      <div class="field"><label>ФИО *</label><input class="input" id="fio" placeholder="Иванов Иван Иванович"></div>
      <div class="field"><label>Телефон *</label><input class="input" id="phone" placeholder="+7 999 123-45-67" inputmode="tel"></div>
      <div class="field"><label>Город и адрес / пункт выдачи *</label><input class="input" id="address" placeholder="Москва, ул. Ленина, 1 или ПВЗ"></div>
      <div class="field"><label>Комментарий</label><textarea class="input" id="comment" placeholder="Необязательно"></textarea></div>
    </div>
    <div class="summary-card"><div id="checkoutStep1Items"></div><div class="summary-total"><span>Сумма заказа</span><span id="checkoutStep1Total">0 ₽</span></div></div>
    <button class="btn-primary" onclick="goPaymentStep()">Далее — к оплате</button>
  </div>
  <div id="checkoutStep2" style="display:none;">
    <div class="pay-box"><div class="pay-title">Реквизиты для оплаты</div><div class="pay-text" id="payDetails"></div><button class="copy-btn" onclick="copyPay()">Скопировать реквизиты</button></div>
    <div class="upload-box">
      <div class="label">Подтверждение оплаты *</div>
      <label class="upload-label" for="receiptInput">📎 Прикрепить чек (фото / PDF)</label>
      <input type="file" id="receiptInput" accept="image/*,.pdf" onchange="onReceiptSelected(this)">
      <div class="receipt-preview" id="receiptPreview"><div id="receiptPreviewMedia"></div><div style="flex:1;text-align:left;font-size:12px;"><span id="receiptFileName"></span></div><button class="del-x" type="button" onclick="removeReceipt()">✕</button></div>
    </div>
    <div class="summary-card"><div class="summary-total"><span>К оплате</span><span id="checkoutTotal">0 ₽</span></div><div class="eta-line">Срок доставки: <b>__ETA_TEXT__</b></div></div>
    <div class="checkout-actions"><button class="btn-ghost" onclick="showCheckoutStep(1)">← Назад</button><button class="btn-primary" id="submitOrderBtn" onclick="submitOrder(this)">Подтвердить заказ</button></div>
  </div>
</div>
<div id="successView" class="view">
  <div class="success-box">
    <div class="success-icon">✓</div>
    <div class="success-title">Заказ <span id="successOrderId"></span> принят</div>
    <div class="success-sub">Ожидайте подтверждения.</div>
    <div style="display:flex;gap:10px;margin-top:14px;"><button class="btn-ghost" style="flex:1;" onclick="afterSuccess()">В каталог</button><button class="btn-primary" style="flex:1;" onclick="openOrdersFromSuccess()">Мои заказы</button></div>
  </div>
</div>
<div id="ordersView" class="view">
  <div class="view-head"><div class="view-title">Мои заказы</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div>
  <button class="btn-ghost" style="margin-bottom:12px;" onclick="loadMyOrders()">🔄 Обновить</button>
  <div id="ordersList"></div>
</div>
<div class="sheet-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <img id="mImg" class="sheet-img" src="" alt="">
    <div class="sheet-title" id="mName"></div>
    <div class="sheet-desc" id="mDesc"></div>
    <div class="price-grid">
      <div class="price-box"><small>Юани</small><span id="pCny"></span></div>
      <div class="price-box"><small>Рубли</small><span id="pRub"></span></div>
      <div class="price-box"><small>Евро</small><span id="pEur"></span></div>
      <div class="price-box"><small>Доллары</small><span id="pUsd"></span></div>
    </div>
    <div><div class="label">Размер</div><div class="chips" id="mSizes"></div></div>
    <div><div class="label">Цвет</div><div class="chips" id="mColors"></div></div>
    <button class="btn-primary" onclick="addToCartFromModal()">Добавить в корзину</button>
  </div>
</div>
<div class="sheet-bg" id="contactsModal" onclick="if(event.target===this)closeContacts()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <div class="sheet-title">Контакты</div>
    <div class="contact-row"><div><b>Telegram</b><div style="color:var(--muted);font-size:12px;">@Gtey65</div></div><button class="btn-ghost" onclick="openLink('__CONTACTS_URL__')">Написать</button></div>
    <button class="btn-primary" onclick="closeContacts()">Закрыть</button>
  </div>
</div>
<script>
const tg = window.Telegram.WebApp;
tg.ready(); tg.expand();
const PAYMENT_DETAILS = __PAYMENT_JSON__;
let products = [];
let cart = JSON.parse(localStorage.getItem("shop_cart_v3") || "[]");
let activeCat = "Все", currentProduct = null, selectedSize = null, selectedColor = null, checkoutStep = 1;
let receiptBase64 = "", receiptMime = "", receiptName = "";
let visibleCount = 60;
function fmt(n) { return Number(n).toLocaleString("ru-RU") + " ₽"; }
function saveCart() { localStorage.setItem("shop_cart_v3", JSON.stringify(cart)); updateCartBadge(); }
function updateCartBadge() { document.getElementById("cartCount").textContent = cart.length; document.getElementById("drawerCartCount").textContent = cart.length; }
function openLink(url) { closeMenu(); if (tg.openLink) tg.openLink(url); else window.open(url, "_blank"); }
function openMenu() { document.getElementById("drawer").classList.add("open"); document.getElementById("drawerOverlay").classList.add("open"); }
function closeMenu() { document.getElementById("drawer").classList.remove("open"); document.getElementById("drawerOverlay").classList.remove("open"); }
function closeContacts() { document.getElementById("contactsModal").classList.remove("open"); }
function goFromMenu(t) { closeMenu(); if (t === "contacts") { document.getElementById("contactsModal").classList.add("open"); return; } showView(t); if (t === "ordersView") loadMyOrders(); }
function showView(id) {
  ["catalogView","cartView","checkoutView","successView","ordersView"].forEach(v => document.getElementById(v).classList.toggle("active", v === id));
  if (id === "cartView") renderCart();
  if (id === "checkoutView") { showCheckoutStep(1); renderCheckout(); }
  window.scrollTo(0, 0);
}
async function loadCatalog() {
  const res = await fetch("/api/catalog?v=" + Date.now());
  products = await res.json();
  visibleCount = 60;
  renderCats(); renderGrid(); updateCartBadge();
}
function renderCats() {
  const cats = ["Все", ...new Set(products.map(p => p.category))];
  document.getElementById("catsBar").innerHTML = cats.map(c => `<button class="cat-pill ${c===activeCat?'active':''}" onclick="setCat('${c}')">${c}</button>`).join("");
}
function setCat(c) { activeCat = c; visibleCount = 60; renderCats(); renderGrid(); }
function renderGrid() {
  const grid = document.getElementById("productsGrid");
  const list = activeCat === "Все" ? products : products.filter(p => p.category === activeCat);
  if (!list.length) { grid.innerHTML = `<div class="empty" style="grid-column:1/-1;">Пусто</div>`; document.getElementById("loadMoreBtn").style.display = "none"; return; }
  const shown = list.slice(0, visibleCount);
  grid.innerHTML = shown.map(p => `
    <div class="card" onclick="openProduct(${p.id})">
      <div class="card-img-wrap"><img class="card-img" src="${p.photo_url}" loading="lazy" alt=""><div class="card-cat">${p.category}</div></div>
      <div class="card-body"><div class="card-title">${p.name}</div><div class="card-foot"><div><div class="card-price">¥${p.price_cny} · ${fmt(p.price_rub)}</div><div class="card-alt">€${p.price_eur} · $${p.price_usd}</div></div></div></div>
    </div>
  `).join("");
  document.getElementById("loadMoreBtn").style.display = list.length > visibleCount ? "block" : "none";
}
function loadMore() { visibleCount += 60; renderGrid(); }
function openProduct(id) {
  const p = products.find(x => x.id === id); if (!p) return;
  currentProduct = p; selectedSize = null; selectedColor = null;
  document.getElementById("mImg").src = p.photo_url;
  document.getElementById("mName").textContent = p.name;
  document.getElementById("mDesc").textContent = p.description;
  document.getElementById("pCny").textContent = "¥ " + p.price_cny;
  document.getElementById("pRub").textContent = fmt(p.price_rub);
  document.getElementById("pEur").textContent = "€ " + p.price_eur;
  document.getElementById("pUsd").textContent = "$ " + p.price_usd;
  const sizes = p.sizes.split(",").map(s => s.trim()).filter(Boolean);
  const colors = p.colors.split(",").map(s => s.trim()).filter(Boolean);
  document.getElementById("mSizes").innerHTML = sizes.map(s => `<button class="chip" data-val="${s}" onclick="pickSize('${s}')">${s}</button>`).join("");
  document.getElementById("mColors").innerHTML = colors.map(c => `<button class="chip" data-val="${c}" onclick="pickColor('${c}')">${c}</button>`).join("");
  document.getElementById("modalBg").classList.add("open");
}
function pickSize(v) { selectedSize = v; document.querySelectorAll("#mSizes .chip").forEach(b => b.classList.toggle("active", b.dataset.val===v)); }
function pickColor(v) { selectedColor = v; document.querySelectorAll("#mColors .chip").forEach(b => b.classList.toggle("active", b.dataset.val===v)); }
function closeModal() { document.getElementById("modalBg").classList.remove("open"); }
function addToCartFromModal() {
  if (!currentProduct) return;
  if (!selectedSize || !selectedColor) { tg.showAlert("Выберите размер и цвет"); return; }
  cart.push({ product_id:currentProduct.id, name:currentProduct.name, price:currentProduct.price, price_cny:currentProduct.price_cny, photo_url:currentProduct.photo_url, size:selectedSize, color:selectedColor, selected:true });
  saveCart(); closeModal();
}
function renderCart() {
  const box = document.getElementById("cartList"), summary = document.getElementById("cartSummary"), btn = document.getElementById("toCheckoutBtn");
  if (!cart.length) { box.innerHTML = `<div class="empty">Корзина пуста</div>`; summary.style.display="none"; btn.style.display="none"; return; }
  box.innerHTML = cart.map((it, idx) => `
    <div class="cart-row"><img class="cart-thumb" src="${it.photo_url}"><div class="cart-mid"><div class="cart-name">${it.name}</div><div class="cart-meta">Размер: ${it.size} · Цвет: ${it.color}</div><div class="cart-price">${fmt(it.price)} ${it.price_cny?'· ¥'+it.price_cny:''}</div></div><div class="cart-controls"><input class="check" type="checkbox" ${it.selected?'checked':''} onchange="toggleItem(${idx})"><button class="del-x" onclick="removeItem(${idx})">✕</button></div></div>
  `).join("");
  const total = cart.filter(x=>x.selected).reduce((s,x)=>s+x.price,0);
  document.getElementById("cartTotal").textContent = fmt(total);
  summary.style.display="block"; btn.style.display="block";
}
function toggleItem(i) { cart[i].selected = !cart[i].selected; saveCart(); renderCart(); }
function removeItem(i) { cart.splice(i,1); saveCart(); renderCart(); }
function goCheckout() { if (!cart.filter(x=>x.selected).length) { tg.showAlert("Отметьте товары"); return; } showView("checkoutView"); }
function showCheckoutStep(s) { checkoutStep=s; document.getElementById("checkoutStep1").style.display=s===1?"block":"none"; document.getElementById("checkoutStep2").style.display=s===2?"block":"none"; document.getElementById("stepPill1").classList.toggle("active",s===1); document.getElementById("stepPill2").classList.toggle("active",s===2); }
function renderCheckout() { const sel=cart.filter(x=>x.selected); document.getElementById("checkoutStep1Items").innerHTML=sel.map(x=>`<div class="summary-line"><span>${x.name} (${x.size}, ${x.color})</span><span>${fmt(x.price)}</span></div>`).join(""); const tot=sel.reduce((s,x)=>s+x.price,0); document.getElementById("checkoutStep1Total").textContent=fmt(tot); document.getElementById("checkoutTotal").textContent=fmt(tot); document.getElementById("payDetails").textContent=PAYMENT_DETAILS; }
function checkoutBack() { if (checkoutStep===2) showCheckoutStep(1); else showView("cartView"); }
function goPaymentStep() { const f=document.getElementById("fio").value.trim(), p=document.getElementById("phone").value.trim(), a=document.getElementById("address").value.trim(); if(f.length<5){tg.showAlert("Введите ФИО");return;} if(p.replace(/\D/g,"").length<10){tg.showAlert("Неверный телефон");return;} if(a.length<5){tg.showAlert("Введите адрес");return;} showCheckoutStep(2); }
function copyPay() { navigator.clipboard?.writeText(PAYMENT_DETAILS).then(()=>tg.showAlert("Скопировано")); }
function onReceiptSelected(inp) { const file=inp.files[0]; if(!file)return; receiptName=file.name; receiptMime=file.type||"image/jpeg"; const r=new FileReader(); r.onload=()=>{ receiptBase64=r.result; document.getElementById("receiptFileName").textContent=receiptName; document.getElementById("receiptPreviewMedia").innerHTML=receiptMime.startsWith("image/")?`<img src="${receiptBase64}">`:`<div style="width:42px;height:42px;display:flex;align-items:center;justify-content:center;background:#2a2a30;border-radius:6px;font-size:10px;">PDF</div>`; document.getElementById("receiptPreview").style.display="flex"; }; r.readAsDataURL(file); }
function removeReceipt() { receiptBase64=""; document.getElementById("receiptInput").value=""; document.getElementById("receiptPreview").style.display="none"; }
async function submitOrder(btn) {
  if(!receiptBase64){tg.showAlert("Прикрепите чек");return;}
  const user=tg.initDataUnsafe?.user; if(!user){tg.showAlert("Откройте из бота");return;}
  const selected=cart.filter(x=>x.selected); btn.disabled=true; btn.textContent="Отправляем...";
  try {
    const res=await fetch("/api/checkout?v="+Date.now(),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({user_id:user.id,username:user.username||"",first_name:user.first_name||"",full_name:document.getElementById("fio").value.trim(),phone:document.getElementById("phone").value.trim(),address:document.getElementById("address").value.trim(),comment:document.getElementById("comment").value.trim(),items:selected.map(x=>({product_id:x.product_id,size:x.size,color:x.color})),receipt_base64:receiptBase64,receipt_mime:receiptMime,receipt_filename:receiptName})});
    const data=await res.json();
    if(!res.ok||!data.ok){btn.disabled=false;btn.textContent="Подтвердить заказ";tg.showAlert("Ошибка: "+(data.error||res.status));return;}
    cart=cart.filter(x=>!x.selected); saveCart(); document.getElementById("successOrderId").textContent="#"+data.order_id; showView("successView");
  } catch(e){btn.disabled=false;btn.textContent="Подтвердить заказ";tg.showAlert("Сеть: "+e);}
}
function afterSuccess(){removeReceipt();showView("catalogView");}
function openOrdersFromSuccess(){removeReceipt();showView("ordersView");loadMyOrders();}
function statusColor(st){return{"Новый":"#3b82f6","В работе":"#eab308","Отправлен":"#06b6d4","Едет в ПВЗ":"#f97316","Доставлен":"#22c55e","Отменён":"#ef4444"}[st]||"#8e8e98";}
async function loadMyOrders(){
  const user=tg.initDataUnsafe?.user; if(!user)return;
  const box=document.getElementById("ordersList"); box.innerHTML="Загрузка...";
  const res=await fetch(`/api/my_orders?user_id=${user.id}&v=${Date.now()}`); const orders=await res.json();
  if(!orders.length){box.innerHTML=`<div class="empty">Заказов нет</div>`;return;}
  box.innerHTML=orders.map(o=>`<div class="order-card"><div class="order-head"><b>Заказ #${o.id}</b><span class="status-badge" style="background:${statusColor(o.status)}">${o.status}</span></div><div style="font-size:11px;color:var(--muted);margin-bottom:8px;">${o.created_at}</div>${o.items.map(it=>`<div style="display:flex;justify-content:space-between;font-size:13px;padding:4px 0;border-bottom:1px solid #1e1e25;"><span>${it.name} (${it.size}, ${it.color})</span><span>${fmt(it.price)}</span></div>`).join("")}<div style="display:flex;justify-content:space-between;margin-top:8px;"><small>Срок: ${o.eta}</small><b>${fmt(o.total)}</b></div></div>`).join("");
}
loadCatalog();
</script>
</body>
</html>
"""


async def handle_index(request):
    html = (
        MINI_APP_HTML
        .replace("__REVIEWS_URL__", REVIEWS_URL)
        .replace("__SUPPORT_URL__", SUPPORT_URL)
        .replace("__CONTACTS_URL__", CONTACTS_URL)
        .replace("__PAYMENT_JSON__", json.dumps(PAYMENT_DETAILS, ensure_ascii=False))
        .replace("__ETA_TEXT__", ETA_TEXT)
    )
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


async def handle_health(request):
    return web.Response(text="ok")


async def handle_catalog_api(request):
    async with pool.acquire() as con:
        rows = await con.fetch(
            "SELECT id,category,name,description,price,price_cny,sizes,colors,photo_id,photo_url,source FROM products WHERE active=1 ORDER BY (source='yupoo') DESC, id DESC"
        )
    data = []
    for r in rows:
        pb = price_bundle(r["price"], r["price_cny"] or 0)
        data.append({"id":r["id"],"category":r["category"],"name":r["name"],"description":r["description"],**pb,"sizes":r["sizes"],"colors":r["colors"],"photo_url":f"/api/img/{r['id']}"})
    return web.json_response(data)


async def handle_my_orders_api(request):
    uid = int(request.query.get("user_id") or 0)
    if not uid:
        return web.json_response([], status=400)
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,items,total,status,created_at FROM orders WHERE user_id=$1 ORDER BY id DESC LIMIT 30", uid)
    return web.json_response([{"id":r["id"],"total":r["total"],"status":r["status"],"created_at":r["created_at"],"items":json.loads(r["items"]),"eta":ETA_TEXT} for r in rows])


async def handle_img(request):
    pid = int(request.match_info["pid"])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT photo_id, photo_url FROM products WHERE id=$1", pid)

    if row and row["photo_url"]:
        img_url = normalize_img(row["photo_url"])

        for proxied in (
            f"https://images.weserv.nl/?url={quote(img_url.replace('https://', '').replace('http://', ''))}&w=600",
            f"https://wsrv.nl/?url={quote(img_url, safe='')}&w=600",
        ):
            try:
                async with ClientSession() as session:
                    async with session.get(proxied, timeout=10) as resp:
                        ctype = resp.content_type or ""
                        if resp.status == 200 and ctype.startswith("image/"):
                            body = await resp.read()
                            if len(body) > 1000:
                                return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
            except Exception:
                pass

        store_match = re.search(r"photo\.yupoo\.com/([^/]+)/", img_url)
        store = store_match.group(1) if store_match else "unknown"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
            "Referer": f"https://{store}.x.yupoo.com/" if store != "unknown" else "https://yupoo.com/",
        }
        try:
            async with ClientSession(headers=headers) as session:
                async with session.get(img_url, timeout=10) as resp:
                    ctype = resp.content_type or ""
                    if resp.status == 200 and ctype.startswith("image/"):
                        body = await resp.read()
                        if len(body) > 1000:
                            return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
        except Exception:
            pass

    photo_id = (row["photo_id"] if row and row["photo_id"] else DEFAULT_PHOTO_ID)
    try:
        if photo_id in img_cache:
            body, ctype = img_cache[photo_id]
        else:
            tg_file = await bot.get_file(photo_id)
            url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}"
            async with ClientSession() as session:
                async with session.get(url) as resp:
                    body = await resp.read(); ctype = resp.content_type or "image/jpeg"
                    img_cache[photo_id] = (body, ctype)
        return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
    except Exception:
        return web.Response(text=FALLBACK_SVG, content_type="image/svg+xml")


async def _send_file_get_id(chat_id: int, file_bytes: bytes, filename: str, mime: str, caption: str = ""):
    bio = io.BytesIO(file_bytes); bio.name = filename
    if mime.startswith("image/"):
        msg = await bot.send_photo(chat_id, InputFile(bio, filename=filename), caption=caption)
        return msg, msg.photo[-1].file_id, "photo"
    msg = await bot.send_document(chat_id, InputFile(bio, filename=filename), caption=caption)
    return msg, msg.document.file_id, "document"


async def handle_checkout_api(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    uid = int(data.get("user_id") or 0)
    if not uid:
        return web.json_response({"ok": False, "error": "no user"}, status=400)
    full_name = str(data.get("full_name") or "").strip()
    phone = str(data.get("phone") or "").strip()
    address = str(data.get("address") or "").strip()
    comment = str(data.get("comment") or "").strip()[:1000]
    receipt_b64 = str(data.get("receipt_base64") or "")
    receipt_mime = str(data.get("receipt_mime") or "image/jpeg")
    receipt_name = str(data.get("receipt_filename") or "receipt.jpg")
    if len(full_name) < 5 or not 10 <= len(re.sub(r"\D","",phone)) <= 15 or len(address) < 5:
        return web.json_response({"ok": False, "error": "Проверьте поля"}, status=400)
    if "," in receipt_b64:
        receipt_b64 = receipt_b64.split(",", 1)[1]
    try:
        file_bytes = base64.b64decode(receipt_b64)
    except Exception:
        return web.json_response({"ok": False, "error": "Битый чек"}, status=400)

    valid_items, total = [], 0
    async with pool.acquire() as con:
        await con.execute("INSERT INTO users(user_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name", uid, data.get("username") or "", data.get("first_name") or "")
        for it in data.get("items") or []:
            pid = int(it.get("product_id") or 0)
            size, color = str(it.get("size","")).strip(), str(it.get("color","")).strip()
            p = await con.fetchrow("SELECT id,name,price FROM products WHERE id=$1 AND active=1", pid)
            if p and size and color:
                valid_items.append({"product_id":p["id"],"name":p["name"],"price":p["price"],"size":size,"color":color})
                total += p["price"]
    if not valid_items:
        return web.json_response({"ok": False, "error": "Пустая корзина"}, status=400)

    target_admin_id = ADMIN_ID
    if not target_admin_id and ADMIN_USERNAME:
        async with pool.acquire() as con:
            target_admin_id = await con.fetchval("SELECT user_id FROM users WHERE lower(username)=$1", ADMIN_USERNAME)

    receipt_file_id, receipt_type, receipt_msg_id = "", "photo", None
    try:
        if target_admin_id:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(target_admin_id, file_bytes, receipt_name, receipt_mime, caption="⏳ Обработка...")
            receipt_msg_id = msg.message_id
        else:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(uid, file_bytes, receipt_name, receipt_mime)
            await bot.delete_message(uid, msg.message_id)
    except Exception:
        log.exception("Ошибка чека")

    async with pool.acquire() as con:
        order_id = await con.fetchval("""
            INSERT INTO orders(user_id,items,total,full_name,phone,address,comment,receipt_file_id,receipt_type,status,created_at)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'Новый',$10) RETURNING id
        """, uid, json.dumps(valid_items, ensure_ascii=False), total, full_name, phone, address, comment, receipt_file_id, receipt_type, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", order_id)

    if target_admin_id:
        lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in valid_items]
        uname = f"@{data.get('username')}" if data.get("username") else "нет username"
        admin_text = f"📦 <b>Новый заказ #{order_id}</b>\nФИО: {escape(full_name)}\nТелефон: {escape(phone)}\nАдрес: {escape(address)}\nКомментарий: {escape(comment or '—')}\nПокупатель: {uname} / <code>{uid}</code>\n\n" + "\n".join(lines) + f"\n\n<b>Сумма: {money(total)}</b>"
        kb = order_status_kb(order_id, row["status"])
        sent = False
        if receipt_msg_id:
            try:
                await bot.edit_message_caption(target_admin_id, receipt_msg_id, caption=admin_text, reply_markup=kb)
                sent = True
            except Exception:
                pass
        if not sent:
            await bot.send_message(target_admin_id, admin_text, reply_markup=kb)

    try:
        await bot.send_message(uid, f"✅ <b>Заказ #{order_id} принят</b>. Срок доставки: <b>{ETA_TEXT}</b>.")
    except Exception:
        pass
    return web.json_response({"ok": True, "order_id": order_id})


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/catalog", handle_catalog_api)
    app.router.add_get("/api/my_orders", handle_my_orders_api)
    app.router.add_post("/api/checkout", handle_checkout_api)
    app.router.add_get("/api/img/{pid}", handle_img)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    return runner


async def setup_menu_button(url: str):
    try:
        await bot.set_chat_menu_button(menu_button=types.MenuButtonWebApp(text="🛍 Магазин", web_app=WebAppInfo(url=url)))
    except Exception:
        pass


async def main():
    global pool
    if not BOT_TOKEN or not DATABASE_URL:
        raise RuntimeError("Нет BOT_TOKEN или DATABASE_URL")
    await fetch_fx_rates()
    pool = await asyncpg.create_pool(
        DATABASE_URL.strip().strip('"').strip("'"),
        min_size=1, max_size=5,
        max_inactive_connection_lifetime=60,
        statement_cache_size=0
    )
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    runner = await start_web_server()
    full_url = webapp_full_url()
    if full_url.startswith("https://"):
        await setup_menu_button(full_url)

    while True:
        try:
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling()
        except Exception as e:
            log.error(f"Polling error: {e}")
            await asyncio.sleep(6)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        logging.exception(f"Fatal: {e}")
        raise
