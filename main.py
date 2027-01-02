from functools import lru_cache
import hashlib
import asyncio
import base64
import colorsys
import io
import json
import gzip
import hmac
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from html import escape, unescape
import hashlib
import time
from urllib.parse import quote, unquote, parse_qsl, urlparse

import asyncpg
from aiohttp import web, ClientSession
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, InputFile
from PIL import Image

# ==================== ENV ====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "Gtey65").lstrip("@").lower()
WEBAPP_URL = (os.getenv("WEBAPP_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").strip()
PORT = int(os.getenv("PORT", "10000"))

PAYMENT_DETAILS = os.getenv("PAYMENT_DETAILS", "Перевод на карту: 2200 0000 0000 0000 (Сбербанк)")
REVIEWS_URL = "https://t.me/otzovi643"
SUPPORT_URL = "https://t.me/mishcorj0102"
CONTACTS_URL = "https://t.me/mishcorj0102"
ETA_TEXT = os.getenv("ETA_TEXT", "7–14 дней")
YUPOO_FIXED_CNY = float(os.getenv("YUPOO_FIXED_CNY", "200"))

try:
    MD_TZ = ZoneInfo("Europe/Chisinau")
except Exception:
    MD_TZ = timezone(timedelta(hours=2))

PRICE_RE = r"(\d+(?:[.,]\d+)?)\s*(?:Y(?![A-Za-z0-9])|¥|￥|元|CNY)|[¥￥]\s*(\d+(?:[.,]\d+)?)"
STRIP_RE = r"(?<!\d)\d{2,4}(?:[.,]\d+)?\s*(?:Y(?![A-Za-z0-9])|¥|￥|元|CNY)|[¥￥]\s*\d+(?:[.,]\d+)?"

MAX_PHOTOS_PER_COLOR = 12
MAX_COLORS = 5

DEFAULT_PHOTO_ID = os.getenv(
    "DEFAULT_PHOTO_ID",
    "AgACAgIAAxkBAAIEHWsj9329GUqMdb7OmZrGeQEuf5ZUAAIiLGsbEYAgSScXgeEwGRKpAQADAgADeAADPQQ"
).strip()
# =========================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("shop_bot")

bot = Bot(token=BOT_TOKEN, parse_mode=types.ParseMode.HTML)
dp = Dispatcher(bot, storage=MemoryStorage())

CATEGORIES = ["Обувь", "Шлёпанцы", "Футболки", "Кофты", "Куртки", "Верхняя одежда", "Нижняя одежда", "Аксессуары"]
STATUSES = ["Принят", "Оформление", "Отправка", "Отправлен", "В пути", "Доставлен", "Отменён"]
EMOJI_IDS = {"catalog": "5436318760006863764", "cart": "5938492039971737551", "fav": "6030425896546996257",
             "orders": "5778672437122045013", "reviews": "6037421444789440735", "support": "5891207662678317861",
             "contacts": "6028346797368283073", "search": "5888620056551625531"}
HELP_TEXT = f'Возникли трудности с оформлением заказа? Пиши <tg-emoji emoji-id="{EMOJI_IDS["support"]}">👤</tg-emoji> @mishcorj0102'
LAST_ORDER: dict = {}
ORDER_SQL = "SELECT o.*, u.username FROM orders o LEFT JOIN users u ON u.user_id=o.user_id WHERE o.id=$1"

pool: asyncpg.Pool = None
ADMIN_IDS = set()
ADMIN_ADD_CODE = os.getenv("ADMIN_ADD_CODE", "8790468").strip()
img_cache: dict = {}
MEDIA_GROUPS: dict = {}
FX = {"CNY": 1.0, "RUB": 11.9, "EUR": 0.128, "USD": 0.138, "MDL": 2.45}

HOODIE_COLOR_PHOTOS = {
    "Темно зеленый": [
        "https://photo.yupoo.com/vx798134596/be0d69c1/09fd9fc7.jpg",
        "https://photo.yupoo.com/vx798134596/b0fb43cf/a873b585.jpg",
        "https://photo.yupoo.com/vx798134596/d5354ecc/78c2f565.jpg",
        "https://photo.yupoo.com/vx798134596/1a9f8a02/60f0ee41.jpg",
        "https://photo.yupoo.com/vx798134596/2a4e6a84/b9cddb98.jpg",
    ],
    "Синий": [
        "https://photo.yupoo.com/vx798134596/3eccef50/9dc81dc1.jpg",
        "https://photo.yupoo.com/vx798134596/3ba867d3/0e97ecaf.jpg",
        "https://photo.yupoo.com/vx798134596/dfd49f82/0378e5eb.jpg",
        "https://photo.yupoo.com/vx798134596/5851d6ca/20897237.jpg",
        "https://photo.yupoo.com/vx798134596/a24872dd/fa6118fa.jpg",
    ],
    "Серый": [
        "https://photo.yupoo.com/vx798134596/3dde0b84/9bc3951a.jpg",
        "https://photo.yupoo.com/vx798134596/c896a846/72ca186e.jpg",
        "https://photo.yupoo.com/vx798134596/702fa5ec/6859465f.jpg",
        "https://photo.yupoo.com/vx798134596/3b4beb0a/ef48f8ff.jpg",
        "https://photo.yupoo.com/vx798134596/8cda4bcd/abcf0e91.jpg",
        "https://photo.yupoo.com/vx798134596/ec28bfb9/65a62bcf.jpg",
    ],
    "Черный": [
        "https://photo.yupoo.com/vx798134596/f13507d4/5b9719d3.jpg",
        "https://photo.yupoo.com/vx798134596/aa7d9f12/99c0f383.jpg",
        "https://photo.yupoo.com/vx798134596/eb3629ba/43d7745a.jpg",
        "https://photo.yupoo.com/vx798134596/bd6d48d2/58203713.jpg",
    ],
    "Темно-серый": [
        "https://photo.yupoo.com/vx798134596/612aa2ce/2ed7befb.jpg",
        "https://photo.yupoo.com/vx798134596/26fbd989/95437c1d.jpg",
        "https://photo.yupoo.com/vx798134596/0b436e99/22eca4bc.jpg",
        "https://photo.yupoo.com/vx798134596/b3a1b352/ab278992.jpg",
    ],
}

DEMO_PRODUCTS = [
    ("Верхняя одежда", "Winter Jacket Oversize", "Warm padded jacket, water-repellent fabric, loose fit.", 6490, "S,M,L,XL", "Чёрный,Хаки,Графит"),
    ("Верхняя одежда", "Puffer Arctic Pro", "Insulated puffer jacket up to -25C, lightweight.", 11900, "M,L,XL,XXL", "Чёрный,Тёмно-синий"),
    ("Верхняя одежда", "Tech Nylon Bomber", "Matte nylon bomber, ribbed cuffs, minimal fit.", 5490, "S,M,L,XL", "Чёрный,Олива"),
    ("Обувь", "Nike Air Basic", "Everyday sneakers with Air cushioning.", 7990, "40,41,42,43,44", "Белый,Чёрный"),
    ("Обувь", "New Balance 530", "Retro silhouette, breathable upper.", 9290, "40,41,42,43,44,45", "Серебристый,Белый"),
    ("Верхняя одежда", "Hoodie Fleece Premium", "Heavyweight fleece hoodie 340g, soft inside.", 3490, "S,M,L,XL,2XL", "Серый,Чёрный,Бежевый"),
    ("Верхняя одежда", "Crewneck Heavyweight", "Cotton crewneck sweatshirt 400g, keeps shape.", 3890, "M,L,XL,2XL", "Чёрный,Кремовый"),
    ("Верхняя одежда", "Longsleeve Base Layer", "Basic longsleeve for daily wear.", 2190, "S,M,L,XL", "Белый,Чёрный,Хаки"),
    ("Верхняя одежда", "Basic Tee Cotton", "100% cotton, regular fit.", 1990, "S,M,L,XL", "Белый,Чёрный,Олива"),
    ("Нижняя одежда", "Cargo Pants Utility", "Straight cargo pants with side pockets.", 4690, "M,L,XL", "Чёрный,Серый,Хаки"),
    ("Нижняя одежда", "Wide Leg Denim", "Wide straight jeans, high waist.", 4290, "S,M,L,XL", "Синий,Чёрный"),
    ("Нижняя одежда", "Socks (3 pairs)", "Dense cotton socks, basic colors.", 690, "Универсальный", "Чёрный,Белый,Серый"),
    ("Аксессуары", "Classic Cap", "Adjustable strap, dense cotton, embroidery.", 1290, "Универсальный", "Чёрный,Белый,Красный"),
]



def webapp_full_url() -> str:
    if not WEBAPP_URL:
        return ""
    sep = "&" if "?" in WEBAPP_URL else "?"
    return f"{WEBAPP_URL}{sep}v=129"


def price_bundle(price_rub: int, price_cny: float = 0):
    # В базе исторически хранится внутренний эквивалент в RUB/CNY;
    # покупателю показываем только MDL, USD и EUR.
    if price_cny and price_cny > 0:
        cny = float(price_cny)
    else:
        cny = float(price_rub or 0) / max(FX.get("RUB", 11.9), 0.0001)
    return {
        "price": int(price_rub or round(cny * FX.get("RUB", 11.9))),
        "price_cny": round(cny, 2),
        "price_mdl": round(cny * FX.get("MDL", 2.45), 2),
        "price_usd": round(cny * FX.get("USD", 0.138), 2),
        "price_eur": round(cny * FX.get("EUR", 0.128), 2),
    }


# ===== ЦЕНЫ (только товары Yupoo: price_cny = закупка) =====
EUR_PER_CNY = 0.13953
DELIVERY_EUR_KG = 20

# вес пары в кг
SHOE_WEIGHT_RUN, SHOE_WEIGHT_BASIC, SHOE_WEIGHT_BOOT = 1.5, 1.9, 2.3
BOOT_RE = r"boot|ботин|сапог|\bugg|угг|chelsea|timberland|martens"
RUN_RE = r"\brun|бегов|спортив|marathon|pegasus|vaporfly|alphafly|\bgel[- ]|asics|salomon|hoka|vomero"
MARGIELA_RE = r"margiela|\bgats?\b|german army|маржел|марджел"


def sale_eur(category: str, name: str, cny: float) -> float:
    n = (name or "").lower()
    k, floor = 1.35, 0
    if category in ("Обувь", "Шлёпанцы"):
        if re.search(BOOT_RE, n):
            weight = SHOE_WEIGHT_BOOT
        elif re.search(RUN_RE, n):
            weight = SHOE_WEIGHT_RUN
        else:
            weight = SHOE_WEIGHT_BASIC
        if cny > 350:
            floor = 100
        if re.search(MARGIELA_RE, n):
            floor = 110
    elif category == "Аксессуары":
        weight, k = 0.3, 2
    elif re.search(r"sock|носк|\btee\b|t-shirt|футболк|long ?sleeve|лонгслив", n):
        weight, k = 0.2, 2
    elif category == "Нижняя одежда":
        weight, floor = 0.8, 45
    elif re.search(r"jacket|puffer|bomber|coat|куртк|пухов", n):
        weight, floor = 1.2, 45
    else:
        weight, floor = 0.7, 45
    price = (round(cny * EUR_PER_CNY, 2) + weight * DELIVERY_EUR_KG) * k
    if k < 2:
        price = max(floor, round(price / 2.5) * 2.5)
    return round(price, 2)


RETAIL_FACTOR = 1.12


JACKET_RE = re.compile(r"\b(?:jackets?|bombers?|windbreakers?|parkas?|puffers?|anoraks?|куртк\w*|пуховик\w*|бомбер\w*|ветровк\w*|анорак\w*)\b|羽绒服|夹克", re.I)


@lru_cache(maxsize=32768)
def suit_label(value):
    value = value or ""
    if re.search(r"\b(?:tracksuits?|track[ -]suits?|sweat[ -]?suits?)\s+(?:pants|tops?|jackets?|bottoms?|trousers|hoodies?)\b", value, re.I):
        return False
    if re.search(r"\b(?:track[ -]?suits?|sweat[ -]?suits?|jogging suits?|спортивн\w* костюм\w*|спорткостюм\w*)\b|运动套装", value, re.I):
        return True
    bottom = re.search(r"\b(?:pants|sweatpants|trousers|joggers?|штаны|брюки)\b", value, re.I)
    top = re.search(r"\b(?:hoodies?|hoody|sweatshirts?|jackets?|zip[- ]?up coat|худи|толстовка|кофта)\b", value, re.I)
    pair = re.search(r"\btop\s+(?:\d+\s+)?pants\b", value, re.I)
    return bool(bottom and (top or (pair and not re.search(r"\b(?:t-?shirts?|tees?|shorts|shirts?)\b",value,re.I))))


def is_tracksuit(p):
    return any(suit_label(p.get(k)) for k in ("name","title","supplier_hint"))


def runner_price(p, model):
    return any(re.search(r"\b(?:balenciaga|blcg)\s+runner(?:\s+led)?(?:\s*/.*)?$", v.strip(), re.I)
               for v in (model, p.get("title"), p.get("name")) if v)


def product_bundle(p, model=False):
    if model is False:
        _, model = resolved_product(p)
    # Apply once at the catalog/checkout boundary. Stored orders keep their totals.
    if not p.get("fixed_eur") and runner_price(p, model):
        unit = 112 / FX["EUR"]
        return {"price":round(unit * FX["RUB"]), "price_mdl":round(unit * FX["MDL"],2),
                "price_usd":round(unit * FX["USD"],2), "price_eur":112.0}
    prices = base_product_bundle(p)
    factor = RETAIL_FACTOR * (1.30 if is_tracksuit(p) else 1)
    for field in ("price", "price_mdl", "price_usd", "price_eur"):
        value = prices[field] * factor
        prices[field] = round(value) if field == "price" else round(value, 2)
    return prices


def base_product_bundle(p):
    if eur := p.get("fixed_eur"):
        cny = eur / FX["EUR"]
        return {"price": int(round(cny * FX["RUB"])), "price_mdl": round(cny * FX["MDL"]),
                "price_usd": round(cny * FX["USD"], 2), "price_eur": eur}
    if p["source"] != "yupoo":
        return price_bundle(p["price"], p["price_cny"] or 0)
    eur = sale_eur(p["category"], p["name"], float(p["price_cny"] or YUPOO_FIXED_CNY))
    cny = eur / FX["EUR"]
    return {"price": int(round(cny * FX["RUB"])), "price_mdl": round(cny * FX["MDL"]),
            "price_usd": round(cny * FX["USD"], 2), "price_eur": eur}


def item_money(x):
    p = x if "price_eur" in x else price_bundle(x.get("price", 0))
    return p["price_mdl"], p["price_usd"], p["price_eur"]


def order_totals(items):
    return [round(sum(v), 2) for v in zip(*map(item_money, items))] or [0, 0, 0]


def fmt_money(v):
    return f"{v[0]:.0f} MDL · ${v[1]:.2f} · €{v[2]:.2f}"


def product_link(pid, color):
    base = webapp_full_url()
    return f"{base}&product={pid}&color={quote(color)}" if base else ""


def yupoo_link(album_id, photo_url):
    a = re.match(r"yupoo_album:(\d+)", album_id or "")
    st = re.search(r"photo\.yupoo\.com/([^/]+)/", photo_url or "")
    return f"https://{st.group(1)}.x.yupoo.com/albums/{a.group(1)}?uid=1" if a and st else ""


def get_size_type(category: str) -> str:
    if category in ("Обувь", "Шлёпанцы"):
        return "Обувь (EU 36–46)"
    if category == "Аксессуары":
        return "Универсальный (One Size)"
    if category == "Нижняя одежда":
        return "Размер одежды / обуви по карточке"
    return "Одежда (XS–3XL)"


def normalize_img(u: str) -> str:
    if not u:
        return ""
    u = str(u).strip().strip('"\'')
    u = u.replace("\\/", "/").replace("\\u002f", "/").replace("\\u002F", "/").replace("&amp;", "&")
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("photo."):
        u = "https://" + u
    u = re.sub(r"/(?:small|square|big|thumb)\.(jpg|jpeg|png|webp)(\?.*)?$", r"/medium.\1", u, flags=re.I)
    return u


def thumb_url(u: str) -> str:
    no_scheme = u.replace("https://", "").replace("http://", "")
    return f"https://images.weserv.nl/?url={quote(no_scheme)}&w=120"


def clean_yupoo_title(title: str) -> str:
    t = (title or "").strip()
    t = re.split(r"\s*\|\s*(?:album|yolo66|Supplier|WhatsApp|YOLO\d+)", t, flags=re.I)[0].strip()
    t = re.sub(r"\s*\|\s*\d+\s*$", "", t).strip()
    t = re.sub(r"[\u4e00-\u9fff]+", " ", translate_terms(t))
    t = re.sub(r"\s+", " ", t).strip(" -_|")
    return t


def english_fallback_name(category: str, aid: str) -> str:
    mapping = {"Обувь": "Shoes", "Верхняя одежда": "Clothing", "Нижняя одежда": "Bottomwear", "Аксессуары": "Accessory"}
    return f"{mapping.get(category, 'Product')} #{aid}"


def guess_category(title: str) -> str:
    """Распределяет товар по одному из четырёх разделов каталога."""
    if found := explicit_category(title):
        return found
    # хвост поставщика убираем: внутри «WhatsApp» есть «hat»
    t = re.split(r"\|\s*(?:album|yolo\d*|supplier|whatsapp)|whatsapp", title or "", flags=re.I)[0]
    t = t.lower().replace("ё", "е")
    if re.search(r"(?<!\d)(?:3[5-9]|4[0-2])\s*[-–—~]\s*(?:4[0-8])(?!\d)", t) or shoe_model(t):
        return "Обувь"
    shoe_words = [
        "ботин", "туфл", "лофер", "слипон", "сандал", "кед", "кроссов", "обув",
        "сапог", "угг", "ugg", "boot", "boots", "chelsea", "loafer", "sandal",
        "slipper", "moccasin", "derby", "oxford", "timberland", "jordan", "dunk",
        "yeezy", "gats", "sneaker", "shoe", "air max", "air force", "af1", "new balance",
        "samba", "gazelle", "superstar", "campus", "forum", "shox", "vapormax", "crocs", "nike air", "air jordan", "air max", "air force",
        "rick owens", "balenciaga", "mcqueen", "puma", "asics", "converse", "vans",
        "鞋子", "男鞋", "女鞋", "运动鞋", "板鞋", "帆布鞋", "跑鞋", "篮球鞋",
        "马丁靴", "雪地靴", "运动鞋", "板鞋", "凉鞋", "拖鞋", "皮鞋", "鞋"
    ]
    if any(w in t for w in shoe_words):
        return "Обувь"
    accessory_words = [
        "часы", "watch", "watches", "ремень", "belt", "сумк", "bag", "рюкзак", "backpack",
        "кошел", "wallet", "очк", "glasses", "cap", "кепк", "hat", "шапк", "шарф", "scarf",
        "браслет", "bracelet", "кольц", "ring", "цепоч", "necklace", "перчатк", "glove",
        "饰品", "帽子", "包", "腰带", "手表", "眼镜", "皮带", "钥匙扣", "手链"
    ]
    # латинские слова ищем только целиком, русские и китайские — как часть слова
    if any(re.search(rf"\b{w}(?:e?s)?\b", t) if w.isascii() else w in t for w in accessory_words):
        return "Аксессуары"
    lower_words = [
        "носк", "sock", "штаны", "pants", "trousers", "cargo", "брюк", "шорт", "shorts",
        "jogger", "sweatpant", "джинс", "jeans", "denim", "裤子", "长裤", "短裤", "运动裤", "袜",
        "legging", "леггинс", "трико", "underwear", "underpants", "briefs", "boxers", "трусы"
    ]
    if any(w in t for w in lower_words):
        return "Нижняя одежда"
    # Остальные предметы одежды относятся к верхней одежде.
    return "Верхняя одежда"


# явный тип вещи важнее бренда: «Balenciaga Hoodie» — не обувь
TYPE_LOWER_RE = r"\b(?:pants|shorts|jeans|trousers|joggers?|sweatpants|leggings|boxers|briefs|underwear)\b|штаны|брюк|шорты|джинс|трусы|长裤|短裤|裤"
TYPE_TOP_RE = (r"\b(?:hoodies?|jackets?|t[- ]?shirts?|tees?|shirts?|sweatshirts?|sweaters?|coats?|vests?|pullovers?|"
               r"long ?sleeves?|jerseys?|puffer|windbreaker|cardigan|polo(?= shirt))\b|худи|куртк|пухов|футболк|свитшот|лонгслив|卫衣|外套|羽绒服|短袖|长袖")
TYPE_ACC_RE = (r"\b(?:watch(?:es)?|belts?|bags?|backpacks?|wallets?|(?:sun)?glasses|caps?|hats?|beanies?|scarf|scarves|"
               r"bracelets?|necklaces?|gloves?|keychains?)\b|сумк|рюкзак|кошел|ремень|кепк|шапк|шарф|часы|очки|帽子|腰带|手表|眼镜|钥匙扣")
SIZE_RANGE_RE = r"(?<![\d.])(?:3[5-9]|4[0-2])(?:\.5)?\s*[-–—~]\s*4[0-8](?:\.5)?(?!\d)"



# Keep supplier names intact for variant matching, search and order records.

# Long masked spellings can be normalized in both supplied titles and OCR text.
ALIASES = {
    "chromehearts": "Chrome Hearts", "chromeheart": "Chrome Hearts",
    "chromhearts": "Chrome Hearts", "chom": "Chrome Hearts", "chrom": "Chrome Hearts",
    "克罗心": "Chrome Hearts", "supreme": "Supreme", "stussy": "Stussy",
    "offwhite": "Off-White", "newbalance": "New Balance", "blcg": "Balenciaga",
    "balenciaga": "Balenciaga", "nike": "Nike", "adidas": "Adidas",
    "louisvuitton": "Louis Vuitton", "stoneisland": "Stone Island",
    "moncler": "Moncler", "thenorthface": "The North Face", "ralphlauren": "Ralph Lauren",
}
MASKED = re.compile(r"克罗心|(?<![a-z0-9])(?:" + "|".join(
    r"[\s.*_/-]*".join(k) for k in sorted(ALIASES, key=len, reverse=True)
) + r")(?![a-z0-9])", re.I)


def canonical_label(value):
    return MASKED.sub(lambda m: ALIASES[re.sub(r"[\s.*_/-]", "", m[0].lower())], value or "")


# Preserve the spelling used by the brand filter, including unusual capitalisation.
EXTRA_BRANDS = {b.casefold(): b for b in (
    "grounds", "X-Bionic", "Yamatomichi", "Nanamica", "UNDERMYCAR",
    "MLB", "Premiata", "Klättermusen", "Keen", "Vareallday", "Rough Play", "Mertra", "Rhude", "Enfants Riches Déprimés", "Enfants Riches Deprimes", "Numeris",
    "Altra", "Tumi", "ALYX 9SM", "Topologie", "Gramicci", "Nanga", "Umbro", "Outdoor Products",
    "Satoshi Nakamoto", "Grailz", "Junya Watanabe", "Paul & Shark", "Choooself",
    "Saucony", "Alo", "Onitsuka Tiger", "Raf Simons", "Norda", "Mizuno", "Brooks", "Veja",
    "Lanvin", "Alexander McQueen", "Maison Mihara Yasuhiro", "Mihara Yasuhiro", "Vibram",
    "E.R.D", "Purple Brand", "Cole Buxton", "Travis Scott", "Undefeated", "Godspeed", "HUF",
    "WE11DONE", "ICECREAM", "DGK", "Pleasures", "FR2", "Karl Lagerfeld", "Valentino", "RRR123",
    "Mardi Mercredi", "ERL", "Thug Club", "Ksubi", "IH NOM UH NIT", "Kiton", "S/Double",
    "God Selection XXX", "Gant", "Project G/R", "Jil Sander", "House of Errors", "Goldwin",
    "Mastermind", "Aimé Leon Dore", "Under Armour", "Zegna", "FILA", "EMIS", "C.P. Company",
    "Mixed Emotion", "Goldbergh", "Drew House", "Syna World", "Represent", "Vibram FiveFingers",
    "On Running", "Acne Studios", "Alexander Wang", "AMI Paris", "Arte Antwerp",
    "Beams", "Bottega Veneta", "Brain Dead", "Brunello Cucinelli", "Casablanca",
    "Coach", "Columbia", "Dsquared2", "Emporio Armani", "Golden Goose", "Hugo Boss",
    "Human Made", "Kith", "Levi's", "Lululemon", "Maison Kitsuné", "Mammut",
    "Martine Rose", "Max Mara", "Montbell", "Moose Knuckles", "New Era", "NOCTA",
    "Oakley", "Palace", "Pandora", "Sacai", "Salvatore Ferragamo", "Vivienne Westwood",
    "Yohji Yamamoto", "Birkenstock", "Billionaire Boys Club", "Anti Social Social Club",
    "And Wander", "Our Legacy", "Fear of God", "Dr. Martens", "Arc'teryx",
    "Maison Margiela", "Comme des Garçons", "Hoka", "Timberland", "Crocs", "MCM",
    "Barbour", "Bvlgari", "Cartier", "Dickies", "Evisu", "Fred Perry", "Fjallraven",
    "Guess", "Helly Hansen", "Kapital", "Longchamp", "Moschino", "Michael Kors",
    "Montblanc", "Nautica", "Needles", "Neighborhood", "Patta", "Saint Michael",
    "Thrasher", "Tory Burch", "A Bathing Ape", "Sp5der",
)}
CARD_BRAND = re.compile(
    r"\b(?:" + "|".join(re.escape(b) for b in EXTRA_BRANDS) + r")\b|"
    r"\b(?:supreme|s[.*_-]?p[.*_-]?e|tom ford|nike|adidas|new balance|air jordan|jordan|"
    r"asics|reebok|puma|salomon|vans|converse|balenciaga|gucci|dior|prada|louis vuitton|"
    r"maison margiela|rick owens|burberry|moncler|stone island|the north face|stussy|"
    r"ralph lauren|chrome hearts|off[- ]?white|суприм|офф?[- ]?(?:в|у)?айт|найк|адидас|стусси|баленсиага|essential[s]?|fear of god|vetements|corteiz|trapstar|represent|palm angels|gallery dept|patagonia|diesel|kenzo|hellstar|sp5der|jacquemus|miu miu|loro piana|canada goose|under armour|saint laurent|vlone|eric emanuel|denim tears|broken planet|cp company|a bathing ape|bape|carhartt|celine|fendi|ugg|yeezy|"
    r"comme des gar[cç]ons|calvin klein|tommy hilfiger|dolce (?:&|and) gabbana|"
    r"arcteryx|arc'teryx|amiri|lacoste|givenchy|versace|balmain|chanel|loewe|hermes)\b", re.I)
CARD_TYPES = [
    ("Обувь", "Boots", "Ботинки", r"boots?|ботинки|сапоги"),
    ("Обувь", "Loafers", "Лоферы", r"loafers?|лоферы"),
    ("Обувь", "Sandals", "Сандалии", r"sandals?|сандалии"),
    ("Обувь", "Slides", "Шлёпанцы", r"slides?|slippers?|шл[её]панцы"),
    ("Обувь", "Sneakers", "Кроссовки", r"sneakers?|trainers?|кроссовки|кеды"),
    ("Верхняя одежда", "Tracksuit", "Спортивный костюм", r"track[ -]?suits?(?!\s+(?:pants|tops?|jackets?|bottoms?|trousers|hoodies?)\b)|спортивный костюм"),
    ("Верхняя одежда", "Football Kit", "Футбольная форма", r"football kit"),
    ("Верхняя одежда", "Basketball Apparel", "Баскетбольная форма", r"nba basketball(?=\s+\d{8}\b)"),
    ("Верхняя одежда", "Long Sleeve", "Лонгслив", r"long[- ]?sleeves?|лонгслив"),
    ("Верхняя одежда", "Hoodie", "Худи", r"hoodies?|худи"),
    ("Верхняя одежда", "T-Shirt", "Футболка", r"t[- ]?shirts?|tees?|футболка"),
    ("Верхняя одежда", "Shirt", "Рубашка", r"shirts?|рубашка"),
    ("Верхняя одежда", "Sweatshirt", "Свитшот", r"sweatshirts?|свитшот"),
    ("Верхняя одежда", "Sweater", "Свитер", r"sweaters?|свитер"),
    ("Верхняя одежда", "Jacket", "Куртка", r"jackets?|куртка"),
    ("Верхняя одежда", "Vest", "Жилет", r"vests?|жилет"),
    ("Верхняя одежда", "Polo", "Поло", r"polo(?!\s+(?:ralph|sport))|поло"),
    ("Верхняя одежда", "Coat", "Пальто", r"coats?(?!.*\bpants\b)|пальто"),
    ("Верхняя одежда", "Cardigan", "Кардиган", r"cardigans?|кардиган"),
    ("Нижняя одежда", "Skirt", "Юбка", r"(?:long |mini )?skirts?|юбка"),
    ("Нижняя одежда", "Leggings", "Легинсы", r"leggings|леггинсы|легинсы"),
    ("Верхняя одежда", "Yoga Apparel", "Одежда для йоги", r"yoga apparel"),
    ("Верхняя одежда", "Crewneck", "Свитшот", r"crewnecks?"),
    ("Верхняя одежда", "Dress", "Платье", r"dresses|dress(?! (?:shoes?|shirts?|socks?))|платье"),
    ("Нижняя одежда", "Jeans", "Джинсы", r"jeans|джинсы"),
    ("Нижняя одежда", "Shorts", "Шорты", r"shorts|шорты"),
    ("Нижняя одежда", "Pants", "Брюки", r"pants|sweatpants|trousers|joggers?|брюки|штаны"),
    ("Нижняя одежда", "Socks", "Носки", r"socks?|носки"),
    ("Аксессуары", "Tie", "Галстук", r"neckties?|ties?(?=\s*(?:\d{8}\b|$))|галстук"),
    ("Аксессуары", "Scarf", "Шарф", r"scarves|scarfs?|шарф"),
    ("Аксессуары", "Beanie", "Шапка", r"beanies?|шапка"),
    ("Аксессуары", "Headgear", "Головной убор", r"headgear"),
    ("Аксессуары", "Umbrella", "Зонт", r"umbrellas?|зонт"),
    ("Аксессуары", "Earmuffs", "Наушники", r"earmuffs?"),
    ("Аксессуары", "Wristband", "Напульсник", r"wristbands?|напульсник"),
    ("Аксессуары", "Knee Pad", "Наколенник", r"knee pads?|наколенник"),
    ("Аксессуары", "Towel", "Полотенце", r"towels?|полотенце"),
    ("Аксессуары", "Backpack", "Рюкзак", r"backpacks?|рюкзак"),
    ("Аксессуары", "Gloves", "Перчатки", r"gloves?|перчатки"),
    ("Нижняя одежда", "Underwear", "Бельё", r"underwear|underpants|boxers|briefs|трусы"),
    ("Верхняя одежда", "Jersey", "Джерси", r"jerseys?|джерси"),
    ("Аксессуары", "Bag", "Сумка", r"bags?|сумка"),
    ("Аксессуары", "Cap", "Кепка", r"caps?|кепка"),
    ("Аксессуары", "Belt", "Ремень", r"belts?|ремень"),
    ("Аксессуары", "Bracelet", "Браслет", r"bracelets?|браслет"),
    ("Аксессуары", "Necklace", "Ожерелье", r"necklaces?|ожерелье"),
    ("Аксессуары", "Ring", "Кольцо", r"rings?|кольцо"),
    ("Аксессуары", "Earrings", "Серьги", r"earrings?|серьги"),
    ("Аксессуары", "Wallet", "Кошелёк", r"wallets?|кошел[её]к"),
    ("Аксессуары", "Sunglasses", "Солнцезащитные очки", r"sunglasses|солнцезащитные очки"),
    ("Аксессуары", "Jewelry", "Украшения", r"jewel(?:lery|ry)|украшения"),
    ("Аксессуары", "Watch", "Часы", r"watch(?:es)?|часы"),
]
CARD_PATTERN = re.compile(r"\b(?:" + "|".join(f"({p})" for _, _, _, p in CARD_TYPES) + r")\b", re.I)
CARD_DEFAULT = {"Шлёпанцы": ("Slides", "Шлёпанцы"), "Футболки": ("T-Shirt", "Футболка"),
                "Куртки": ("Jacket", "Куртка"), "Кофты": ("Sweatshirt", "Кофта"),
                "Обувь": ("Footwear", "Обувь"), "Верхняя одежда": ("Tops", "Верхняя одежда"),
                "Нижняя одежда": ("Bottoms", "Нижняя одежда"), "Аксессуары": ("Accessories", "Аксессуары")}


def card_type(raw):
    match = CARD_PATTERN.search(raw)
    return CARD_TYPES[match.lastindex - 1][:3] if match else None


@lru_cache(maxsize=8192)
def brand_of(raw):
    match = CARD_BRAND.search(canonical_label(raw))
    if not match:
        return ""
    word = match.group().lower()
    if word in EXTRA_BRANDS:
        return EXTRA_BRANDS[word]
    if word == "суприм" or re.fullmatch(r"s[.*_-]?p[.*_-]?e", word):
        return "Supreme"
    if word.startswith(("off", "оф")):
        return "Off-White"
    return {"найк":"Nike", "адидас":"Adidas", "стусси":"Stussy", "баленсиага":"Balenciaga",
            "fear of god":"Fear of God", "comme des garcons":"Comme des Garçons",
            "comme des garçons":"Comme des Garçons", "dolce and gabbana":"Dolce & Gabbana",
            "ugg":"UGG", "bape":"BAPE", "cp company":"C.P. Company"}.get(word, word.title())


# Only use initialisms in supplier product labels, never in OCR or free-form notes.
BRAND_CODES = {
    "CH": "Chrome Hearts", "LV": "Louis Vuitton", "NB": "New Balance",
    "OW": "Off-White", "TNF": "The North Face", "RL": "Ralph Lauren",
    "SI": "Stone Island", "FOG": "Fear of God", "YSL": "Saint Laurent",
    "CDG": "Comme des Garçons", "CK": "Calvin Klein", "TH": "Tommy Hilfiger",
    "DG": "Dolce & Gabbana", "PA": "Palm Angels", "AJ": "Air Jordan",
}
BRAND_CODE_RE = re.compile(
    r"(?<![^\W_])(?:" + "|".join(r"[.*_ -]?".join(code) for code in BRAND_CODES)
    + r")(?![^\W_])")
BRAND_CODE_SEP = re.compile(r"[.*_ -]")


@lru_cache(maxsize=16384)
def expand_supplier_code(value):
    """Require one unambiguous uppercase code in a product-name position."""
    if not value or not re.search(r"[A-Z]", value):
        return value
    matches = list(BRAND_CODE_RE.finditer(value))
    if len(matches) != 1:
        return value
    match = matches[0]
    before, after = value[:match.start()], value[match.end():]
    if re.match(r"[-_]\d", after) or re.search(r"\d[-_]$", before):
        return value  # e.g. TH-1234 may be a stock code
    if re.search(r"\b(?:batch|sku|size|code|id|art)\s*[:#-]?\s*$", before, re.I):
        return value
    if re.match(r"^\s*(?:batch|factory|version|size|sku|code)\b", after, re.I):
        return value
    if re.search(r"[a-zA-Z]", before) and not card_type(value) and not before.endswith(("[","(","【")):
        return value
    brand = BRAND_CODES[BRAND_CODE_SEP.sub("", match[0])]
    return " ".join((before.rstrip("._- "), brand, after.lstrip("._- "))).strip()


# The supplier hides letters with emoji. Older imports turn each run of
# hidden letters into a space. Keep these patterns out of OCR evidence.
SUPPLIER_MASKS = {
    "GGDB": "Golden Goose", "AI E L N D RE": "Aimé Leon Dore", "U D R A MO R": "Under Armour",
    "VE SA E": "Versace", "CA I K E": "Calvin Klein", "Z G A": "Zegna",
    "M ED E TI N": "Mixed Emotion", "MIHARAYASUHIROMMY": "Maison Mihara Yasuhiro",
    "ST S Y": "Stussy", "S P E E": "Supreme",
    "CH OM HE RTS": "Chrome Hearts", "C RH RTT": "Carhartt",
    "C RT Z": "Corteiz", "RA PH AU EN": "Ralph Lauren",
    "P M A G S": "Palm Angels", "D N MT RS": "Denim Tears",
    "M IS N M R IE A": "Maison Margiela", "L C ST": "Lacoste",
    "G C I": "Gucci", "O W TE": "Off-White",
    "A DI AS": "Adidas", "DI AS": "Adidas", "ON RU I G": "On Running",
    "ON RU": "On Running", "B RB RRY": "Burberry", "RB RRY": "Burberry",
    "B L IA A": "Balenciaga", "BL IA A": "Balenciaga", "B L NC G": "Balenciaga",
    "AIR J RD N": "Air Jordan", "A T YX": "Arc'teryx", "AR E AN W RP": "Arte Antwerp",
    "A EX D R W NG": "Alexander Wang", "BR IN D AD": "Brain Dead",
    "B TT A V N TA": "Bottega Veneta", "BR N L O C CI L I": "Brunello Cucinelli",
    "C LI E": "Celine", "C A H": "Coach", "C A E": "Chanel", "CO M A": "Columbia",
    "C TZ": "Corteiz", "C S BL C": "Casablanca", "C L IN K E N": "Calvin Klein",
    "C N A G EE": "Canada Goose", "C N A G E": "Canada Goose", "D E E": "Diesel", "D Q R D2": "Dsquared2",
    "D LC GA B A": "Dolce & Gabbana", "E P R A M N": "Emporio Armani",
    "GI EN H": "Givenchy", "H R E": "Hermes", "H G B S": "Hugo Boss",
    "H M N MA E": "Human Made", "LE IS": "Levi's", "L UL M N": "Lululemon",
    "L O P A A": "Loro Piana", "MA MA A": "Max Mara", "M MM T": "Mammut",
    "M U M U": "Miu Miu", "M T B L": "Montbell", "MA TI E R E": "Martine Rose",
    "M SE K CK S": "Moose Knuckles", "M S N K S N": "Maison Kitsuné",
    "N C A": "NOCTA", "N W E A": "New Era", "OA L Y": "Oakley", "P A A": "Prada",
    "P LA E": "Palace", "P D RA": "Pandora", "P TAG N A": "Patagonia",
    "S C I": "Sacai", "S 5D R": "Sp5der", "SA T LA E": "Saint Laurent",
}
MASK_GAP = r"[\s.*_/-]+"
SUPPLIER_MASK_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:" + "|".join(MASK_GAP.join(code.split()) for code in sorted(SUPPLIER_MASKS, key=len, reverse=True))
    + r")(?![A-Za-z0-9])", re.I)
WEAR_NOTE = re.compile(
    r"\s*[（(]\s*i\s*['’]?m\s*\d{2,3}\s*cm\s*[,/]?\s*\d{2,3}\s*kg\s*"
    r"[,/]?\s*i\s*wear\s*(?:size\s*)?[a-z0-9]{1,6}\s+in\s+the\s+photo\s*[.。]?\s*[)）]", re.I)


# Only decode short masks at the start of an eight-digit supplier item.
# Never interpret a size in the middle of a title as a brand.
ARTICLE_MASKS = {
    "VA L Y": "Vareallday", "K O": "Kenzo", "F D": "Fendi",
    "K T": "Kith", "M RT A": "Mertra", "R U E": "Rhude", "L E": "Loewe",
    "A I": "AMI Paris", "N K": "Nike", "D O": "Dior", "C.P.": "C.P. Company",
    "DREW": "Drew House", "SYNA": "Syna World",
}
ARTICLE_MASK = re.compile(
    r"^(?P<prefix>\s*(?:1:1\s+)?(?:TOP\s+\d+\s+PANTS\s+)?(?:\d{2,4}\s+)?)"
    r"(?P<mask>" + "|".join(map(re.escape, ARTICLE_MASKS)) + r")(?=\s+.*\b\d{8}\b)")


@lru_cache(maxsize=8192)
def supplier_label(value):
    text = WEAR_NOTE.sub(" ", value or "").replace("🔥", " ").replace("\ufe0f", "")
    text = re.sub(r"(?i)монклер|蒙口|盟可睐|蒙克莱", " Moncler ", text)
    text = re.sub(r"羽绒服|羽絨服", " Down Jacket ", text)
    text = re.sub(r"夹克|夾克|冲锋衣", " Jacket ", text)
    text = re.sub(r"(?i)\bdown[ -]coat\b", "Down Jacket", text)
    if JACKET_RE.search(text):
        text = re.sub(r"(?i)\b(?:m[ ._-]*c[ ._-]*l[ ._-]*r|moncl[e*]r|m[o*]ncl[e*]r|moncl(?:er)?[®™])\b", "Moncler", text)
    text = re.sub(r"(?i)\bpaul\s*&\s*shark\b", "Paul & Shark", text)
    text = re.sub(r"(?i)\bneighbohood\b", "Neighborhood", text)
    text = re.sub(r"^(\d{2,4})(?=C RH RTT\b)", r"\1 ", text)
    if re.match(r"^C\d{3}\b", text, re.I) and JACKET_RE.search(text) and not brand_of(text):
        if re.search(r"\bmaicai\b", text, re.I):
            text = "Arc'teryx " + re.sub(r"\bmaicai\b", "Macai", text, flags=re.I)
        elif re.search(r"\bSV Jacket SV[78]\b", text, re.I):
            text = "Arc'teryx Alpha SV " + text
    # Glued garment types and supplier style numbers should still tokenize.
    text = re.sub(r"\b(CAP|SHIRT|HOODIE|SWEATER|JACKET|SHORTS|PANTS|SOCKS)(?=\d{8}\b)", r"\1 ", text)
    text = re.sub(r"\bKLATTERMUSEN\b", "Klättermusen", text, flags=re.I)
    if re.search(r"\bbatch\b.*\b(?:alpha sv|beta (?:sl|ar|jk)|cerium lt|thorium vest)\b", text, re.I) and not brand_of(text):
        text = "Arc'teryx " + text
        if re.search(r"\balpha sv\s+[78]\s+(?:X?S|M)-X+L\b", text, re.I) and not card_type(text):
            text += " Jacket"
    text = re.sub(r"\bCPCOMPANY\b", "C.P. Company", text, flags=re.I)
    if re.search(r"\b(?:Thorium|Solano)(?: Down)? (?:Hoody|Hoodie|Vest|Jacket)\b", text, re.I) and not brand_of(text):
        text = "Arc'teryx " + text
    if re.search(r"\bTF 20\d\d\b.*\b(?:CU4489|FB7921|IH4302|HV0949)\b", text, re.I):
        text = re.sub(r"\bTF\b", "Nike Tech Fleece", text, count=1)
    text = re.sub(r"(?i)\bBD Batch (?=P-NUM689-\d{3}\b)", "BD Batch Numeris ", text)
    text = re.sub(r"(?i)\brafsimons\b", "Raf Simons", text)
    text = re.sub(r"(?i)\btee(?=_)", "T-Shirt ", text)
    text = re.sub(r"(?i)\bff-white(?=\s+3\.0 off court)", "Off-White", text)
    text = re.sub(r"(?i)\bLP(?=.*\bFA[A-Z]\d{4}(?!\d))", "Loro Piana", text)
    text = re.sub(r"(?i)\bBD Batch GOOSE(?=\s+\d{5}\s+\d\d-\d\d)", "BD Batch Golden Goose", text)
    if "skool" in text.lower() and not brand_of(text):
        text = re.sub(r"(?i)\bBatch Skool(?=\s+\d\d-\d\d\s+VN[0O])", "Batch Vans Skool", text)
    text = re.sub(r"\bVNO00(?=[A-Z0-9]{6}\b)", "VN000", text)
    text = re.sub(r"(?<!\w)(\d{2,4})(?=(?:VA L Y|K O|F D)\s)", r"\1 ", text)
    text = ARTICLE_MASK.sub(lambda m: m["prefix"] + ARTICLE_MASKS[m["mask"]], text)
    text = re.sub(r"^(\s*(?:\d+\s+)?)L(?= & (?:NIGO|YAYOI KUSAMA|THE DARJEELING LIMITED)\b)", r"\1Louis Vuitton", text)
    text = re.sub(r"\bN W BA A E\b", "New Balance", text)
    text = re.sub(r"\bSilde\b", "Slide", text, flags=re.I)
    text = re.sub(r"\bFOOTBALLSWEATER\b", "FOOTBALL SWEATER", text)
    text = re.sub(r"\bBken\b(?=.*\b\d{6,7}\b)", "Birkenstock", text, flags=re.I)
    text = re.sub(r"\bXY Batch BV(?=\s+3\d-4\d)", "XY Batch Bottega Veneta", text, flags=re.I)
    text = re.sub(r"(?i)\b(?:WZ (?:Batch )?)?(?:Five Fingers|Finger Chukka Boot)(?=.*(?:\d{2}[WM]\d{4}|S20MLC1))",
                  "Vibram FiveFingers", text)
    if not re.search(r"the north face", text, re.I) and re.search(r"\b(?:1996 retro nuptse|himalayan goose down 550)\b", text, re.I):
        text = "The North Face " + text
    text = re.sub(r"(?i)\b(?:maison )?mihara yas[u]?hiro\b", "Maison Mihara Yasuhiro", text)
    text = re.sub(r"(?i)\b(?:birken)(?= |$)", "Birkenstock", text)
    text = re.sub(r"(?i)\bPRA(?=.*4E3400)", "Prada", text)
    text = re.sub(r"(?i)\b6&(?:quot;?)?\s*Premium Waterproof Boot(?=.*TB-)", "Timberland 6-Inch Premium Waterproof Boot", text)
    text = re.sub(r"\bJAKCET\b", "JACKET", text, flags=re.I)
    text = re.sub(r"\bHOODY\b", "Hoodie", text, flags=re.I)
    text = re.sub(r"(?<!\w)(N K|D O)(?=\s+(?:& |COTTON |DOWN |SOCKS?|TROUSERS|JEANS|SLIPPERS|SUNGLASSES|JEWELRY|BELT|VEST|SWEATSHIRTS?|COAT|SHIRT|POLO))",
                  lambda m: {"N K":"Nike", "D O":"Dior"}[m[1]], text)
    # Supplier L mask: require price, explicit garment type and eight-digit article.
    text = re.sub(r"^(\s*\d{2,4}\s+)L(?=\s+(?:T-?SHIRTS?|SHIRTS?|HOODIES?|SWEATERS?|SWEATSHIRTS?|JACKETS?|COATS?|PANTS|TROUSERS|JEANS|SHORTS|LONG SLEEVE|POLO)\s+\d{8}\b)", r"\1Louis Vuitton", text)
    text = SUPPLIER_MASK_RE.sub(
        lambda m: SUPPLIER_MASKS.get(re.sub(MASK_GAP, " ", m[0].upper()), m[0]), text)
    # Two remaining letters are useful only as separate supplier tokens. Keep
    # SKU fragments and ordinary words ("do", "nk", "PA") out of these rules.
    text = re.sub(r"(?<!\w)(N K|D O)(?=\s+(?:TF\s+)?(?:T-?SHIRTS?|SWEATERS?|HOODIES?|JACKETS?|PANTS|SHORTS|LONG SLEEVE|SNEAKERS?|BAGS?|CAPS?|SHOES?|TOP|SUIT)\b)",
                  lambda m: {"N K":"Nike","D O":"Dior"}[m[1]], text)
    return canonical_label(text.strip())


def supplier_labels(row):
    name = supplier_label(row["name"])
    hint = supplier_label(row["supplier_hint"])
    desc = row["description"] or ""
    if (row["source"] != "yupoo" or row["title"] or row["album_id"] == "hoodie_main"
            or brand_of(name) or brand_of(hint) or brand_of(desc)):
        return name, hint, desc
    expanded = expand_supplier_code(name)
    expanded_hint = expand_supplier_code(hint)
    field = re.search(r"(?im)^\s*(?:brand|model|бренд|модель)\s*:\s*([^\n|;]+)", desc)
    labelled = expand_supplier_code(field[1]) if field else ""
    candidates = {brand_of(v) for v in (expanded, expanded_hint, labelled)} - {""}
    if len(candidates) != 1:
        return name, hint, desc
    if labelled and not brand_of(expanded_hint):
        expanded_hint = " ".join((expanded_hint, labelled)).strip()
    return expanded, expanded_hint, desc


JACKET_FAMILIES = {
    "Moncler": ("Maya 70", "Maya", "Mayaf", "Montbeliard", "Montgenevre", "Montcla", "Montclar",
                "Maire", "Cardere", "Bady", "Badyfur", "Acorus", "Grimpeurs", "Cluny", "Amiot"),
    "The North Face": ("1996 Retro Nuptse", "1996 Nuptse", "Nuptse", "Baltoro", "Himalayan", "McMurdo"),
    "Arc'teryx": ("Alpha SV", "Alpha AR", "Beta AR", "Beta SL", "Beta LT", "Beta", "Cerium LT",
                  "Cerium", "Macai", "Solano", "Thorium", "Atom LT", "Atom", "Rush", "Sabre"),
    "Canada Goose": ("Expedition", "Chilliwack", "Wyndham", "Langford", "Macmillan", "Crofton"),
    "Patagonia": ("Nano Puff", "Down Sweater", "Torrentshell"),
}
JACKET_MODELS = {b: re.compile(r"\b(?:" + "|".join(m.replace(" ",r"[ -]+") for m in models) + r")\b", re.I)
                 for b, models in JACKET_FAMILIES.items()}


def jacket_info(labels):
    source, hint, desc = labels
    text = " ".join(labels)
    brand = next((brand_of(v) for v in labels if brand_of(v)), "")
    if not brand:
        if re.search(r"\bnuptse\b", text, re.I):
            brand = "The North Face"
        elif re.search(r"\b(?:cerium|macai|solano|alpha sv|beta (?:ar|sl|lt))\b|\b(?:TZ|SJ) batch (?:rush|sabre|beta) jacket\b", text, re.I):
            brand = "Arc'teryx"
        elif re.search(r"\b(?:montbeliard|montgenevre|montcla|mayaf|maya 70)\b", text, re.I):
            brand = "Moncler"
    model = ""
    if brand in JACKET_MODELS and (match := JACKET_MODELS[brand].search(text)):
        key = re.sub(r"[ -]+", " ", match[0]).casefold()
        model = next(m for m in JACKET_FAMILIES[brand] if m.casefold() == key)
    if not model:
        marked = re.search(r"(?i)\b(?:model|модель)\s*[:：]\s*([A-Za-z0-9-]{2,25})\b", text)
        if marked and not brand_of(marked[1]) and not JACKET_RE.search(marked[1]):
            model = marked[1]
    kind = next((label for pattern,label in (
        (r"\b(?:down|puffer|пуховик\w*)\b","Down Jacket / Пуховик"),
        (r"\b(?:parka|парка)\b","Parka / Парка"),
        (r"\b(?:bomber|бомбер\w*)\b","Bomber / Бомбер"),
        (r"\b(?:windbreaker|ветровк\w*)\b","Windbreaker / Ветровка"))
        if re.search(pattern,text,re.I)), "Jacket / Куртка")
    if kind == "Jacket / Куртка":
        if re.search(r"\bfleece\b", source, re.I):
            kind = "Fleece Jacket / Флисовая куртка"
        elif re.search(r"\bdenim\b", source, re.I):
            kind = "Denim Jacket / Джинсовая куртка"
    return brand, " ".join(filter(None,(brand, model, kind)))


def order_item_name(row, resolved=None):
    row, model = resolved if resolved is not None else resolved_product(row)
    if model:
        return model
    if is_tracksuit(row) and not row.get("title"):
        return suit_name(row)
    if not row["title"] and row["source"] == "yupoo" and storefront_section(row) == "Куртки":
        return jacket_info(supplier_labels(row))[1]
    if row.get("_photo_brand"):
        return card_name(" ".join(supplier_labels(row)), row["category"])
    if row["title"]:
        return row["title"]
    name = public_name(row["name"])
    if row["source"] == "yupoo":
        source, hint, desc = supplier_labels(row)
        name = model_name(source)
        brand = brand_of(hint) or brand_of(desc)
        if brand and not brand_of(name):
            name = f"{brand} {name}"
    return english_name(name, row["category"], row["id"])


def suit_name(row):
    brand = brand_of(supplier_label(row["name"])) or brand_of(row.get("supplier_hint"))
    return f"{brand} Tracksuit / Спортивный костюм".strip()


def card_name(raw, category):
    brand = brand_of(raw)
    kind = card_type(raw)
    if kind and ((category == "Кофты" and kind[1] in ("Hoodie", "Sweater", "Sweatshirt"))
                 or (category == "Футболки" and kind[1] in ("T-Shirt", "Long Sleeve", "Polo"))):
        category = kind[0]
    en, ru = kind[1:] if kind and kind[0] == category else CARD_DEFAULT.get(category, ("Item", "Товар"))
    return f"{brand} {en} / {ru}".strip()


MEASURE_RE = re.compile(
    r"(?<!\w)(?:(?:X{0,3}[SML]|\dXL)\s*[:：-]?\s*)?"
    r"(?:chest|bust|waist|length|shoulders?|sleeve|hips?|inseam|стелька|длина|плечи|грудь|талия|рукав|胸围|衣长|肩宽|袖长|腰围)"
    r"\s*[:：=-]?\s*\d{1,3}(?:[.,]\d+)?(?:\s*[-–]\s*\d{1,3})?\s*(?:cm|см|厘米|mm|мм)?(?!\d)", re.I)


def measurements(raw):
    return ", ".join(dict.fromkeys(m.group().strip() for m in MEASURE_RE.finditer(raw or "")))[:450]


def album_description(category, title, html=""):
    visible = re.sub(r"<[^>]*>", " ", re.sub(r"<(script|style)\b.*?</\1>", "", html or "", flags=re.I | re.S))
    return measurements(title + " " + visible) or f"{get_size_type(category)}."


def select_photos(urls, html=""):
    """Keep the cover and prioritize captioned details, then sample the whole album."""
    urls = list(dict.fromkeys(urls))
    if len(urls) <= MAX_PHOTOS_PER_COLOR:
        return urls
    tags = re.findall(r"<img\b[^>]*>", html, re.I)
    details = " ".join(tag for tag in tags if re.search(
        r"tag|label|detail|size chart|measure|бирк|замер|尺码|吊牌|细节|水洗标", tag, re.I))
    selected = {0, 1, len(urls) - 1}
    for i, url in enumerate(urls):
        if len(selected) >= MAX_PHOTOS_PER_COLOR:
            break
        if photo_key(url).split("://")[-1] in details:
            selected.add(i)
    while len(selected) < MAX_PHOTOS_PER_COLOR:
        points = sorted(selected)
        a, b = max(zip(points, points[1:]), key=lambda pair: pair[1] - pair[0])
        selected.add((a + b) // 2)
    return [urls[i] for i in sorted(selected)]


def explicit_category(title: str):
    """Раздел по явным признакам в названии; None — признаков нет."""
    t = re.split(r"\|\s*(?:album|yolo\d*|supplier|whatsapp)|whatsapp", title or "", flags=re.I)[0].lower().replace("ё", "е")
    kind = card_type(t)
    if kind:
        return kind[0]
    shoes = bool(re.search(SIZE_RANGE_RE, t) or label_model(t))
    if re.search(r"\bsocks?\b|носк|袜", t) and not shoes:
        return "Нижняя одежда"
    if re.search(TYPE_TOP_RE, t):
        return "Верхняя одежда"
    if re.search(TYPE_LOWER_RE, t):
        return "Нижняя одежда"
    if re.search(TYPE_ACC_RE, t) and not shoes:
        return "Аксессуары"
    if shoes or re.search(r"\b(?:sneakers?|shoes?|boots?|loafers?|sandals?|slippers?)\b|кроссов|ботин|сапог|鞋|靴", t):
        return "Обувь"
    return None


async def fix_categories_v2(con):
    """Выполняется один раз. Ручные переносы не трогает."""
    await con.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
    if await con.fetchval("SELECT 1 FROM migrations WHERE name='categories_v2'"):
        return
    async with con.transaction():
        rows = await con.fetch("SELECT id,name,category,sizes,category_manual FROM products WHERE source='yupoo'"
                               " AND album_id IS DISTINCT FROM 'hoodie_main'")
        changes = []
        for r in rows:
            cat = r["category"] if r["category_manual"] else (explicit_category(r["name"]) or r["category"])
            letters = not re.search(r"\b(?:3[5-9]|4[0-8])\b", r["sizes"] or "")
            wrong = (cat == "Обувь" and letters) or (cat == "Верхняя одежда" and not letters) or cat != r["category"]
            sizes = r["sizes"]
            if wrong or (cat == "Обувь" and re.search(SIZE_RANGE_RE, r["name"])):
                sizes = parse_sizes_from_title(r["name"], cat)
            if cat != r["category"] or sizes != r["sizes"]:
                changes.append((r["id"], cat, sizes, f"{get_size_type(cat)}."))
        await con.executemany("UPDATE products SET category=$2,sizes=$3,description=$4 WHERE id=$1", changes)
        await con.execute("INSERT INTO migrations(name) VALUES('categories_v2')")
    log.info(f"Исправлены разделы/размеры: {len(changes)}")


def parse_sizes_from_title(title: str, cat: str) -> str:
    t = title or ""
    if cat == "Аксессуары" or (cat == "Нижняя одежда" and any(w in (title or "").lower() for w in ["носк", "sock"])):
        return "Универсальный"

    if cat == "Обувь":
        # Размеры EU: не подставляем буквенные размеры одежды для обуви.
        m_shoe = re.search(r"(?<![\d.])(3[5-9]|4[0-8])(?:\.5)?\s*[-–—~]\s*(3[5-9]|4[0-8])(?:\.5)?(?!\d)", t)
        if m_shoe:
            a, b = int(m_shoe.group(1)), int(m_shoe.group(2))
            if a <= b <= 48:
                return ",".join(str(x) for x in range(a, b + 1))
        nums = re.findall(r"\b(3[5-9]|4[0-8])\b", t)
        if len(nums) >= 2:
            return ",".join(sorted(set(nums), key=int))
        return "36,37,38,39,40,41,42,43,44,45"

    size_map = {
        "xs": "XS", "s": "S", "m": "M", "l": "L", "xl": "XL",
        "2xl": "2XL", "xxl": "2XL", "3xl": "3XL", "xxxl": "3XL",
        "4xl": "4XL", "5xl": "5XL"
    }
    order = ["XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL"]
    m_cl = re.search(
        r"\b(xs|s|m|l|xl|xxl|2xl|xxxl|3xl|4xl|5xl)\s*[-–—]\s*(xs|s|m|l|xl|xxl|2xl|xxxl|3xl|4xl|5xl)\b",
        t, re.I
    )
    if m_cl:
        a = size_map[m_cl.group(1).lower()]
        b = size_map[m_cl.group(2).lower()]
        if a in order and b in order:
            i, j = order.index(a), order.index(b)
            if i <= j:
                return ",".join(order[i:j + 1])
    return "S,M,L,XL,2XL,3XL"


# ===== АНГЛИЙСКИЕ НАЗВАНИЯ =====
# Длинные фразы идут раньше коротких (сортируются по длине ниже).
NAME_TRANSLATIONS = {
    "新百伦": "New Balance", "耐克": "Nike", "阿迪达斯": "Adidas", "亚瑟士": "Asics", "彪马": "Puma",
    "匡威": "Converse", "万斯": "Vans", "萨洛蒙": "Salomon", "巴黎世家": "Balenciaga", "马吉拉": "Maison Margiela",
    "乔丹": "Jordan", "椰子": "Yeezy", "昂跑": "On Running", "古驰": "Gucci", "迪奥": "Dior", "路易威登": "Louis Vuitton",
    "黑白": "Black White", "黑色": "Black", "白色": "White", "灰色": "Grey", "红色": "Red", "蓝色": "Blue",
    "绿色": "Green", "棕色": "Brown", "米色": "Beige", "粉色": "Pink", "黄色": "Yellow", "紫色": "Purple",
    "银色": "Silver", "金色": "Gold", "橙色": "Orange",
    "运动鞋": "Sneakers", "板鞋": "Skate Shoes", "跑鞋": "Running Shoes", "篮球鞋": "Basketball Shoes",
    "帆布鞋": "Canvas Shoes", "马丁靴": "Boots", "雪地靴": "Snow Boots", "凉鞋": "Sandals", "拖鞋": "Slippers",
    "皮鞋": "Leather Shoes", "卫衣": "Hoodie", "外套": "Jacket", "羽绒服": "Down Jacket", "短袖": "T-Shirt",
    "长袖": "Longsleeve", "长裤": "Pants", "短裤": "Shorts", "帽子": "Cap", "袜子": "Socks",
    "кроссовки": "Sneakers", "кеды": "Sneakers", "ботинки": "Boots", "куртка": "Jacket", "пуховик": "Down Jacket",
    "худи": "Hoodie", "свитшот": "Sweatshirt", "футболка": "T-Shirt", "лонгслив": "Longsleeve",
    "штаны": "Pants", "брюки": "Pants", "джинсы": "Jeans", "шорты": "Shorts", "носки": "Socks",
    "кепка": "Cap", "шапка": "Beanie", "сумка": "Bag", "рюкзак": "Backpack", "ремень": "Belt", "часы": "Watch",
    "черные": "Black", "черный": "Black", "белые": "White", "белый": "White", "серые": "Grey", "серый": "Grey",
    "красный": "Red", "синий": "Blue", "зеленый": "Green", "бежевый": "Beige", "коричневый": "Brown",
}
CJK_CYR_RE = r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffefА-Яа-яЁё]+"


TRANSLATION_RULES = tuple((re.compile(re.escape(src), re.I), " " + NAME_TRANSLATIONS[src] + " ")
                          for src in sorted(NAME_TRANSLATIONS, key=len, reverse=True))


def translate_terms(text: str) -> str:
    t = (text or "").replace("ё", "е").replace("Ё", "Е")
    if t.isascii():
        return t
    for pattern, replacement in TRANSLATION_RULES:
        t = pattern.sub(replacement, t)
    return t


SHORT_MODELS = (
    (r"(?:\b(?:Nike\s+)?(?:Air\s+)?)\bA?J ?(\d{1,2})\b", r"Air Jordan \1"),
    (r"(?:\bNike\s+)?\bAF[- ]?1\b", "Nike Air Force 1"),
    (r"(?:\bSalomon\s+)?\bXT[- ]?Q(?:UEST)?\b\s*/?", "Salomon XT-Quest "),
)


def english_name(name: str, category: str, pid) -> str:
    """Название только на английском; в базе ничего не меняется."""
    t = re.sub(CJK_CYR_RE, " ", translate_terms(name))
    for pattern, full in SHORT_MODELS:
        t = re.sub(pattern, full, t, flags=re.I)
    t = re.sub(r"[\[(]\s*[\])]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -_|,.:/&+")
    if len(re.findall(r"[A-Za-z]", t)) < 2:
        return english_fallback_name(category, str(pid))
    return t


def public_name(name: str) -> str:
    """Название для покупателя: без закупочной цены."""
    t = re.sub(STRIP_RE, " ", name or "", flags=re.I)
    t = re.sub(r"[【\[(]\s*[】\])]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -_|,.:") or "Товар"


def model_name(name: str) -> str:
    """Только модель: без фабрики (batch) и размеров."""
    t = public_name(name)
    t = re.sub(r"\bbatch\s*[:：]\s*[A-Za-z0-9]+", " ", t, flags=re.I)
    t = re.sub(r"\b(?=[A-Za-z0-9]*[A-Za-z])[A-Za-z0-9]{1,8}[\s\-_]*batch\b|\bbatch\b", " ", t, flags=re.I)
    t = re.sub(r"\b(?:LJR|PKGOD|PK|H12|G5)\b", " ", t, flags=re.I)
    num = r"(?:3[5-9]|4\d)(?:\.5)?"
    t = re.sub(rf"(?:\b(?:sizes?|eur?)\b\s*[:：]?\s*)?(?<![\d\-]){num}\s*[-–—]\s*{num}(?![\d\-])", " ", t, flags=re.I)
    t = re.sub(rf"\s{num}\s+{num}\s*$", " ", t)
    let = r"(?:XS|S|M|L|XL|XXL|XXXL|2XL|3XL|4XL|5XL)"
    t = re.sub(rf"\b{let}\s*[-–—]\s*{let}\b", " ", t, flags=re.I)
    t = re.sub(r"\bsizes?\b\s*[:：]?", " ", t, flags=re.I)
    t = re.sub(r"[\[(]\s*[\])]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -_|,.:/#&+") or public_name(name)


COLOR_RE = (r"(?<!off-)(?<!off )\b(?:(?:dark|light)\s+)?(?:black|white|grey|gray|blue|red|green|brown|beige|pink|yellow|orange|"
            r"purple|silver|gold|navy|cream|khaki|olive|sail|tan|burgundy|maroon|ivory|charcoal|graphite|"
            r"turquoise|teal|violet|lilac|mint|coral|sand|apricot|multicolor)\b")
GENERIC_NAMES = {"new balance", "maison margiela", "air jordan", "rick owens", "louis vuitton"}
# артикулы: Nike (DD1391-100, 555088-134), Asics (1201A019-108), Adidas (IE3438)
ARTICLE_RE = r"\b(?:[A-Z]{1,3}\d{4}[- ]\d{3}|\d{6}[- ]\d{3}|\d{4}[A-Z]\d{3}(?:[- ]\d{3})?|[A-Z]{2}\d{4})\b"
STYLE_RE = r"\b([A-Z]{2}\d{4}|\d{6})[- ]\d{3}\b"   # первая часть = модель, после дефиса = цвет
SALOMON_RE = r"salomon|\bxt-|speedcross|\bacs\b"


def base_model(name: str) -> str:
    """Название без цвета и артикула: по нему объединяются расцветки."""
    t = re.sub(ARTICLE_RE, " ", name, flags=re.I)
    if re.search(SALOMON_RE, t, re.I):
        t = re.sub(r"\bL?\d{6,8}\b", " ", t)   # у Salomon номер = расцветка
    t = re.sub(COLOR_RE, " ", t, flags=re.I)
    t = re.sub(r"\bcolou?r(?:way)?s?\b", " ", t, flags=re.I)
    t = re.sub(r"(?<!\w)[/&+\-]+(?!\w)|[\[(]\s*[\])]|[,;|]", " ", t)
    return re.sub(r"\s+", " ", t).strip(" -_|,.:/#&+")


# модели обуви: все расцветки и коллаборации одной модели идут в одну карточку
SHOE_MODELS = (
    (r"\bshox[\s-]*tl\b", "Nike Shox TL"),
    (r"\bshox[\s-]*r4\b", "Nike Shox R4"),
    (r"\bshox[\s-]*nz\b", "Nike Shox NZ"),
    (r"\b(?:air[\s-]*force(?:[\s-]*(?:1|one)(?!\d))?|af[\s-]?1(?!\d))", "Nike Air Force 1"),
    (r"\b(?:air[\s-]*jordan|jordan|aj)[\s-]*(\d{1,2})(?![\d.])", "Air Jordan {}"),
    (r"\bsb[\s-]*dunk|\bdunk\b.*\bsb\b", "Nike SB Dunk"),
    (r"\bdunks?\b", "Nike Dunk"),
    (r"\bair[\s-]*max[\s-]*(plus|tn|dn8|dn|\d{1,4})\b", "Nike Air Max {}"),
    (r"\b(?:new[\s-]*balance|nb)\b.*?(?<![A-Za-z0-9-])[A-Z]{0,2}(2002R?|1906[RADL]?|9060|1000|860|99[0-3](?:v\d)?|327|530|550|574|480|740|610|1080|204L)(?!\d)", "New Balance {}"),
    (r"\byeezy\b.*?(?<![A-Za-z0-9-])(350|380|450|500|700|750|slide|foam)(?!\d)", "Adidas Yeezy {}"),
    (r"\b(samba|gazelle|campus|spezial|superstar)\b", "Adidas {}"),
    (r"\bgel[\s-]*(kayano[\s-]*14|1130|1090|nyc)\b", "Asics Gel-{}"),
    (r"\b(blazer|cortez|vomero|p-?6000)\b", "Nike {}"),
    (r"\b(kobe|lebron)[\s-]*(\d{1,2})?\b", "Nike {}"),
    (r"\b(?:balenciaga|blcg)\b.*\b(track|triple[\s-]*s|3xl|10xl|cargo)\b", "Balenciaga {}"),
    (r"\b(xt-?6|xt-?4|speedcross|xt-quest)\b", "Salomon {}"),
    (r"\b(speedcat)\b", "Puma {}"),
    (r"\b(old[\s-]*skool|sk8)\b", "Vans {}"),
    (r"\b(chuck[\s-]*70)\b", "Converse {}"),
    (r"\b(ultra[\s-]*boost)\b", "Adidas {}"),
)


ON_MODEL = re.compile(
    r"(?<![a-z0-9])(?:on[\s-]*(?:running[\s-]*)?|昂跑\s*)?cloud[\s-]*"
    r"(?P<line>monster|surfer|runner|swift|venture|stratus|horizon|vista|flow|flyer|"
    r"boom|ultra|nova|tilt|rock|away|pulse|go|ace|spark|rift|roam|wander|sky|x)?"
    r"[\s-]*(?P<version>[1-9](?:\.[0-9])?)?(?![a-z0-9])", re.I)
ON_SUFFIX = re.compile(
    r"[\s-]*(waterproof|wp|gtx|gore[- ]?tex|hyper|trail|next|peak|echo|"
    r"coast|push|combo|federer|form|void|ease|lux|ad|re|mid|low|high|s|z|[1-9])"
    r"(?![a-z0-9])", re.I)


def on_model(label):
    text = label or ""
    m = ON_MODEL.search(text)
    if not m:
        return None
    line = (m["line"] or "").lower()
    if not line and (not m["version"] or re.match(r"[–—-]\d{2}", text[m.end():])):
        return None
    model = "On Cloud" + (" X" if line == "x" else line)
    if m["version"]:
        model += " " + m["version"]
    pos = m.end()
    while suffix := ON_SUFFIX.match(text, pos):
        part = suffix[1].lower().replace("-", "").replace(" ", "")
        model += " " + {"wp": "Waterproof", "gtx": "GTX", "goretex": "GTX",
                         "ad": "AD"}.get(part, part.title())
        pos = suffix.end()
    return model


def on_card_model(row):
    title = row.get("title") or ""
    if title and not re.fullmatch(r"(?:(?:On(?: Running)?|On Cloud)\s+)?(?:Footwear|Shoes|Sneakers)\s*/\s*(?:Обувь|Кроссовки)|On Cloud", title.strip(), re.I):
        return on_model(title)
    return next((model for field in ("name", "supplier_hint", "description")
                 if (model := on_model(row.get(field)))), None)


@lru_cache(maxsize=8192)
def shoe_model(name: str):
    if model := on_model(name):
        return model
    for pattern, title in SHOE_MODELS:
        m = re.search(pattern, name, re.I)
        if not m:
            continue
        if m.groups():
            if not any(m.groups()):
                continue
            g = " ".join(x for x in m.groups() if x)
            g = g.upper().replace("V", "v") if g[0].isdigit() else g.title()
            title = title.format("2002R" if g == "2002" else g)
        # Low / Mid / High — разные модели; у Air Force 1 «Low» — обычная версия
        h = re.search(r"\b(low|mid|high|hi)\b", name, re.I)
        h = {"hi": "High"}.get(h.group(1).lower(), h.group(1).title()) if h else ""
        if title == "Nike Air Force 1":
            if re.search(r"\bshadow\b", name, re.I):
                title += " Shadow"
            h = "" if h == "Low" else h
        return f"{title} {h}".strip()
    return None


# бренды и общие слова: сами по себе не называют модель
BRAND_RE = (r"\b(?:nike|adidas|puma|asics|reebok|new balance|air jordan|jordan|salomon|vans|converse|balenciaga|gucci|dior|prada|"
            r"louis vuitton|maison margiela|rick owens|wmns|w|sb|air|max|zoom|originals?|sneakers?|shoes?)\b")


EXTRA_COLORS = (r"\b(?:wheat|volt|university|royal|bred|chicago|panda|triple|metallic|neon|rose|sky|wine|coffee|"
                r"camo|denim|off[- ]white(?=\s*$)|men'?s?|women'?s?|unisex|new|version|sneakers?|shoes?|size)\b")


# A six-digit number alone can also be a garment ID. Only match in a
# Salomon label or the specific shoe supplier's batch + article format.
SALOMON_STYLES = {
    code: "Salomon " + family
    for family, codes in {
        "XT-6": "410866 412529 413173 414551 417413 417510 454564 471366 471482 474448 474451 475822 475908 476904 477376 477377 477805 478640 478641 478644 478646 478661 479531 491304 491546 492059",
        "XT-6 ADV": "413949 454666",
        "XT-6 GTX": "416635 474455 474506 475811 475813 478614 492014 492022",
        "XT-6 EXPANSE": "416722 417414 417416 471339 472422 472885 474681 475731 477242 478085 478101 478760 491303",
        "XT-6 Recut": "473057 473058",
        "XT-6 Shadow": "478738 478739",
        "XT-6 Nocturne": "491314",
        "XT-MM6": "479494 491070 491083 491999 492002 492003",
        "X-Alp": "474200 475961 491655",
        "X-Alp MM6": "475361 475362",
        "S/Lab Ultra Glide": "477012",
        "XT-4 OG": "470242 471329 471331 471332 475684 476043 478470 478770 491088",
        "XT-4 Protective": "476748 478769 478771",
        "XT-4 Mule": "475402 478113",
        "XT-4": "492116",
    }.items() for code in codes.split()
}
SALOMON_CONTEXT = re.compile(r"\bsalomon\b|^(?:C\d+\s+)?(?:GX|M|LAB)\s+batch\s+(?:(?:black|white|grey|brown|pink|silver|purple|blue|beige|MM6|T-4)\s+)*L?\d{6}", re.I)
SALOMON_ARTICLE = re.compile(r"(?<![A-Za-z0-9])L?(\d{6})(?:00\d{0,2})?(?!\d)", re.I)

# Keep product lines and variants such as GTX, LED and different generations distinct.
# Exact style references have priority over descriptions reused across albums.
# Restrict numeric codes to footwear supplier labels, not arbitrary inventory IDs.
UGG_STYLES = {
    "1171541": "Astromel", "1184410": "Micro", "1158313": "Classic Twin Seam New Heights",
    "1181470": "Quill",
    "1122553": "Tazz", "1144096": "Tasman Weather Hybrid", "1122170": "Highland",
    "1158311": "Classic Ultra Mini New Heights", "1186330": "Tasman Woven",
    "1179472": "Classic Mini Outpost", "1134991": "Classic Mini Platform",
    "1173930": "Disquette Chalet", "1174512": "Classic Novelty Thermal",
    "1152050": "Burleigh Chelsea", "1103652": "Classic Double Bow Mini",
    "1167612": "Bea Mary Jane", "1179050": "Tasman Outpost", "1184390": "Neumel Distort",
    "1158208": "Neumel High Weather Hybrid", "1151773": "Burleigh Chukka",
    "1016223": "Classic Short II", "1174574": "RetroChic Lace",
}
BOOT_STYLE = re.compile(r"(?<![a-z0-9])(?:W/)?(1\d{6})(?!\d)", re.I)
TIMBERLAND_STYLE = re.compile(r"\bTB-?(?:0?(?:10061|10073)|110061|110073|0A6DD4|0A1TUU)(?=-|\s|$)", re.I)
FOOTWEAR_CONTEXT = re.compile(r"\b(?:ugg|snow boots?|(?:OT|ZS|QH) batch)\b", re.I)


def footwear_style(value):
    if FOOTWEAR_CONTEXT.search(value):
        for article in BOOT_STYLE.findall(value):
            if article in UGG_STYLES:
                return "UGG " + UGG_STYLES[article]
    if re.search(r"\bXC2\.0 Batch 35\.5-48 10061\b", value, re.I):
        return "Timberland 6-Inch Premium Waterproof"
    if re.search(r"\bbape x crocs classic clog sandals\b", value, re.I):
        return "Crocs Classic Clog x BAPE"
    if re.search(r"\bpremium waterproof boot\s+tb(?:1007[2678]|10082|10038|7353[36])\b", value, re.I):
        return "Timberland 6-Inch Premium Waterproof"
    if TIMBERLAND_STYLE.search(value):
        return "Timberland 6-Inch Premium Waterproof"
    if re.search(r"\bTB-?0?(?:23061|32085)\b", value, re.I):
        return "Timberland Waterproof Chukka"
    if re.search(r"\bTB-?07353[78]\b", value, re.I):
        return "Timberland Classic Oxford"
    if re.search(r"\b(?:sandales chypre|chypre sandals?)\b", value, re.I):
        return "Hermes Chypre"
    if re.search(r"\bS20MLC1\b", value, re.I):
        return "Vibram FiveFingers x Suicoke Low Cut"
    if re.search(r"\b18W720[123]\b", value, re.I):
        return "Vibram FiveFingers V-Soul"
    if re.search(r"\bmind\s*001\b", value, re.I):
        return "Nike Mind 001"
    if re.search(r"\bX Batch 3XL (?:SM|SL)\d{4} Slippers\b", value, re.I):
        return "Balenciaga 3XL Mule"
    return None


def footwear_suffix(model):
    if model in ("Nike Mind 001", "Balenciaga 3XL Mule"):
        return "Мюли"
    if model.startswith(("Birkenstock Arizona", "Hermes Chypre")):
        return "Сандалии"
    if model.startswith(("Birkenstock Boston", "Crocs Classic Clog", "UGG Tazz", "UGG Tasman", "UGG Disquette")):
        return "Сабо"
    if model.startswith("Timberland"):
        return "Ботинки"
    if model.startswith(("UGG", "Vibram FiveFingers")):
        return "Обувь"
    if model == "Adidas F50":
        return "Бутсы"
    return "Кроссовки"


SUPPLIER_SHOES = {
    "Maison Mihara Yasuhiro Blakey": r"blakey(?=\s+(?:7\d\d|mmy)\b)",
    "Onitsuka Tiger Mexico 66 SD": r"me\s*xico 66 sd",
    "New Balance 750": r"nb750(?=\s+3\d-4\d)",
    "Mizuno Wave Rider 10": r"wave rider 10",
    "Mizuno Racer S": r"racer s(?=.*d1gh(?:2235|2436))",
    "Mizuno Adventure": r"racer s(?=.*d1gh230110)",
    "Gucci MAC80": r"mac80(?=.*3\d-4\d)",
    "Zegna Triple Stitch": r"triple stitch(?=.*40-4\d)",
    "Moncler Trailgrip": r"trailgrip(?=\s+(?:\d{5} )?40-4\d)",
    "Premiata Steven": r"steven(?=\s+36-45\s+1053\b)",
    "Dior B80 Lounge": r"b80 lounge",
    "Adidas Adipista": r"asipista(?=.*(?:hq|js|ki)\d{4})",
    "Adidas Hyperboost X": r"hyperboost(?=.*kz9621)",
    "Adidas Hyperboost Run": r"hyperboost(?=.*kz1011)",
    "Adidas Adizero Adios Pro Evo 3": r"adizero adios pro evo 3",
    "Adidas Adizero Adios Pro 5": r"adizero adios 5 m(?=.*ki8294)",
    "Raf Simons Ultrasceptre": r"raf(?: simons)? ultrasceptre",
    "Raf Simons Antei Low": r"raf simons (?:antei low|.*?hr74000[16][ls]\d*)",
    "Raf Simons Antei-22": r"raf simons .*?hr740004l\d*",
    "Raf Simons Cylon-21": r"raf simons (?:cylon-21|.*?hr74000[378][ls]\d*)",
    "Asics Gel-Nimbus 28": r"1011c127|1012b899",
    "Asics Gel-Nimbus 29": r"1011c335|1012c060|1011c302",
    "Mizuno Wave Lightning Z8": r"wave lightning z8",
    "Mizuno Wave Prophecy 13.2": r"wave prophecy 13\.2",
    "Numeris Eclipse": r"eclipse(?=.*p-num689)",
    "Numeris Signet": r"(?:batch)?signet(?=.*p-num689)",
    "Adidas Hyperboost Edge": r"hyperboost edge",
    "Adidas Badbo 1.0": r"badbo 1\.0",
    "New Balance Ellipse v1": r"ellipse v1(?=.*melps)",
    "Gucci Cub3d": r"cub3d",
    "Dior B9S": r"bd batch b9s",
    "Puma H-Street": r"puma.*\b403775",
    "Nike Air Max Dawn": r"air max dawn",
    "Keen Zionic ADV": r"zionic adv",
    "Gucci Ace": r"(?:ot batch|gucci) ace(?=\s+3\d-4\d)",
    "Puma H-Street OG": r"puma.*\b403692",
    "Puma Bella UT": r"bella ut",
    "Under Armour Sola": r"sola(?=.*6005284)",
    "Nike Mind 002": r"mind\s*002",
    "Hoka Tor Summit": r"tor summit",
    "Norda 002": r"norda 002",
    "Onitsuka Tiger Runspark": r"runsp\s*ark(?=.*1183b480)",
    "Mizuno Halo Mix TL": r"halo mix tl",
    "Mizuno Halo Mix": r"halo mix(?! tl)(?=.*(?:d1ga|d1gh))",
    "Birkenstock Boston Soft Footbed": r"birken(?:stock)? boston soft footbed|(?:bken|birkenstock|bd batch).*?\b0560771",
    "Bottega Veneta Orbit": r"(?:bv|bottega veneta) orbit|(?:741357|755915)v2x40\d*|816635v55b0\d*|796481v4je1\d*",
    "Maison Mihara Yasuhiro Peterson": r"a(?:01|11)fw702|a04fw729|a15fw723",
    "Maison Mihara Yasuhiro Hank": r"a05fw704(?:fw\d+)?",
    "Maison Mihara Yasuhiro Hank Vintage": r"a09fw734",
    "Maison Mihara Yasuhiro Wayne": r"a08fw708",
    "Maison Mihara Yasuhiro Baker": r"a02fw704|a07fw719",
    "Louis Vuitton Tilted": r"tilted sneaker",
    "Off-White Out Of Office": r"out of offi?ce(?!\s+(?:ooo )?low)",
    "Hoka Clifton 11": r"clifton 11|117657[23](?=-[a-z])",
    "Hoka Clifton Pro": r"clifton pro|11765[13]0(?=-[a-z])",
    "Nike NOCTA Hot Step 2": r"hot step 2|dz7293(?=-\d{3})",
    "Asics Gel-AMMG Trail": r"gel[ -]?ammg trail|1203b274",
    "Asics Gel-AMMG": r"gel[ -]?ammg(?!.*1203b274)|1203b289",
    "Dior B22": r"gc batch b22",
    "Adidas F50": r"f50(?=\s+xh\d{4,})",
    "Adidas Raf Simons Response Trail": r"raf simons response trail(?!\s+2\b)",
    "Numeris Y825": r"(?:numeris|bd batch).*?\by825",
    "On Cloudmonster 3": r"3mg1005\d{4}",
    "On Cloud X 5": r"3(?:mg3008|wg3006)\d{4}",
    "On K-Tech 2": r"3mg1084\d{4}",
    "On Cloudsoma": r"cloudsoma",
    "Vans Knu Skool": r"knu skool|vn0007dq\w{3}",
    "Vans Era 95": r"(?:otw )?era 95|vn000e8t\w{3}",
    "Vans Premium Authentic": r"premium authentic|vn000d9n\w{3}",
    "Vans Authentic 44": r"authentic (?:reissue )?44(?=.*vn0)|vn000d99\w{3}",
    "Vans Slip-On 98": r"slip-on 98(?=.*vn0)|vn000eg1\w{3}",
    "Vans Carver Low": r"vn000z3x\w{3}",
    "Vans Old Skool 36": r"(?:batc)?old skool 36|vn000e8v\w{3}",
    "Vans Old Skool Bolt": r"vn0009q5\w{3}",
    "Altra Timp 5 BOA": r"timp 5 boa",
    "Birkenstock Arizona Soft Footbed": r"(?:bken|birkenstock|bd batch).*?\b0?95130[13]",
    "Converse Chuck 70 High": r"chuck taylor all star 70 hi",
    "Converse Chuck Taylor All Star High": r"chuck taylor all star hi",
    "Adidas Raf Simons Ozweego 3": r"ozweego 3 raf simons",
    "Adidas Raf Simons Ozweego Bunny": r"ozweego bunny raf simons",
    "Adidas Ozweego": r"ozweego(?= (?:[a-z]{1,2}\d{4,5}|raf simons))",
    "Adidas Japan": r"japan(?=.*(?:ih5489|ih5490))|japan m(?=.*(?:kj|ji|jq)\d{4})",
    "The North Face Glenclyffe Urban Low": r"glenclyffe urban(?=.*nf0a8a96)",
    "The North Face Glenclyffe Urban": r"glenclyffe urban",
    "Asics Gel-Kayano 14": r"1203a(?:537|549)|1201a(?:019|457)|1202a105",
    "Asics Gel-NYC": r"1203a(?:383|663)",
    "Asics Gel-DS Trainer 14": r"gel[ -]?ds trainer 14|1203a60[678]",
    "Asics Gel Kinetic 2.0": r"1203a678",
    "Salomon X-Alp MM6": r"xt-alp (?:475361|475362)",
    "Salomon X-Alp": r"xt-alp",
    "Salomon XT-EVO": r"xt-evo",
    "Gucci Screener": r"screener(?=.*3\d-4\d)",
    "Hoka Hopara 2": r"hopara\s*2",
    "Hoka Speedgoat 7": r"speedgoat 7",
    "Dior B23": r"batch b23(?=.*3\d-4\d)",
    "Dior B27": r"batch b27(?=.*3\d-4\d)",
    "Dior B33": r"batch b33(?=.*3\d-4\d)",
    "Saucony ProGrid Guide 7": r"progrid guide\s*7",
    "Mizuno Wave Prophecy": r"wave prophecy(?=\s+3\d-4\d)",
    "Adidas Adizero Evo SL": r"adizero evo sl",
    "Adidas Adizero Boston 13": r"adizero boston 13",
    "Adidas Yeezy Foam": r"foam rnnr",
    "New Balance 2000": r"nb2000",
    "New Balance 983": r"nb983",
    "Louis Vuitton Trainer": r"trainer(?=.*\b1a[a-z0-9]{4}\b)",
    "Converse Chuck 70": r"1970s(?=.*3\d-4\d)",
    "Birkenstock Boston": r"gd batch boston(?=\s+3\d-4\d)",
    "Saucony ProGrid Omni 9": r"(?:pro[ -]?grid\s*)?omni\s*9",
    "Saucony Ride Millennium": r"ride millennium",
    "Adidas Taekwondo": r"taekwondo(?=.*\b[A-Z]{2}\d{4}\b)",
    "Adidas Billie Jean King": r"billie jean king(?=.*\b[A-Z]{2}\d{4}\b)",
    "Adidas Yeezy 350 V2": r"350 (?:boost )?v2",
    "Adidas Raf Simons Response Trail 2": r"response trail 2",
    "Adidas Raf Simons Ozweego 2": r"ozweego 2",
    "Balenciaga Triple S 2": r"triple[ -]?s[. -]?2",
    "Balenciaga Track 3.0 LED": r"track\s*3\.0.*led",
    "Balenciaga Track 3.0": r"track\s*3\.0",
    "Balenciaga Runner": r"runner\s*7\.[05]|7 runner",
    "Balenciaga 3XL": r"x batch 3xl(?=\s+\w*\d{4}\s+(?:[a-z]+\s+)?3\d-4\d)",
    "Balenciaga Defender": r"defender(?=\s+3\d-4\d)",
    "Balenciaga Pocket": r"(?:balenciaga )?pocket (?:sneaker|pocket|27)",
    "Balenciaga Radar": r"balenciaga radar",
    "Balenciaga Jet": r"balenciaga jet",
    "Balenciaga Arena": r"balenciaga arena",
    "Alo Runner": r"a0590u",
    "Alo Sunset": r"a0891u",
    "Alo Sherpa Sunset": r"a1219u",
    "Chanel CC Runner": r"cc runner",
    "Dior B30": r"b30(?=\s+(?:h\d|black|white|grey|blue|navy|brown|beige|3\d-4\d))",
    "Lanvin Curb": r"(?:lanvin )?leather curb(?!.*(?:three generations|3rd))",
    "Lanvin Curb 3": r"(?:lanvin )?leather curb.*(?:three generations|3rd)",
    "Loewe Ballet Runner 2.0": r"ballet runner 2\.0",
    "Off-White Be Right Back": r"be right back",
    "Off-White Out Of Office Low": r"out of offi?ce(?: ooo)? low",
    "Off-White ODSY-2000": r"odsy[ -]?2000",
    "Off-White Off Court Low 3.0": r"3\.0 off court low",
    "On The Roger Pro 3": r"the roger pro 3",
    "On Cloudsolo": r"cloudsolo",
    "Hoka Bondi 9": r"bondi 9",
    "Hoka Stinson 7": r"stinson 7",
    "Asics Gel-Cumulus 16": r"gel[ -]?cumulus 16",
    "Onitsuka Tiger Mexico 66": r"mexico 66(?!\s+(?:sd|slip|sabot))",
    "Nike Air Zoom Pegasus Premium": r"pegasus premium",
    "Nike Mind 001": r"mind\s*001",
    "Nike Mercurial Vapor 16 Elite": r"mercurial vapor 16 elite",
    "Nike Kobe 6": r"kb\s*6",
    "Nike Hot Step Air Terra": r"hot step air terra",
    "Air Jordan Legacy 312": r"312系列合集|air jordan legacy 312",
    "Puma Suede XL": r"suede xl",
    "Brooks Glycerin Max": r"glycerin max(?!\s+2\b)",
    "Moncler Trailgrip GTX": r"trailgrip (?:gore[ -]?tex|gtx)",
    "Norda 001": r"norda 001",
    "Veja Campo": r"veja campo",
    "BAPE Sta": r"bape sta",
    "Prada America's Cup": r"4e3400|america(?:.?|&#x27;?\s*)s cup",
    "Rick Owens Vintage Sneaks": r"rick owens vintage sneaks",
    "Raf Simons Pharaxus": r"raf simons pharaxus",
    "Birkenstock Arizona Birkibuc": r"birken(?:stock)? arizona birkibuc",
    "Saucony Endorphin Elite 3": r"endorphin elite 3",
    "Saucony Endorphin Speed 5": r"endorphin speed 5",
    "Prada PRAX 01": r"prax 0?1",
    "Gucci Rhyton": r"rhyton(?= yo\b)|gucci rhyton",
    "grounds MOOPIE": r"(?:m batch|grounds) moopie(?= (?:black |green |purple )?\d)",
    "Off-White Off Court 3.0": r"3\.0 off court(?! low)|off court 3\.0",
    "Crocs Classic Clog": r"crocs classic clog",
}
SUPPLIER_SHOE_RE = re.compile(r"(?<![a-z0-9])(?:" + "|".join(
    "(" + pattern + ")" for pattern in SUPPLIER_SHOES.values()) + r")(?![a-z0-9])", re.I)
SUPPLIER_SHOE_NAMES = tuple(SUPPLIER_SHOES)


def supplier_shoe(value):
    if SALOMON_CONTEXT.search(value):
        for number in SALOMON_ARTICLE.findall(value):
            if number in SALOMON_STYLES:
                return SALOMON_STYLES[number]
        if re.search(r"\bLAB batch T-4 \d{6}\b", value, re.I):
            return "Salomon XT-4"
    match = SUPPLIER_SHOE_RE.search(value)
    if match:
        return SUPPLIER_SHOE_NAMES[match.lastindex - 1]


# Match model families before the older broad rules. Keep real versions separate.
FAMILY_RULES = tuple((re.compile(r"(?<![a-z0-9])(?:" + pattern + r")(?![a-z0-9])", re.I), label)
    for pattern, label in (
    (r"xt[ -]?6(?:[ -]?(expanse|adv|gtx|gore[ -]?tex|mindful|ft))?", "Salomon XT-6"),
    (r"xt[ -]?4(?:[ -]?(og|adv|gtx))?", "Salomon XT-4"),
    (r"xt[ -]?quest(?:[ -]?(2|adv))?", "Salomon XT-Quest"),
    (r"xt[ -]?pathway(?:[ -]?(2))?", "Salomon XT-Pathway"),
    (r"acs[ -]?(pro|plus)", "Salomon ACS"),
    (r"xa[ -]?pro[ -]?3d(?:[ -]?(v[89]))?", "Salomon XA Pro 3D"),
    (r"speed[ -]?cross(?:[ -]?([1-6]))?", "Salomon Speedcross"),
    (r"(?:maison margiela|mm6|margiela)[ -]+(?:replica|gats?)", "Maison Margiela GAT"),
    (r"(?:lv|louis vuitton)[ -]+trainer(?:[ -]?(maxi|2))?", "Louis Vuitton Trainer"),
    (r"gel[ -]?nimbus[ -]?(\d{1,2})", "Asics Gel-Nimbus"),
    (r"(?:zoom[ -]?)?pegasus[ -]?(\d{1,2})", "Nike Pegasus"),
    (r"(?:salomon[ -]+)?xt[ -]?slate", "Salomon XT-Slate"),
    (r"xt[ -]?pu\.?re", "Salomon XT-PU.RE"),
    (r"gats?|german army trainers?|德训鞋?", "Maison Margiela GAT"),
    (r"super[ -]?star(?:[ -]?(82|ii|2|adv))?", "Adidas Superstar"),
    (r"samba(?:[ -]?(og|adv|xlg|lt))?", "Adidas Samba"),
    (r"gazelle(?:[ -]?(indoor|bold))?", "Adidas Gazelle"),
    (r"campus[ -]?(00s|80s)", "Adidas Campus"),
    (r"stan[ -]?smith", "Adidas Stan Smith"),
    (r"handball[ -]?spezial", "Adidas Handball Spezial"),
    (r"(?:zoom[ -]?)?vomero(?:[ -]?(5|18|plus))?", "Nike Vomero"),
    (r"gel[ -]?kayano[ -]?(\d{1,2})", "Asics Gel-Kayano"),
    (r"gel[ -]?nyc", "Asics Gel-NYC"),
    (r"gel[ -]?1130", "Asics Gel-1130"),
    (r"gel[ -]?kahana[ -]?(\d)", "Asics Gel-Kahana"),
    (r"nb[ -]?(9060|1906[radl]?|2002r?|530|550|574|740|99[0-3](?:v\d)?)", "New Balance"),
))
BAL_FAMILIES = re.compile(r"\b(runner|track|triple[ -]?s|3xl|10xl|cargo|defender|bouncer|reptile|paris sneaker|circuit|stapler|tyrex|hike sneaker|speed trainer|6xl|hype)(?:[ -]?(2(?:\.0)?|led|v2))?\b", re.I)


@lru_cache(maxsize=32768)
def family_model(label):
    value = supplier_label(label).replace("_", " ")
    value = re.sub(r"[‐‑–—]", "-", value)
    value = value.replace("德训鞋", " GAT ").replace("德训", " GAT ")
    if re.search(r"[\u4e00-\u9fff]", value):
        value = translate_terms(value)
    if model := footwear_style(value) or supplier_shoe(value):
        return model
    if re.search(r"\b(?:balenciaga|blcg|bale|巴黎世家)\b", value, re.I):
        if re.search(r"\brunning\b(?!\s+shoes?\b)", value, re.I) and not BAL_FAMILIES.search(value):
            return "Balenciaga Runner"
        if m := BAL_FAMILIES.search(value):
            line = re.sub(r"[ -]", "", m[1].lower())
            line = {"triples":"Triple S", "3xl":"3XL", "10xl":"10XL", "6xl":"6XL",
                    "tyrex":"Tyrex"}.get(line, m[1].title())
            version = (m[2] or "").upper()
            return ("Balenciaga " + line + " " + version).strip()
    for pattern, model in FAMILY_RULES:
        if m := pattern.search(value):
            suffix = (m[1] or "").upper() if m.groups() else ""
            if suffix in ("GORETEX", "GORE-TEX", "GORE TEX"):
                suffix = "GTX"
            if suffix == "2002":
                suffix = "2002R"
            return (model + " " + suffix).strip()
    return shoe_model(value)


@lru_cache(maxsize=32768)
def label_model(label):
    if not label:
        return None
    kind = card_type(label)
    if kind and kind[0] != "Обувь":
        return None
    if kind and kind[1] != "Sneakers":
        return footwear_style(label)
    if re.search(TYPE_TOP_RE + "|" + TYPE_LOWER_RE + "|" + TYPE_ACC_RE, label, re.I):
        return None
    return family_model(label)


def source_shoe_name(name, brand):
    """Keep unfamiliar named models, without promoting stock codes or generic labels."""
    if re.search(r"(?i)\b(?:batch|^)\s*(?:RO / Rick Owens|Alexander McQueen|Golden Goose(?: Deluxe Brand)?)\s*(?:\d+|Black|Pink|Green)?$", name):
        return None
    if re.search(r"(?i)\b(?:Vibram FiveFingers|Bottega Veneta|Birkenstock)\b", name) and not shoe_core(CARD_BRAND.sub(" ", name)):
        return None
    if re.search(r"(?i)\b(?:Loro Piana|Vans Skool)\b", name) and re.search(
            r"(?i)\b(?:FA[A-Z]\d{4}|VN0\w{7,8})", name):
        return None
    if not brand or re.search(r"(?i)https?://|whatsapp|telegram|@|yupoo", name):
        return None
    name = re.sub(r"^C\d+\s+", "", name)
    if re.search(r"\bgolden goose(?: deluxe brand)?(?: \d+| Green| Pink| Black)?$", name, re.I):
        return None
    core = CARD_BRAND.sub(" ", base_model(model_name(name)))
    core = re.sub(r"\b(?:sneakers?|shoes?|trainers?|footwear|unisex|running|casual|sports?|"
                  r"basketball|leather|skate|athletic|canvas|new|version|style|men|women|"
                  r"batch|product|clothing|originals?|size|model|colour|color|sku|item|"
                  r"low|mid|high|classic|logo|basic|outdoor|fashion|mesh|quality)\b", " ", core, flags=re.I)
    core = re.sub(r"\b(?:p?\d{3,}|[a-z]*\d{5,}[a-z]*)\b", " ", core, flags=re.I)
    core = " ".join(core.strip(" -_/,#.").split())
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .-]{1,40}", core)
            or not re.search(r"[A-Za-z]{3}", core) or len(core.split()) > 4):
        return None
    height = re.search(r"\b(low|mid|high)\b", name, re.I)
    return f"{brand} {core}" + (" " + height[1].title() if height else "")


def resolved_product(row):
    """Share evidence and category between the shop and new orders. Never edit stored rows."""
    if row["source"] != "yupoo" or row["album_id"] == "hoodie_main":
        return row, None
    title = (row["title"] or "").strip()
    generic = re.fullmatch(r"(?:Footwear|Sneakers|Shoes|Tops)\s*/\s*(?:Обувь|Кроссовки|Верхняя одежда)|On Cloud",
                           CARD_BRAND.sub("", title).strip(), re.I)
    name, hint, desc = supplier_labels(row)
    fields = [name, hint, desc]
    if title and not generic:
        fields = [title]
    kind = next((k for v in fields[:2] if (k := card_type(v or ""))), None)
    model = None
    sneaker = (not kind or kind[1] == "Sneakers") and not re.search(
        TYPE_TOP_RE + "|" + TYPE_LOWER_RE + "|" + TYPE_ACC_RE, fields[0], re.I)
    brand = ""
    if kind and kind[0] == "Обувь" and not sneaker:
        model = next((v for field in fields if field and (v := footwear_style(field))), None)
    if sneaker:
        brand = next((b for v in [title, *fields] if (b := brand_of(v))), "")
        for field in fields:
            if not field:
                continue
            model = label_model(field)
            if not model and brand and not brand_of(field):
                model = label_model(brand + " " + field)
            if model:
                break
    category = row["category"]
    if not row.get("category_manual") and category not in SPECIAL_SECTIONS and (not title or generic or kind or model):
        category = "Обувь" if model else (explicit_category(fields[0]) or
                    (explicit_category(hint) if len(fields) > 1 else None) or category)
    # Brand and stock number alone can identify footwear in these supplier
    # formats, but cannot justify assigning the whole brand a single model.
    if (not model and sneaker and not title and not row.get("category_manual")
            and category == "Верхняя одежда" and re.search(
                r"^(?:C\d+\s+)?(?:(?:\w+\s+)?Batch\s+)?(?:Numeris P-NUM689-\d{3}|Golden Goose(?: Deluxe Brand)?(?: \d+| Green| Pink| Black)?|"
                r"(?:Maison )?Mihara Yasuhiro\s+No\.?\s*\d+)$", name, re.I)):
        category = "Обувь"
    if (not model and sneaker and category == "Обувь" and (not title or generic)
            and not row.get("category_manual") and explicit_category(name) in (None, "Обувь")):
        model = source_shoe_name(name, brand)
    if not row.get("category_manual") and category == "Обувь" and model in ("Nike Mind 001", "Balenciaga 3XL Mule"):
        category = "Шлёпанцы"
    if (category in ("Верхняя одежда", "Нижняя одежда") and row["category"] == "Обувь"
            and row.get("sizes") and re.search(r"\b(?:3[5-9]|4[0-8])\b", row["sizes"])):
        row = dict(row, sizes=parse_sizes_from_title(name, category))
    if category == "Аксессуары" and category != row["category"] and row.get("sizes"):
        row = dict(row, sizes="Универсальный")
    if category != row["category"] or (generic and model and category in ("Обувь", "Шлёпанцы")):
        row = dict(row, category=category, title=None if generic and model else row["title"])
    if category in ("Обувь", "Шлёпанцы") and row.get("sizes") and not row.get("category_manual"):
        if re.search(SIZE_RANGE_RE, name) and not re.search(r"\b(?:3[5-9]|4[0-8])\b", row["sizes"]):
            row = dict(row, sizes=parse_sizes_from_title(name, category))
    allowed_slide = category == "Шлёпанцы" and model in ("Nike Mind 001", "Balenciaga 3XL Mule")
    if (category != "Обувь" and not allowed_slide) or (title and not generic and not on_model(title)):
        model = None
    return row, model


def shoe_core(name: str) -> str:
    """Ключ модели: без цветов, артикулов, номеров поставщика и общих слов."""
    t = base_model(model_name(name)).lower()
    t = re.sub(EXTRA_COLORS, " ", t, flags=re.I)
    t = re.sub(BRAND_RE, " ", t)
    words = [w for w in re.findall(r"[a-z0-9]+", t)
             if not (len(w) >= 5 and any(c.isdigit() for c in w)) and not re.fullmatch(r"p\d{2,4}", w)]
    core = "".join(words)
    return core if re.search(r"[a-z]{2}", re.sub(r"low|mid|high", "", core)) else ""


def variant_key(category, name):
    if category == "Обувь" and (model := shoe_model(name)):
        return category, model
    # «Running Shoes» без модели — не название: такие не объединяем
    if category == "Обувь" and re.fullmatch(r"(?:(?:running|basketball|skate|canvas|leather|casual|sports?)\s*)?(?:shoes|sneakers)?",
                                            base_model(model_name(name)).lower()):
        return None
    if category == "Обувь" and (core := shoe_core(name)):
        return category, core
    base = base_model(name).lower()
    compact = re.sub(r"[\s\-_]+", "", base)
    # обувь с понятным названием модели объединяется независимо от артикула
    if category == "Обувь":
        core = " ".join(re.sub(BRAND_RE, " ", base).split())
        if re.search(r"[a-z]{2}", re.sub(r"\b(?:low|mid|high)\b", "", core)):
            return category, re.sub(r"[\s\-_]+", "", core)
    code = re.search(STYLE_RE, name, re.I)
    # без Low/Mid/High в названии разные модели отличаем по первой части артикула
    if code and not re.search(r"\b(?:low|mid|high)\b", base):
        return category, compact, code.group(1).upper()
    if base in GENERIC_NAMES or (len(base.split()) < 2 and base != "gats"):
        return None
    return category, compact


# ручные объединения: все товары с этим словом в названии идут в одну карточку.
# Порядок важен: «BLCG Defender» попадёт в Defender, а не в BLCG
MERGE_RULES = (
    ("Обувь", r"\bgats\b", "Gats"),
    ("Обувь", r"\bdefender\b", "Defender"),
    ("Обувь", r"\b(?:balenciaga|blcg)\b.*\brunning\b|(?<!\bon )\brunning\b(?!\s+shoes?\b)", "Running"),
    ("Обувь", r"\bblcg\b", "BLCG"),
    ("Верхняя одежда", r"\bhellstar\b", "HELLSTAR"),
    ("Верхняя одежда", r"\bamiri\b", "AMIRI"),
)
TSHIRT_RE = r"\bt[- ]?shirts?\b|\btees?\b|футболк|短袖|T恤"


def merge_title(category: str, name: str, description: str = ""):
    for cat, pattern, title in MERGE_RULES:
        if category == cat and re.search(pattern, name, re.I):
            return title
    # Clothing объединяем только для футболок
    if (category == "Верхняя одежда" and re.search(r"\bclothing\b", name, re.I)
            and re.search(TSHIRT_RE, f"{name} {description}", re.I)):
        return "Clothing"
    return None


def normalize_sizes(category: str, sizes: str) -> str:
    """Чинит размеры обуви: «35,47» — это диапазон, «Универсальный» — ошибка импорта."""
    if category not in ("Обувь", "Шлёпанцы"):
        return sizes
    parts = [x.strip() for x in (sizes or "").split(",") if x.strip()]
    nums = [int(x) for x in parts if x.isdigit()]
    if len(parts) == 2 and len(nums) == 2 and nums[1] - nums[0] >= 5:
        return ",".join(str(x) for x in range(nums[0], nums[1] + 1))
    if not parts or all(not re.search(r"\d", x) for x in parts):
        return ",".join(str(x) for x in range(36, 46))
    return sizes


VARIANT_FIELDS = ("price", "price_mdl", "price_usd", "price_eur", "sizes", "description")


# такие названия не говорят, что это за вещь: по ним не объединяем
VAGUE_WORDS = set(("nike adidas puma asics new balance air jordan maison margiela rick owens louis vuitton gucci dior prada "
                   "balenciaga salomon vans converse running basketball skate canvas leather casual sport sports shoes shoe "
                   "sneakers sneaker clothing hoodie jacket down shirt t pants shorts jeans cap beanie bag backpack belt watch "
                   "socks sweatshirt longsleeve boots snow sandals slippers bottomwear accessory product "
                   "black white grey red blue green brown beige pink yellow purple silver gold orange").split())


def name_key(category, label):
    words = re.findall(r"[a-zа-я0-9]+", (label or "").lower())
    if not words or all(w in VAGUE_WORDS for w in words):
        return None
    return category, "name", " ".join(words)


def merge_same_names(data):
    """Карточки с одинаковым названием в одном разделе получают общий ключ."""
    by_name = {}
    for it in data:
        nk = name_key(it["category"], it["_title"] or it["name"])
        if nk:
            key = by_name.setdefault(nk, it["_key"] or nk)
            it["_key"] = key


def group_variants(items):
    groups = {}
    for it in items:
        groups.setdefault(it.pop("_key", None) or it["id"], []).append(it)
    out = []
    for members in groups.values():
        head = members[0]
        display = head.get("_display")
        desc = head["description"]
        for member in members:
            member.pop("_display", None)
        titles = [m.pop("_title", None) for m in members]
        manual = next((x for x in [m.pop("_manual", None) for m in members] if x), None)
        head["ids"] = [m["id"] for m in members]
        if len(members) > 1:
            photos, src, info = {}, {}, {}
            for m in members:
                variants = [(k, v) for k, v in m["color_photos"].items() if v] or [("", [m["photo_url"]])]
                found = " ".join(re.findall(COLOR_RE, m["name"], re.I)).title()
                for key, arr in variants:
                    if found and len(variants) == 1:
                        label = found
                    elif key not in ("", "Стандарт"):
                        label = key
                    elif code := re.search(ARTICLE_RE + r"|\b\d{6}\b", m["name"], re.I):
                        label = code.group(0)
                    else:
                        label = f"Расцветка {len(photos) + 1}"
                    label, n, first = label[:26], 2, label[:26]
                    while label in photos:
                        label, n = f"{first} {n}", n + 1
                    photos[label], src[label] = arr, [m["id"], key]
                    info[label] = {f: m.get(f) for f in VARIANT_FIELDS}
            name = titles[0] or (head["category"] == "Обувь" and shoe_model(head["name"])) or base_model(head["name"])
            # поиск по артикулу и названию любой расцветки
            head["search"] = " ".join(dict.fromkeys(" ".join(m["name"] for m in members).split()))
            head.update(name=name, description=f"Model: {name}", color_photos=photos,
                        colors=",".join(photos), color_src=src, variants=info)
        if display and not manual:
            head.setdefault("search", head["name"])
            head.update(name=display, description=desc)
        if manual:
            measures = measurements(desc)
            head.setdefault("search", head["name"])
            head.update(name=manual, description=manual + (f" · Замеры: {measures}" if measures else ""))
        out.append(head)
    return out


def parse_price_sizes_cat(title: str, aid: str = ""):
    title = supplier_label(title)
    price_cny = YUPOO_FIXED_CNY
    m_p = re.search(PRICE_RE, title or "", re.I)
    if m_p:
        try:
            price_cny = float((m_p.group(1) or m_p.group(2)).replace(",", "."))
        except Exception:
            pass

    cat = explicit_category(title) or guess_category(title)
    sizes = parse_sizes_from_title(title, cat)
    clean_name = public_name(clean_yupoo_title(title))
    if cat == "Обувь" and (model := label_model(title)) and not label_model(clean_name):
        clean_name = model + " " + clean_name
    latin_name = re.sub(r"[^A-Za-zéÉçÇ'0-9\s\-_/&+()\[\].,:#]+", " ", clean_name)
    latin_name = re.sub(r"\s+", " ", latin_name).strip()
    if len(latin_name) < 3 and latin_name not in BRAND_CODES:
        latin_name = english_fallback_name(cat, aid or str(abs(hash(title or "item")) % 10000))
    return price_cny, sizes, cat, latin_name[:120]


async def _http_get(url: str, headers: dict = None, timeout: int = 10) -> str:
    try:
        async with ClientSession(headers=headers or {}) as s:
            async with s.get(url, timeout=timeout, allow_redirects=True) as r:
                if r.status == 200:
                    return await r.text(errors="ignore")
    except Exception:
        pass
    return ""


yupoo_limit = asyncio.Semaphore(4)


async def fetch_text_parallel(url: str):
    m = re.search(r"https?://([a-zA-Z0-9\-]+)\.x\.yupoo\.com", url)
    store = m.group(1) if m else "unknown"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
        "Referer": f"https://{store}.x.yupoo.com/" if store != "unknown" else "https://yupoo.com/",
    }
    # без uid=1 Yupoo вместо альбома отдаёт «album is not exist»
    if re.search(r"/albums/\d+", url) and "uid=" not in url:
        url += ("&" if "?" in url else "?") + "uid=1"
    for pause in (0, 3, 8):
        await asyncio.sleep(pause)
        async with yupoo_limit:  # не больше 4 запросов сразу, иначе Yupoo блокирует
            html = await _http_get(url, headers=headers, timeout=20)
        if html and len(html) > 1000 and "album is not exist" not in html:
            return html, "direct", f"direct:{len(html)}"
    html = await _http_get(f"https://r.jina.ai/{url}", timeout=15)
    if html and len(html) > 500:
        return html, "jina", f"jina:{len(html)}"
    html = await _http_get(f"https://api.codetabs.com/v1/proxy?quest={quote(url, safe='')}", timeout=15)
    return html, "ct", f"ct:{len(html)}"


def extract_all_album_photos(html: str):
    """Извлекает все изображения Yupoo, включая lazy-load/data-src и URL в JSON."""
    raw = str(html or "")
    raw = (raw.replace("\\/", "/").replace("\\u002f", "/")
              .replace("\\u002F", "/").replace("&amp;", "&")
              .replace("\\x3D", "=").replace("\\u003d", "="))
    # Сначала берём полные URL, не требуя расширение в конце пути:
    # у Yupoo часть ссылок содержит параметры или суффиксы размера.
    patterns = [
        r"https?://photo\.yupoo\.com/[^\s\"'<>\\]+",
        r"//photo\.yupoo\.com/[^\s\"'<>\\]+",
        r"photo\.yupoo\.com/[^\s\"'<>\\]+",
        r"(?:src|data-src|data-origin-src|data-original|data-lazy-src|content)\s*=\s*[\"']([^\"']*photo\.yupoo\.com[^\"']*)",
    ]
    candidates = []
    for pat in patterns:
        for m in re.finditer(pat, raw, re.I):
            candidates.append(m.group(1) if m.lastindex else m.group(0))
    norm, seen = [], set()
    for item in candidates:
        item = item.strip().rstrip(";,.)]}")
        item = item.replace("\\/", "/").replace("&amp;", "&")
        # Отбрасываем аватары/иконки, оставляем изображения товара.
        ni = normalize_img(item)
        if not ni or "photo.yupoo.com/" not in ni.lower():
            continue
        if not re.search(r"\.(?:jpg|jpeg|png|webp)(?:[?#].*)?$", ni, re.I):
            continue
        key = ni.split("?", 1)[0]
        if key not in seen and not any(x in key.lower() for x in ("avatar", "logo", "icon")):
            seen.add(key)
            norm.append(ni)
    return norm


def extract_category_albums(html: str):
    html = str(html or "").replace("\\/", "/").replace("\\u002f", "/").replace("\\u002F", "/").replace("&amp;", "&")
    albums = []
    seen = set()

    for m in re.finditer(r'<a[^>]+album__main[^>]*>.*?</a>', html, re.I | re.S):
        block = m.group(0)
        hm = re.search(r'href=["\']([^"\']+)["\']', block, re.I)
        if not hm:
            continue
        idm = re.search(r"/albums/(\d+)", hm.group(1))
        if not idm:
            continue
        aid = idm.group(1)
        if aid in seen:
            continue
        seen.add(aid)
        tm = re.search(r'title=["\']([^"\']+)["\']', block, re.I) or re.search(r'alt=["\']([^"\']+)["\']', block, re.I)
        title = re.sub(r"<[^>]+>", "", tm.group(1)).strip() if tm else ""
        cm = re.search(r'(?:data-src|data-origin-src|src)=["\']([^"\']*photo\.yupoo\.com[^"\']+)["\']', block, re.I)
        cover = normalize_img(cm.group(1)) if cm else ""
        albums.append({"album_id": aid, "name": title, "cover_url": cover})

    # Also collect album links from collection cards rendered as data attributes
    # or embedded JSON. Keep the first pass results and merge unique IDs.
    pos_list = []
    for m in re.finditer(r"/albums/(\d+)", html, re.I):
        pos_list.append((m.start(), m.group(1)))

    img_matches = list(re.finditer(r'(?:https?:)?//?[^\s"\'<>\\\)]*photo\.yupoo\.com/[^\s"\'<>\\\)]+?\.(?:jpg|jpeg|png|webp)', html, re.I))

    for pos, aid in pos_list:
        if aid in seen:
            continue
        seen.add(aid)
        best_img = ""
        best_dist = 10**9
        for im in img_matches:
            dist = abs(im.start() - pos)
            if dist < best_dist and dist < 3000:
                best_dist = dist
                best_img = normalize_img(im.group(0))
        win = html[max(0, pos - 500):min(len(html), pos + 500)]
        tm = re.search(r'title=["\']([^"\']{2,200})["\']', win, re.I) or re.search(r'alt=["\']([^"\']{2,200})["\']', win, re.I)
        title = re.sub(r"<[^>]+>", "", tm.group(1)).strip() if tm else ""
        albums.append({"album_id": aid, "name": title, "cover_url": best_img})

    return albums


def extract_album_page_info(html: str, aid: str, store: str, title_only=False):
    html = str(html or "").replace("\\/", "/").replace("\\u002f", "/").replace("\\u002F", "/").replace("&amp;", "&")
    title = ""
    tm = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if tm:
        title = re.sub(r"<[^>]+>", "", tm.group(1)).strip()
    title = re.sub(r"\s*\|\s*.*yupoo.*$", "", title, flags=re.I).strip()
    if not title or title.lower() in ("yupoo", "album", "albums") or title.upper().startswith("IMG_"):
        title = f"Product {store} #{aid}"
    if title_only:
        return title, ""
    img_url = ""
    og = re.search(r'(?:property|name)=["\']og:image["\'][^>]*content=["\']([^"\']+)', html, re.I) or re.search(r'content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']og:image["\']', html, re.I)
    if og:
        img_url = normalize_img(og.group(1))
    if not img_url:
        imgs = extract_all_album_photos(html)
        if imgs:
            img_url = imgs[0]
    return title, img_url


def get_webpage_img_and_title(message: types.Message):
    title, img = "", ""
    wp = getattr(message, "web_page", None)
    if wp:
        title = getattr(wp, "title", "") or getattr(wp, "description", "") or ""
        photo = getattr(wp, "photo", None)
        if isinstance(photo, list) and photo:
            img = getattr(photo[-1], "url", "") or ""
        elif photo:
            img = getattr(photo, "url", "") or ""
        if not img:
            thumb = getattr(wp, "thumbnail", None)
            if thumb:
                img = getattr(thumb, "url", "") or ""
    return title, img


async def fetch_fx_rates():
    global FX
    try:
        async with ClientSession() as s:
            async with s.get("https://open.er-api.com/v6/latest/CNY", timeout=8) as r:
                d = (await r.json()).get("rates") or {}
                if d.get("CNY") and d.get("RUB") and d.get("USD") and d.get("EUR") and d.get("MDL"):
                    FX = {
                        "CNY": 1.0,
                        "RUB": float(d["RUB"]),
                        "EUR": float(d.get("EUR", 0.128)),
                        "USD": float(d["USD"]),
                        "MDL": float(d.get("MDL", 2.45)),
                    }
    except Exception as e:
        log.warning(f"FX: {e}")


async def download_thumb(url: str) -> bytes:
    try:
        async with ClientSession() as session:
            async with session.get(url, timeout=10) as resp:
                if resp.status == 200:
                    return await resp.read()
    except Exception:
        pass
    return b""


def classify_pixel_color(r: float, g: float, b: float) -> str:
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    h *= 360.0
    if s < 0.16 or v < 0.12:
        if v < 0.28:
            return "Черный"
        if v > 0.78:
            return "Белый"
        if v < 0.42:
            return "Темно-серый"
        return "Серый"
    if h < 15 or h >= 340:
        if v > 0.65 and s < 0.45:
            return "Бежевый"
        if v < 0.45:
            return "Коричневый"
        if s > 0.55 and v > 0.45:
            return "Красный"
        return "Бордовый"
    if h < 40:
        if v < 0.45:
            return "Коричневый"
        if s < 0.35 and v > 0.65:
            return "Бежевый"
        return "Оранжевый"
    if h < 68:
        if s < 0.45 and v < 0.65:
            return "Хаки"
        if v > 0.65 and s > 0.45:
            return "Желтый"
        return "Бежевый"
    if h < 165:
        if v < 0.38:
            return "Темно-зеленый"
        return "Зеленый"
    if h < 200:
        if v < 0.5:
            return "Синий"
        return "Голубой"
    if h < 250:
        if v < 0.35:
            return "Темно-синий"
        return "Синий"
    if h < 290:
        return "Фиолетовый"
    return "Розовый"


def detect_color_from_image_bytes(data: bytes) -> str:
    try:
        img = Image.open(io.BytesIO(data)).convert("RGB")
        w, h = img.size
        crop = img.crop((int(w * 0.22), int(h * 0.22), int(w * 0.78), int(h * 0.78)))
        crop = crop.resize((40, 40))
        counts = {}
        for px in crop.getdata():
            c = classify_pixel_color(*px)
            counts[c] = counts.get(c, 0) + 1
        if not counts:
            return "Стандарт"
        return max(counts.items(), key=lambda kv: kv[1])[0]
    except Exception:
        return "Стандарт"


async def group_photos_by_color(photos):
    if len(photos) <= MAX_PHOTOS_PER_COLOR:
        return {"Стандарт": photos[:MAX_PHOTOS_PER_COLOR]}

    max_analyze = min(len(photos), 80)
    step = max(1, len(photos) // max_analyze)
    indices = list(range(0, len(photos), step))[:max_analyze]

    tasks = [download_thumb(thumb_url(photos[idx])) for idx in indices]
    blobs = await asyncio.gather(*tasks)

    by_color = {}
    for idx, blob in zip(indices, blobs):
        if not blob:
            continue
        color = detect_color_from_image_bytes(blob)
        by_color.setdefault(color, []).append(photos[idx])

    if not by_color:
        return {"Стандарт": photos[:MAX_PHOTOS_PER_COLOR]}

    sorted_colors = sorted(by_color.items(), key=lambda kv: -len(kv[1]))
    if len(sorted_colors) > MAX_COLORS:
        merged = sorted_colors[:MAX_COLORS - 1]
        rest = []
        for _, arr in sorted_colors[MAX_COLORS - 1:]:
            rest.extend(arr)
        merged.append(("Другие", rest))
        sorted_colors = merged

    groups = {}
    for color, arr in sorted_colors:
        if arr:
            groups[color] = arr[:MAX_PHOTOS_PER_COLOR]
    return groups or {"Стандарт": photos[:MAX_PHOTOS_PER_COLOR]}


async def upsert_product(con, category, name, description, price_rub, price_cny, photo_url, sizes, colors, source, album_id, photo_id=None, color_photos=None):
    row = await con.fetchrow("SELECT id FROM products WHERE album_id=$1 ORDER BY id LIMIT 1", album_id)
    if row:
        await con.execute(
            """UPDATE products SET category=CASE WHEN category_manual THEN category ELSE $2 END, name=$3, description=$4, price=$5, price_cny=$6,
               photo_url=CASE WHEN photos_manual THEN photo_url ELSE $7 END, sizes=$8,
               colors=CASE WHEN photos_manual THEN colors ELSE $9 END, source=$10, active=1,
               color_photos=CASE WHEN photos_manual THEN color_photos ELSE $11 END WHERE id=$1""",
            row["id"], category, name, description, price_rub, price_cny, photo_url, sizes, colors, source, color_photos
        )
        return row["id"], False
    pid = await con.fetchval(
        """INSERT INTO products(category,name,description,price,price_cny,photo_id,photo_url,sizes,colors,source,active,album_id,color_photos)
           VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,1,$11,$12) RETURNING id""",
        category, name, description, price_rub, price_cny, photo_id, photo_url, sizes, colors, source, album_id, color_photos
    )
    return pid, True


ACC_RE = (r"\b(?:watch(?:es)?|belts?|bags?|backpacks?|wallets?|(?:sun)?glasses|caps?|hats?|beanies?|scarf|scarves|"
          r"bracelets?|rings?|necklaces?|gloves?|keychains?)\b")
TOP_RE = r"\b(?:hoodies?|jackets?|t[- ]?shirts?|tees?|shirts?|sweat\w*|sweaters?|coats?|vests?|pullovers?|longsleeves?|jerseys?)\b"
LOWER_RE = r"\b(?:pants|shorts|jeans|trousers|joggers|socks?)\b"


def fixed_category(name: str, category: str) -> str:
    """Раздел для товара Yupoo, попавшего не туда из-за «WhatsApp»."""
    if category == "Аксессуары":
        if re.search(ACC_RE, name, re.I) and not shoe_model(name):
            return category
        if re.search(TOP_RE, name, re.I):
            return "Верхняя одежда"
        return "Нижняя одежда" if re.search(LOWER_RE, name, re.I) else "Обувь"
    if (category == "Верхняя одежда" and (shoe_model(name) or re.search(r"\b(?:sneakers?|shoes?|boots?)\b", name, re.I))
            and not re.search(TOP_RE + "|" + LOWER_RE, name, re.I)):
        return "Обувь"
    return category


async def fix_shoe_categories(con):
    """Выполняется один раз."""
    await con.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
    if await con.fetchval("SELECT 1 FROM migrations WHERE name='shoe_categories'"):
        return
    async with con.transaction():
        rows = await con.fetch("SELECT id,name,category FROM products WHERE source='yupoo' AND NOT category_manual")
        changes = []
        for r in rows:
            cat = fixed_category(r["name"], r["category"])
            if cat != r["category"]:
                name = re.sub(r"^(?:Accessory|Clothing) #", "Shoes #", r["name"]) if cat == "Обувь" else r["name"]
                changes.append((r["id"], cat, name, parse_sizes_from_title(name, cat), f"{get_size_type(cat)}."))
        await con.executemany("UPDATE products SET category=$2,name=$3,sizes=$4,description=$5 WHERE id=$1", changes)
        await con.execute("INSERT INTO migrations(name) VALUES('shoe_categories')")
    log.info(f"Перемещено товаров: {len(changes)}")


async def has_supplier_hint(con):
    return await con.fetchval("""
        SELECT EXISTS (SELECT 1 FROM pg_catalog.pg_attribute
        WHERE attrelid='products'::regclass AND attname='supplier_hint'
        AND attnum > 0 AND NOT attisdropped)
    """)


async def ensure_supplier_hint(con):
    if not await has_supplier_hint(con):
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS supplier_hint TEXT", timeout=15)
    await con.fetch("SELECT supplier_hint FROM products LIMIT 0")


async def init_db():
    async with pool.acquire() as con:
        await con.execute("""
        CREATE TABLE IF NOT EXISTS users(user_id BIGINT PRIMARY KEY, username TEXT, first_name TEXT);
        CREATE TABLE IF NOT EXISTS admins(user_id BIGINT PRIMARY KEY, username TEXT, added_by BIGINT, added_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS products(
            id BIGSERIAL PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL,
            description TEXT NOT NULL, price INTEGER NOT NULL, photo_id TEXT,
            sizes TEXT NOT NULL, colors TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS favorites(user_id BIGINT NOT NULL, product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP::text, PRIMARY KEY(user_id, product_id));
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
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS color_photos TEXT;")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS category_manual BOOLEAN NOT NULL DEFAULT FALSE;")

        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS title TEXT;")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS fixed_eur DOUBLE PRECISION;")
        try:
            await ensure_supplier_hint(con)
        except (asyncpg.PostgresError, asyncio.TimeoutError):
            log.exception("Supplier hints unavailable, using legacy catalog")
        await con.execute("ALTER TABLE products ADD COLUMN IF NOT EXISTS photos_manual BOOLEAN NOT NULL DEFAULT FALSE;")
        # UGG: фиксированная цена 190 €
        await con.execute("UPDATE products SET fixed_eur=190 WHERE fixed_eur IS NULL AND (name ~* '\\yuggs?\\y' OR name ~* 'угг')")
        await con.execute("DROP INDEX IF EXISTS idx_products_album_id;")
        await con.execute("CREATE INDEX IF NOT EXISTS idx_products_album_id ON products(album_id);")
        await con.execute("DELETE FROM products WHERE album_id LIKE 'hoodie:%';")
        await con.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS postcode TEXT;")
        await con.execute("ALTER TABLE orders ADD COLUMN IF NOT EXISTS street TEXT;")

        # Перераспределяем категории и размеры
        await fix_shoe_categories(con)
        await fix_categories_v2(con)
        rows = await con.fetch("SELECT id, name, category, sizes, category_manual FROM products WHERE source IS DISTINCT FROM 'yupoo'")
        old_category_map = {
            "Кроссовки": "Обувь",
            "Куртки": "Верхняя одежда", "Бомберы": "Верхняя одежда", "Кофты": "Верхняя одежда",
            "Свитшоты": "Верхняя одежда", "Лонгсливы": "Верхняя одежда", "Футболки": "Верхняя одежда",
            "Штаны": "Нижняя одежда", "Джинсы": "Нижняя одежда", "Носки": "Нижняя одежда",
        }
        for r in rows:
            if r["category_manual"] or r["category"] in SPECIAL_SECTIONS:
                continue
            new_cat = guess_category(r["name"])
            # Для старых записей используем прежнюю подкатегорию как подсказку,
            # если название товара слишком общее для автоматической классификации.
            if new_cat == "Верхняя одежда" and r["category"] in old_category_map:
                new_cat = old_category_map[r["category"]]
            if new_cat != r["category"]:
                await con.execute("UPDATE products SET category=$1 WHERE id=$2", new_cat, r["id"])
        global ADMIN_IDS
        ADMIN_IDS = {int(x["user_id"]) for x in await con.fetch("SELECT user_id FROM admins")}
        if ADMIN_ID:
            ADMIN_IDS.add(ADMIN_ID)
        if ADMIN_USERNAME:
            root_id = await con.fetchval("SELECT user_id FROM users WHERE lower(username)=$1 ORDER BY user_id LIMIT 1", ADMIN_USERNAME)
            if root_id:
                ADMIN_IDS.add(int(root_id))

        existing = {r["name"] for r in await con.fetch("SELECT name FROM products WHERE source='local' OR source IS NULL")}
        for item in DEMO_PRODUCTS:
            if item[1] not in existing:
                cny = round(item[3] / FX["RUB"], 1)
                await con.execute(
                    "INSERT INTO products(category,name,description,price,price_cny,sizes,colors,source) VALUES($1,$2,$3,$4,$5,$6,$7,'local')",
                    item[0], item[1], item[2], item[3], cny, item[4], item[5]
                )

        cny = YUPOO_FIXED_CNY
        rub = int(round(cny * FX["RUB"]))
        colors_order = list(HOODIE_COLOR_PHOTOS.keys())
        cover = HOODIE_COLOR_PHOTOS["Черный"][0] if "Черный" in HOODIE_COLOR_PHOTOS else HOODIE_COLOR_PHOTOS[colors_order[0]][0]
        color_photos_json = json.dumps(HOODIE_COLOR_PHOTOS, ensure_ascii=False)
        await upsert_product(
            con, "Верхняя одежда", "Hoodie (5 colors)",
            "Худи / кофта. Выбери цвет — фото переключатся. Замеры внутри карточки.",
            rub, cny, cover, "S,M,L,XL,2XL,3XL", ",".join(colors_order),
            "yupoo", "hoodie_main", color_photos=color_photos_json
        )
        log.info("DB init complete")


async def save_user(user: types.User):
    async with pool.acquire() as con:
        await con.execute(
            "INSERT INTO users(user_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name",
            user.id, user.username or "", user.first_name or ""
        )


def is_admin(user: types.User) -> bool:
    if not user:
        return False
    if int(user.id) in ADMIN_IDS:
        return True
    if ADMIN_ID and user.id == ADMIN_ID:
        return True
    uname = (user.username or "").lstrip("@").lower()
    return bool(ADMIN_USERNAME and uname == ADMIN_USERNAME)


def is_admin_data(data: dict) -> bool:
    uid = int(data.get("user_id") or 0)
    uname = (data.get("username") or "").lstrip("@").lower()
    if uid in ADMIN_IDS:
        return True
    if ADMIN_ID and uid == ADMIN_ID:
        return True
    return bool(ADMIN_USERNAME and uname == ADMIN_USERNAME)


def money(amount) -> str:
    pb = price_bundle(int(amount or 0), 0)
    return f"{pb['price_mdl']:g} MDL · ${pb['price_usd']:.2f} · €{pb['price_eur']:.2f}"


def blue_btn(**kw):
    b = InlineKeyboardButton(**kw)
    b.values["style"] = "primary"
    return b


def menu_btn(text, emoji, key, premium, **kw):
    b = blue_btn(text=text if premium else f"{emoji} {text}", **kw)
    if premium:
        b.values["icon_custom_emoji_id"] = EMOJI_IDS[key]
    return b


def main_kb(user: types.User, premium: bool = True):
    rows = []
    full_url = webapp_full_url()
    if full_url.startswith("https://"):
        rows.append([menu_btn("Открыть магазин", "🛍", "catalog", premium, web_app=WebAppInfo(url=full_url))])
    rows.append([menu_btn("Отзывы", "💬", "reviews", premium, url=REVIEWS_URL),
                 menu_btn("Техподдержка", "👤", "support", premium, url=SUPPORT_URL)])
    if is_admin(user):
        rows.append([menu_btn("Заказы", "📦", "orders", premium, callback_data="admin_orders"),
                     blue_btn(text="➕ Добавить товар", callback_data="admin_add")])
        rows.append([blue_btn(text="👥 Админы", callback_data="admin_list")])
        rows.append([blue_btn(text="👤 Добавить администратора", callback_data="admin_add_user")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_rich(chat_id: int, text: str, user: types.User = None):
    try:
        await bot.send_message(chat_id, text, reply_markup=main_kb(user) if user else None)
    except Exception as e:
        log.warning(f"premium emoji: {type(e).__name__}")
        await bot.send_message(chat_id, re.sub(r"</?tg-emoji[^>]*>", "", text),
                               reply_markup=main_kb(user, premium=False) if user else None)


def order_status_kb(order_id: int, current_status: str):
    btns = []
    for i, s in enumerate(STATUSES):
        prefix = "● " if s == current_status else ""
        btns.append(blue_btn(text=f"{prefix}{s}", callback_data=f"st:{order_id}:{i}"))
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([blue_btn(text="🔄 Обновить карточку", callback_data=f"order:{order_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_order_text(row, items):
    d = dict(row)
    fields = [("👤 ФИО", "full_name"), ("📞 Телефон", "phone"), ("📮 Индекс", "postcode"),
              ("🏙 Город / ПВЗ", "address"), ("🏠 Улица", "street"), ("📝 Комментарий", "comment")]
    info = "\n".join(f"{t}: <code>{escape(str(d.get(k) or '—'))}</code>" for t, k in fields)
    buyer = f"@{escape(d['username'])}" if d.get("username") else "нет username"
    goods = []
    for n, x in enumerate(items, 1):
        links = []
        app_url = x.get("link") or product_link(x.get("product_id"), x.get("color", ""))
        if app_url:
            links.append(f'<a href="{escape(app_url)}">В приложении</a>')
        if x.get("yupoo"):
            links.append(f'<a href="{escape(x["yupoo"])}">У поставщика</a>')
        goods.append(f"<blockquote><b>{n}. {escape(x['name'])}</b>\nРазмер: <code>{escape(x['size'])}</code> · Цвет: {escape(x['color'])}\n"
                     f"Цена: <b>{fmt_money(item_money(x))}</b>\n🔗 {' · '.join(links) or 'нет ссылки'}</blockquote>")
    return (f"📦 <b>Заказ #{d['id']}</b>\n🔵 Статус: <b>{escape(d['status'])}</b>\n🗓 {d['created_at']}\n\n"
            f"<blockquote>{info}</blockquote>\nПокупатель: {buyer} · <code>{d['user_id']}</code>\n\n"
            f"🛍 <b>Товары ({len(items)})</b>\n" + "\n".join(goods) +
            f"\n💰 <b>Итого: {fmt_money(order_totals(items))}</b>\n🚚 Срок: {ETA_TEXT}")


class AddProduct(StatesGroup):
    details = State()
    photo = State()


class AdminFindOrder(StatesGroup):
    order_id = State()


class AddAdmin(StatesGroup):
    username = State()
    code = State()


@dp.errors_handler()
async def global_errors_handler(update, exception):
    log.exception(f"Handler error: {exception}")
    return True


# Local recognition is optional. The shop runs without the model and its dependencies.
vision_job = None
vision_cancel = asyncio.Event()
VISION_ROW = """SELECT p.id,p.name,p.title,p.category,p.photo_id,p.photo_url,p.color_photos,
   p.description,p.album_id,p.source,p.supplier_hint FROM products p"""
VISION_TABLE = """CREATE TABLE IF NOT EXISTS shop_photo_review(
    pid BIGINT PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    signature TEXT NOT NULL, label TEXT NOT NULL, reason TEXT NOT NULL, status TEXT NOT NULL,
    strong BOOLEAN NOT NULL, changed_at TIMESTAMPTZ NOT NULL DEFAULT now())"""


def vision_signature(row):
    fields = ("name","category","photo_id","photo_url","color_photos","album_id","supplier_hint","description")
    return hashlib.sha256(json.dumps([row[k] for k in fields]).encode()).hexdigest()[:20]


def vision_source(value):
    """Accept stored Telegram files and public Yupoo images, not arbitrary URLs."""
    url = str(value or "").strip().replace("\\/", "/").replace("&amp;", "&")
    if url.startswith("tg:") and len(url) > 3 and url[3:] != DEFAULT_PHOTO_ID:
        return url
    url = re.sub(r"^(?:https?:)?//", "", url, flags=re.I)
    if re.fullmatch(r"photo\.yupoo\.com/[a-zA-Z0-9_.-]+/[^\s<>]+", url, re.I):
        return "https://photo.yupoo.com/" + url.split("/", 1)[1]
    return ""


def vision_urls(row, deep=False):
    try:
        groups = photo_groups(row)
    except (ValueError, TypeError):
        groups = {}
    cover = vision_source(row["photo_url"])
    telegram = vision_source("tg:" + (row["photo_id"] or ""))
    blocks = [[u for raw in arr if (u := vision_source(raw))] for arr in groups.values()]
    blocks = [arr for arr in blocks if arr]
    arr = next((arr for arr in blocks if cover and any(photo_key(u) == photo_key(cover) for u in arr)),
               blocks[0] if len(blocks) == 1 or (blocks and not cover) else [])
    unique = {}
    for url in [cover, *arr]:
        if url:
            unique.setdefault(photo_key(url), url)
    urls = list(unique.values())
    chosen = [urls[0], urls[-1], urls[len(urls)//2]] if urls else []
    if deep and len(urls) > 2:
        chosen.extend([urls[1], urls[-2], *urls[2:-2]])
    if telegram:
        chosen.append(telegram)
    return list(dict.fromkeys(chosen))


class VisionPhotoError(Exception):
    """Short safe reason for Telegram. Never include request URLs or file tokens."""


def check_vision_bytes(data):
    if not data:
        raise VisionPhotoError("пустой файл")
    if len(data) > 6000000:
        raise VisionPhotoError("файл больше 6 МБ")
    if data[:256].lstrip().lower().startswith((b"<", b"{", b"[")):
        raise VisionPhotoError("вместо фото получена страница")
    return data


async def vision_read(client, url, headers):
    from urllib.parse import urljoin
    for _ in range(3):
        async with client.get(url, headers=headers, timeout=8, allow_redirects=False) as response:
            if response.status in (301,302,303,307,308):
                redirected = urljoin(url, response.headers.get("Location", ""))
                if headers and redirected != url and redirected.startswith("https://photo.yupoo.com/") and vision_source(redirected):
                    url = redirected
                    continue
                raise VisionPhotoError("перенаправление")
            if response.status != 200:
                raise VisionPhotoError(f"HTTP {response.status}")
            if (response.content_length or 0) > 6000000:
                raise VisionPhotoError("файл больше 6 МБ")
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data) > 6000000:
                    raise VisionPhotoError("файл больше 6 МБ")
            return check_vision_bytes(bytes(data))
    raise VisionPhotoError("слишком много перенаправлений")


async def vision_image(url, client, deep=False):
    url = vision_source(url)
    if not url:
        raise VisionPhotoError("неподдерживаемая ссылка")
    if url.startswith("tg:"):
        fid = url[3:]
        if fid in img_cache:
            return check_vision_bytes(img_cache[fid][0])
        info = await asyncio.wait_for(bot.get_file(fid), 10)
        if info.file_size and info.file_size > 6000000:
            raise VisionPhotoError("файл Telegram больше 6 МБ")
        return await vision_read(client, f"https://api.telegram.org/file/bot{BOT_TOKEN}/{info.file_path}", {})
    normalized = normalize_img(url)
    small = re.sub(r"/(?:medium|large)\.(jpe?g|png|webp)", r"/small.\1", normalized, flags=re.I)
    # Use bytes already served by the Mini App even if the supplier page is offline.
    fallback = None
    for key in ((normalized,800), (normalized,360), (small,"small")):
        if key in thumb_cache:
            try:
                cached = check_vision_bytes(thumb_cache[key][0])
                if not deep or key[1] == 800:
                    return cached
                fallback = fallback or cached
            except VisionPhotoError:
                continue
    store = urlparse(normalized).path.split("/")[1]
    headers = {"Referer": f"https://{store}.x.yupoo.com/", "User-Agent": "Mozilla/5.0"}
    first_error = None
    for candidate in dict.fromkeys((normalized, url, small)):
        try:
            data = await vision_read(client, candidate, headers)
            return data
        except VisionPhotoError as exc:
            if str(exc) == "HTTP 429":
                raise
            if fallback:
                return fallback
            if str(exc) in ("HTTP 401","HTTP 403"):
                raise
            first_error = first_error or exc
        except (asyncio.TimeoutError, OSError):
            if fallback:
                return fallback
            raise
    raise first_error or VisionPhotoError("нет фото")


def vision_kind(results):
    from collections import Counter
    votes = Counter()
    for item in results:
        kind, score, gap = item["kind"]
        if kind and score >= 0.22 and gap >= 0.001:
            votes[kind] += 1
    if votes:
        name, count = votes.most_common(1)[0]
        if count * 2 > sum(votes.values()):
            return card_type(name), votes
    return None, votes


def vision_details(row, results, reason):
    kind, _ = vision_kind(results)
    if kind:
        description = "по фото — " + kind[2].lower()
        if kind[0] != row["category"]:
            description += " (другой раздел)"
    else:
        description = "тип по фото неясен"
    ocr = sum(bool(item.get("ocr_ok")) for item in results)
    return f"№{row['id']} · фото {len(results)}, OCR {ocr} · {description} · {reason}"


def vision_suggestion(row, results):
    from collections import Counter
    if not results:
        return "", "Фото недоступны", False
    old, hint, desc = supplier_labels(row)
    brand_before = brand_of(old) or brand_of(hint) or brand_of(desc)
    kind_before = card_type(old) or card_type(hint)
    # Similarities are ranking signals, not calibrated probabilities.
    written, logos = Counter(), Counter()
    kind, types_seen = vision_kind(results)
    evidence = {}
    for item in results:
        words = canonical_label(" ".join(item["text"].split()))
        hits = {brand_of(m[0]) for m in CARD_BRAND.finditer(words)
                if len(m[0]) >= 4 and m[0].lower() not in ("represent","essential","essentials")}
        written.update(hits - {""})
        for hit in hits - {""}:
            evidence.setdefault(("text",hit), item.get("position"))
        name, score, gap = item["brand"]
        if name and score >= 0.235 and gap >= 0.005:
            logo = brand_of(name) or name
            logos[logo] += 1
            evidence.setdefault(("logo",logo), item.get("position"))
    if len(written) > 1:
        return "", "На фото разные марки", False
    brand = next(iter(written), "")
    notes = []
    if brand:
        notes.append("надпись на фото")
    elif len(logos) == 1 and max(logos.values()) >= 2:
        brand = next(iter(logos))
        notes.append("визуальное сходство на двух фото")
    elif len(logos) == 1 and any(x["brand"][2] >= 0.006 and x["brand"][1] >= 0.25 and x["brand"][0] for x in results):
        brand = next(iter(logos))
        notes.append("предположение по одному фото — проверь логотип")
    if not brand:
        brand = brand_before
        if brand:
            notes.append("бренд из карточки")
    if not brand:
        return "", "Бренд не определён", False
    if kind_before and kind and types_seen[kind[1]] < 2:
        kind = None
    if kind and kind[0] != row["category"]:
        return "", "Тип вещи не совпадает с разделом", False
    if kind:
        notes.append("тип по фото")
    else:
        kind = kind_before
        notes.append("тип из карточки")
    if not kind or kind[0] != row["category"]:
        return "", "Тип не определён", False
    if brand == brand_before and kind == kind_before and brand_of(old) == brand and card_type(old):
        return "", "Уже совпадает", False
    model = shoe_model(old) if kind[0] == "Обувь" else ""
    if model and brand_of(model) and brand_of(model) != brand:
        return "", "Бренд расходится с моделью обуви", False
    prefix = model if model and brand.casefold() in model.casefold() else brand
    label = f"{prefix} {kind[1]} / {kind[2]}"
    position = evidence.get(("text" if written else "logo", brand))
    if position:
        notes.append(f"кадр №{position}")
    strong = (written[brand] >= 2 and not brand_before and kind == kind_before
              and types_seen[kind[1]] >= 1 and len(types_seen) == 1 and not (set(logos) - {brand}))
    return label, ", ".join(notes), strong


async def vision_review(message):
    async with pool.acquire() as con:
        row = await con.fetchrow(VISION_ROW.replace("SELECT ", "SELECT v.label,v.reason,v.signature, ", 1) +
            """ JOIN shop_photo_review v ON v.pid=p.id WHERE p.active=1 AND coalesce(p.title,'')=''
                AND v.status='pending' ORDER BY v.changed_at LIMIT 1""")
    if not row:
        return await message.answer("Предложений пока нет. /vision — проверить следующую партию.")
    pid = row["id"]
    caption = (f"Товар №{pid}\nСейчас: {escape(public_name(row['name'])[:100])}\n"
               f"Предложение: <b>{escape(row['label'])}</b>\nОснование: {escape(row['reason'])}")
    kb = InlineKeyboardMarkup()
    for action, text in (("yes","Применить"),("no","Пропустить")):
        kb.insert(InlineKeyboardButton(text, callback_data=f"vpic:{action}:{pid}:{row['signature']}"))
    frame = re.search(r"кадр №([1-8])$", row["reason"])
    urls = vision_urls(row, deep=bool(frame))
    if frame and int(frame[1]) <= len(urls):
        urls.insert(0, urls.pop(int(frame[1])-1))
    async with ClientSession() as client:
        for url in urls:
            try:
                img = await vision_image(url, client)
                if img:
                    return await bot.send_photo(message.chat.id, InputFile(io.BytesIO(img), filename="photo.jpg"),
                                                caption=caption, reply_markup=kb, protect_content=True)
            except Exception:
                continue
    await message.answer(caption + "\nНе удалось показать фото. Сверь товар перед применением.", reply_markup=kb)


async def vision_decide(pid, signature, accept, strong_only=False):
    async with pool.acquire() as con, con.transaction():
        rec = await con.fetchrow("SELECT * FROM shop_photo_review WHERE pid=$1 AND status='pending' FOR UPDATE", pid)
        if not rec or rec["signature"] != signature or (strong_only and not rec["strong"]):
            return "Уже обработано"
        status = "skipped"
        if accept:
            row = await con.fetchrow(VISION_ROW + " WHERE p.id=$1 AND p.active=1 FOR UPDATE",pid)
            if not row or row["title"] or vision_signature(row) != signature:
                status = "stale"
            else:
                await con.execute("UPDATE products SET title=$1 WHERE id=$2", rec["label"], pid)
                status = "applied"
        await con.execute("UPDATE shop_photo_review SET status=$1,changed_at=now() WHERE pid=$2",status,pid)
    return {"applied":"Применено","skipped":"Пропущено","stale":"Карточка изменилась, оставил как есть"}[status]


async def vision_refresh():
    async with catalog_lock:
        catalog_cache["bodies"] = None
        refresh_catalog()


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("vpic:"), state="*")
async def vision_callback(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        return await call.answer("Нет доступа")
    _, action, pid, sig = call.data.split(":")
    result = await vision_decide(int(pid), sig, action == "yes")
    if result == "Применено":
        await vision_refresh()
    await call.answer(result)
    try:
        await call.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await vision_review(call.message)


async def vision_batch(message, limit, target, retry=False, deep=False):
    from collections import Counter
    folder = os.path.dirname(os.path.abspath(__file__))
    worker = os.path.join(folder, "shop_vision.py")
    python = os.path.join(folder, ".vision-env", "bin", "python")
    if not all(os.path.isfile(p) for p in (python,worker,os.path.join(folder,".shop-model","vectors.npz"))):
        return await message.answer("Сначала установи модель на сервере.")
    proc = None
    stats = Counter()
    failures = []
    details = []
    ocr_count = 0
    scanned = 0
    try:
        args = ["--deep"] if deep else []
        proc = await asyncio.create_subprocess_exec(python, "-u", worker, *args, stdin=-1, stdout=-1)
        last = 9223372036854775807
        intro = "До 6 фото на товар, проверяю надписи крупнее." if deep else "Смотрю сохранённые фото."
        await message.answer(intro + " Каталог не меняю. Остановка — /vision stop")
        async with ClientSession() as client:
            while scanned < limit and not vision_cancel.is_set():
                if deep and scanned:
                    break  # Do not re-select unresolved rows updated during this pass.
                async with pool.acquire() as con:
                    if deep:
                        rows = await con.fetch(VISION_ROW + """ JOIN shop_photo_review v ON p.id=v.pid
                            WHERE p.active=1 AND coalesce(p.title,'')='' AND v.status='unknown'
                            AND v.reason='Бренд не определён'
                            ORDER BY v.changed_at DESC, p.id DESC LIMIT 5""")
                    else:
                        rows = await con.fetch(VISION_ROW + """ LEFT JOIN shop_photo_review v ON p.id=v.pid
                        WHERE p.active=1 AND coalesce(p.title,'')='' AND p.id<$1
                        AND (($4::boolean AND v.status IN ('offline','failed'))
                            OR (NOT $4 AND (($2::bigint IS NULL AND (v.pid IS NULL OR v.status='stale'
                             OR (v.status IN ('offline','failed') AND v.changed_at < now()-interval '12 hours')))
                            OR p.id=$2))) ORDER BY p.id DESC LIMIT $3""", last,target,min(50,limit-scanned),retry)
                if not rows:
                    break
                for row in rows:
                    if vision_cancel.is_set():
                        break
                    last = row["id"]
                    results = []
                    seen_images = set()
                    reasons = []
                    urls = vision_urls(row, deep)
                    if not urls:
                        reasons.append("нет ссылки или ID фото")
                    for position, url in enumerate(urls[:8], start=1):
                        if vision_cancel.is_set() or len(results) >= (6 if deep else 2):
                            break
                        try:
                            data = await asyncio.wait_for(vision_image(url,client,deep=deep), 16)
                        except VisionPhotoError as exc:
                            reasons.append(str(exc))
                            if str(exc) == "HTTP 429":
                                break
                            continue
                        except asyncio.TimeoutError:
                            reasons.append("тайм-аут")
                            continue
                        except Exception as exc:
                            reasons.append(type(exc).__name__)
                            continue
                        if not data:
                            reasons.append("пустой файл")
                            continue
                        digest = hashlib.sha256(data).digest()
                        if digest in seen_images:
                            continue
                        seen_images.add(digest)
                        proc.stdin.write(base64.b64encode(data)+b"\n")
                        await asyncio.wait_for(proc.stdin.drain(),30)
                        raw = await asyncio.wait_for(proc.stdout.readline(),45)
                        if not raw:
                            raise RuntimeError("worker stopped")
                        item = json.loads(raw)
                        if "error" in item:
                            reasons.append("обработка: " + str(item["error"])[:45])
                        else:
                            if deep:
                                item["position"] = position
                            results.append(item)
                    if vision_cancel.is_set():
                        break
                    label, reason, strong = vision_suggestion(row,results)
                    ocr_count += sum(bool(item.get("ocr_ok")) for item in results)
                    if results and limit <= 5:
                        details.append(vision_details(row, results, label or reason))
                    if deep:
                        strong = False  # Expanded searches always require individual review.
                    status = "pending" if label else "unknown"
                    if deep and not label and any(r.get("ocr_ok") for r in results) and not reasons:
                        status = "unresolved"
                    if not results:
                        status = "failed" if seen_images else "offline"
                        reason = ", ".join(dict.fromkeys(reasons)) or "нет данных"
                        failures.append(f"№{last} — {reason}")
                    async with pool.acquire() as con:
                        await con.execute("""INSERT INTO shop_photo_review(pid,signature,label,reason,strong,status)
                            VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(pid) DO UPDATE SET
                            signature=excluded.signature,label=excluded.label,reason=excluded.reason,
                            strong=excluded.strong,status=excluded.status,changed_at=now()
                            WHERE shop_photo_review.status <> 'applied'""",
                            last,vision_signature(row),label,reason,strong,status)
                    scanned += 1
                    stats[status if label or not results else reason] += 1
                    stats["strong"] += int(strong)
                    if scanned % 250 == 0 and scanned < limit:
                        await message.answer(f"Проверено {scanned}. Предложений: {stats['pending']}.")
                    if "HTTP 429" in reasons or (scanned >= 10 and scanned == len(failures)):
                        await message.answer("Остановка: лимит запросов или первые 10 товаров не удалось проверить.")
                        vision_cancel.set()
                        break
        summary = [f"Карточек: {scanned}. Фото обработаны у {scanned-len(failures)}. Предложений: {stats['pending']}.",
                   f"Не загружено: {stats['offline']}. Ошибок обработки: {stats['failed']}."]
        summary += [f"{k}: {v}" for k,v in stats.items() if k not in ("pending","offline","strong","failed")]
        summary += failures[:5]
        summary += details
        if details and not ocr_count:
            summary.append("Чтение надписей не сработало. Проверь Tesseract и язык eng на сервере.")
        if stats["Бренд не определён"] and not deep:
            summary.append("/vision deep — последние 5 без бренда, до 6 фото каждого.")
        if stats["strong"]:
            summary.append(f"Два подтверждения по надписям: {stats['strong']}.")
        if not scanned and retry:
            summary.append("Нет доступных для повтора карточек.")
        if not scanned and deep:
            summary.append("Нет проверенных карточек с неопределённым брендом.")
        if stats["pending"]:
            summary.append("/review — посмотреть предложения.")
        await message.answer("\n".join(summary))
        if stats["pending"]:
            await vision_review(message)
    except Exception as exc:
        log.error("Photo recognition: %s", type(exc).__name__)
        await message.answer(f"Распознавание прервано ({type(exc).__name__}). Проверено: {scanned}.")
    finally:
        if proc is not None and proc.returncode is None:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 4)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


mask_report_lock = asyncio.Lock()


def unresolved_labels(rows):
    """Use the storefront rules on a bounded page of data, without any photo or supplier requests."""
    missing = []
    for row in rows:
        source, hint, desc = supplier_labels(row)
        if any(brand_of(v) for v in (row["title"], source, hint, desc)):
            continue
        if resolved_product(row)[1]:
            continue
        # Keep original letter fragments, even single letters. Do not export descriptions or links.
        original = row["title"] or row["name"] or ""
        original = re.split(r"https?://|www\.|whatsapp|telegram|@", original, flags=re.I)[0]
        original = " ".join(WEAR_NOTE.sub("", original).split())[:120]
        prefix = CARD_PATTERN.split(original, 1)[0]
        key = " ".join(re.findall(r"[A-ZА-ЯЁ][A-ZА-ЯЁ0-9']*", prefix.upper()))[:60]
        missing.append((key or "(без букв перед типом)", row["id"], original))
    return missing


@dp.message_handler(commands=["masks"], state="*")
async def mask_report(message: types.Message):
    if message.chat.type != "private" or not is_admin(message.from_user):
        return
    if mask_report_lock.locked():
        return await message.answer("Отчёт уже готовится.")
    async with mask_report_lock:
        await message.answer("Проверяю сохранённые названия Yupoo. Фото не загружаю, товары не меняю.")
        last, total, missing = 0, 0, 0
        groups = {}
        async with pool.acquire() as con:
            hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
        while True:
            async with pool.acquire() as con:
                rows = await con.fetch(f"""SELECT id,name,title,category,category_manual,description,album_id,source,{hint}
                    FROM products WHERE id>$1 AND active=1 AND source='yupoo'
                    AND album_id IS DISTINCT FROM 'hoodie_main' ORDER BY id LIMIT 500""", last)
            if not rows:
                break
            last = rows[-1]["id"]
            total += len(rows)
            unknown = await asyncio.get_running_loop().run_in_executor(None, unresolved_labels, rows)
            missing += len(unknown)
            for key, pid, title in unknown:
                group = groups.setdefault(key, [0, []])
                group[0] += 1
                if len(group[1]) < 2:
                    group[1].append(f"№{pid} {title}")
        summary = f"Активных позиций Yupoo: {total}. Без бренда: {missing}. Групп для проверки: {len(groups)}."
        if not groups:
            return await message.answer(summary)
        lines = [summary, "Количество — начало названия — примеры"]
        for key, (count, examples) in sorted(groups.items(), key=lambda pair: -pair[1][0]):
            lines.append(f"{count} — {key} — " + " | ".join(examples))
        await message.answer_document(InputFile(io.BytesIO("\n".join(lines).encode()), filename="masks.txt"),
                                      caption=summary)


def review_page(rows):
    items = json.loads(gzip.decompress(build_catalog(rows)[False]))["items"]
    by_id = {pid: item for item in items for pid in item["ids"]}
    issues = []
    for row in rows:
        item = by_id.get(row["id"])
        if not item:
            continue
        label = item["name"]
        issues_for_row = []
        if not item["brand"]:
            issues_for_row.append("нет бренда")
        if re.search(r"\b(?:Footwear|Tops|Bottoms|Accessories)\s*/", label, re.I):
            issues_for_row.append("общий тип")
        if (item["category"] == "Обувь" and not label_model(label) and not row["title"]
                and not (auto_enabled and (saved := AUTO_RESULTS.get(row["id"])) and saved[2]
                         and saved[0] == auto_signature(row))
                and not label_model(row["name"]) and not label_model(row["supplier_hint"])):
            issues_for_row.append("проверить модель")
        if issues_for_row:
            original = re.split(r"https?://|www\.|whatsapp|telegram|@", public_name(row["name"]), flags=re.I)[0]
            issues.append(f"№{row['id']} · {item['category']} · {label[:90]} ← {original[:120]} · {', '.join(issues_for_row)}")
    return issues


# Optional, reversible storefront hints. Never modify a product row from OCR.
AUTO_RESULTS = {}
auto_enabled = False
auto_status = "Инициализация"
auto_wake = asyncio.Event()
auto_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".catalog-ocr.sqlite3")


def auto_signature(row):
    return vision_signature(row) if not (row.get("title") or row.get("category_manual")
        or row.get("photos_manual") or row["source"] != "yupoo" or row["album_id"] == "hoodie_main") else None


def auto_display(row):
    """Resolve normal prices first. Only change presentation of unedited cards."""
    product, model = resolved_product(row)
    prices = product_bundle(product, model)
    entry = AUTO_RESULTS.get(row["id"]) if auto_enabled else None
    if not entry or auto_signature(row) != entry[0] or model:
        return product, model, prices
    _, brand, shoe = entry
    if shoe:
        if product["category"] != "Обувь":
            product = dict(product, category="Обувь",
                           sizes=parse_sizes_from_title(row["name"], "Обувь"))
        model = shoe
        if runner_price(product, model):
            prices = product_bundle(product, model)
    if brand:
        product = dict(product, supplier_hint=(brand + " " + (row["supplier_hint"] or "")).strip(),
                       _photo_brand=True)
    return product, model, prices


def auto_candidate(row):
    """Skip identified models, labelled clothing and albums without independent images."""
    product, model = resolved_product(row)
    if model:
        return False
    name, hint, desc = supplier_labels(row)
    kind = card_type(name) or card_type(hint)
    return (not any(brand_of(v) for v in (name, hint, desc))
            or not kind or product["category"] == "Обувь")


def auto_evidence(row, readings):
    """One vote per distinct image. Never persist raw OCR output."""
    from collections import Counter
    names, shoes = Counter(), Counter()
    source, hint, desc = supplier_labels(row)
    known = {brand_of(v) for v in (source, hint, desc)} - {""}
    kind = card_type(source) or card_type(hint)
    for text in readings:
        words = " ".join(text.split())[:1200]
        brands = {brand_of(m[0]) for m in CARD_BRAND.finditer(words)
                  if len(m[0]) >= 4 and m[0].casefold() not in
                  {"represent", "essential", "essentials", "coach", "guess", "palace",
                   "diesel", "pleasures", "originals"}}
        brands.discard("")
        names.update(brands)
        # Require both the written brand and recognizable model on the same photo.
        # Do not accept a bare stock number, a size or ambiguous generic models.
        if len(brands) == 1:
            model = label_model(words)
            if (model and brand_of(model) in brands and model not in
                    {"Balenciaga 3XL", "Balenciaga 10XL", "Balenciaga Cargo", "Balenciaga Track",
                     "Nike Mind 001", "Nike Blazer", "Nike Air Force 1 Shadow"}
                    and not re.search(r"\b(?:size|sizes)\s+(?:3XL|10XL)\b", words, re.I)):
                shoes[model] += 1
    if len(names) != 1 or len(shoes) > 1:
        return "", ""
    brand, votes = names.most_common(1)[0]
    if votes < 2 or (known and known != {brand}):
        return "", ""
    can_move = (not kind and row["category"] in ("Верхняя одежда", "Обувь")
                and not re.search(r"\b(?:apparel|clothing|sportswear|jersey|kit|wear|vest)\b", source, re.I)
                and not re.search(TYPE_TOP_RE + "|" + TYPE_LOWER_RE + "|" + TYPE_ACC_RE, source, re.I))
    if shoes and (can_move or (kind and kind[1] == "Sneakers")):
        model, votes = shoes.most_common(1)[0]
        if votes >= 2:
            return brand, model
    return ("", "") if known else (brand, "")


def auto_frame(data):
    # Downsample before OCR and remove borders where supplier watermarks are common.
    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        if w*h > 12000000 or min(w,h) < 100 or im.format not in ("JPEG","PNG","WEBP"):
            raise ValueError("unsupported frame")
        im.draft("L", (900,900))
        im.thumbnail((1100,1100))
        w,h = im.size
        gray = im.convert("L").crop((w//12,h//12,w-w//12,h-h//12))
        buf = io.BytesIO()
        gray.save(buf, format="PNG")
        return buf.getvalue()


async def auto_read(frame):
    import shutil
    cmd = ["tesseract","stdin","stdout","-l","eng","--psm","11"]
    if shutil.which("nice"):
        cmd = ["nice", "-n", "12", *cmd]
    proc = await asyncio.create_subprocess_exec(*cmd, stdin=-1,stdout=-1,stderr=-3,
                                               env=dict(os.environ, OMP_THREAD_LIMIT="1"))
    try:
        out, _ = await asyncio.wait_for(proc.communicate(frame), 12)
        if proc.returncode:
            raise RuntimeError("OCR")
        return out.decode(errors="ignore")[:1200]
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()


def auto_room():
    # Check both the host and a possible cgroup v2 service limit.
    try:
        with open("/proc/meminfo") as f:
            available = int(next(x for x in f if x.startswith("MemAvailable:")).split()[1])*1024
        root = "/sys/fs/cgroup"
        if os.path.isfile(root+"/memory.max"):
            with open(root+"/memory.max") as f:
                limit = f.read().strip()
            if limit.isdigit():
                with open(root+"/memory.current") as f:
                    available = min(available, int(limit)-int(f.read()))
        return available >= 240*1024*1024
    except (OSError, ValueError, StopIteration):
        return False


async def auto_pause(seconds):
    try:
        await asyncio.wait_for(auto_wake.wait(), seconds)
    except asyncio.TimeoutError:
        pass
    auto_wake.clear()


async def auto_scan(row, client):
    seen, readings = set(), []
    for url in vision_urls(row, True)[:4]:
        if not url.startswith("https://photo.yupoo.com/"):
            continue
        if not auto_enabled or not auto_room():
            return None
        try:
            data = await asyncio.wait_for(vision_image(url,client,deep=True),15)
            frame = await asyncio.to_thread(auto_frame,data)
            digest = hashlib.sha256(frame).digest()
            if digest in seen:
                continue
            seen.add(digest)
            async with ocr_lock:
                readings.append(await auto_read(frame))
        except VisionPhotoError as exc:
            if str(exc) in ("HTTP 429","HTTP 403","HTTP 401"):
                raise
            continue
        except (OSError, ValueError, asyncio.TimeoutError, Image.DecompressionBombError):
            continue
        if len(readings) >= 3:
            break
    if len(readings) < 2:
        return None
    return auto_evidence(row,readings)


def auto_db():
    import sqlite3
    conn = sqlite3.connect(auto_path, timeout=0.2, isolation_level=None)
    conn.execute("CREATE TABLE IF NOT EXISTS config (id INTEGER PRIMARY KEY, enabled INTEGER)")
    conn.execute("""CREATE TABLE IF NOT EXISTS scans (
        pid INTEGER PRIMARY KEY, signature TEXT, brand TEXT, model TEXT, retry INTEGER)""")
    return conn


async def auto_pass(db, client):
    global auto_status
    last = 9223372036854775807
    errors = 0
    async with pool.acquire() as con:
        hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
    while auto_enabled:
        if (not auto_room() or photo_sync_lock.locked() or catalog_lock.locked()
                or (vision_job and not vision_job.done())):
            auto_status = "Пауза на время нагрузки или импорта"
            await auto_pause(15)
            continue
        async with pool.acquire() as con:
            rows = await con.fetch(f"""SELECT id,category_manual,category,name,description,photo_id,photo_url,
                source,color_photos,album_id,title,photos_manual,{hint} FROM products
                WHERE active=1 AND source='yupoo' AND id<$1 AND coalesce(title,'')=''
                AND NOT coalesce(category_manual,false) AND NOT coalesce(photos_manual,false)
                AND album_id IS DISTINCT FROM 'hoodie_main' ORDER BY id DESC LIMIT 60""", last)
        if not rows:
            return
        for row in rows:
            if not auto_enabled:
                return
            last = row["id"]
            sig = auto_signature(row)
            old = db.execute("SELECT signature,retry FROM scans WHERE pid=?", (last,)).fetchone()
            if not sig or (old and old[0]==sig and (not old[1] or old[1]>time.time())):
                continue
            if not auto_candidate(row) or len([u for u in vision_urls(row,True)
                    if u.startswith("https://photo.yupoo.com/")]) < 2:
                continue
            while auto_enabled and (not auto_room() or photo_sync_lock.locked() or catalog_lock.locked()
                                    or (vision_job and not vision_job.done())):
                auto_status = "Пауза на время нагрузки или импорта"
                await auto_pause(15)
            if not auto_enabled:
                return
            auto_status = f"Проверяю №{last}"
            result = await auto_scan(row,client)
            if not auto_enabled:
                return
            brand, model = result or ("","")
            retry = 0 if result else int(time.time())+86400
            db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?,?,?)",(last,sig,brand,model,retry))
            if brand:
                AUTO_RESULTS[last] = (sig,brand,model)
            else:
                AUTO_RESULTS.pop(last,None)
            errors = 0 if result else errors+1
            if errors >= 8:
                raise RuntimeError("download")
            await auto_pause(0.3)
        await asyncio.sleep(0.1)


async def auto_loop():
    import shutil
    global auto_status, auto_enabled
    db = None
    try:
        db = auto_db()
        setting = db.execute("SELECT enabled FROM config WHERE id=1").fetchone()
        auto_enabled = not setting or bool(setting[0])
        AUTO_RESULTS.update({i:(sig,b,m) for i,sig,b,m in db.execute(
            "SELECT pid,signature,brand,model FROM scans WHERE brand<>''")})
        async with ClientSession() as client:
            while True:
                if not auto_enabled:
                    auto_status = "Отключено"
                    await auto_pause(3600)
                    continue
                try:
                    if not shutil.which("tesseract"):
                        auto_status = "На сервере нет Tesseract"
                        await auto_pause(600)
                        continue
                    probe = await asyncio.create_subprocess_exec(
                        "tesseract","--list-langs",stdout=-1,stderr=-3)
                    langs, _ = await probe.communicate()
                    if probe.returncode or b"eng" not in langs.splitlines():
                        auto_status = "Нет английского словаря Tesseract"
                        await auto_pause(600)
                        continue
                    await auto_pass(db,client)
                    if auto_enabled:
                        auto_status = "Обход завершён. Проверяю новые товары каждые 15 минут"
                        await auto_pause(900)
                except Exception as exc:
                    log.warning("Background OCR paused: %s",type(exc).__name__)
                    auto_status = "Ошибка фото или OCR, следующая попытка через 15 минут"
                    await auto_pause(900)
    except Exception as exc:
        auto_status = "Не удалось открыть локальный кэш распознавания"
        log.warning("Automatic catalog hints disabled: %s", type(exc).__name__)
    finally:
        if db:
            db.close()


@dp.message_handler(commands=["autofix"], state="*")
async def auto_command(message: types.Message):
    global auto_enabled
    if message.chat.type != "private" or not is_admin(message.from_user):
        return
    arg = (message.get_args() or "").strip().lower()
    if arg not in ("","on","off","status"):
        return await message.answer("/autofix — статус, /autofix off — отключить, /autofix on — включить.")
    try:
        db = auto_db()
        try:
            if arg in ("on","off"):
                db.execute("INSERT OR REPLACE INTO config VALUES(1,?)",(int(arg=="on"),))
                auto_enabled = arg=="on"
                auto_wake.set()
            total,valid,failed = db.execute("""SELECT count(*), count(nullif(brand,'')),
                 count(nullif(retry,0)) FROM scans""").fetchone()
        finally:
            db.close()
    except Exception:
        return await message.answer("Кэш распознавания недоступен. Витрина работает отдельно.")
    if arg in ("on","off"):
        await vision_refresh()
    state = ("Запускаю" if arg=="on" else auto_status) if auto_enabled else "Отключено"
    await message.answer(f"{state}. В кэше: {total}. С подтверждением: {valid}. На повтор: {failed}.\n"
                         "/autofix off — скрыть автоисправления, /autofix on — возобновить.")


def jacket_report(body):
    items = json.loads(gzip.decompress(body))["items"]
    jackets = [p for p in items if p["category"] == "Куртки"]
    moncler = [p for p in jackets if p["brand"] == "Moncler"]
    missing = sum(not p["brand"] for p in jackets)
    summary = f"Карточек в разделе «Куртки» — {len(jackets)}, Moncler — {len(moncler)}, без бренда — {missing}."
    lines = [f"№{p['id']} · {p['name']} · {p.get('search', '')}" for p in
             sorted(jackets, key=lambda p: (p["brand"] != "Moncler", bool(p["brand"])))]
    return summary, "\n".join(lines).encode()


jacket_export_lock = asyncio.Lock()


def jacket_photos(body):
    return [(pid, p["name"]) for p in json.loads(gzip.decompress(body))["items"]
            if p["category"] == "Куртки" and not p["brand"] for pid in p["ids"]]


def jacket_preview(data):
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 12000000 or im.format not in ("JPEG", "WEBP", "PNG"):
            raise ValueError("unsupported image")
        im.draft("RGB", (720,720))
        im.thumbnail((720,720))
        buf = io.BytesIO()
        im.convert("RGB").save(buf, format="JPEG", quality=85)
        return buf.getvalue()


async def export_jacket_photos(message, bodies):
    import tempfile, zipfile
    from aiohttp import ClientError
    if jacket_export_lock.locked():
        return await message.answer("Архив уже готовится.")
    async with jacket_export_lock:
        loop = asyncio.get_running_loop()
        items = await loop.run_in_executor(None, jacket_photos, bodies[False])
        if not items:
            return await message.answer("Курток без бренда нет.")
        await message.answer(f"Собираю по одному фото для {len(items)} товаров без бренда. Каталог не меняю.")
        saved = 0
        notes = []
        with tempfile.SpooledTemporaryFile(max_size=2000000) as buf:
            with zipfile.ZipFile(buf, "w") as archive:
                async with ClientSession() as client:
                    for pid, label in items:
                        if buf.tell() > 40000000:
                            break
                        url = bodies["covers"].get(pid)
                        if not vision_source(url):
                            notes.append(f"{pid} — нет ссылки")
                            continue
                        try:
                            data = await asyncio.wait_for(vision_image(url, client), 10)
                            jpg = await loop.run_in_executor(None, jacket_preview, data)
                        except (VisionPhotoError, ClientError, asyncio.TimeoutError, OSError, ValueError, Image.DecompressionBombError) as exc:
                            notes.append(f"{pid} — фото недоступно")
                            if str(exc) == "HTTP 429":
                                break
                        else:
                            archive.writestr(f"{pid}.jpg", jpg)
                            notes.append(f"{pid} — {label}")
                            saved += 1
                        await asyncio.sleep(0.2)
                archive.writestr("index.txt", "\n".join(notes))
            buf.seek(0)
            await message.answer_document(InputFile(buf, filename="jackets.zip"),
                caption=f"Фото курток без бренда — {saved} из {len(items)}. Имя файла — номер товара.")


@dp.message_handler(commands=["jackets_check"], state="*")
async def check_jackets(message: types.Message):
    if message.chat.type != "private" or not is_admin(message.from_user):
        return
    bodies = await get_catalog_bodies()
    if message.get_args().strip().lower() == "photos":
        return await export_jacket_photos(message, bodies)
    summary, report = await asyncio.get_running_loop().run_in_executor(None, jacket_report, bodies[False])
    if not report:
        return await message.answer(summary)
    await message.answer_document(InputFile(io.BytesIO(report), filename="jackets.txt"), caption=summary)


@dp.message_handler(commands=["catalog_check"], state="*")
async def check_catalog_names(message: types.Message):
    if message.chat.type != "private" or not is_admin(message.from_user):
        return
    if mask_report_lock.locked():
        return await message.answer("Отчёт уже готовится.")
    async with mask_report_lock:
        await message.answer("Проверяю названия активных товаров Yupoo. Фото не загружаю.")
        last = total = 0
        issues = []
        async with pool.acquire() as con:
            hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
        while True:
            async with pool.acquire() as con:
                rows = await con.fetch(f"""SELECT id,category_manual,category,name,description,price,price_cny,
                    sizes,colors,photo_id,photo_url,source,color_photos,album_id,title,fixed_eur,photos_manual,{hint}
                    FROM products WHERE active=1 AND source='yupoo' AND id>$1
                    AND album_id IS DISTINCT FROM 'hoodie_main' ORDER BY id LIMIT 300""", last)
            if not rows:
                break
            last = rows[-1]["id"]
            total += len(rows)
            issues.extend(await asyncio.get_running_loop().run_in_executor(None, review_page, rows))
        summary = f"Проверено товаров Yupoo: {total}. На витрине без бренда, с общим названием или нераспознанной моделью обуви: {len(issues)}."
        if not issues:
            return await message.answer(summary)
        report = io.BytesIO("\n".join(issues).encode())
        await message.answer_document(InputFile(report, filename="catalog_check.txt"), caption=summary)


@dp.message_handler(commands=["names"], state="*")
async def inspect_names(message: types.Message):
    if message.chat.type != "private" or not is_admin(message.from_user):
        return
    match = re.fullmatch(r"(\d{1,18})(?:\s*[-–]\s*(\d{1,18}))?", (message.get_args() or "").strip())
    if not match or not 0 <= int(match[2] or match[1]) - int(match[1]) < 5:
        return await message.answer("Укажи один номер или до пяти подряд, например /names 100-104")
    lo, hi = int(match[1]), int(match[2] or match[1])
    async with pool.acquire() as con:
        hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
        rows = await con.fetch(f"""SELECT id,category_manual,category,name,description,price,price_cny,
            sizes,colors,photo_id,photo_url,source,color_photos,album_id,title,fixed_eur,photos_manual,{hint}
            FROM products WHERE active=1 AND id BETWEEN $1 AND $2 ORDER BY id""",lo,hi)
    # Use the same variant grouping and display logic as the storefront, without refreshing the cache.
    bodies = build_catalog(rows)
    items = json.loads(gzip.decompress(bodies[False]))["items"]
    by_id = {pid: item for item in items for pid in item["ids"]}
    lines = ["Сохранённое название → витрина. Без загрузки фото."]
    for row in rows:
        item = by_id.get(row["id"])
        name = public_name(row["name"])[:95]
        if row["supplier_hint"]:
            name += " · " + row["supplier_hint"][:55]
        result = item["name"][:95] if item else "Нет фото для витрины"
        if item and not item["brand"]:
            result += " (бренд не найден)"
        if row["title"]:
            result += " (задано вручную)"
        lines.append(f"№{row['id']}  {escape(name)} → {escape(result)}")
    if len(rows) > 1:
        lines.append(f"Карточек в этой выборке: {len(items)}.")
        for item in items:
            if len(item["ids"]) > 1:
                ids = ", ".join(str(pid) for pid in item["ids"])
                lines.append(f"Вместе: {ids}.")
    if not rows:
        lines.append("Нет активных товаров с такими номерами.")
    await message.answer("\n\n".join(lines), disable_web_page_preview=True)


@dp.message_handler(commands=["vision","review","vision_apply"], state="*")
async def vision_command(message: types.Message):
    global vision_job
    if not is_admin(message.from_user) or message.chat.type != "private":
        return
    cmd, _, arg = message.text.strip().partition(" ")
    cmd, arg = cmd.split("@")[0], arg.strip().lower()
    if cmd == "/vision" and arg == "stop":
        vision_cancel.set()
        return await message.answer("Остановка запрошена.")
    async with pool.acquire() as con:
        await ensure_supplier_hint(con)
        await con.execute(VISION_TABLE)
    if cmd == "/review":
        return await vision_review(message)
    if cmd == "/vision_apply":
        async with pool.acquire() as con:
            rows = await con.fetch("SELECT pid,signature FROM shop_photo_review WHERE status='pending' AND strong ORDER BY changed_at LIMIT 100")
        if arg != "yes":
            return await message.answer(f"Найдено {len(rows)} предложений с двумя совпавшими надписями и совпадением типа. "
                                        "Чтобы применить до 100 таких предложений, отправь /vision_apply yes")
        count = 0
        try:
            for row in rows:
                count += int(await vision_decide(row["pid"],row["signature"],True,True) == "Применено")
        finally:
            if count:
                await vision_refresh()
        return await message.answer(f"Применено: {count}.")
    if vision_job is not None and not vision_job.done():
        return await message.answer("Проверка уже запущена. /vision stop — остановить.")
    target = None
    retry = arg == "retry"
    deep = arg == "deep"
    if retry or deep:
        limit = 5
    elif re.fullmatch(r"id [0-9]{1,18}",arg):
        target, limit = int(arg[3:]), 1
    elif arg == "all":
        limit = 1000000
    elif not arg or re.fullmatch(r"[0-9]{1,4}",arg):
        limit = min(1000,max(1,int(arg or "5")))
    else:
        return await message.answer("/vision 5 — пять товаров, /vision deep — до пяти без бренда, /vision retry — ошибки загрузки и обработки, /vision id 123 — конкретный товар, /vision all — весь каталог.")
    vision_cancel.clear()
    vision_job = asyncio.create_task(vision_batch(message,limit,target,retry,deep))


@dp.message_handler(commands=["start"], state="*")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.finish()
    await save_user(message.from_user)
    await send_rich(message.chat.id, "Добро пожаловать в <b>Trendystoremd</b> 💙\n\n" + HELP_TEXT, message.from_user)


@dp.message_handler(commands=["id"])
async def cmd_id(message: types.Message):
    await message.answer(f"Ваш ID: <code>{message.from_user.id}</code>")


@dp.message_handler(commands=["cancel"], state="*")
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.finish()
    await send_rich(message.chat.id, "Отменено.", message.from_user)


@dp.callback_query_handler(lambda c: c.data == "home", state="*")
async def cb_home(call: types.CallbackQuery, state: FSMContext):
    await state.finish()
    await call.answer()
    await send_rich(call.message.chat.id, "Меню:", call.from_user)


async def send_admin_orders_menu(message: types.Message):
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,total,status,full_name FROM orders ORDER BY id DESC LIMIT 8")
    if not rows:
        await message.answer("Заказов пока нет.")
        return
    btns = [[blue_btn(text=f"Заказ #{r['id']}", callback_data=f"order:{r['id']}")] for r in rows]
    btns.append([blue_btn(text="🔎 Ввести номер заказа", callback_data="admin_find_order")])
    btns.append([blue_btn(text="🔄 Обновить список", callback_data="admin_orders")])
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
    text = getattr(message, "text", "") or ""
    text = text.strip().lstrip("#")
    if not text.isdigit():
        await message.answer("Нужно число.")
        return
    async with pool.acquire() as con:
        row = await con.fetchrow(ORDER_SQL, int(text))
    if not row:
        await message.answer("Не найден.")
        return
    await state.finish()
    await send_order_card(message.chat.id, row)


def fits_caption(html_text: str) -> bool:
    plain = unescape(re.sub(r"<[^>]+>", "", html_text))
    return len(plain.encode("utf-16-le")) // 2 <= 1024


async def send_order_card(chat_id: int, row, receipt_msg_id: int = None):
    text = format_order_text(row, json.loads(row["items"]))
    kb = order_status_kb(row["id"], row["status"])
    try:
        if receipt_msg_id:
            if fits_caption(text):
                await bot.edit_message_caption(chat_id, receipt_msg_id, caption=text, reply_markup=kb)
                return
        elif row["receipt_file_id"]:
            send = bot.send_photo if row["receipt_type"] == "photo" else bot.send_document
            if fits_caption(text):
                await send(chat_id, row["receipt_file_id"], caption=text, reply_markup=kb)
                return
            msg = await send(chat_id, row["receipt_file_id"], caption=f"🧾 Чек к заказу #{row['id']}")
            receipt_msg_id = msg.message_id
    except Exception:
        log.exception("receipt")
    # слишком длинный заказ для подписи: отдельным ответом на чек
    await bot.send_message(chat_id, text, reply_markup=kb, reply_to_message_id=receipt_msg_id,
                           allow_sending_without_reply=True, disable_web_page_preview=True)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("order:"))
async def cb_order_detail(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        return
    oid = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        row = await con.fetchrow(ORDER_SQL, oid)
    await call.answer()
    if row:
        await send_order_card(call.from_user.id, row)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("st:"))
async def cb_change_status(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        return
    _, oid_txt, idx_txt = call.data.split(":")
    oid, idx = int(oid_txt), int(idx_txt)
    if not 0 <= idx < len(STATUSES):
        return
    status = STATUSES[idx]
    async with pool.acquire() as con:
        row = await con.fetchrow(ORDER_SQL, oid)
        if not row:
            return
        if row["status"] == status:
            await call.answer("Этот статус уже стоит")
            return
        await con.execute("UPDATE orders SET status=$1 WHERE id=$2", status, oid)
        row = await con.fetchrow(ORDER_SQL, oid)
    await call.answer(f"Статус: {status}")
    text = format_order_text(row, json.loads(row["items"]))
    kb = order_status_kb(oid, status)
    try:
        if call.message.caption is not None:
            await call.message.edit_caption(caption=text, reply_markup=kb)
        else:
            await call.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
    except Exception:
        await send_order_card(call.from_user.id, row)
    try:
        await bot.send_message(row["user_id"], f"🔔 Заказ #{oid}: статус изменён на <b>{status}</b>.")
    except Exception:
        pass


@dp.callback_query_handler(lambda c: c.data == "admin_list")
async def cb_admin_list(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT user_id, username FROM admins ORDER BY added_at ASC")
        root_id = ADMIN_ID or await con.fetchval("SELECT user_id FROM users WHERE lower(username)=$1 ORDER BY user_id LIMIT 1", ADMIN_USERNAME)
    lines = []
    if root_id:
        async with pool.acquire() as con:
            root_uname = await con.fetchval("SELECT username FROM users WHERE user_id=$1", int(root_id))
        lines.append(f"• Основной администратор: @{escape(root_uname or 'без_username')} (<code>{int(root_id)}</code>)")
    seen = set()
    for row in rows:
        uid = int(row["user_id"])
        if uid in seen or (root_id and uid == int(root_id)):
            continue
        seen.add(uid)
        uname = (row["username"] or "").strip()
        lines.append(f"• @{escape(uname) if uname else 'без_username'} (<code>{uid}</code>)")
    await call.message.answer("<b>Администраторы магазина</b>\n" + ("\n".join(lines) if lines else "Список пока пуст."))
    await call.answer()


@dp.callback_query_handler(lambda c: c.data == "admin_add_user")
async def cb_admin_add_user(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    await state.finish()
    await state.set_state(AddAdmin.username)
    await call.answer()
    await call.message.answer(
        "Отправьте @username человека, которого нужно назначить администратором.\n"
        "Важно: человек должен заранее открыть бота и нажать /start, иначе Telegram не даст определить его ID по username."
    )


@dp.message_handler(state=AddAdmin.username)
async def step_add_admin_username(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    username = (message.text or "").strip().lstrip("@").lower()
    if not re.fullmatch(r"[a-z0-9_]{5,32}", username):
        await message.answer("Укажите корректный Telegram username, например @username.")
        return
    async with pool.acquire() as con:
        target = await con.fetchrow(
            "SELECT user_id, username, first_name FROM users WHERE lower(username)=$1 ORDER BY user_id LIMIT 1",
            username
        )
        existing = await con.fetchval("SELECT 1 FROM admins WHERE lower(username)=$1", username)
    if not target:
        await message.answer("Не нашёл этого пользователя. Пусть он сначала откроет бота и нажмёт /start, затем повторите.")
        return
    if int(target["user_id"]) == int(message.from_user.id):
        await message.answer("Вы уже администратор.")
        return
    if existing:
        await message.answer("Этот пользователь уже является администратором.")
        await state.finish()
        return
    await state.update_data(target_id=int(target["user_id"]), target_username=username)
    await state.set_state(AddAdmin.code)
    await message.answer("Введите код подтверждения для назначения администратора:")


@dp.message_handler(state=AddAdmin.code)
async def step_add_admin_code(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    supplied = (message.text or "").strip()
    if not hmac.compare_digest(supplied, ADMIN_ADD_CODE):
        data = await state.get_data()
        attempts = int(data.get("attempts", 0)) + 1
        if attempts >= 3:
            await state.finish()
            await message.answer("Неверный код. Попытки исчерпаны, начните добавление заново.")
        else:
            await state.update_data(attempts=attempts)
            await message.answer(f"Неверный код. Осталось попыток: {3-attempts}.")
        return
    data = await state.get_data()
    target_id = int(data["target_id"])
    username = data["target_username"]
    async with pool.acquire() as con:
        await con.execute(
            "INSERT INTO admins(user_id, username, added_by, added_at) VALUES($1,$2,$3,$4) ON CONFLICT(user_id) DO NOTHING",
            target_id, username, int(message.from_user.id), datetime.now(MD_TZ).strftime("%Y-%m-%d %H:%M:%S")
        )
    ADMIN_IDS.add(target_id)
    await state.finish()
    await send_rich(message.chat.id, f"✅ @{escape(username)} назначен администратором. Его Telegram ID сохранён автоматически.", message.from_user)
    try:
        await bot.send_message(target_id, "Вам выданы права администратора магазина. Нажмите /start, чтобы открыть меню администратора.")
    except Exception:
        pass


@dp.callback_query_handler(lambda c: c.data == "admin_add")
async def cb_admin_add(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        return
    await state.set_state(AddProduct.details)
    await call.answer()
    await call.message.answer("Отправьте: <code>Категория | Название (English) | Описание | Базовая цена MDL (до +12%) | Размеры | Цвета</code>\nИли кинь ссылку на альбом / категорию Yupoo.")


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
        await message.answer("Нужно ровно 6 полей через | (или ссылку Yupoo).")
        return
    category, name, desc, price, sizes, colors = parts
    if category not in CATEGORIES or not re.fullmatch(r"\d+(?:[.,]\d{1,2})?", price) or float(price.replace(",", ".")) <= 0:
        await message.answer("Проверьте раздел и цену в MDL.")
        return
    await state.update_data(category=category, name=name, description=desc, price=int(round(float(price.replace(",", ".")) / max(FX.get("MDL", 2.45), 0.0001) * FX.get("RUB", 11.9))), sizes=sizes, colors=colors)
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
    cny = round(data["price"] / max(FX.get("RUB", 11.9), 0.0001), 2)
    async with pool.acquire() as con:
        pid = await con.fetchval(
            "INSERT INTO products(category,name,description,price,price_cny,photo_id,sizes,colors,source) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'local') RETURNING id",
            data["category"], data["name"], data["description"], data["price"], cny, photo_id, data["sizes"], data["colors"]
        )
    await state.finish()
    await message.answer(f"✅ Товар добавлен (ID: {pid})")


async def finalize_media_group(mg_id: str, user_id: int):
    await asyncio.sleep(2.5)
    data = MEDIA_GROUPS.pop(mg_id, None)
    if not data or not data["photos"]:
        return
    title = data.get("caption") or "Product from photo"
    price_cny, sizes, cat, clean_name = parse_price_sizes_cat(title, mg_id[:6])
    rub = int(round(price_cny * FX["RUB"]))
    photos = [f"tg:{fid}" for fid in data["photos"][:MAX_PHOTOS_PER_COLOR]]
    cp = json.dumps({"Стандарт": photos}, ensure_ascii=False)
    try:
        async with pool.acquire() as con:
            await upsert_product(
                con, cat, clean_name, f"Импорт из Telegram.", rub, price_cny,
                photos[0], sizes, "Стандарт", "yupoo", f"tg_album:{mg_id}", color_photos=cp
            )
        await bot.send_message(user_id, f"✅ Альбом добавлен: <b>{escape(clean_name[:80])}</b>\nФото: <b>{len(photos)}</b> | Цена: <b>{price_cny:g}¥</b> | Размер: <b>{sizes}</b>")
    except Exception as e:
        log.exception(f"finalize_media_group: {e}")
        await bot.send_message(user_id, f"⚠️ Ошибка сохранения альбома: {e}")


@dp.message_handler(content_types=types.ContentType.PHOTO, state="*")
async def admin_media_group_photos(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    if await state.get_state():
        return
    mg = getattr(message, "media_group_id", None)
    if not mg:
        return
    cap = getattr(message, "caption", "") or ""
    if mg not in MEDIA_GROUPS:
        MEDIA_GROUPS[mg] = {"photos": [], "caption": cap}
        asyncio.create_task(finalize_media_group(mg, message.from_user.id))
    MEDIA_GROUPS[mg]["photos"].append(message.photo[-1].file_id)
    if cap and not MEDIA_GROUPS[mg]["caption"]:
        MEDIA_GROUPS[mg]["caption"] = cap


async def sync_album_list_page(url: str, message: types.Message, sub: str, category_hint: str = ""):
    """Открывает страницу категории/коллекции и добавляет каждый альбом отдельным товаром."""
    if "/categories/" in url and not re.search(r"[?&]page=", url):
        albums, title = await list_all_albums(url.split("#")[0])
        category_hint = category_hint or explicit_category(title) or guess_category(title)
    else:
        html, _, _ = await fetch_text_parallel(url)
        albums = extract_category_albums(html) if html else []





    if not albums:
        await message.reply("⚠️ На странице не найдено альбомов.")
        return

    await message.reply(f"⏳ Нашёл товаров/альбомов: <b>{len(albums)}</b>. Обрабатываю каждый...")

    added = 0
    updated = 0
    errors = 0

    for alb in albums:
        res = await import_album(alb, sub, category_hint)
        if res == "added":
            added += 1
        elif res == "updated":
            updated += 1
        else:
            errors += 1

    await message.reply(
        f"✅ Готово.\nДобавлено товаров: <b>{added}</b>\nОбновлено: <b>{updated}</b>\nОшибок: <b>{errors}</b>"
    )


async def import_supplier_albums(message, sub):
    """Import the supplier index, preserving existing card IDs and manual edits."""
    from collections import Counter
    base = f"https://{sub}.x.yupoo.com"
    counts = Counter()
    albums = {}
    finished = 0

    async def report(state):
        await message.reply(
            f"{sub} • {state}\nПроверено {finished} из {len(albums)}. "
            f"Добавлено: {counts['added']}. Дополнено: {counts['updated']}. "
            f"Без изменений: {counts['kept']}. Ошибок: {counts['error']}.")

    async def get(url, listing=False):
        result, reason = await sync_page(url, listing, session)
        if reason in ("HTTP 401", "HTTP 403", "HTTP 429", "HTTP 567", "Проверка доступа"):
            raise SupplierUnavailable(reason)
        return result, reason

    try:
        async with photo_sync_lock, ClientSession(headers={"User-Agent": "Mozilla/5.0", "Referer": base + "/"}) as session:
            await message.reply(f"{sub} • собираю список альбомов со всех страниц.")
            next_expected = False
            for page in range(1, 1501):
                html, reason = await get(f"{base}/albums/?page={page}", True)
                if not html:
                    if page > 1 and reason in ("HTTP 404", "Нет списка") and not next_expected:
                        break
                    raise SupplierUnavailable(f"страница {page} — {reason}")
                next_expected = bool(re.search(rf"[?&;]page={page+1}(?!\d)", html))
                before = len(albums)
                for album in extract_category_albums(html):
                    albums.setdefault(album["album_id"], album)
                if len(albums) == before:
                    if next_expected:
                        raise SupplierUnavailable(f"повтор страницы {page}")
                    break
            else:
                raise SupplierUnavailable("достигнут предел страниц")
            if not albums:
                return await message.reply("Список пуст. Товары не изменены.")
            await report("начинаю импорт до 12 фото на расцветку")
            failures = 0
            for aid, album in albums.items():
                link = f"{base}/albums/{aid}"
                result, reason = await get(link + "?uid=1")
                if not result and reason in ("HTTP 404", "Альбом недоступен"):
                    result, reason = await get(link)
                status = "error"
                if result:
                    try:
                        status = await import_album(album, sub, strict=True, fetched=result)
                    except Exception:
                        log.exception("Import failed for %s/%s", sub, aid)
                failures = failures + 1 if status == "error" and reason not in (
                    "HTTP 404", "Альбом недоступен", "Инструкция вместо товара", "Нет фото") else 0
                counts[status] += 1
                finished += 1
                if failures >= 5:
                    raise SupplierUnavailable(reason or "пять ошибок обработки подряд")
                if finished % 100 == 0:
                    await report("импорт идёт")
    except (SupplierFrozen, SupplierUnavailable) as exc:
        await report("остановлено — " + (str(exc) or "магазин заморожен"))
    except Exception:
        log.exception("Supplier import failed: %s", sub)
        await report("импорт прерван, проверь журнал shop")
    else:
        await report("обход завершён")
    finally:
        store_imports.discard(sub)
        if counts["added"] or counts["updated"]:
            async with catalog_lock:
                catalog_cache["time"] = float("-inf")
                refresh_catalog()


async def extend_imported_card(con, aid, photos, model):
    # Lock exact and split albums. Never re-enable hidden rows or replace manual galleries.
    key = "yupoo_album:" + aid
    rows = await con.fetch("""SELECT id, active, album_id, photos_manual, photo_url, color_photos,
                              name, title, supplier_hint, description FROM products
                              WHERE album_id=$1 OR album_id LIKE $2 FOR UPDATE""", key, key + ":%")
    if not rows:
        return None
    row = rows[0]
    if len(rows) != 1 or row["album_id"] != key or not row["active"]:
        return "kept"
    groups = photo_groups(row)
    hint = model if model and not any(label_model(row[k]) for k in ("name","supplier_hint","title")) else None
    if row["photos_manual"] or len(groups) > 1:
        if hint and not row["title"]:
            await con.execute("UPDATE products SET supplier_hint=$2 WHERE id=$1", row["id"], hint)
            return "updated"
        return "kept"
    saved = next(iter(groups.values()), [])
    if not saved and row["photo_url"]:
        saved.append(row["photo_url"])
    seen = {photo_key(u) for u in saved}
    if seen and seen.isdisjoint(map(photo_key, photos)):
        return "kept"
    fresh = missing_gallery_photos(photos, seen, len(saved))
    if not fresh and not hint:
        return "kept"
    groups[next(iter(groups), "Стандарт")] = saved + fresh
    await con.execute("""UPDATE products SET color_photos=$2, supplier_hint=COALESCE($3,supplier_hint),
                         photo_url=COALESCE(NULLIF(photo_url,''),$4) WHERE id=$1""",
                      row["id"], json.dumps(groups, ensure_ascii=False), hint, (saved + fresh)[0])
    return "updated"


async def import_album(alb: dict, sub: str, category_hint: str = "", strict: bool = False, fetched=None) -> str:
    """Один альбом = товар: до 12 фото. strict: без фото не создаём, чтобы повторить позже."""
    aid = alb["album_id"]
    alb_title = alb["name"] or ""
    if fetched is None:
        alb_html, _, _ = await fetch_text_parallel(f"https://{sub}.x.yupoo.com/albums/{aid}")
    else:
        alb_html, photos = fetched
    page_title = unescape(extract_album_page_info(alb_html, aid, sub, title_only=True)[0])
    model = label_model(alb_title)
    if not model and explicit_category(alb_title) in (None, "Обувь"):
        model = label_model(page_title)
    if model and not label_model(alb_title):
        alb_title = (alb_title + " " + model).strip() if alb_title else page_title
    if supplier_page_issue(alb_html, album=True) or supplier_page_issue(f"<title>{escape(alb_title)}</title>", album=True):
        return "error"
    if fetched is None:
        photos = ordered_album_photos(alb_html) if alb_html else []
    if alb_html and not alb_title:
        t2, _ = extract_album_page_info(alb_html, aid, sub)
        alb_title = t2
    if not photos and alb["cover_url"] and not strict:
        photos = [alb["cover_url"]]
    if not photos:
        return "error"

    # Для каждого товара из Yupoo-коллекции сохраняем только до 12 фото.

    photos = select_photos(photos, alb_html or '')

    price_cny, sizes, cat, clean_name = parse_price_sizes_cat(alb_title, aid)
    # Название модели иногда не содержит тип товара (например, GATs),
    # поэтому используем категорию самой Yupoo-коллекции как fallback.
    if model:
        cat = "Обувь"
        sizes = parse_sizes_from_title(alb_title, cat)
        if not label_model(clean_name):
            clean_name = (model + " " + clean_name)[:120]
    if not explicit_category(alb_title) and cat == "Верхняя одежда" and category_hint in CATEGORIES and category_hint != "Верхняя одежда":
        cat = category_hint
        sizes = parse_sizes_from_title(alb_title, cat)
    rub = int(round(price_cny * FX["RUB"]))

    if len(photos) > 1:
        groups = await group_photos_by_color(photos)
    else:
        groups = {"Стандарт": photos}

    cp = json.dumps(groups, ensure_ascii=False)
    cover = next(iter(groups.values()))[0]
    colors_str = ",".join(groups.keys()) or "Стандарт"

    try:
        async with pool.acquire() as con, con.transaction():
            if fetched is not None:
                existing = await extend_imported_card(con, aid, fetched[1], model)
                if existing:
                    return existing
            pid, ins = await upsert_product(
                con, cat, clean_name, album_description(cat, alb_title, alb_html),
                rub, price_cny, cover, sizes, colors_str, "yupoo",
                f"yupoo_album:{aid}", color_photos=cp
            )
        if pid:
            return "added" if ins else "updated"
    except Exception as e:
        log.warning(f"import_album {aid}: {e}")
    return "error"


async def list_all_albums(url: str, quick: bool = False):
    """Все альбомы списка со всех страниц и заголовок первой страницы."""
    found, title = {}, ""
    for page in range(1, 301):
        html, _, _ = await fetch_text_parallel(url + ("&" if "?" in url else "?") + f"page={page}")
        if page == 1:
            tm = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.I | re.S)
            title = tm.group(1) if tm else ""
        new = [a for a in extract_category_albums(html or "") if a["album_id"] not in found]
        if not new:
            break
        found.update({a["album_id"]: a for a in new})
        # quick: не запрашиваем следующую страницу, если ссылки на неё нет
        if quick and not re.search(rf"[?&;]page={page + 1}(?!\d)", html):
            break
    return list(found.values()), title


async def run_album_batches(items, process):
    """Bound pending coroutines even for categories with thousands of albums."""
    for start in range(0, len(items), 16):
        await asyncio.gather(*(process(item) for item in items[start:start + 16]))


store_imports = set()


async def import_store(store_url: str, message: types.Message, sub: str):
    """Обходит все категории магазина и добавляет товары, которых ещё нет в базе."""
    try:
        html = ""
        for path in ("/categories", "/albums"):
            page, _, _ = await fetch_text_parallel(store_url + path)
            html += page or ""
        cats = list(dict.fromkeys(re.findall(r"/categories/(\d+)", html)))
        status = await message.reply(f"⏳ Категорий найдено: {len(cats)}. Собираю список товаров...")
        async with pool.acquire() as con:
            rows = await con.fetch("SELECT album_id FROM products WHERE album_id LIKE 'yupoo_album:%'")
        seen = {r["album_id"].split(":")[1] for r in rows}
        stats = {"added": 0, "updated": 0, "error": 0}
        sem = asyncio.Semaphore(4)
        done, last = 0, 0.0

        failed = []

        async def one(alb, hint, retry=True):
            async with sem:
                try:
                    res = await import_album(alb, sub, hint, strict=True)
                except Exception as e:
                    log.warning(f"import_store {alb['album_id']}: {e}")
                    res = "error"
            if res == "error" and retry:
                failed.append((alb, hint))
                return
            stats[res] += 1

        async def category(url):
            nonlocal done, last
            try:
                quick = "/categories/" in url
                items, title = await list_all_albums(url, quick)
                hint = (explicit_category(title) or guess_category(title)) if quick else ""
                todo = [a for a in items if a["album_id"] not in seen]
                seen.update(a["album_id"] for a in todo)
                await run_album_batches(todo, lambda album: one(album, hint))
            except Exception as e:
                log.warning(f"import_store {url}: {e}")
            done += 1
            if time.monotonic() - last > 20:
                last = time.monotonic()
                try:
                    await status.edit_text(f"⏳ Категории: {done} из {len(cats)}. "
                                           f"Добавлено товаров: {stats['added']}, ошибок: {stats['error']}")
                except Exception:
                    pass

        # пачками по 4 категории: товары добавляются сразу
        urls = [f"{store_url}/categories/{c}" for c in cats]
        for i in range(0, len(urls), 4):
            await asyncio.gather(*(category(u) for u in urls[i:i + 4]))
        # в конце общий список: товары без категории
        await category(f"{store_url}/albums")
        if failed:
            await asyncio.sleep(60)
            await run_album_batches(failed, lambda pair: one(*pair, retry=False))
        await message.reply(f"✅ Импорт окончен. Добавлено: {stats['added']}, ошибок: {stats['error']}.\n"
                            "Чтобы добрать пропущенное, отправьте ту же команду ещё раз.")
    except Exception as e:
        log.exception("import_store")
        await message.reply(f"⚠️ Импорт прерван: {escape(str(e))}")
    finally:
        store_imports.discard(sub)


def ordered_album_photos(html: str):
    """Фото альбома в порядке страницы, без повторов одного снимка в разных размерах."""
    # Preserve source order even if the page mixes original, lazy and regular images.
    raw = (html or "").replace("\\/", "/")
    tags = re.findall(r"<img\b[^>]*>", raw, re.I)
    originals = re.findall(r"""data-origin-src\s*=\s*["']([^"']+)""", raw, re.I)
    urls = [normalize_img(u) for u in originals if "photo.yupoo.com/" in u]
    if len({photo_key(u) for u in urls}) < MAX_PHOTOS_PER_COLOR:
        owners = {photo_key(u).split("/")[0] for u in urls}
        inline = []
        for tag in tags:
            if re.search(r"avatar|logo|icon|recommend|album__cover", tag, re.I):
                continue
            attrs = dict(re.findall(r"""\s([\w-]+)\s*=\s*["']([^"']+)""", tag, re.I))
            attrs = {k.lower(): v for k, v in attrs.items()}
            gallery = re.search(r"(?:image|photo|gallery)__(?:img|image|photo)", attrs.get("class", ""), re.I)
            fields = ("data-origin-src", "data-original", "data-lazy-src", "data-src", "data-original-src")
            if gallery:
                fields += ("src",)
            for field in fields:
                u = normalize_img(attrs.get(field))
                if urlparse(u).hostname != "photo.yupoo.com" or not u.startswith("https://"):
                    continue
                if owners and photo_key(u).split("/")[0] not in owners:
                    continue
                inline.append(u)
                break
        if urls and set(map(photo_key, urls)) <= set(map(photo_key, inline)):
            urls = inline
        elif urls:
            urls.extend(inline)
        elif any(re.search(r"(?:image|photo|gallery)__(?:img|image|photo)", tag, re.I) for tag in tags) and inline:
            urls = inline
    if not urls:
        urls = extract_all_album_photos(raw)
    unique = {}
    for u in urls:
        unique.setdefault(photo_key(u), u)
    return list(unique.values())


def photo_key(u: str) -> str:
    if not u:
        return ""
    if "photo.yupoo.com/" in u:
        return normalize_img(u).split("?",1)[0].split("photo.yupoo.com/",1)[1].rsplit("/",1)[0]
    return u.split("?",1)[0]


def new_photos(photos, seen):
    """Фото, которых ещё нет в карточке. Первое берём, только если других нет."""
    fresh = lambda arr: [u for u in arr if photo_key(u) not in seen]
    return fresh(photos[1:]) or fresh(photos[:1])


async def append_photos(pid: int, color: str, urls: list, limit: int) -> int:
    async with pool.acquire() as con, con.transaction():
        row = await con.fetchrow("SELECT photo_url, color_photos FROM products WHERE id=$1 FOR UPDATE", pid)
        if not row:
            return 0
        cp = json.loads(row["color_photos"] or "{}")
        if not any(cp.values()):
            cp = {"Стандарт": [row["photo_url"]] if row["photo_url"] else []}
        key = color if color in cp else next(iter(cp))
        seen = {photo_key(u) for arr in cp.values() for u in arr}
        extra = new_photos(urls, seen) if len(urls) > 1 else [u for u in urls if photo_key(u) not in seen]
        extra = extra[:max(0, limit - len(cp[key]))]
        if extra:
            cp[key] += extra
            cover = row["photo_url"] or cp[key][0]
            await con.execute("UPDATE products SET color_photos=$1, photo_url=$2, colors=$3, photos_manual=TRUE WHERE id=$4",
                              json.dumps(cp, ensure_ascii=False), cover, ",".join(cp), pid)
        return len(extra)


photo_sync_lock = asyncio.Lock()
ocr_lock = asyncio.Lock()


async def read_brand(photos):
    """Local English OCR only on supplier images. Never send images to an AI service."""
    async with ocr_lock:
        for url in photos[:2]:
            if urlparse(url).hostname != "photo.yupoo.com" or not url.startswith("https://"):
                continue
            data = await download_thumb(url)
            if not data or len(data) > 8000000:
                continue
            proc = await asyncio.create_subprocess_exec(
                "tesseract", "stdin", "stdout", "-l", "eng", "--psm", "11",
                stdin=-1, stdout=-1, stderr=-1, env=dict(os.environ, OMP_THREAD_LIMIT="1"))
            try:
                out, err = await asyncio.wait_for(proc.communicate(data), 15)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                continue
            if proc.returncode:
                log.warning("OCR: %s", err[:150])
                continue
            brands = {brand_of(m.group()) for m in CARD_BRAND.finditer(out.decode(errors="ignore"))
                      if len(m.group()) >= 4}
            if len(brands) == 1:
                return brands.pop()
    return ""


def photo_groups(row):
    cp = json.loads(row["color_photos"] or "{}")
    if not isinstance(cp, dict) or any(not isinstance(v, list) or not all(isinstance(u, str) for u in v) for v in cp.values()):
        raise ValueError("invalid gallery")
    return cp


def match_album(aid, photos, linked, index):
    cards = linked.get(aid, [])
    if not cards:
        hits = {}
        for u in photos:
            for row in index.get(photo_key(u), []):
                hits.setdefault(row["id"], (row, set()))[1].add(photo_key(u))
        if not hits:
            return []
        if len(hits) != 1:
            return None
        row, keys = next(iter(hits.values()))
        saved = {photo_key(u) for arr in photo_groups(row).values() for u in arr if "photo.yupoo.com/" in u}
        if row["photo_url"] and "photo.yupoo.com/" in row["photo_url"]:
            saved.add(photo_key(row["photo_url"]))
        if len(keys) < 2 or not saved <= keys or str(row["album_id"]).startswith("yupoo_album:"):
            return None
        return [(row, photos)]
    if len(cards) == 1 and cards[0]["album_id"] == "yupoo_album:" + aid:
        return [(cards[0], photos)]
    # Require complete split numbering and verify each block against saved photos.
    parts = {r["album_id"]: r for r in cards}
    if len(cards) < 2 or len(photos) < len(cards):
        return None
    chunk = len(photos) // len(cards)
    pairs = []
    for i in range(len(cards)):
        r = parts.get(f"yupoo_album:{aid}:{i}")
        if not r:
            return None
        own = photos[i*chunk:(i+1)*chunk if i+1 < len(cards) else None]
        saved = {photo_key(u) for arr in photo_groups(r).values() for u in arr}
        if r["photo_url"]:
            saved.add(photo_key(r["photo_url"]))
        if not saved or not saved <= {photo_key(u) for u in own}:
            return None
        pairs.append((r, own))
    return pairs


class SupplierUnavailable(Exception):
    pass


class SupplierFrozen(Exception):
    """An explicit freeze notice, never inferred from an HTTP status."""


def supplier_page_issue(html, album=False):
    headings = re.findall(r"<(?:title|h1)\b[^>]*>(.*?)</(?:title|h1)>", html or "", re.S | re.I)
    for heading in headings:
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", heading)).casefold().split())
        if re.search(r"\baccount (?:is |has been )?(?:temporarily )?frozen\b|"
                     r"\b(?:the )?page is temporarily frozen\b|(?:账号|账户|空间)(?:已被|已|被)?(?:暂时)?冻结", text):
            return "frozen"
        if album and re.search(r"\b(?:taobao disguised link|taobao catalog guide|"
                               r"how to (?:order|place an order)|ordering guide)\b|淘宝伪装链接|如何订购", text):
            return "guide"
    return ""


async def supplier_probe(sub, session, aid=None):
    """Read the home page and a small sample. Never start imports or update products."""
    base = f"https://{sub}.x.yupoo.com"
    _, reason = await sync_page(base + "/", "home", session)
    if reason:
        return f"{sub} • главная страница: {reason}. Проверка остановлена."
    report = [f"{sub} • главная страница открывается"]
    if aid:
        samples = [aid]
    else:
        listing, reason = await sync_page(base + "/albums/?page=1", "probe", session)
        if reason:
            return f"{sub} • список альбомов: {reason}."
        ids = list(dict.fromkeys(a["album_id"] for a in extract_category_albums(listing)))
        if not ids:
            return f"{sub} • список открылся, но ссылки на альбомы не найдены."
        samples = list(dict.fromkeys([ids[0], ids[len(ids)//2], ids[-1]]))
    for sample in samples:
        result, reason = await sync_page(f"{base}/albums/{sample}?uid=1", "sample", session)
        if result:
            report.append(f"{sample} • найдено фото: {len(result[1])}")
        else:
            report.append(f"{sample} • {reason}")
            if reason in ("HTTP 429", "HTTP 403", "HTTP 567", "Проверка доступа"):
                break
    return "\n".join(report)


async def check_supplier(message, sub, url):
    match = re.search(r"/albums/(\d+)", urlparse(url).path)
    async with ClientSession(headers={"User-Agent": "Mozilla/5.0",
                                     "Referer": f"https://{sub}.x.yupoo.com/"}) as session:
        try:
            report = await asyncio.wait_for(supplier_probe(sub, session, match[1] if match else None), 35)
        except asyncio.TimeoutError:
            report = f"{sub} • проверка не завершилась за 35 секунд. Доступность не подтверждена."
        except SupplierFrozen:
            report = f"{sub} • Yupoo сообщает о временной заморозке. Полный обход пока не запускай."
    await message.reply(report)


async def add_album_photos(url: str, message: types.Message, sub: str):
    async with photo_sync_lock:
        async with ClientSession(headers={"User-Agent": "Mozilla/5.0",
                                         "Referer": f"https://{sub}.x.yupoo.com/"}) as session:
            try:
                _, reason = await sync_page(f"https://{sub}.x.yupoo.com/", "home", session)
                if reason:
                    await message.reply(f"{sub} • главная: {reason}. Обход не запущен. Проверь /check https://{sub}.x.yupoo.com")
                    return
                await sync_existing(url, message, sub, session)
            except SupplierUnavailable as exc:
                await message.reply(f"⏸ {sub} • {exc}. Обход остановлен. Уже записанные фото сохранены. "
                                    f"Проверка: /check https://{sub}.x.yupoo.com")
            except SupplierFrozen:
                await message.reply(f"⏸ Yupoo сообщает о заморозке {sub}. Обход остановлен. "
                                    f"Сохранённые фото остаются в базе. Проверка: /check https://{sub}.x.yupoo.com")


async def sync_page(url, listing=False, session=None):
    """Bound concurrency and back off together when the supplier asks us to wait."""
    global supplier_pause
    if session is None:
        async with ClientSession(headers={"User-Agent": "Mozilla/5.0",
                                         "Referer": "https://" + urlparse(url).netloc + "/"}) as client:
            return await sync_page(url, listing, client)
    quick = listing in ("home", "probe", "sample")
    if quick and supplier_pause > time.monotonic():
        return None, "HTTP 429"
    for attempt in range(1 if quick else 4):
        async with sync_slots:
            await asyncio.sleep(max(0, supplier_pause - time.monotonic()))
            try:
                async with session.get(url, timeout=8 if quick else 25) as response:
                    status = response.status
                    html = ""
                    if status in (200, 401, 403, 404, 410):
                        html = await response.text(errors="ignore")
                        issue = supplier_page_issue(html, listing in (False, "sample"))
                        if issue == "frozen":
                            raise SupplierFrozen()
                        if status == 200 and issue == "guide":
                            return None, "Инструкция вместо товара"
                    if status in (401, 403, 404, 410, 567):
                        return None, f"HTTP {status}"
                    reason = f"HTTP {status}"
                    if status == 429:
                        delay = response.headers.get("Retry-After", "")
                        delay = int(delay) if delay.isdigit() else 20 * (attempt+1)
                        supplier_pause = time.monotonic() + max(5, delay)
                        if delay > 120:
                            return None, reason
                    if status == 200:
                        if re.search(r"<title[^>]*>[^<]*(captcha|access denied|just a moment|安全验证)", html, re.I):
                            return None, "Проверка доступа"
                        if "album is not exist" in html:
                            return None, "Альбом недоступен"
                        if listing == "home":
                            if not re.search(r"/(?:albums|categories)\b", html, re.I):
                                return None, "Нет ссылок на каталог"
                            return html, ""
                        if listing == "menu" and "/categories/" in html:
                            return html, ""
                        if listing and listing != "sample":
                            if re.search(r"/albums/\d+|album__main|pagination|album__empty|暂无相册", html.replace("\\/", "/"), re.I):
                                return html, ""
                            reason = "Нет списка"
                        else:
                            photos = ordered_album_photos(html)
                            if photos:
                                return (html, photos), ""
                            return None, "Нет фото"
            except SupplierFrozen:
                raise
            except Exception as exc:
                reason = type(exc).__name__
        if quick:
            return None, reason
        if attempt < 3:
            await asyncio.sleep(3 * 2**attempt)
    return None, reason


sync_slots = asyncio.Semaphore(2)
supplier_pause = 0.0


async def sync_workers(items, action, count=4):
    queue = iter(items)
    async def worker():
        for item in queue:
            await action(item)
    tasks = [asyncio.create_task(worker()) for _ in range(count)]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def missing_gallery_photos(candidates, seen, count):
    fresh = []
    for url in candidates:
        if count + len(fresh) >= MAX_PHOTOS_PER_COLOR:
            break
        key = photo_key(url)
        if key and key not in seen:
            seen.add(key)
            fresh.append(url)
    return fresh


def full_gallery(row):
    try:
        groups = photo_groups(row)
        return bool(groups) and all(
            len({photo_key(u) for u in arr if u}) >= MAX_PHOTOS_PER_COLOR for arr in groups.values()
        )
    except (ValueError, TypeError):
        return False


async def sync_existing(url, message, sub, session=None):
    failures = 0

    async def fetch(url, listing=False):
        nonlocal failures
        result, reason = await sync_page(url, listing, session)
        if reason in ("HTTP 567", "HTTP 429", "Проверка доступа"):
            raise SupplierUnavailable(reason)
        transient = reason.startswith(("HTTP 5", "HTTP 403", "HTTP 401", "Client", "Server", "Timeout", "Connection"))
        failures = failures + 1 if transient else 0
        if failures >= 5:
            raise SupplierUnavailable(f"5 ошибок доступа подряд, последняя — {reason}")
        return result, reason

    from collections import Counter
    import shutil
    try:
        async with pool.acquire() as con:
            await ensure_supplier_hint(con)
    except (asyncpg.PostgresError, asyncio.TimeoutError) as exc:
        log.exception("Supplier hint migration failed")
        return await message.reply(f"Не удалось подготовить supplier_hint ({type(exc).__name__}). Обход не запущен. Проверьте права на таблицу products и журнал shop.")
    preview = (message.text or "").startswith("/preview")
    repair = (message.text or "").startswith("/repair")
    ocr = (message.text or "").startswith("/brands")
    if ocr and not shutil.which("tesseract"):
        ocr = False
        await message.reply("Нет Tesseract. Проверю фото и названия без чтения надписей.")
    if ocr:
        proc = await asyncio.create_subprocess_exec("tesseract","--list-langs",stdout=-1,stderr=-1)
        out, err = await proc.communicate()
        if b"eng" not in (out+err).splitlines():
            ocr = False
            await message.reply("Нет языка eng. Проверю фото и названия без чтения надписей.")
    await message.reply("⏳ Проверяю страницы и карточки…")
    url = re.sub(r"([?&])page=\d+&?", r"\1", url.split("#")[0]).rstrip("?&")
    single = re.search(r"/albums/(\d+)", url)
    ids = {single.group(1)} if single else set()
    if not urlparse(url).path.strip("/"):
        url = f"https://{sub}.x.yupoo.com/albums"
    page_errors = []
    page_reasons = Counter()
    page = 1
    from_db = repair and not single and urlparse(url).path.rstrip("/") == "/albums"
    root_sync = not single and urlparse(url).path.rstrip("/") == "/albums" and "?" not in url
    photo_only = root_sync and not (repair or preview or (message.text or "").startswith("/brands"))
    live, covers, routes = set(), {}, {}
    if from_db:
        url = f"https://{sub}.x.yupoo.com/albums/"
    categories = set()
    def record_page(html, albums):
        categories.update(re.findall(r"/categories/(\d+)", html))
        for a in albums:
            if a["cover_url"]:
                covers.setdefault(photo_key(a["cover_url"]), set()).add(a["album_id"])
        for aid, suffix in re.findall(r"""href=["'](?:https?://[^/]+)?/albums/(\d+)(/?(?:\?[^"'<>]*)?)["']""", html, re.I):
            routes[aid] = unescape(suffix)

    while not single:
        reason = ""
        try:
            html, reason = await fetch(f"{url}{'&' if '?' in url else '?'}page={page}", True)
            if from_db and reason == "HTTP 404":
                html, reason = await fetch(f"{url.rstrip('/')}?page={page}", True)
            if reason:
                log.warning("Supplier %s page %s: %s", sub, page, reason)
            if not html or re.search(r"<title[^>]*>[^<]*(captcha|access denied|just a moment|安全验证)", html, re.I):
                raise ValueError("empty or blocked page")
            albums = extract_category_albums(html)
            new = {a["album_id"] for a in albums} - live
            if from_db or photo_only:
                record_page(html, albums)
        except (SupplierFrozen, SupplierUnavailable):
            raise
        except Exception as exc:
            page_reasons[reason or type(exc).__name__] += 1
            page_errors.append(page)
            if page_errors[-3:] == [page-2, page-1, page]:
                break
            page += 1
            continue
        if not new:
            if not re.search(rf"[?&;]page={page+1}(?!\d)", html):
                break
            page_errors.append(page)
        live.update(new)
        if not from_db:
            ids.update(new)
        page += 1
        if from_db and (not new or page > 1500):
            break
    if not ids and not from_db and not page_errors:
        return await message.reply("⚠️ Не удалось прочитать список альбомов.")
    async with pool.acquire() as con:
        rows = await con.fetch("""SELECT id, active, description, name, title, album_id, photo_url,
            color_photos, supplier_hint FROM products WHERE source='yupoo' OR album_id LIKE 'yupoo_album:%'""")
    linked, index, galleries = {}, {}, {}
    for r in rows:
        m = re.fullmatch(r"yupoo_album:(\d+)(?::\d+)?", r["album_id"] or "")
        if m:
            linked.setdefault(m[1], []).append(r)
        try:
            urls = [u for arr in photo_groups(r).values() for u in arr]
        except Exception:
            urls = []
        if m and (from_db or photo_only or (root_sync and page_errors)):
            if r["active"] and any((u or "").lower().startswith("https://photo.yupoo.com/" + sub.lower() + "/")
                                   for u in urls + [r["photo_url"]]):
                ids.add(m[1])
        if from_db:
            if (m and r["active"] and len(urls) >= MAX_PHOTOS_PER_COLOR
                    and len(photo_groups(r)) == 1 and m[1] in ids
                    and r["album_id"] == "yupoo_album:" + m[1]
                    and all(u.startswith("https://photo.yupoo.com/") for u in urls)):
                galleries.setdefault(photo_key(urls[0]), []).append((m[1], urls))
            continue
        for u in set(urls + [r["photo_url"]]):
            if u and "photo.yupoo.com/" in u:
                index.setdefault(photo_key(u), []).append(r)
    del rows
    if from_db and not ids:
        return await message.reply(f"Нет прямых привязок к {sub}. Запусти /brands https://{sub}.x.yupoo.com")
    if photo_only:
        known = ids.intersection(linked)
        by_cover = {aid for key in covers.keys() & index.keys() for aid in covers[key]}
        ids = known | by_cover
        if not ids:
            return await message.reply(f"У {sub} нет совпадений по ID или обложке. "
                                       f"Для полной сверки по фото: /brands {url}")
        await message.reply(f"По ID: {len(known)}. Дополнительно по обложке: {len(by_cover - known)}. "
                            f"Полная сверка остальных альбомов: /brands {url}")
    total_ids = len(ids)
    full = set()
    if from_db or photo_only:
        full = {aid for aid in ids & linked.keys() if all(full_gallery(row) for row in linked[aid])}
    ids.difference_update(full)
    if from_db or full:
        await message.reply(f"В базе {total_ids}. Уже по 12 фото: {len(full)}. Проверю: {len(ids)}.")
    async def scan_categories():
        if not categories:
            menu, _ = await fetch(f"https://{sub}.x.yupoo.com/categories", listing="menu")
            if menu:
                categories.update(re.findall(r"/categories/(\d+)", menu))
        if not categories:
            return
        # Cache only completed category indexes. Album contents are always checked separately.
        from pathlib import Path
        import tempfile
        cache_enabled = True
        folder = Path(".")
        try:
            folder = Path.home() / ".cache" / "shop-yupoo"
            folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        except (OSError, RuntimeError):
            cache_enabled = False
        finished = cached = 0
        targets = sorted(categories)
        await notice(f"Сверяю {len(targets)} категорий. Уже добавлено фото: {details['photos']}.")
        async def scan(cat):
            nonlocal finished, cached
            path = folder / f"{sub}-{cat}.json.gz"
            if cache_enabled:
                try:
                    if 0 <= time.time() - path.stat().st_mtime < 4 * 3600:
                        with gzip.open(path, "rt", encoding="utf8") as f:
                            entries = json.load(f)
                        for aid, key, suffix in entries:
                            if not aid.isdigit():
                                continue
                            live.add(aid)
                            if key:
                                covers.setdefault(key, set()).add(aid)
                            if suffix is not None:
                                routes.setdefault(aid, suffix)
                        cached += 1
                        return
                except (OSError, EOFError, TypeError, ValueError, AttributeError):
                    pass
            seen_cat = set()
            entries = []
            for number in range(1, 301):
                link = f"https://{sub}.x.yupoo.com/categories/{cat}?page={number}"
                body, reason = await fetch(link, True)
                if not body:
                    page_reasons["Категории " + reason] += 1
                    return
                albums = extract_category_albums(body)
                fresh = {a["album_id"] for a in albums} - seen_cat
                if not fresh:
                    return
                seen_cat.update(fresh)
                live.update(fresh)
                record_page(body, albums)
                for a in albums:
                    aid = a["album_id"]
                    entries.append((aid, photo_key(a["cover_url"]), routes.get(aid)))
                if not re.search(rf"[?&;]page={number+1}(?!\d)", body):
                    break
            else:
                return
            if cache_enabled and entries:
                try:
                    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
                        f.write(gzip.compress(json.dumps(entries).encode(), 1))
                    os.replace(f.name, path)
                except OSError:
                    log.warning("Cannot save category cache")
        async def one(cat):
            nonlocal finished
            await scan(cat)
            finished += 1
            if finished % 50 == 0 or time.monotonic() - last_update > 90:
                await progress(f"Категории: {finished}/{len(targets)}, из кэша: {cached}. "
                               f"Найдено прямых совпадений: {len(ids & live)}.")
        await sync_workers(targets, one)
        await notice(f"Категорий: {finished}, из кэша: {cached}. Прямых совпадений: {len(ids & live)} из {len(ids)}.")
    stats, details = Counter(), Counter()
    problems = []
    retry_missing = {}
    scanning_initial = False
    progress_msg = None
    last_update = 0.0

    async def notice(text):
        try:
            return await message.reply(text)
        except Exception:
            log.warning("Не удалось отправить прогресс")

    async def progress(text, force=False):
        nonlocal progress_msg, last_update
        now = time.monotonic()
        if not force and now - last_update < 45:
            return
        last_update = now
        if progress_msg is not None:
            try:
                await progress_msg.edit_text(text)
                return
            except Exception:
                pass
        progress_msg = await notice(text)

    async def fetch_current(aid):
        root = f"https://{sub}.x.yupoo.com/albums/{aid}"
        for suffix in dict.fromkeys((routes.get(aid, "?uid=1"), "?uid=1", "")):
            result, reason = await fetch(root + suffix)
            if result or reason not in ("HTTP 404", "Альбом недоступен"):
                return result, reason
        return None, reason

    async def process(aid):
        try:
            saved = set()
            candidates = set()
            if from_db or (photo_only and aid in linked):
                for row in linked[aid]:
                    for u in [row["photo_url"]] + [u for arr in photo_groups(row).values() for u in arr]:
                        if u and "photo.yupoo.com/" in u:
                            saved.add(photo_key(u))
                if from_db:
                    candidates = set().union(*(covers.get(k, set()) for k in saved)) - {aid}
            # Reuse a unique full gallery only if the complete saved sequence is its prefix.
            local = []
            if from_db and len(linked[aid]) == 1 and len(saved) >= 5:
                original = linked[aid][0]
                groups = photo_groups(original)
                if len(groups) == 1 and original["album_id"] == "yupoo_album:" + aid:
                    keys = [photo_key(u) for u in next(iter(groups.values()))]
                    if keys and len(keys) < MAX_PHOTOS_PER_COLOR and set(keys) == saved:
                        local = [arr for other, arr in galleries.get(keys[0], [])
                                 if other != aid and list(map(photo_key, arr[:len(keys)])) == keys]
            if len(local) == 1:
                result, reason = ("", list({photo_key(u): u for u in local[0]}.values())), ""
                details["local"] += 1
            elif aid in retry_missing:
                result, reason = None, retry_missing[aid]
            else:
                result, reason = await fetch_current(aid)
            if scanning_initial and not result and reason in ("HTTP 404", "Альбом недоступен"):
                retry_missing[aid] = reason
                return None
            if not result and reason in ("HTTP 404", "Альбом недоступен") and len(candidates) == 1:
                replacement = next(iter(candidates))
                # Only read the replacement gallery. Never move its ID or overwrite its owner.
                if any(r["album_id"] != "yupoo_album:" + replacement for r in linked.get(replacement, [])):
                    return "Альбом разделён на товары"
                result, reason = await fetch_current(replacement)
                if result:
                    matches = saved.intersection(map(photo_key, result[1]))
                    if len(matches) < 2 or matches != saved or len(linked[aid]) != 1:
                        return "Не подтверждена замена"
                    details["recovered"] += 1
            if not result:
                return reason
            html, photos = result
            if saved and saved.isdisjoint(map(photo_key, photos)):
                return "Фото не совпали"
            pairs = match_album(aid, photos, linked, index)
            if not pairs:
                return "Нет совпадения с товаром" if pairs == [] else "Неоднозначно"
            if any(not r["active"] for r, _ in pairs):
                return "Неактивные"
            title = unescape(extract_album_page_info(html, aid, sub, title_only=True)[0]) if html else ""
            changes = []
            offered = 0
            for r, own in pairs:
                cp = photo_groups(r)
                if len(cp) > 1:
                    # Partition only when all color anchors form separate contiguous blocks.
                    owners = {}
                    for color, arr in cp.items():
                        for u in arr:
                            if owners.setdefault(photo_key(u),color) != color:
                                return "Неоднозначные цвета"
                    blocks = {}
                    for u in own:
                        anchor = owners.get(photo_key(u))
                        if anchor is not None and (not blocks or anchor != next(reversed(blocks))):
                            if anchor in blocks:
                                return "Неоднозначные цвета"
                            blocks[anchor] = []
                        if not blocks:
                            return "Нет привязки обложки"
                        blocks[next(reversed(blocks))].append(u)
                    if set(blocks) != set(cp) or any(photo_key(cp[k][0]) != photo_key(v[0]) for k,v in blocks.items()):
                        return "Неоднозначные цвета"
                else:
                    key = next(iter(cp), "Стандарт")
                    if not cp.setdefault(key, []) and r["photo_url"]:
                        cp[key].append(r["photo_url"])
                    blocks = {key: own}
                seen = {photo_key(u) for arr in cp.values() for u in arr}
                extra = []
                for key, candidates in blocks.items():
                    offered = max(offered, len({photo_key(u) for u in candidates}))
                    fresh = missing_gallery_photos(candidates, seen, len(cp[key]))
                    cp[key].extend(fresh)
                    extra.extend(fresh)
                cover = r["photo_url"] or next((u for arr in cp.values() for u in arr if u.startswith("http")), None)
                old = r["supplier_hint"] or ""
                raw = r["name"] or ""
                source = title if len(pairs) == 1 else ""
                labels = [supplier_label(v) for v in (raw,source,old)]
                brand = next((brand_of(v) for v in labels if brand_of(v)), "")
                if not brand:
                    codes = {brand_of(expand_supplier_code(v)) for v in labels}
                    codes.discard("")
                    if len(codes) == 1:
                        brand = codes.pop()
                if ocr and not brand and not r["title"]:
                    brand = await read_brand(own)
                kind = card_type(raw) or card_type(source) or card_type(old)
                model = next((m for v in labels if (m := label_model(v))), None)
                hint = model or " ".join(filter(None, [brand, kind[1] if kind else ""]))
                if not model and any(JACKET_RE.search(v) for v in labels):
                    jacket_brand, jacket_name = jacket_info(tuple(labels))
                    hint = jacket_name if jacket_brand else (old or hint)
                desc = r["description"]
                if len(pairs) == 1 and not measurements(desc):
                    dims = measurements(album_description("", title, html))
                    if dims:
                        desc = ((desc or "") + " " + dims).strip()
                if extra or cover != r["photo_url"] or hint != old or desc != r["description"]:
                    changes.append((r, json.dumps(cp, ensure_ascii=False), desc, hint, len(extra), bool(brand and brand != brand_of(old)), cover))
            photo_status = ("Найдено до 5 фото" if offered <= 5 else
                            "Найдено 6–11 фото" if offered < MAX_PHOTOS_PER_COLOR else
                            "Нет новых уникальных фото")
            if not changes:
                return photo_status if from_db else "Без изменений"
            if not preview:
                async with pool.acquire() as con, con.transaction():
                    for r, cp, desc, hint, _, _, cover in changes:
                        result = await con.execute("""UPDATE products SET color_photos=$1, description=$2,
                            supplier_hint=$3, photo_url=$10 WHERE id=$4 AND active=1 AND color_photos IS NOT DISTINCT FROM $5
                            AND description IS NOT DISTINCT FROM $6 AND album_id IS NOT DISTINCT FROM $7
                            AND supplier_hint IS NOT DISTINCT FROM $8 AND photo_url IS NOT DISTINCT FROM $9""",
                            cp, desc, hint, r["id"], r["color_photos"], r["description"], r["album_id"],
                            r["supplier_hint"], r["photo_url"], cover)
                        if result != "UPDATE 1":
                            raise ValueError("карточка изменилась")
            details["photos"] += sum(c[4] for c in changes)
            details["cards"] += sum(bool(c[4]) for c in changes)
            details["brands"] += sum(c[5] for c in changes)
            if from_db and not any(c[4] for c in changes):
                details["metadata"] += 1
                return photo_status
            return "Будет обновлено" if preview else "Обновлено"
        except (SupplierFrozen, SupplierUnavailable):
            raise
        except Exception as exc:
            log.warning("album %s: %s", aid, exc)
            return "Ошибка " + type(exc).__name__ + (": " + str(exc) if isinstance(exc, ValueError) and str(exc) == "карточка изменилась" else "")

    async def handle(aid):
        status = await process(aid)
        if status is None:
            return
        stats[status] += 1
        done = sum(stats.values())
        if status not in ("Обновлено", "Будет обновлено", "Без изменений", "Найдено до 5 фото",
                          "Найдено 6–11 фото", "Нет новых уникальных фото"):
            problems.append(f"{status}\thttps://{sub}.x.yupoo.com/albums/{aid}")
        if done == 1 or done % 10 == 0 or time.monotonic() - last_update >= 90:
            reasons = ", ".join(f"{k}: {v}" for k,v in stats.most_common(5))
            await progress(f"Проверено {done} из {len(ids)}. Новых фото: {details['photos']}\n{reasons}")

    try:
        if from_db:
            # Start with known albums, then index categories only for the remaining rows.
            initial = ids & live
            remaining = ids - initial
            if initial:
                scanning_initial = True
                await sync_workers(sorted(initial, key=int, reverse=True), handle)
                scanning_initial = False
                remaining.update(retry_missing)
            if remaining:
                await scan_categories()
                def priority(aid):
                    if aid in live:
                        return 0
                    if any(photo_key(row["photo_url"]) in covers for row in linked[aid]):
                        return 1
                    return 2
                await sync_workers(sorted(remaining, key=lambda a: (priority(a), -int(a))), handle)
        else:
            await sync_workers(sorted(ids, key=lambda a: a not in linked), handle)
    finally:
        if not preview:
            async with catalog_lock:
                catalog_cache["time"] = float("-inf")
                refresh_catalog()
    report = ["Предпросмотр" if preview else "Проверка завершена", f"Альбомов к проверке: {len(ids)}"]
    if from_db:
        report.append(f"Уже по 12 фото: {len(full)}. Обновлены только данные: {details['metadata']}")
        report.append(f"Совпадений в базе: {details['local']}")
        report.append(f"В списке поставщика: {len(live)}. Найдено по фото: {details['recovered']}")
    report.extend(f"{k}: {v}" for k,v in stats.items())
    report.extend([f"Карточек с новыми фото: {details['cards']}", f"Новых фото: {details['photos']}",
                   f"Карточек с новым брендом: {details['brands']}"])
    if page_errors:
        report.append("⚠️ Список неполный. Ошибки страниц: " + str(page_errors[:30]))
    report.extend(f"Страницы — {reason}: {count}" for reason, count in page_reasons.items())
    report.insert(1, f"Поставщик: {sub}")
    if progress_msg:
        await progress(f"Проверено {sum(stats.values())} из {len(ids)}. Новых фото: {details['photos']}", True)
    await message.reply("\n".join(report))
    if problems:
        await message.reply_document(InputFile(io.BytesIO("\n".join(sorted(problems)).encode()), filename="albums.txt"))


async def process_album_url(url: str, sub: str, aid: str, message: types.Message, title: str, tg_img: str):
    """Обрабатывает один альбом. Если внутри несколько товаров — делит на отдельные."""
    html, _, _ = await fetch_text_parallel(url)
    if supplier_page_issue(html, album=True):
        await message.reply("Альбом заморожен или содержит инструкцию. Товар не добавлен.")
        return
    photos = ordered_album_photos(html) if html else []
    page_title = title or ""
    if html and not page_title:
        tm = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if tm:
            page_title = re.sub(r"<[^>]+>", "", tm.group(1)).strip()
    if html and not photos:
        _, og_img = extract_album_page_info(html, aid, sub)
        if og_img:
            photos = [og_img]
    if tg_img and not photos:
        photos = [tg_img]

    if not photos:
        await message.reply("⚠️ В альбоме не найдено фото.")
        return

    # Проверяем, есть ли в альбоме несколько разных товаров (разделены + / ; / \n или разными моделями)
    raw_title = page_title or title
    parts = [p.strip() for p in re.split(r"\s*[+;\n]\s*", raw_title) if p.strip()]

    # Также если в названии есть явно несколько диапазонов размеров или моделей через " | "
    if len(parts) <= 1 and " | " in raw_title:
        pipe_parts = [p.strip() for p in raw_title.split(" | ") if p.strip()]
        meta_words = ("album", "yolo", "supplier", "whatsapp", "catalog")
        cleaned_pipe = [p for p in pipe_parts if not any(w in p.lower() for w in meta_words) and not p.isdigit()]
        # Если каждый кусок содержит цену или размер/модель — считаем несколькими товарами
        if len(cleaned_pipe) > 1 and sum(1 for p in cleaned_pipe if re.search(r"\d+\s*(?:Y|¥|元)", p, re.I) or re.search(r"\d{2}\s*[-–—]\s*\d{2}", p)) >= 2:
            parts = cleaned_pipe

    is_multi = len(parts) > 1

    if is_multi and len(photos) >= len(parts):
        chunk = max(1, len(photos) // len(parts))
        added = 0
        for idx, part in enumerate(parts):
            sub_photos = photos[idx * chunk:(idx + 1) * chunk] if idx < len(parts) - 1 else photos[idx * chunk:]
            if not sub_photos:
                continue
            # Не более 12 фотографий на отдельный товар.
            sub_photos = select_photos(sub_photos, html or '')
            p_cny, p_sizes, p_cat, p_name = parse_price_sizes_cat(part, f"{aid}_{idx}")
            p_rub = int(round(p_cny * FX["RUB"]))
            groups = await group_photos_by_color(sub_photos) if len(sub_photos) > 1 else {"Стандарт": sub_photos}
            cp = json.dumps(groups, ensure_ascii=False)
            cover = next(iter(groups.values()))[0]
            colors_str = ",".join(groups.keys()) or "Стандарт"
            async with pool.acquire() as con:
                await upsert_product(
                    con, p_cat, p_name, album_description(p_cat, part), p_rub, p_cny,
                    cover, p_sizes, colors_str, "yupoo", f"yupoo_album:{aid}:{idx}", color_photos=cp
                )
            added += 1
        await message.reply(f"✅ В альбоме найдено несколько товаров. Добавлено: <b>{added}</b>")
        return

    # Обычный один товар из альбома: берём только до 12 фото.
    photos = select_photos(photos, html or '')
    price_cny, sizes, cat, clean_name = parse_price_sizes_cat(page_title or title, aid)
    rub = int(round(price_cny * FX["RUB"]))

    if len(photos) > 1:
        await message.reply("⏳ Анализирую цвета и группирую фото...")
        groups = await group_photos_by_color(photos)
    else:
        groups = {"Стандарт": photos}

    cp = json.dumps(groups, ensure_ascii=False)
    cover = next(iter(groups.values()))[0]
    colors_str = ",".join(groups.keys()) or "Стандарт"

    async with pool.acquire() as con:
        await upsert_product(
            con, cat, clean_name, album_description(cat, raw_title, html), rub, price_cny,
            cover, sizes, colors_str, "yupoo", f"yupoo_album:{aid}", color_photos=cp
        )
    total_photos = sum(len(v) for v in groups.values())
    color_list = ", ".join(f"{k} ({len(v)})" for k, v in groups.items())
    await message.reply(
        f"✅ Добавлен 1 товар: <b>{escape(clean_name[:80])}</b>\n"
        f"Категория: <b>{cat}</b> | Размер: <b>{sizes}</b> ({get_size_type(cat)})\n"
        f"Фото: <b>{total_photos}</b> | Цена: <b>{price_cny:g}¥</b>\n"
        f"Цвета: {escape(color_list)}"
    )


async def process_yupoo_message(message: types.Message):
    try:
        text = getattr(message, "text", "") or ""
        url = ""
        wp = getattr(message, "web_page", None)
        if wp and getattr(wp, "url", None):
            url = wp.url
        elif getattr(message, "entities", None):
            for ent in message.entities or []:
                if getattr(ent, "type", "") in ("url", "text_link"):
                    url = getattr(ent, "url", None) or text[ent.offset:ent.offset + ent.length]
                    break
        if not url:
            m_url = re.search(r"https?://\S*yupoo\.com\S*", text, re.I)
            if m_url:
                url = m_url.group(0)
        if "yupoo.com" not in url or not is_admin(message.from_user):
            return False

        m_sub = re.search(r"https?://([a-zA-Z0-9\-]+)\.x\.yupoo\.com", url)
        sub = m_sub.group(1) if m_sub else "tg"
        if re.match(r"^/check(?:@\w+)?(?:\s|$)", text.strip(), re.I):
            if m_sub:
                await check_supplier(message, sub, url)
            else:
                await message.reply("Пример: /check https://yolo66.x.yupoo.com")
            return True
        title, tg_img = get_webpage_img_and_title(message)

        # Обычная ссылка только добавляет фото. Новые товары: /import <ссылка>
        if not text.startswith("/import"):
            links = re.findall(r"https?://[a-zA-Z0-9-]+\.x\.yupoo\.com[^\s,]*", text)
            for link in dict.fromkeys(links or [url]):
                await add_album_photos(link, message, urlparse(link).hostname.split(".")[0])
            return True

        # Yupoo collection is a LIST of albums, not a single album/product.
        if "/collections/" in url:
            collection_html, _, _ = await fetch_text_parallel(url)
            collection_title = ""
            if collection_html:
                tm = re.search(r"<title[^>]*>(.*?)</title>", collection_html, re.I | re.S)
                if tm:
                    collection_title = re.sub(r"<[^>]+>", " ", tm.group(1))
            hint = guess_category(collection_title)
            await sync_album_list_page(url, message, sub, hint)
            return True

        # A root URL imports the full index. Explicit page links keep their scope.
        if m_sub and urlparse(url).path.rstrip("/") == "/albums" and not urlparse(url).query:
            if sub in store_imports:
                await message.reply("Импорт этого магазина уже идёт.")
            else:
                store_imports.add(sub)
                asyncio.create_task(import_supplier_albums(message, sub))
            return True

        # Список всех альбомов
        if re.search(r"/albums/?(\?|$)", url):
            await sync_album_list_page(url, message, sub)
            return True

        if "/categories/" in url:
            await sync_album_list_page(url, message, sub)
            return True

        # Весь магазин: все категории, в фоне
        if re.fullmatch(r"https?://[a-zA-Z0-9\-]+\.x\.yupoo\.com/?(\?.*)?", url):
            if sub in store_imports:
                await message.reply("⏳ Импорт этого магазина уже идёт.")
            else:
                store_imports.add(sub)
                asyncio.create_task(import_store(f"https://{sub}.x.yupoo.com", message, sub))
            return True

        # Одиночный альбом
        m_aid = re.search(r"/albums/(\d+)", url) or re.search(r"(\d{5,})", url)
        if m_aid:
            aid = m_aid.group(1)
            await process_album_url(url, sub, aid, message, title, tg_img)
            return True

        await message.reply("⚠️ Не удалось распознать ссылку Yupoo.")
        return True
    except Exception as e:
        log.exception(f"process_yupoo_message: {e}")
        try:
            await message.reply(f"⚠️ Ошибка при добавлении ссылки: {escape(str(e))}")
        except Exception:
            pass
        return True


@dp.message_handler(content_types=types.ContentType.TEXT, state="*")
async def handle_yupoo_links(message: types.Message, state: FSMContext):
    if await state.get_state():
        return
    await process_yupoo_message(message)


# ==================== MINI APP HTML ====================
MINI_APP_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Trendystoremd</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root { --bg:#0b0b0e; --surface:#141418; --surface-2:#1c1c22; --border:#272730; --text:#f5f5f7; --muted:#8e8e98; --red:#2563eb; --red-soft:rgba(37,99,235,0.14); }
  * { box-sizing:border-box; margin:0; padding:0; -webkit-tap-highlight-color:transparent; }
  body { background:var(--bg); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; padding-bottom:30px; min-height:100vh; }
  button,input,textarea { font-family:inherit; }
  .top { position:sticky; top:0; z-index:30; background:rgba(11,11,14,0.94); border-bottom:1px solid var(--border); padding:10px 14px; display:flex; align-items:center; justify-content:space-between; height:56px; }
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
  .drawer-head { padding:18px 12px 14px; gap:8px; min-width:0; border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; }
  .drawer-brand { min-width:0; flex:1; font-weight:800; letter-spacing:1.8px; font-size:17px; }
  .drawer-brand span { color:var(--red); }
  .drawer-close { flex:0 0 auto; white-space:nowrap; padding:0 9px; font-size:12px; background:var(--surface-2); border:1px solid var(--border); color:var(--muted); min-width:64px; height:32px; border-radius:8px; cursor:pointer; }
  .drawer-menu { padding:10px; display:flex; flex-direction:column; gap:4px; }
  .drawer-item { display:flex; align-items:center; gap:12px; width:100%; background:transparent; border:none; color:var(--text); padding:12px; border-radius:11px; font-size:14.5px; font-weight:600; text-align:left; cursor:pointer; }
  .drawer-badge { margin-left:auto; background:var(--red); color:#fff; font-size:11px; font-weight:800; padding:2px 7px; border-radius:99px; }
  .view { display:none; padding:14px 14px 30px; max-width:720px; margin:0 auto; }
  .view.active { display:block; }
  .search-wrap { margin-bottom:8px; }
  .search-input { width:100%; background:var(--surface); border:1px solid var(--border); border-radius:12px; padding:11px 14px; color:var(--text); font-size:14px; outline:none; }
  .search-input::placeholder { color:var(--muted); }
  .total-count { font-size:12.5px; color:var(--muted); margin:0 0 8px 2px; font-weight:600; }
  .cats { display:flex; gap:8px; overflow-x:auto; padding:2px 0 12px; scrollbar-width:none; }
  .cats::-webkit-scrollbar { display:none; }
  .cat-pill { white-space:nowrap; background:var(--surface); color:var(--muted); border:1px solid var(--border); padding:8px 14px; border-radius:999px; font-size:13px; font-weight:600; cursor:pointer; }
  .cat-pill.active { background:var(--red); color:#fff; border-color:var(--red); }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:16px; overflow:hidden; display:flex; flex-direction:column; cursor:pointer; content-visibility:auto; contain-intrinsic-size:auto 290px; }
  .card-img-wrap { position:relative; width:100%; height:170px; background:#17171c; overflow:hidden; }
  .card-img { width:100%; height:100%; object-fit:cover; display:block; }
  .favorite-heart { position:absolute; top:9px; right:9px; z-index:4; width:34px; height:34px; border:0; border-radius:50%; background:rgba(0,0,0,.62); color:#fff; font-size:21px; display:flex; align-items:center; justify-content:center; cursor:pointer; }
  .favorite-heart.active { color:#3b82f6; }
  .favorite-modal-btn { width:100%; margin:10px 0; background:var(--surface-2); border:1px solid var(--border); color:var(--text); border-radius:11px; padding:12px; font-weight:700; }
  .bulk-toolbar { display:none; position:sticky; top:60px; z-index:25; background:#202027; border:1px solid var(--border); border-radius:12px; padding:10px; margin:0 0 12px; gap:8px; align-items:center; flex-wrap:wrap; }
  .bulk-toolbar.open { display:flex; }
  .bulk-toolbar select { flex:1; min-width:130px; background:#111116; color:#fff; border:1px solid var(--border); border-radius:8px; padding:9px; }
  .card.bulk-selected { outline:3px solid var(--red); }
  .bulk-mark { display:none; position:absolute; left:9px; top:9px; z-index:5; width:25px; height:25px; border-radius:50%; background:var(--red); color:white; align-items:center; justify-content:center; font-weight:800; }
  .card.bulk-selected .bulk-mark { display:flex; }
  .drawer-item img { flex:0 0 20px; }

  .card-cat { position:absolute; left:8px; top:8px; background:rgba(0,0,0,0.68); color:#ddd; font-size:10px; font-weight:700; text-transform:uppercase; padding:4px 7px; border-radius:6px; }
  .card-body { padding:10px 11px 12px; display:flex; flex-direction:column; gap:6px; flex:1; }
  .card-title { font-size:13.5px; font-weight:650; line-height:1.3; }
  .card-foot { display:flex; align-items:center; justify-content:space-between; margin-top:auto; }
  .card-price { font-size:13.5px; font-weight:800; }
  .card-alt { font-size:11px; color:var(--muted); margin-top:2px; line-height:1.3; }
  .sheet-bg { position:fixed; inset:0; background:rgba(0,0,0,0.78); display:none; align-items:flex-end; z-index:60; }
  .sheet-bg.open { display:flex; }
  .sheet { background:var(--surface); width:100%; max-width:720px; margin:0 auto; max-height:92vh; overflow-y:auto; border-radius:22px 22px 0 0; border-top:1px solid var(--border); padding:14px 16px 30px; display:flex; flex-direction:column; gap:13px; }
  .sheet-handle { width:40px; height:4px; border-radius:99px; background:#3a3a44; margin:0 auto 2px; }
  .gallery-wrap { position:relative; width:100%; height:380px; max-height:55vh; min-height:260px; border-radius:14px; overflow:hidden; background:#1b1b20; flex-shrink:0; }
  .gallery { display:flex; width:100%; height:100%; overflow-x:auto; scroll-snap-type:x mandatory; scrollbar-width:none; -webkit-overflow-scrolling:touch; }
  .gallery::-webkit-scrollbar { display:none; }
  .gallery-img { flex:0 0 100%; width:100%; height:100%; object-fit:contain; scroll-snap-align:center; display:block; background:#111; }
  .gallery-counter { position:absolute; right:10px; bottom:10px; background:rgba(0,0,0,0.65); color:#fff; font-size:11px; font-weight:700; padding:4px 8px; border-radius:99px; z-index:2; }
  .sheet-title { font-size:19px; font-weight:750; }
  .sheet-desc { color:var(--muted); font-size:13.5px; line-height:1.45; }
  .price-grid { display:grid; grid-template-columns:1fr 1fr 1fr; gap:8px; }
  .price-box { background:var(--surface-2); border:1px solid var(--border); border-radius:10px; padding:8px 6px; font-size:13px; font-weight:700; text-align:center; }
  .price-box small { display:block; font-size:10px; color:var(--muted); font-weight:600; margin-bottom:2px; }
  .label { font-size:11.5px; font-weight:700; color:var(--muted); text-transform:uppercase; margin-bottom:7px; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; }
  #mColors { max-height:250px; overflow-y:auto; }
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
  .cart-price { font-size:13px; font-weight:750; margin-top:5px; }
  .cart-controls { display:flex; flex-direction:column; align-items:flex-end; gap:8px; }
  .check { width:22px; height:22px; accent-color:var(--red); }
  .del-x { background:transparent; border:1px solid var(--border); color:var(--muted); width:28px; height:28px; border-radius:8px; cursor:pointer; }
  .summary-card { background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:14px; margin:14px 0; }
  .summary-line { display:flex; justify-content:space-between; gap:10px; font-size:13.5px; margin-bottom:7px; }
  .summary-total { display:flex; justify-content:space-between; font-size:17px; font-weight:800; padding-top:9px; border-top:1px solid var(--border); }
  .eta-line { margin-top:10px; padding-top:10px; border-top:1px dashed var(--border); font-size:12.5px; color:var(--muted); }
  .steps { display:flex; gap:8px; margin-bottom:16px; }
  .step-pill { flex:1; padding:9px; border-radius:10px; background:var(--surface); border:1px solid var(--border); font-size:12.5px; font-weight:650; color:var(--muted); text-align:center; }
  .step-pill.active { background:var(--red-soft); border-color:rgba(37,99,235,0.5); color:#fff; }
  .form-card { background:var(--surface); border:1px solid var(--border); border-radius:16px; padding:14px; margin-bottom:14px; }
  .field { margin-bottom:12px; }
  .field label { display:block; font-size:12px; color:var(--muted); font-weight:600; margin-bottom:6px; }
  .input { width:100%; background:var(--surface-2); border:1px solid var(--border); border-radius:11px; padding:12px 13px; color:#fff; font-size:14.5px; outline:none; }
  .pay-box { background:linear-gradient(145deg,#0c1426,#141417); border:1px solid rgba(37,99,235,0.45); border-radius:14px; padding:14px; margin-bottom:14px; }
  .pay-title { font-size:11.5px; color:var(--red); font-weight:800; margin-bottom:6px; }
  .pay-text { font-size:14px; line-height:1.45; white-space:pre-wrap; margin-bottom:11px; }
  .copy-btn { background:rgba(37,99,235,0.18); border:1px solid var(--red); color:#fff; padding:8px 13px; border-radius:9px; font-size:12.5px; font-weight:650; cursor:pointer; }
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
  .measure-block { background:var(--surface-2); border:1px solid var(--border); border-radius:14px; padding:12px; }
  .size-table { width:100%; border-collapse:collapse; font-size:12px; margin-top:4px; }
  .size-table th, .size-table td { border:1px solid var(--border); padding:6px 3px; text-align:center; }
  .size-table th { background:var(--surface); color:var(--muted); font-weight:700; font-size:10.5px; line-height:1.2; }
  .size-table td { background:var(--surface-2); font-weight:650; }
  .size-table tr:nth-child(even) td { background:#1a1a20; }
  .measure-hint { margin-top:8px; font-size:11px; color:var(--muted); text-align:center; line-height:1.35; }
  .admin-photo-grid { display:flex; flex-wrap:wrap; gap:12px; padding-top:4px; }
  .admin-photo { position:relative; width:76px; height:76px; flex-shrink:0; }
  .admin-photo img { width:76px; height:76px; object-fit:cover; border-radius:10px; border:1px solid var(--border); }
  .admin-photo button { position:absolute; top:-8px; right:-8px; background:var(--red); color:#fff; border:2px solid var(--surface); width:26px; height:26px; border-radius:50%; font-size:13px; font-weight:800; cursor:pointer; display:flex; align-items:center; justify-content:center; z-index:5; }
  .brand,.drawer-brand { letter-spacing:-0.3px; font-size:19px; font-style:italic; background:linear-gradient(90deg,#60a5fa,#2563eb); -webkit-background-clip:text; background-clip:text; color:transparent; }
  .drawer-item { color:#60a5fa; }
  .del-x { width:auto; height:auto; padding:7px 10px; font-size:12px; line-height:1.2; white-space:nowrap; flex-shrink:0; }
  .favorite-heart svg { width:23px; height:19px; fill:none; stroke:currentColor; stroke-width:2; stroke-linejoin:round; }
  .favorite-heart.active svg { fill:currentColor; }
  .stock { align-self:flex-start; font-size:11px; font-weight:700; color:#2ecc71; background:rgba(46,204,113,0.14); padding:3px 8px; border-radius:99px; }
  .search-wrap { position:relative; }
  .search-ico { position:absolute; left:12px; top:50%; transform:translateY(-50%); width:20px; height:20px; }
  .search-input { padding-left:40px; }
  .pay-card { background:linear-gradient(135deg,#1d4ed8,#0b1f4d); border-radius:14px; padding:16px; margin-bottom:11px; }
  .pay-bank { font-weight:700; font-size:14px; }
  .pay-num { font-size:20px; font-weight:700; letter-spacing:1.5px; margin:20px 0 14px; white-space:nowrap; }
  .pay-holder { font-size:14px; font-weight:650; } .pay-holder small { display:block; font-size:10.5px; opacity:.7; }
  .help-line { font-size:13px; color:var(--muted); margin-bottom:14px; } .help-line a { color:#60a5fa; }
  .tgi { width:22px; height:22px; object-fit:contain; vertical-align:middle; }
  .load-more { background:#2563eb; border-color:#2563eb; color:#fff; }
</style>
</head>
<body>
<header class="top">
  <div class="top-left">
    <button class="burger" onclick="openMenu()"><span></span><span></span><span></span></button>
    <div class="brand">Trendystoremd</div>
  </div>
  <button class="cart-btn" onclick="showView('cartView')">Корзина <span class="cart-count" id="cartCount">0</span></button>
</header>
<div class="drawer-overlay" id="drawerOverlay" onclick="closeMenu()"></div>
<aside class="drawer" id="drawer">
  <div class="drawer-head"><div class="drawer-brand">Trendystoremd</div><button class="drawer-close" onclick="closeMenu()">Закрыть</button></div>
  <div class="drawer-menu">
    <button class="drawer-item" onclick="goFromMenu('catalogView')"><img class="tgi" src="/api/custom_emoji?e=catalog" alt="" onerror="this.replaceWith('📝')">Каталог</button>
    <button class="drawer-item" onclick="goFromMenu('favoritesView')"><img class="tgi" src="/api/custom_emoji?e=fav" alt="" onerror="this.replaceWith('❤️')">Избранное <span class="drawer-badge" id="favoriteCount">0</span></button>
    <button class="drawer-item" onclick="goFromMenu('cartView')"><img class="tgi" src="/api/custom_emoji?e=cart" alt="" onerror="this.replaceWith('🛒')">Корзина <span class="drawer-badge" id="drawerCartCount">0</span></button>
    <button class="drawer-item" onclick="goFromMenu('ordersView')"><img class="tgi" src="/api/custom_emoji?e=orders" alt="" onerror="this.replaceWith('📦')">Мои заказы</button>
    <button class="drawer-item" onclick="openLink('__REVIEWS_URL__')"><img class="tgi" src="/api/custom_emoji?e=reviews" alt="" onerror="this.replaceWith('⭐')">Отзывы</button>
    <button class="drawer-item" onclick="openLink('__SUPPORT_URL__')"><img class="tgi" src="/api/custom_emoji?e=support" alt="" onerror="this.replaceWith('💬')">Техподдержка</button>
    <button class="drawer-item" onclick="goFromMenu('contacts')"><img class="tgi" src="/api/custom_emoji?e=contacts" alt="" onerror="this.replaceWith('📞')">Контакты</button>
  </div>
</aside>
<div id="catalogView" class="view active">
  <div class="search-wrap">
    <img class="search-ico" src="/api/custom_emoji?static=1&e=search" alt="" onerror="this.outerHTML='<span class=search-ico>🔍</span>'"><input id="searchInput" class="search-input" type="search" placeholder="Бренд, модель или тип вещи" oninput="onSearch(this.value)">
  </div>
  <div class="total-count" id="totalCount">Загружаем каталог…</div>
  <div class="cats" id="catsBar"></div>
  <div class="cats" id="filtersBar"></div>
  <select hidden id="photoFilter" class="input" aria-label="Количество фото в карточке" style="display:none;margin:0 14px 10px;width:calc(100% - 28px)" onchange="changePhotoFilter()"></select>
  <select id="brandFilter" class="input" aria-label="Бренд" style="margin:0 14px 12px;width:calc(100% - 28px)" onchange="visibleCount=30;renderGrid()"></select>
  <div class="bulk-toolbar" id="bulkToolbar"><b id="bulkCount">Выбрано: 0</b><button class="btn-ghost" onclick="bulkDelete()">Удалить</button><select id="bulkCategory"><option value="">Переместить в категорию…</option><option>Обувь</option><option>Шлёпанцы</option><option>Футболки</option><option>Кофты</option><option>Куртки</option><option>Верхняя одежда</option><option>Нижняя одежда</option><option>Аксессуары</option></select><button class="btn-primary" onclick="bulkMove()">Переместить</button><button class="btn-ghost" onclick="selectAllFound()">Выбрать все найденные</button><input id="mergeName" class="input" placeholder="Общее название"><button class="btn-ghost" onclick="bulkMerge()">Объединить в карточку</button><button class="btn-ghost" onclick="clearBulkSelection()">Отмена</button></div>
  <div class="grid" id="productsGrid"></div>
  <button class="load-more" id="loadMoreBtn" onclick="loadMore()" style="display:none;">Показать ещё</button>
</div>
<div id="favoritesView" class="view"><div class="view-head"><div class="view-title">Избранное</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div><div class="grid" id="favoritesGrid"></div></div>
<div id="cartView" class="view">
  <div class="view-head"><div class="view-title">Корзина</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div>
  <div id="cartList"></div>
  <div class="summary-card" id="cartSummary" style="display:none;">
    <div class="summary-total"><span>Итого</span><span id="cartTotal">0 MDL</span></div>
    <div class="eta-line" id="cartTotalAlt"></div>
    <div class="eta-line">Срок доставки: <b>__ETA_TEXT__</b></div>
  </div>
  <button class="btn-primary" id="toCheckoutBtn" onclick="goCheckout()" style="display:none;">Перейти к оформлению</button>
</div>
<div id="checkoutView" class="view">
  <div class="view-head"><div class="view-title">Оформление</div><button class="btn-ghost" id="checkoutBackBtn" onclick="checkoutBack()">← Назад</button></div>
  <div class="steps"><div class="step-pill active" id="stepPill1">1. Данные</div><div class="step-pill" id="stepPill2">2. Оплата</div></div>
  <div class="help-line">Возникли трудности с оформлением заказа? Пиши <img class="tgi" src="/api/custom_emoji?e=support" alt="" onerror="this.replaceWith('👤')"> <a href="#" onclick="openLink('__SUPPORT_URL__');return false;">@mishcorj0102</a></div>
  <div id="checkoutStep1">
    <div class="form-card">
      <div class="field"><label>ФИО *</label><input class="input" id="fio" placeholder="Иванов Иван Иванович"></div>
      <div class="field"><label>Телефон *</label><input class="input" id="phone" placeholder="+373 60 123-45-67" inputmode="tel"></div>
      <div class="field"><label>Город / пункт выдачи *</label><input class="input" id="address" placeholder="Кишинёв или ПВЗ"></div>
      <div class="field"><label>Улица, дом *</label><input class="input" id="street" placeholder="ул. Штефана чел Маре, 1"></div>
      <div class="field"><label>Почтовый индекс *</label><input class="input" id="postcode" placeholder="MD-2001"></div>
      <div class="field"><label>Комментарий</label><textarea class="input" id="comment" placeholder="Необязательно"></textarea></div>
    </div>
    <div class="summary-card"><div id="checkoutStep1Items"></div><div class="summary-total"><span>Сумма заказа</span><span id="checkoutStep1Total">0 MDL</span></div></div>
    <button class="btn-primary" onclick="goPaymentStep()">Далее — к оплате</button>
  </div>
  <div id="checkoutStep2" style="display:none;">
    <div class="pay-box"><div class="pay-title">Реквизиты для оплаты</div><div class="pay-card"><div class="pay-bank">Moldindconbank</div><div class="pay-num" onclick="copyPay()">4028 1204 1061 4156</div><div class="pay-holder"><small>Получатель</small>Cojocari Mihail</div></div><button class="copy-btn" onclick="copyPay()">Скопировать номер карты</button></div>
    <div class="upload-box">
      <div class="label">Подтверждение оплаты *</div>
      <label class="upload-label" for="receiptInput">📎 Прикрепить чек (фото / PDF)</label>
      <input type="file" id="receiptInput" accept="image/*,.pdf" onchange="onReceiptSelected(this)">
      <div class="receipt-preview" id="receiptPreview"><div id="receiptPreviewMedia"></div><div style="flex:1;text-align:left;font-size:12px;"><span id="receiptFileName"></span></div><button class="del-x" type="button" onclick="removeReceipt()">Удалить</button></div>
    </div>
    <div class="summary-card"><div class="summary-total"><span>К оплате</span><span id="checkoutTotal">0 MDL</span></div><div class="eta-line">Срок доставки: <b>__ETA_TEXT__</b></div></div>
    <div class="checkout-actions"><button class="btn-ghost" onclick="showCheckoutStep(1)">← Назад</button><button class="btn-primary" id="submitOrderBtn" onclick="submitOrder(this)">Подтвердить заказ</button></div>
  </div>
</div>
<div id="successView" class="view">
  <div class="success-box">
    <div class="success-icon"></div>
    <div class="success-title">Заказ <span id="successOrderId"></span> принят</div>
    <div class="success-sub">Ожидайте подтверждения.</div>
    <div style="display:flex;gap:10px;margin-top:14px;"><button class="btn-ghost" style="flex:1;" onclick="afterSuccess()">В каталог</button><button class="btn-primary" style="flex:1;" onclick="openOrdersFromSuccess()">Мои заказы</button></div>
  </div>
</div>
<div id="ordersView" class="view">
  <div class="view-head"><div class="view-title">Мои заказы</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div>
  <button class="btn-ghost" style="margin-bottom:12px;" onclick="loadMyOrders()"> Обновить</button>
  <div id="ordersList"></div>
</div>
<div class="sheet-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <div class="gallery-wrap">
      <div class="gallery" id="mGallery"></div>
      <div class="gallery-counter" id="mGalleryCounter">1 / 1</div>
    </div>
    <div class="sheet-title" id="mName"></div>
    <div class="stock">✓ В наличии</div>
    <div class="sheet-desc" id="mDesc"></div>
    <div class="price-grid">
      <div class="price-box"><small>Молдавские леи</small><span id="pMdl"></span></div>
      <div class="price-box"><small>Доллары</small><span id="pUsd"></span></div>
      <div class="price-box"><small>Евро</small><span id="pEur"></span></div>
    </div>
    <div id="colorsBlock"><div class="label">Цвет</div><div class="chips" id="mColors"></div></div>
    <div><div class="label" id="sizeLabel">Размер</div><div class="chips" id="mSizes"></div></div>
    <div class="measure-block" id="measureBlock">
      <div class="label">Замеры (см) / Measurements (cm)</div>
      <table class="size-table">
        <thead>
          <tr>
            <th>Размер<br>Size</th>
            <th>Длина<br>Length</th>
            <th>Грудь<br>Chest</th>
            <th>Плечи<br>Shoulder</th>
            <th>Рукав<br>Sleeve</th>
          </tr>
        </thead>
        <tbody>
          <tr><td>S</td><td>63</td><td>96</td><td>40</td><td>61</td></tr>
          <tr><td>M</td><td>66</td><td>102</td><td>42.5</td><td>62</td></tr>
          <tr><td>L</td><td>70</td><td>110</td><td>46.5</td><td>62</td></tr>
          <tr><td>XL</td><td>73</td><td>118</td><td>50.5</td><td>63</td></tr>
          <tr><td>2XL</td><td>76</td><td>126</td><td>52.5</td><td>63</td></tr>
          <tr><td>3XL</td><td>79</td><td>134</td><td>54.5</td><td>64</td></tr>
        </tbody>
      </table>
      <div class="measure-hint">Погрешность ручных измерений 1–2 см<br>Manual measurement error 1–2 cm</div>
    </div>
    <button class="favorite-modal-btn" id="modalFavoriteBtn" onclick="toggleFavorite(currentProduct?.id)">♡ Добавить в избранное</button>
    <button class="btn-primary" onclick="addToCartFromModal()">Добавить в корзину</button>
    <div id="adminBlock" style="display:none; margin-top:12px; border-top:1px solid var(--border); padding-top:12px;">
      <div class="label">Админ</div>
      <label class="label" for="moveCategorySelect">Переместить в категорию</label>
      <select id="moveCategorySelect" class="input" style="margin-bottom:10px;"><option>Обувь</option><option>Шлёпанцы</option><option>Футболки</option><option>Кофты</option><option>Куртки</option><option>Верхняя одежда</option><option>Нижняя одежда</option><option>Аксессуары</option></select>
      <button class="btn-ghost" style="width:100%; margin-bottom:10px;" onclick="moveProductCategory()">Переместить товар</button>
      <button class="btn-ghost" style="width:100%; margin-bottom:10px;" onclick="deleteProduct()">Удалить товар</button>
      <label class="label" for="adminName">Название</label>
      <input id="adminName" class="input" style="margin-bottom:10px;">
      <label class="label" for="adminPrice">Новая цена, € (пусто — не менять)</label>
      <input id="adminPrice" class="input" inputmode="decimal" style="margin-bottom:10px;">
      <button class="btn-ghost" style="width:100%; margin-bottom:10px;" onclick="saveProduct()">Сохранить название и цену</button>
      <label class="label" for="adminFiles">Добавить фото в выбранный цвет</label>
      <input id="adminFiles" type="file" accept="image/*" multiple class="input" style="margin-bottom:10px;" onchange="uploadPhotos(this)">
      <input id="adminAlbum" class="input" placeholder="Ссылка на альбом Yupoo" style="margin-bottom:10px;">
      <button class="btn-ghost" style="width:100%; margin-bottom:10px;" onclick="addAlbum()">Добавить фото из альбома</button>
      <div id="adminPhotos"></div>
    </div>
  </div>
</div>
<div class="sheet-bg" id="contactsModal" onclick="if(event.target===this)closeContacts()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <div class="sheet-title">Контакты</div>
    <div class="contact-row"><div><b>Telegram</b><div style="color:var(--muted);font-size:12px;">@mishcorj0102</div></div><button class="btn-ghost" onclick="openLink('__CONTACTS_URL__')">Написать</button></div>
    <button class="btn-primary" onclick="closeContacts()">Закрыть</button>
  </div>
</div>
<script>
const tg = window.Telegram.WebApp;
tg.ready(); tg.expand();
const rawFetch = window.fetch.bind(window);
window.fetch = (url, opt = {}) => rawFetch(url, String(url).startsWith("/api/") ? {...opt, headers: {...(opt.headers || {}), "X-Init-Data": tg.initData || ""}} : opt);
const PAYMENT_DETAILS = __PAYMENT_JSON__;
const ADMIN_ID = __ADMIN_ID__;
const ADMIN_USERNAME = '__ADMIN_USERNAME__';
const HEART = '<svg viewBox="0 0 24 22"><path d="M12 20C5 15.5 2 12 2 7.8 2 4.6 4.4 2.5 7.2 2.5c2 0 3.7 1 4.8 2.7 1.1-1.7 2.8-2.7 4.8-2.7 2.8 0 5.2 2.1 5.2 5.3C22 12 19 15.5 12 20Z"/></svg>';
let products = [];
let totalProducts = 0;
let cart = JSON.parse(localStorage.getItem("shop_cart_v3") || "[]");
let activeCat = "Все", searchQuery = "", currentProduct = null, selectedSize = null, selectedColor = null, checkoutStep = 1;
let receiptBase64 = "", receiptMime = "", receiptName = "";
let visibleCount = 30;
let sortMode = '', filteredList = [];
let favoriteIds = new Set();
let selectedProductIds = new Set();
let longPressTimer = null, longPressTriggered = false;

function fmtMdl(n) { return Number(n || 0).toLocaleString("ru-RU", {maximumFractionDigits: 2}) + " MDL"; }
function fmtUsd(n) { return "$" + Number(n || 0).toFixed(2); }
function fmtEur(n) { return "€" + Number(n || 0).toFixed(2); }
function priceLine(p) { return `${fmtMdl(p.price_mdl)} · ${fmtUsd(p.price_usd)} · ${fmtEur(p.price_eur)}`; }

function getSizeType(p) {
  if (p && p.size_type) return p.size_type;
  const c = p.category || "";
  if (c === "Обувь" || c === "Шлёпанцы") return "Обувь (EU 36–46)";
  if (c === "Аксессуары") return "Универсальный (One Size)";
  return "Одежда (S–3XL)";
}

function saveCart() { localStorage.setItem("shop_cart_v3", JSON.stringify(cart)); updateCartBadge(); }
function updateCartBadge() { document.getElementById("cartCount").textContent = cart.length; document.getElementById("drawerCartCount").textContent = cart.length; }
function openLink(url) { closeMenu(); if (url.startsWith("https://t.me/") && tg.openTelegramLink) tg.openTelegramLink(url); else if (tg.openLink) tg.openLink(url); else window.open(url, "_blank"); }
function openMenu() { document.getElementById("drawer").classList.add("open"); document.getElementById("drawerOverlay").classList.add("open"); }
function closeMenu() { document.getElementById("drawer").classList.remove("open"); document.getElementById("drawerOverlay").classList.remove("open"); }
function closeContacts() { document.getElementById("contactsModal").classList.remove("open"); }
function goFromMenu(t) { closeMenu(); if (t === "contacts") { document.getElementById("contactsModal").classList.add("open"); return; } showView(t); if (t === "ordersView") loadMyOrders(); }
function showView(id) {
  ["catalogView","favoritesView","cartView","checkoutView","successView","ordersView"].forEach(v => document.getElementById(v).classList.toggle("active", v === id));
  if (id === "cartView") renderCart();
  if (id === "favoritesView") renderFavorites();
  if (id === "checkoutView") { showCheckoutStep(1); renderCheckout(); }
  window.scrollTo(0, 0);
}
function isAdmin() { return !!window.SHOP_IS_ADMIN; }
function idsOf(p) { return p.ids || [p.id]; }
function countItems(list) { return list.reduce((n, p) => n + idsOf(p).length, 0); }
function findProduct(id) { return products.find(x => idsOf(x).includes(id)); }
function isFav(p) { return idsOf(p).some(i => favoriteIds.has(Number(i))); }
function variantId() { return currentProduct.color_src?.[selectedColor]?.[0] ?? currentProduct.id; }
async function loadCatalog() {
  const u = tg.initDataUnsafe?.user;
  const favoritesReady = loadFavorites();
  const res = await fetch("/api/catalog" + (u ? "?user_id="+encodeURIComponent(u.id)+"&username="+encodeURIComponent(u.username||"") : ""));
  const data = await res.json();
  await favoritesReady;
  if (Array.isArray(data)) {
    products = data; totalProducts = data.length;
  } else {
    products = data.items || []; totalProducts = data.total || products.length;
    window.SHOP_IS_ADMIN = !!data.is_admin;
  }
  setupPhotoFilter(data.photo_counts);
  const brands = document.getElementById("brandFilter"), prevBrand = brands.value;
  const names = [...new Set(products.map(p=>p.brand).filter(Boolean))].sort();
  brands.replaceChildren(new Option("Все бренды",""), ...names.map(n=>new Option(n,n)),new Option("Без бренда в описании","?"));
  brands.value = names.includes(prevBrand) || prevBrand==="?" ? prevBrand : "";
  cart = cart.map(it => {
    const p = findProduct(it.product_id);
    if (!p) return it;
    const label = Object.keys(p.color_src || {}).find(k => p.color_src[k][0] === it.product_id);
    const v = p.variants?.[label] || p;
    return {...it, name:p.name, price:v.price, price_mdl:v.price_mdl, price_usd:v.price_usd, price_eur:v.price_eur};
  });
  saveCart();
  visibleCount = 30;
  renderCats(); renderGrid(); updateCartBadge();
  const q = new URLSearchParams(location.search), pid = Number(q.get("product"));
  if (pid) {
    await openProduct(pid);
    const src = currentProduct?.color_src; let c = q.get("color");
    if (src && src[c]?.[0] !== pid) c = Object.keys(src).find(k => src[k][0] === pid);
    if (c && currentProduct?.color_photos?.[c]) pickColor(c);
  }
}
function renderCats() {
  const order = ["Обувь", "Шлёпанцы", "Футболки", "Кофты", "Куртки", "Верхняя одежда", "Нижняя одежда", "Аксессуары"];
  const cats = ["Все", ...order.filter(c => products.some(p => p.category === c))];
  document.getElementById("catsBar").innerHTML = cats.map(c => `<button class="cat-pill ${c===activeCat?'active':''}" onclick="setCat('${c}')">${c}</button>`).join("");
}
function setCat(c) { activeCat = c; visibleCount = 30; renderCats(); renderGrid(); }
const aliases = new Map(Object.entries({
  "суприм":"supreme","офайт":"offwhite","оффайт":"offwhite","оффвайт":"offwhite","офвайт":"offwhite",
  "худак":"hoodie","худи":"hoodie","худики":"hoodie","худик":"hoodie","футболки":"tshirt","футболка":"tshirt","тишерт":"tshirt","tee":"tshirt",
  "найк":"nike","адидас":"adidas","джордан":"jordan","найки":"nike","гуччи":"gucci","стусси":"stussy","баленсиага":"balenciaga",
  "монклер":"moncler","диор":"dior","прада":"prada","пума":"puma","асикс":"asics","кроссы":"кроссовки"
}));
function normalizeSearch(v) {
  return (v || "").toLowerCase().replace(/ё/g,"е").replace(/[^\p{L}\p{N}]+/gu," ").trim()
    .replace(/off\s+white/g,"offwhite").replace(/офф?\s+[ву]?айт/g,"offwhite")
    .replace(/t\s+shirt/g,"tshirt").replace(/ти\s+ш[ие]рт/g,"tshirt")
    .split(/\s+/).map(w=>aliases.get(w)||w).join(" ");
}
function editDistance(a,b) {
  if (Math.abs(a.length-b.length)>2) return 99;
  let prev = Array.from({length:b.length+1},(_,i)=>i);
  for (let i=1;i<=a.length;i++) {
    const cur=[i];
    for(let j=1;j<=b.length;j++) cur[j]=Math.min(cur[j-1]+1,prev[j]+1,prev[j-1]+(a[i-1]===b[j-1]?0:1));
    prev=cur;
  }
  return prev[b.length];
}
function fuzzyTokenMatch(token, words) {
  if (words.some(w => w.includes(token))) return true;
  if (token.length < 4) return false;
  return words.some(w => Math.abs(w.length-token.length)<=2 && editDistance(token,w)<=1);
}
const brandCodes = new Map(Object.entries(__BRAND_CODES__));
function normalizeQuery(value) {
  const text = (value || "").trim().replace(/^[a-z]{2,3}(?=\s|$)/i, code =>
    brandCodes.get(code.toUpperCase()) || code);
  return normalizeSearch(text);
}
let searchTimer;
function onSearch(val) { clearTimeout(searchTimer); searchTimer = setTimeout(() => { searchQuery = normalizeQuery(val); visibleCount = 30; renderGrid(); }, 400); }
function renderGrid(append = false) {
  const grid = document.getElementById("productsGrid");
  let list = activeCat === "Все" ? products : products.filter(p => p.category === activeCat);
  const brand = document.getElementById("brandFilter").value;
  if (brand) list = list.filter(p=>brand==="?" ? !p.brand : p.brand===brand);
  const photos = isAdmin() && Number(document.getElementById('photoFilter').value);
  if (photos) list = list.filter(p => p.adminPhotos === photos);
  if (searchQuery || brand || photos) {
    const tokens = searchQuery.split(/\s+/).filter(Boolean);
    list = list.filter(p => {
      p._hay ??= normalizeSearch([p.brand,p.name,p.category,p.colors,p.description,p.search].join(" "));
      return tokens.every(t => p._hay.includes(t) || (t.length >= 4 && fuzzyTokenMatch(t, p._words ??= p._hay.split(" "))));
    });
    document.getElementById("totalCount").textContent = "Найдено товаров: " + countItems(list) + " из " + totalProducts;
  } else {
    document.getElementById("totalCount").textContent = "Всего доступно товаров: " + totalProducts + (activeCat !== "Все" ? " (в разделе: " + countItems(list) + ")" : "");
  }
  renderFilters();
  if (sortMode === 'new') list = [...list].sort((a, b) => Math.max(...idsOf(b)) - Math.max(...idsOf(a)));
  if (sortMode === 'cheap') list = [...list].sort((a, b) => a.price_mdl - b.price_mdl);
  if (sortMode === 'expensive') list = [...list].sort((a, b) => b.price_mdl - a.price_mdl);
  filteredList = list;
  if (!list.length) {
    grid.innerHTML = `<div class="empty" style="grid-column:1/-1;">Ничего не найдено</div>`;
    document.getElementById("loadMoreBtn").style.display = "none";
    return;
  }
  const from = append ? grid.children.length : 0;
  const html = list.slice(from, visibleCount).map(p => `
    <div class="card ${selectedProductIds.has(p.id)?'bulk-selected':''}" data-product-id="${p.id}" onclick="cardClick(event,${p.id})" onpointerdown="startCardPress(event,${p.id})" onpointerup="cancelCardPress()" onpointerleave="cancelCardPress()" onpointercancel="cancelCardPress()" onpointermove="moveCardPress(event)" oncontextmenu="event.preventDefault()">
      <div class="card-img-wrap"><img class="card-img" src="${p.photo_url}?w=360&cover=2" loading="lazy" decoding="async" alt="" onerror="this.closest('.card').remove()"><div class="bulk-mark">✓</div><div style="position:absolute;right:8px;bottom:8px;background:rgba(0,0,0,.68);color:#fff;font-size:11px;font-weight:700;padding:4px 7px;border-radius:6px;" data-count-for="${p.id}">📷 ${photoCount(p)}</div><button class="favorite-heart ${isFav(p)?'active':''}" onclick="event.stopPropagation();toggleFavorite(${p.id})" aria-label="В избранное">${HEART}</button><div class="card-cat">${p.category}</div></div>
      <div class="card-body">
        <div class="card-title">${p.name}</div>
        <div class="stock">✓ В наличии</div>
        <div class="card-foot">
          <div>
            <div class="card-price">${fmtMdl(p.price_mdl)}</div>
            <div class="card-alt">${fmtUsd(p.price_usd)} · ${fmtEur(p.price_eur)}</div>
          </div>
        </div>
      </div>
    </div>
  `).join("");
  if (append) grid.insertAdjacentHTML("beforeend", html); else grid.innerHTML = html;
  document.getElementById("loadMoreBtn").style.display = list.length > visibleCount ? "block" : "none";
}
async function loadFavorites(){
  const u=tg.initDataUnsafe?.user; if(!u)return;
  try { const r=await fetch(`/api/favorites?user_id=${u.id}`); const d=await r.json(); favoriteIds=new Set((d.ids||[]).map(Number)); updateFavoriteCount(); } catch(e){}
}
function updateFavoriteCount(){const el=document.getElementById('favoriteCount'); if(el)el.textContent=favoriteIds.size;}
async function toggleFavorite(pid){
  const u=tg.initDataUnsafe?.user; if(!u||!pid)return;
  const p=findProduct(Number(pid)); if(!p)return;
  const enable=!isFav(p);
  const targets=enable?[p.id]:idsOf(p).filter(i=>favoriteIds.has(Number(i)));
  for(const id of targets){
    const r=await fetch('/api/favorites/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_id:u.id,product_id:id,enabled:enable})});
    const d=await r.json(); if(!d.ok){tg.showAlert('Не удалось изменить избранное');return;}
    if(enable)favoriteIds.add(Number(id));else favoriteIds.delete(Number(id));
  }
  updateFavoriteCount(); renderGrid(); if(document.getElementById('favoritesView').classList.contains('active'))renderFavorites();
  const b=document.getElementById('modalFavoriteBtn'); if(b&&currentProduct&&p.id===currentProduct.id)b.textContent=enable?'♥ В избранном':'♡ Добавить в избранное';
}
function renderFilters() {
  const chip = (on, click, text) => `<button class="cat-pill ${on?'active':''}" onclick="${click}">${text}</button>`;
  document.getElementById('filtersBar').innerHTML =
    chip(sortMode==='new', "setSort('new')", 'Новинки') + chip(sortMode==='cheap', "setSort('cheap')", 'Сначала дешевле') +
    chip(sortMode==='expensive', "setSort('expensive')", 'Сначала дороже');
}
function setSort(m) { sortMode = sortMode === m ? '' : m; visibleCount = 30; renderGrid(); }
function setupPhotoFilter(counts) {
  const el = document.getElementById('photoFilter');
  const previous = el.value;
  el.hidden = true;
  el.style.display = 'none';
  el.replaceChildren();
  if (!isAdmin() || !Array.isArray(counts) || counts.length !== products.length) return;
  products.forEach((p,i) => { p.adminPhotos = counts[i]; });
  const values = [...new Set(counts)].sort((a,b) => a-b);
  el.add(new Option('Количество фото · Любое', ''));
  for (const n of values) el.add(new Option(n + ' фото', String(n)));
  if (previous && !values.includes(Number(previous))) el.add(new Option(previous + ' фото', previous));
  el.value = previous;
  el.hidden = false;
  el.style.display = 'block';
}
function changePhotoFilter() {
  if (!isAdmin()) return;
  selectedProductIds.clear();
  updateBulkToolbar();
  visibleCount = 30;
  renderGrid();
}
function selectedIds() { return [...selectedProductIds].flatMap(i => { const p = findProduct(i); return p ? idsOf(p) : [i]; }); }
function selectAllFound() { filteredList.forEach(p => selectedProductIds.add(p.id)); updateBulkToolbar(); renderGrid(); }
async function bulkMerge() {
  const name = document.getElementById('mergeName').value.trim();
  if (!name) { tg.showAlert('Впишите общее название'); return; }
  if (await adminPost('edit_product', {ids: selectedIds(), name})) {
    document.getElementById('mergeName').value = '';
    selectedProductIds.clear(); updateBulkToolbar(); await loadCatalog();
  }
}
// выбор проведением пальца, как в галерее
let dragAnchor = null, dragBase = null, dragY = 0, dragX = 0, dragTimer = null;
function paintSelection() {
  document.querySelectorAll('#productsGrid .card').forEach(c => c.classList.toggle('bulk-selected', selectedProductIds.has(Number(c.dataset.productId))));
  updateBulkToolbar();
}
function startDrag(pid) {
  dragBase = new Set(selectedProductIds); dragAnchor = Number(pid);
  selectedProductIds.add(dragAnchor); paintSelection();
}
function dragTo(x, y) {
  const card = document.elementFromPoint(x, y)?.closest('#productsGrid .card');
  if (!card) return;
  const ids = [...document.querySelectorAll('#productsGrid .card')].map(c => Number(c.dataset.productId));
  const a = ids.indexOf(dragAnchor), b = ids.indexOf(Number(card.dataset.productId));
  if (a < 0 || b < 0) return;
  selectedProductIds.clear(); dragBase.forEach(i => selectedProductIds.add(i));
  ids.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(i => selectedProductIds.add(i));
  paintSelection();
}
function stopDrag() { dragAnchor = null; clearInterval(dragTimer); dragTimer = null; }
document.addEventListener('touchmove', e => {
  if (dragAnchor === null) return;
  e.preventDefault();
  dragX = e.touches[0].clientX; dragY = e.touches[0].clientY;
  dragTo(dragX, dragY);
  if (!dragTimer) dragTimer = setInterval(() => {   // прокрутка у краёв экрана
    const step = dragY > innerHeight - 90 ? 14 : dragY < 130 ? -14 : 0;
    if (step) { scrollBy(0, step); dragTo(dragX, dragY); }
  }, 30);
}, {passive: false});
document.addEventListener('touchend', stopDrag);
document.addEventListener('touchcancel', stopDrag);
function photoCount(p) { return (isAdmin() && p.adminPhotos) || Object.values(p.color_photos || {})[0]?.length || p.n || 1; }
async function adminPost(path, body) {
  const u = tg.initDataUnsafe?.user || {};
  try {
    const r = await fetch('/api/admin/' + path, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({user_id:u.id, username:u.username||'', ...body})});
    const d = await r.json();
    if (!d.ok) tg.showAlert(d.error || 'Ошибка');
    return d.ok;
  } catch (e) { tg.showAlert('Ошибка сети'); return false; }
}
async function reopenProduct(id, color) {
  await loadCatalog(); await openProduct(id);
  if (color && currentProduct?.color_photos?.[color]) pickColor(color);
}
function photoTarget() {
  const src = currentProduct.color_src?.[selectedColor];
  return {product_id: src?.[0] ?? currentProduct.id, color: src?.[1] ?? selectedColor};
}
async function saveProduct() {
  const id = currentProduct.id, name = document.getElementById('adminName').value.trim();
  const price = document.getElementById('adminPrice').value.trim();
  if (await adminPost('edit_product', {ids: idsOf(currentProduct), name: name === currentProduct.name ? '' : name, price_eur: price})) await reopenProduct(id);
}
async function shrinkImage(file) {
  const img = await createImageBitmap(file);
  const k = Math.min(1, 1600 / Math.max(img.width, img.height));
  const c = document.createElement('canvas');
  c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL('image/jpeg', 0.85);
}
async function uploadPhotos(input) {
  const id = currentProduct.id, color = selectedColor, target = photoTarget();
  let added = 0;
  for (const file of input.files) {
    let image;
    try { image = await shrinkImage(file); } catch (e) { tg.showAlert('Не удалось прочитать ' + file.name); continue; }
    if (!await adminPost('add_photo', {...target, image})) break;
    added++;
  }
  input.value = '';
  if (added) await reopenProduct(id, color);
}
async function addAlbum() {
  const id = currentProduct.id, color = selectedColor;
  const url = document.getElementById('adminAlbum').value.trim();
  if (await adminPost('add_album', {...photoTarget(), url})) await reopenProduct(id, color);
}
function renderFavorites(){const g=document.getElementById('favoritesGrid');const list=products.filter(isFav);g.innerHTML=list.length?list.map(p=>`<div class="card" onclick="openProduct(${p.id})"><div class="card-img-wrap"><img class="card-img" src="${p.photo_url}?w=360&cover=2" loading="lazy" onerror="this.closest('.card').remove()"><button class="favorite-heart active" onclick="event.stopPropagation();toggleFavorite(${p.id})">${HEART}</button></div><div class="card-body"><div class="card-title">${p.name}</div><div class="stock">✓ В наличии</div><div class="card-price">${fmtMdl(p.price_mdl)}</div></div></div>`).join(''):'<div class="empty">В избранном пока пусто</div>'; }
function beginBulkSelection(pid){if(!isAdmin())return;selectedProductIds.add(Number(pid));updateBulkToolbar();renderGrid();}
let pressX=0,pressY=0;
function startCardPress(e,pid){longPressTriggered=false;if(!isAdmin()||e.target.closest('button'))return;longPressTriggered=false;pressX=e.clientX;pressY=e.clientY;clearTimeout(longPressTimer);longPressTimer=setTimeout(()=>{longPressTriggered=true;startDrag(pid);},450);}
function moveCardPress(e){if(Math.abs(e.clientX-pressX)>8||Math.abs(e.clientY-pressY)>8)cancelCardPress();}
window.addEventListener('scroll',()=>cancelCardPress(),{passive:true});
function cancelCardPress(){clearTimeout(longPressTimer);}
function cardClick(e,pid){if(longPressTriggered){e.preventDefault();longPressTriggered=false;return;}if(selectedProductIds.size){if(!isAdmin())return;const n=Number(pid);selectedProductIds.has(n)?selectedProductIds.delete(n):selectedProductIds.add(n);updateBulkToolbar();renderGrid();return;}openProduct(pid);}
function updateBulkToolbar(){const t=document.getElementById('bulkToolbar');t.classList.toggle('open',selectedProductIds.size>0);document.getElementById('bulkCount').textContent='Выбрано: '+selectedProductIds.size;}
function clearBulkSelection(){selectedProductIds.clear();updateBulkToolbar();renderGrid();}
async function bulkAction(action,category=''){const u=tg.initDataUnsafe?.user;if(!u||!selectedProductIds.size)return;const r=await fetch('/api/admin/bulk_products',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user_id:u.id,username:u.username||'',ids:selectedIds().flatMap(i=>idsOf(findProduct(i)||{id:i})),action,category})});const d=await r.json();if(!d.ok){tg.showAlert('Ошибка: '+(d.error||r.status));return;}selectedProductIds.clear();updateBulkToolbar();if(action==='delete')tg.showAlert('Удалено товаров: '+d.affected);else tg.showAlert('Перемещено товаров: '+d.affected);closeModal();await loadCatalog();}
function bulkDelete(){if(confirm('Удалить выбранные товары ('+selectedProductIds.size+')?'))bulkAction('delete');}
function bulkMove(){const c=document.getElementById('bulkCategory').value;if(!c){tg.showAlert('Выберите категорию');return;}bulkAction('move',c);}

function loadMore() { visibleCount += 30; renderGrid(true); }
function proxyUrl(u) {
  if (!u) return "";
  if (u.startsWith("/")) return u;
  return "/api/gimg?u=" + encodeURIComponent(u);
}
function renderGallery(photos) {
  const gal = document.getElementById("mGallery");
  const counter = document.getElementById("mGalleryCounter");
  if (!photos || !photos.length) {
    gal.innerHTML = "";
    counter.textContent = "0 / 0";
    return;
  }
  gal.innerHTML = photos.map(u => `<img class="gallery-img" src="${proxyUrl(u)}" loading="lazy" alt="">`).join("");
  counter.textContent = "1 / " + photos.length;
  gal.scrollLeft = 0;
  gal.onscroll = () => {
    const idx = Math.round(gal.scrollLeft / Math.max(gal.clientWidth, 1)) + 1;
    counter.textContent = Math.min(Math.max(idx, 1), photos.length) + " / " + photos.length;
  };
}
function updateColorGallery() {
  if (!currentProduct) return;
  const cp = currentProduct.color_photos || {};
  let photos = cp[selectedColor];
  if (!photos || !photos.length) {
    const keys = Object.keys(cp);
    if (keys.length) {
      selectedColor = keys[0];
      photos = cp[selectedColor];
    } else {
      photos = [currentProduct.photo_url];
    }
  }
  renderGallery(photos);
}
function renderAdminPhotos() {
  if (!currentProduct) return;
  const cp = currentProduct.color_photos || {};
  let html = '';
  const entries = Object.entries(cp);
  if (!entries.length) {
    html = `<div class="admin-photo"><img src="${proxyUrl(currentProduct.photo_url)}"><button onclick="deleteCoverPhoto()">✕</button></div>`;
  } else {
    for (const [color, arr] of entries) {
      html += `<div style="width:100%;"><div class="label" style="margin-top:6px;">${color}</div><div class="admin-photo-grid">`;
      arr.forEach((u, idx) => {
        html += `<div class="admin-photo">
          <img src="${proxyUrl(u)}">
          <button onclick="deletePhoto('${color}', ${idx})">✕</button>
        </div>`;
      });
      html += `</div></div>`;
    }
  }
  document.getElementById('adminPhotos').innerHTML = html;
}
async function openProduct(id) {
  const p = findProduct(id); if (!p) return;
  {
    try {
      const r = await fetch('/api/product/' + p.id, {cache:'no-store'});
      if (!r.ok) throw 0;
      p.color_photos = await r.json();
      p.n = Object.values(p.color_photos)[0]?.length || 1;
      const badge = document.querySelector('[data-count-for="'+p.id+'"]');
      if (badge) badge.textContent = '📷 ' + photoCount(p);
    }
    catch (e) { tg.showAlert('Не удалось загрузить фото, попробуйте ещё раз'); return; }
  }
  currentProduct = p; selectedSize = null; selectedColor = null;
  document.getElementById("mName").textContent = p.name;
  document.getElementById("modalFavoriteBtn").textContent = isFav(p) ? "♥ В избранном" : "♡ Добавить в избранное";
  document.getElementById("mDesc").textContent = p.description || "";
  const colors = Object.keys(p.color_photos);
  if (!colors.length) colors.push(...(p.colors || "").split(",").filter(Boolean));
  if (!colors.length) colors.push("Стандарт");
  selectedColor = colors[0];
  document.getElementById("mColors").innerHTML = colors.map((c, i) => `<button class="chip ${i===0?'active':''}" data-val="${c}" onclick="pickColor('${c}')">${p.color_src ? `<img src="/api/img/${p.color_src[c][0]}" loading="lazy" style="width:44px;height:44px;object-fit:cover;border-radius:6px;display:block;margin:0 auto 4px;">` : ""}${c}</button>`).join("");
  document.getElementById("sizeLabel").textContent = "Размер (" + getSizeType(p) + ")";
  showVariant();
  document.getElementById("colorsBlock").style.display = (colors.length > 1 || colors[0] !== "Стандарт") ? "block" : "none";
  const isHoodie = (p.name || "").toLowerCase().includes("hoodie");
  document.getElementById("measureBlock").style.display = isHoodie ? "block" : "none";
  const ab = document.getElementById("adminBlock");
  if (isAdmin()) { ab.style.display = "block"; document.getElementById('moveCategorySelect').value = p.category; document.getElementById('adminName').value = p.name; document.getElementById('adminPrice').value = ''; document.getElementById('adminAlbum').value = ''; renderAdminPhotos(); } else { ab.style.display = "none"; }
  updateColorGallery();
  document.getElementById("modalBg").classList.add("open");
  setTimeout(() => { const g = document.getElementById("mGallery"); if (g) g.scrollLeft = 0; }, 50);
}
function currentVariant() { return currentProduct.variants?.[selectedColor] || currentProduct; }
function showVariant() {
  const v = currentVariant();
  document.getElementById("mDesc").textContent = v.description || currentProduct.description || "";
  document.getElementById("pMdl").textContent = fmtMdl(v.price_mdl);
  document.getElementById("pUsd").textContent = fmtUsd(v.price_usd);
  document.getElementById("pEur").textContent = fmtEur(v.price_eur);
  const sizes = (v.sizes || "S,M,L,XL").split(",").map(s => s.trim()).filter(Boolean);
  if (!sizes.includes(selectedSize)) selectedSize = sizes.length === 1 ? sizes[0] : null;
  document.getElementById("mSizes").innerHTML = sizes.map(s => `<button class="chip ${s===selectedSize?'active':''}" data-val="${s}" onclick="pickSize('${s}')">${s}</button>`).join("");
}
function pickColor(c) {
  selectedColor = c;
  showVariant();
  document.querySelectorAll("#mColors .chip").forEach(b => b.classList.toggle("active", b.dataset.val === c));
  updateColorGallery();
}
function pickSize(v) {
  selectedSize = v;
  document.querySelectorAll("#mSizes .chip").forEach(b => b.classList.toggle("active", b.dataset.val === v));
}
function closeModal() { document.getElementById("modalBg").classList.remove("open"); }
function addToCartFromModal() {
  if (!currentProduct) return;
  if (!selectedColor) selectedColor = (currentProduct.colors || "").split(",")[0] || "Стандарт";
  if (!selectedSize) { tg.showAlert("Выберите размер"); return; }
  const cp = currentProduct.color_photos || {};
  const photos = cp[selectedColor] || [currentProduct.photo_url];
  const cover = photos && photos.length ? photos[0] : currentProduct.photo_url;
  cart.push({
    product_id: variantId(),
    name: currentProduct.name,
    price: currentVariant().price,
    price_mdl: currentVariant().price_mdl,
    price_usd: currentVariant().price_usd,
    price_eur: currentVariant().price_eur,
    photo_url: proxyUrl(cover),
    size: selectedSize,
    color: selectedColor,
    selected: true
  });
  saveCart(); closeModal();
}
async function moveProductCategory() {
  if (!currentProduct) return;
  const u = tg.initDataUnsafe?.user;
  if (!u) return;
  const category = document.getElementById('moveCategorySelect').value;
  const res = await fetch('/api/admin/bulk_products', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({user_id:u.id, username:u.username || '', ids:idsOf(currentProduct), action:'move', category})
  });
  const d = await res.json();
  if (d.ok) {
    closeModal(); await loadCatalog();
    tg.showAlert('Товар перемещён в раздел «' + category + '»');
  } else tg.showAlert('Ошибка: ' + (d.error || res.status));
}

async function deleteProduct() {
  if (!currentProduct) return;
  const u = tg.initDataUnsafe?.user;
  if (!u) return;
  if (!confirm(currentProduct.color_src ? 'Удалить выбранную расцветку?' : 'Удалить товар?')) return;
  const res = await fetch('/api/admin/delete_product', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({user_id: u.id, username: u.username || '', product_id: variantId()})
  });
  const d = await res.json();
  if (d.ok) { closeModal(); await loadCatalog(); }
  else { tg.showAlert('Ошибка: ' + (d.error || res.status)); }
}
async function deletePhoto(color, idx) {
  if (!currentProduct) return;
  const u = tg.initDataUnsafe?.user;
  if (!u) return;
  const res = await fetch('/api/admin/delete_photo', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({user_id: u.id, username: u.username || '', product_id: currentProduct.color_src?.[color]?.[0] ?? currentProduct.id, color: currentProduct.color_src?.[color]?.[1] ?? color, index: idx})
  });
  const d = await res.json();
  if (d.ok && currentProduct.color_src) { closeModal(); await loadCatalog(); return; }
  if (d.ok) {
    currentProduct.color_photos = d.color_photos || {};
    currentProduct.photo_url = d.photo_url || currentProduct.photo_url;
    currentProduct.colors = d.colors || "";
    const colors = (currentProduct.colors || "").split(",").filter(Boolean);
    if (colors.length && !colors.includes(selectedColor)) selectedColor = colors[0];
    if (d.color_photos && Object.keys(d.color_photos).length) {
      const keys = Object.keys(d.color_photos);
      if (!selectedColor || !d.color_photos[selectedColor]) selectedColor = keys[0];
      document.getElementById("mColors").innerHTML = keys.map((c,i)=>`<button class="chip ${c===selectedColor?'active':''}" data-val="${c}" onclick="pickColor('${c}')">${c}</button>`).join("");
    }
    renderAdminPhotos();
    updateColorGallery();
    const idxInList = products.findIndex(x => x.id === currentProduct.id);
    if (idxInList >= 0) products[idxInList].photo_url = "/api/img/" + currentProduct.id + "?v=" + Date.now();
    renderGrid();
  } else {
    tg.showAlert('Ошибка: ' + (d.error || res.status));
  }
}
async function deleteCoverPhoto() {
  if (!currentProduct) return;
  const u = tg.initDataUnsafe?.user;
  if (!u) return;
  if (!confirm('Удалить главное фото?')) return;
  const res = await fetch('/api/admin/delete_cover', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({user_id: u.id, username: u.username || '', product_id: currentProduct.id})
  });
  const d = await res.json();
  if (d.ok) { closeModal(); await loadCatalog(); }
  else { tg.showAlert('Ошибка: ' + (d.error || res.status)); }
}
function renderCart() {
  const box = document.getElementById("cartList"), summary = document.getElementById("cartSummary"), btn = document.getElementById("toCheckoutBtn");
  if (!cart.length) { box.innerHTML = `<div class="empty">Корзина пуста</div>`; summary.style.display="none"; btn.style.display="none"; return; }
  box.innerHTML = cart.map((it, idx) => `
    <div class="cart-row">
      <img class="cart-thumb" src="${it.photo_url}">
      <div class="cart-mid">
        <div class="cart-name">${it.name}</div>
        <div class="cart-meta">Размер: ${it.size} · Цвет: ${it.color}</div>
        <div class="cart-price">${fmtMdl(it.price_mdl)} · ${fmtUsd(it.price_usd)} · ${fmtEur(it.price_eur)}</div>
      </div>
      <div class="cart-controls">
        <input class="check" type="checkbox" ${it.selected?'checked':''} onchange="toggleItem(${idx})">
        <button class="del-x" onclick="removeItem(${idx})">Удалить</button>
      </div>
    </div>
  `).join("");
  const sel = cart.filter(x=>x.selected);
  const totalMdl = sel.reduce((s,x)=>s+x.price_mdl,0);
  const totalUsd = sel.reduce((s,x)=>s+x.price_usd,0);
  const totalEur = sel.reduce((s,x)=>s+x.price_eur,0);
  document.getElementById("cartTotal").textContent = fmtMdl(totalMdl);
  document.getElementById("cartTotalAlt").textContent = fmtUsd(totalUsd) + " · " + fmtEur(totalEur);
  summary.style.display="block"; btn.style.display="block";
}
function toggleItem(i) { cart[i].selected = !cart[i].selected; saveCart(); renderCart(); }
function removeItem(i) { cart.splice(i,1); saveCart(); renderCart(); }
function goCheckout() { if (!cart.filter(x=>x.selected).length) { tg.showAlert("Отметьте товары"); return; } showView("checkoutView"); }
function showCheckoutStep(s) { checkoutStep=s; document.getElementById("checkoutStep1").style.display=s===1?"block":"none"; document.getElementById("checkoutStep2").style.display=s===2?"block":"none"; document.getElementById("stepPill1").classList.toggle("active",s===1); document.getElementById("stepPill2").classList.toggle("active",s===2); }
function renderCheckout() {
  const sel=cart.filter(x=>x.selected);
  document.getElementById("checkoutStep1Items").innerHTML=sel.map(x=>`<div class="summary-line"><span>${x.name} (${x.size}, ${x.color})</span><span>${priceLine(x)}</span></div>`).join("");
  const totalMdl=sel.reduce((s,x)=>s+x.price_mdl,0), totalUsd=sel.reduce((s,x)=>s+x.price_usd,0), totalEur=sel.reduce((s,x)=>s+x.price_eur,0);
  const totalText=`${fmtMdl(totalMdl)} · ${fmtUsd(totalUsd)} · ${fmtEur(totalEur)}`;
  document.getElementById("checkoutStep1Total").textContent=totalText;
  document.getElementById("checkoutTotal").textContent=totalText;
}
function checkoutBack() { if (checkoutStep===2) showCheckoutStep(1); else showView("cartView"); }
function goPaymentStep() { const f=document.getElementById("fio").value.trim(), p=document.getElementById("phone").value.trim(), a=document.getElementById("address").value.trim(); if(f.length<5){tg.showAlert("Введите ФИО");return;} if(p.replace(/\D/g,"").length<8){tg.showAlert("Неверный телефон");return;} if(a.length<3){tg.showAlert("Введите город");return;} if(document.getElementById("street").value.trim().length<3){tg.showAlert("Введите улицу");return;} if(document.getElementById("postcode").value.trim().length<4){tg.showAlert("Введите почтовый индекс");return;} showCheckoutStep(2); }
function copyPay() { navigator.clipboard?.writeText("4028120410614156").then(()=>tg.showAlert("Скопировано")); }
function onReceiptSelected(inp) { const file=inp.files[0]; if(!file)return; receiptName=file.name; receiptMime=file.type||"image/jpeg"; const r=new FileReader(); r.onload=()=>{ receiptBase64=r.result; document.getElementById("receiptFileName").textContent=receiptName; document.getElementById("receiptPreviewMedia").innerHTML=receiptMime.startsWith("image/")?`<img src="${receiptBase64}">`:`<div style="width:42px;height:42px;display:flex;align-items:center;justify-content:center;background:#2a2a30;border-radius:6px;font-size:10px;">PDF</div>`; document.getElementById("receiptPreview").style.display="flex"; }; r.readAsDataURL(file); }
function removeReceipt() { receiptBase64=""; document.getElementById("receiptInput").value=""; document.getElementById("receiptPreview").style.display="none"; }
async function submitOrder(btn) {
  if(!receiptBase64){tg.showAlert("Прикрепите чек");return;}
  const user=tg.initDataUnsafe?.user; if(!user){tg.showAlert("Откройте из бота");return;}
  const selected=cart.filter(x=>x.selected); btn.disabled=true; btn.textContent="Отправляем...";
  try {
    const res=await fetch("/api/checkout?v="+Date.now(),{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({user_id:user.id,username:user.username||"",first_name:user.first_name||"",full_name:document.getElementById("fio").value.trim(),phone:document.getElementById("phone").value.trim(),address:document.getElementById("address").value.trim(),comment:document.getElementById("comment").value.trim(),street:document.getElementById("street").value.trim(),postcode:document.getElementById("postcode").value.trim(),items:selected.map(x=>({product_id:x.product_id,size:x.size,color:x.color})),receipt_base64:receiptBase64,receipt_mime:receiptMime,receipt_filename:receiptName})});
    const data=await res.json();
    if(!res.ok||!data.ok){btn.disabled=false;btn.textContent="Подтвердить заказ";tg.showAlert("Ошибка: "+(data.error||res.status));return;}
    cart=cart.filter(x=>!x.selected); saveCart(); document.getElementById("successOrderId").textContent="#"+data.order_id; showView("successView");
  } catch(e){btn.disabled=false;btn.textContent="Подтвердить заказ";tg.showAlert("Сеть: "+e);}
}
function afterSuccess(){removeReceipt();showView("catalogView");}
function openOrdersFromSuccess(){removeReceipt();showView("ordersView");loadMyOrders();}
function statusColor(st){return{"Принят":"#3b82f6","Оформление":"#6366f1","Отправка":"#0ea5e9","Отправлен":"#06b6d4","В пути":"#2563eb","Доставлен":"#22c55e"}[st]||"#8e8e98";}
async function loadMyOrders(){
  const user=tg.initDataUnsafe?.user; if(!user)return;
  const box=document.getElementById("ordersList"); box.innerHTML="Загрузка...";
  const res=await fetch(`/api/my_orders?user_id=${user.id}&v=${Date.now()}`); if(!res.ok){box.innerHTML=`<div class="empty">Откройте приложение заново из бота</div>`;return;} const orders=await res.json();
  if(!orders.length){box.innerHTML=`<div class="empty">Заказов нет</div>`;return;}
  box.innerHTML=orders.map(o=>`<div class="order-card"><div class="order-head"><b>Заказ #${o.id}</b><span class="status-badge" style="background:${statusColor(o.status)}">${o.status}</span></div><div style="font-size:11px;color:var(--muted);margin-bottom:8px;">${o.created_at}</div>${o.items.map(it=>`<div style="display:flex;justify-content:space-between;font-size:13px;padding:4px 0;border-bottom:1px solid #1e1e25;"><span>${it.name} (${it.size}, ${it.color})</span><span>${priceLine(it)}</span></div>`).join("")}<div style="display:flex;justify-content:space-between;margin-top:8px;"><small>Срок: ${o.eta}</small><b>${fmtMdl(o.total_mdl)} · ${fmtUsd(o.total_usd)} · ${fmtEur(o.total_eur)}</b></div></div>`).join("");
}
loadCatalog().catch(err => {
  console.error(err);
  document.getElementById("totalCount").textContent = "Не удалось загрузить каталог";
  document.getElementById("productsGrid").innerHTML = '<button class="btn-primary" onclick="location.reload()">Повторить</button>';
});
</script>
</body>
</html>
"""


async def handle_index(request):
    html = (
        MINI_APP_HTML
        .replace("__BRAND_CODES__", json.dumps(BRAND_CODES))
        .replace("__REVIEWS_URL__", REVIEWS_URL)
        .replace("__SUPPORT_URL__", SUPPORT_URL)
        .replace("__CONTACTS_URL__", CONTACTS_URL)
        .replace("__ADMIN_ID__", "0")
        .replace("__ADMIN_USERNAME__", "")
        .replace("__PAYMENT_JSON__", json.dumps(PAYMENT_DETAILS, ensure_ascii=False))
        .replace("__ETA_TEXT__", ETA_TEXT)
    )
    return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})


async def handle_health(request):
    return web.Response(text="ok")


_emoji_cache: dict = {}


async def handle_custom_emoji(request):
    key = request.query.get("e", "catalog")
    if key not in EMOJI_IDS:
        raise web.HTTPNotFound()
    try:
        if key not in _emoji_cache:
            async with ClientSession() as session:
                async with session.post(f"https://api.telegram.org/bot{BOT_TOKEN}/getCustomEmojiStickers",
                                        json={"custom_emoji_ids": [EMOJI_IDS[key]]}, timeout=15) as resp:
                    st = (await resp.json())["result"][0]
                tg_file = await bot.get_file((st.get("thumbnail") or {}).get("file_id") or st["file_id"])
                async with session.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}", timeout=15) as resp:
                    img = Image.open(io.BytesIO(await resp.read())).convert("RGBA")
            if st.get("needs_repainting"):
                blue = Image.new("RGBA", img.size, (96, 165, 250, 255))
                blue.putalpha(img.getchannel("A"))
                img = blue
            out = io.BytesIO()
            img.save(out, "PNG")
            _emoji_cache[key] = out.getvalue()
        return web.Response(body=_emoji_cache[key], content_type="image/png", headers={"Cache-Control": "public,max-age=86400"})
    except Exception as e:
        log.warning(f"custom emoji {key}: {type(e).__name__}")
        raise web.HTTPNotFound()


thumb_cache = {}
thumb_cache_size = 0
THUMB_CACHE_MAX = 60 * 1024 * 1024


img_session = None
img_limit = asyncio.Semaphore(12)


def cache_thumb(key, body, ctype):
    global thumb_cache_size
    if key in thumb_cache:
        return
    thumb_cache[key] = (body, ctype)
    thumb_cache_size += len(body)
    while thumb_cache_size > THUMB_CACHE_MAX:
        thumb_cache_size -= len(thumb_cache.pop(next(iter(thumb_cache)))[0])


async def yupoo_small(img_url: str):
    """Готовая миниатюра прямо с Yupoo, без сторонних прокси. None, если не вышло."""
    global img_session
    url = normalize_img(img_url)
    m = re.search(r"photo\.yupoo\.com/([^/]+)/", url)
    small, n = re.subn(r"/(?:medium|large)\.(jpe?g|png|webp)", r"/small.\1", url, flags=re.I)
    if not m or not n:
        return None
    key = (small, "small")
    if key not in thumb_cache:
        if img_session is None:
            img_session = ClientSession(headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36"})
        try:
            async with img_limit:
                async with img_session.get(small, headers={"Referer": f"https://{m.group(1)}.x.yupoo.com/"}, timeout=6) as r:
                    body = await r.read()
                    if r.status != 200 or not r.content_type.startswith("image/") or len(body) < 1000:
                        return None
                    cache_thumb(key, body, r.content_type)
        except Exception:
            return None
    body, ctype = thumb_cache[key]
    return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=2592000"})


async def proxy_image_response(img_url: str, width: int = 800):
    img_url = str(img_url or "").strip()
    if img_url.startswith("tg:"):
        fid = img_url[3:]
        try:
            if fid in img_cache:
                body, ctype = img_cache[fid]
            else:
                tg_file = await bot.get_file(fid)
                async with ClientSession() as session:
                    async with session.get(f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}") as resp:
                        body = await resp.read()
                        ctype = resp.content_type or "image/jpeg"
                        img_cache[fid] = (body, ctype)
            return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
        except Exception:
            raise web.HTTPNotFound()

    img_url = normalize_img(img_url)
    if not img_url.startswith("http"):
        raise web.HTTPNotFound()

    no_scheme = img_url.replace("https://", "").replace("http://", "")
    global thumb_cache_size
    if (img_url, width) in thumb_cache:
        body, ctype = thumb_cache[(img_url, width)]
        return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=604800"})

    proxies = [
        f"https://images.weserv.nl/?url={quote(no_scheme)}&w={width}&q=75",
        f"https://wsrv.nl/?url={quote(img_url, safe='')}&w={width}&q=75",
        f"https://api.codetabs.com/v1/proxy?quest={quote(img_url, safe='')}",
    ]
    for proxied in proxies:
        try:
            async with ClientSession() as session:
                async with session.get(proxied, timeout=10) as resp:
                    ctype = resp.content_type or ""
                    if resp.status == 200 and ctype.startswith("image/"):
                        body = await resp.read()
                        if len(body) > 1000:
                            if width < 800 and (img_url, width) not in thumb_cache:
                                thumb_cache[(img_url, width)] = (body, ctype)
                                thumb_cache_size += len(body)
                                while thumb_cache_size > THUMB_CACHE_MAX:
                                    thumb_cache_size -= len(thumb_cache.pop(next(iter(thumb_cache)))[0])
                            return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=604800"})
        except Exception:
            pass

    store_match = re.search(r"photo\.yupoo\.com/([^/]+)/", img_url)
    store = store_match.group(1) if store_match else "vx798134596"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
        "Referer": f"https://{store}.x.yupoo.com/",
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
    raise web.HTTPBadGateway(text="Image unavailable")


def verify_init_data(init_data: str, max_age: int = 86400):
    """Проверяет подпись Telegram Mini App. Возвращает пользователя или None."""
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        got = pairs.pop("hash")
        check = "\n".join(f"{k}={pairs[k]}" for k in sorted(pairs))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(secret, check.encode(), hashlib.sha256).hexdigest(), got):
            return None
        if time.time() - int(pairs["auth_date"]) > max_age:
            return None
        user = json.loads(pairs["user"])
        user["id"] = int(user["id"])
        return user
    except Exception:
        return None


@web.middleware
async def auth_middleware(request, handler):
    path = request.path
    admin = path.startswith("/api/admin/")
    if admin or path in ("/api/favorites", "/api/favorites/toggle", "/api/my_orders", "/api/checkout"):
        user = verify_init_data(request.headers.get("X-Init-Data", ""))
        if not user:
            return web.json_response({"ok": False, "error": "Откройте приложение заново из бота"}, status=401)
        if admin and not is_admin_data({"user_id": user["id"], "username": user.get("username")}):
            return web.json_response({"ok": False, "error": "forbidden"}, status=403)
        request["user"] = user
    return await handler(request)


async def handle_gimg(request):
    u = request.query.get("u", "")
    if u.startswith("/api/img/"):
        raise web.HTTPFound(u)
    if u.startswith("tg:"):
        async with pool.acquire() as con:
            known = await con.fetchval("SELECT 1 FROM products WHERE photo_url=$1 OR strpos(COALESCE(color_photos,''), $2) > 0 LIMIT 1", u, f'"{u}"')
        if not known:
            raise web.HTTPNotFound()
    elif urlparse(normalize_img(u)).hostname != "photo.yupoo.com":
        raise web.HTTPNotFound()
    return await proxy_image_response(u)


CATALOG_LIMIT = int(os.getenv("CATALOG_LIMIT", "100000"))  # максимум товаров в магазине
CATALOG_TTL = 60  # секунд живёт кэш
catalog_cache = {"time": 0.0, "bodies": None}
catalog_lock = asyncio.Lock()


@web.middleware
async def catalog_reset_middleware(request, handler):
    response = await handler(request)
    if request.path.startswith("/api/admin/"):
        catalog_cache["bodies"] = None  # админ что-то поменял
    return response


def refresh_catalog():
    task = catalog_cache.get("task")
    if task is None or task.done():
        async def refresh():
            try:
                await rebuild_catalog()
            except Exception:
                log.exception("Catalog background refresh failed")
        catalog_cache["task"] = asyncio.create_task(refresh())


async def get_catalog_bodies():
    bodies = catalog_cache["bodies"]
    if bodies is None:
        return await rebuild_catalog()
    loop = asyncio.get_running_loop()
    if loop.time() - catalog_cache["time"] > CATALOG_TTL:
        refresh_catalog()
    return bodies


async def rebuild_catalog():
    async with catalog_lock:
        loop = asyncio.get_running_loop()
        if catalog_cache["bodies"] is None or loop.time() - catalog_cache["time"] > CATALOG_TTL:
            async with pool.acquire() as con:
                hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
                rows = await con.fetch(
                    f"SELECT id,category_manual,category,name,description,price,price_cny,sizes,colors,photo_id,photo_url,source,color_photos,album_id,title,fixed_eur,photos_manual,{hint} FROM products WHERE active=1 ORDER BY (source='yupoo') DESC, id DESC LIMIT $1",
                    CATALOG_LIMIT,
                )
            catalog_cache["bodies"] = await loop.run_in_executor(None, build_catalog, rows)
            catalog_cache["time"] = loop.time()
        return catalog_cache["bodies"]


def supplier_group(category, name, brand, display, fallback, source="", price=None):
    # Use the source title, before the shorter display name drops model details.
    model = shoe_model(name) if category == "Обувь" else None
    if model:
        return (category, brand, "shoe", model.casefold())
    if category == "Обувь" and display.endswith("Footwear / Обувь"):
        return None
    if category == "Шлёпанцы" and not brand:
        return None
    if category == "Обувь" and (not shoe_core(name) or not name_key(category, base_model(name))):
        return None
    kind = card_type(name) or card_type(display)
    core = re.sub(COLOR_RE, " ", name, flags=re.I)
    core = CARD_PATTERN.sub(" ", CARD_BRAND.sub(" ", core))
    core = re.sub(r"\b(?:colou?r(?:way)?|print|pattern|принт|рисунок)\s*#?\s*\d+\b", " ", core, flags=re.I)
    core = re.sub(r"\b(?:ч[её]рн|бел|син|красн|сер)(?:ый|ая|ое|ие|ий|яя)\b", " ", core, flags=re.I)
    words = " ".join(re.findall(r"[a-zа-яё0-9]+", core.casefold()))
    if kind and (kind[0] == category or category in SPECIAL_SECTIONS):
        # Ignore supplier print and stock numbers, retain named models and shoe numbers.
        if category != "Обувь":
            words = re.sub(r"\b(?:sku|art|item|no|code|style|id|#)\s*\d+\b", " ", words)
            words = " ".join(w for w in words.split() if not w.isdigit())
        if category != "Обувь" and (article := re.search(r"\b\d{8}\b", name)):
            return (category, brand, kind[1], words, article[0])
        family = brand or (source, price, display.casefold())
        return (category, family, kind[1], words)
    if name_key(category, words):
        return (category, brand, display, words)
    return (category, brand, display, fallback) if fallback else None


SPECIAL_SECTIONS = ("Шлёпанцы", "Футболки", "Кофты", "Куртки")
SECTION_RULES = [
    ("Куртки", JACKET_RE),
    ("Шлёпанцы", re.compile(r"\b(?:slides?|slippers?|flip[- ]?flops?|шл[её]панц\w*|сланц\w*)\b", re.I)),
    ("Кофты", re.compile(r"\b(?:hoodies?|hooded sweatshirts?|sweatshirts?|crewnecks?|sweaters?|cardigans?|кофт\w*|худи|толстовк\w*|свитшот\w*|свитер\w*|кардиган\w*)\b", re.I)),
    ("Футболки", re.compile(r"\b(?:t[- ]?shirts?|tees?|футболк\w*)\b", re.I)),
]


def storefront_section(row):
    category = row["category"]
    if row["category_manual"]:
        return category
    if is_tracksuit(row):
        return "Верхняя одежда"
    if category not in ("Обувь", "Шлёпанцы", "Аксессуары"):
        label = row["title"] or supplier_label(row["name"])
        if re.search(r"\b(?:vests?|жилет\w*)\b", label, re.I) and not re.search(r"\bjackets?\b", label, re.I):
            return category
        if not card_type(label):
            combined = label + " " + (row["supplier_hint"] or "")
            if (JACKET_MODELS["Moncler"].search(combined) and brand_of(combined) == "Moncler"
                    and not re.search(r"\b(?:vests?|жилет\w*|trailgrip|shoes|sneakers)\b", combined, re.I)):
                return "Куртки"
    if (JACKET_RE.search(row["title"] or "") or JACKET_RE.search(row["name"] or "")
            or (row["source"] == "yupoo" and JACKET_RE.search(supplier_label(row["name"])))
            or (not card_type(row["name"] or "") and JACKET_RE.search(row["supplier_hint"] or ""))):
        return "Куртки"
    if category in SPECIAL_SECTIONS:
        return category
    for label in (row["title"], supplier_label(row["name"]) if row["source"] == "yupoo" else row["name"], row["supplier_hint"]):
        if not label:
            continue
        if re.search(r"\b(?:long[- ]?sleeves?|лонгслив\w*)\b", label, re.I):
            return category
        for section, pattern in SECTION_RULES:
            if pattern.search(label):
                return section
        if card_type(label):
            break
    return category


def gallery_count(item, groups, covers):
    keys = set()
    for urls in groups.values():
        for url in urls:
            if not isinstance(url, str) or url.startswith("/api/img/"):
                continue
            key = photo_key(url.strip())
            if key:
                keys.add(key)
    for pid in item["ids"]:
        if covers.get(pid):
            keys.add(covers[pid])
    return len(keys) or 1


def build_catalog(rows):
    data = []
    for r in rows:
        cp_check = {}
        try:
            cp_check = json.loads(r["color_photos"] or "{}")
        except Exception:
            cp_check = {}
        has_photo = bool((r["photo_url"] and str(r["photo_url"]).startswith("http")) or (r["photo_id"] and r["photo_id"] != DEFAULT_PHOTO_ID) or any(v for arr in cp_check.values() if isinstance(arr, list) for v in arr))
        if not has_photo:
            continue
        r, model, pb = auto_display(r)
        cp = cp_check if isinstance(cp_check, dict) else {}
        supplier = r["source"] == "yupoo" and r["album_id"] != "hoodie_main"
        source_name, hint, desc = supplier_labels(r) if supplier else (r["name"],r["supplier_hint"],r["description"])
        name = model_name(source_name) if supplier else public_name(r["name"])
        name = english_name(name, r["category"], r["id"])
        title = merge_title(r["category"], f"{r['name']} {name}", r["description"] or "")
        if title:
            key = (r["category"], "merge", title)
        elif supplier or (r["category"] == "Обувь" and shoe_model(name)):
            key = variant_key(r["category"], name)
        else:
            key = None
        if r["title"]:
            title, key = r["title"], (r["category"], "title", r["title"].lower())
            if supplier and r["category"] == "Обувь" and not shoe_model(title) and " / " in title:
                key = ("unidentified-shoe", r["id"])
        raw_brand = brand_of(r["title"]) or brand_of(source_name) or brand_of(hint) or brand_of(desc)
        shoe = shoe_model(name) if supplier and r["category"] == "Обувь" else None
        if shoe and not raw_brand:
            raw_brand = brand_of(shoe)
        section = storefront_section(r)
        data.append({
            "brand": raw_brand,
            "_manual": r["title"],
            "_key": key,
            "_title": title,
            "id": r["id"],
            "category": section,
            "name": name,
            "description": (f"Model: {name}" if supplier or re.search(CJK_CYR_RE, r["description"] or "")
                            else f"Model: {name}. {r['description'] or ''}".strip()),
            **pb,
            "sizes": normalize_sizes(section, r["sizes"]),
            "size_type": get_size_type(section),
            "colors": r["colors"],
            "color_photos": cp,
            "photo_url": f"/api/img/{r['id']}",
        })
        if is_tracksuit(r) and not r["title"]:
            display = suit_name(r)
            article = re.search(r"\b\d{8}\b", source_name)
            measures = measurements(desc) or measurements(source_name)
            data[-1].update(_display=display, _title=display,
                            _key=("tracksuit", raw_brand, article[0]) if article and raw_brand else None,
                            description=display + (f" · Замеры: {measures}" if measures else ""))
        elif model and section in ("Обувь", "Шлёпанцы"):
            brand = "On" if model.startswith("On ") else brand_of(model) or raw_brand
            suffix = footwear_suffix(model)
            display = model if brand == "On" else model + " / " + suffix
            measures = measurements(desc) or measurements(source_name)
            data[-1].update(brand=brand, _manual=None, _title=model, _display=display,
                            description=display + (f" · Замеры: {measures}" if measures else ""),
                            _key=("shoe-model", brand, model.casefold()))
        elif supplier and not r["title"]:
            raw = " ".join([source_name, hint, desc])
            display = card_name(raw, r["category"])
            if section == "Куртки":
                brand, display = jacket_info((source_name, hint, desc))
                data[-1].update(brand=brand, _title=display)
            elif shoe:
                display = shoe + " / " + (card_type(raw) or ("", "", "Кроссовки"))[2]
                if raw_brand and raw_brand.lower() not in shoe.lower():
                    display = raw_brand + " " + display
            cover = r["photo_url"] or next((u for arr in cp.values() for u in arr if u), "")
            if r.get("_photo_brand"):
                # A brand alone never identifies a style or justifies grouping.
                data[-1]["_key"] = None
            else:
                data[-1]["_supplier"] = photo_key(cover).split("/")[0].lower() if "photo.yupoo.com/" in cover else "yupoo"
            measures = measurements(r["description"]) or measurements(r["name"])
            data[-1]["_display"] = display
            article = re.search(r"\b\d{8}\b", source_name) if section == "Куртки" else None
            suffix = f" · Артикул {article[0]}" if article else ""
            data[-1]["description"] = display + suffix + (f" · Замеры: {measures}" if measures else "")
    merge_same_names([x for x in data if not x.get("_supplier") and not x["_manual"] and not x.get("_display")])
    for item in data:
        if source := item.pop("_supplier", False):
            item["_key"] = supplier_group(item["category"], item["name"], item["brand"],
                                           item["_display"], item["_key"], source, item["price_mdl"])
        if item["_key"]:
            if item["category"] == "Куртки":
                item["_key"] = (item.get("_display"), item["_key"])
            item["_key"] = (item["category"], item["_key"])
    data = group_variants(data)
    total = sum(len(x["ids"]) for x in data)
    photos = {}
    counts = []
    cover_keys = {r["id"]: photo_key(r["photo_url"]) if r["photo_url"] else
                  ("tg:" + r["photo_id"] if r["photo_id"] and r["photo_id"] != DEFAULT_PHOTO_ID else "")
                  for r in rows}
    for x in data:
        cp = x.pop("color_photos", None) or {}
        cp = {k:v for k,v in cp.items() if v}
        if cp:
            x["colors"] = ",".join(cp)
        x["n"] = len(next(iter(cp.values()), [])) or 1
        counts.append(gallery_count(x, cp, cover_keys))
        photos[x["id"]] = json.dumps(cp)
    payload = json.dumps({"items": data, "total": total}, ensure_ascii=False, separators=(",", ":")).encode()[:-1]
    counts_json = json.dumps(counts, separators=(",", ":")).encode()
    bodies = {
        False: gzip.compress(payload + b',"is_admin":false}', 3, mtime=0),
        True: gzip.compress(payload + b',"is_admin":true,"photo_counts":' + counts_json + b'}', 3, mtime=0),
    }
    bodies["covers"] = {r["id"]: r["photo_url"] for r in rows if r["photo_url"]}
    bodies["auto_covers"] = {r["id"] for r in rows if r["source"] == "yupoo"
                             and not r.get("photos_manual") and r["id"] in photos}
    bodies["photos"] = photos
    return bodies


async def handle_product_api(request):
    bodies = await get_catalog_bodies()
    cp = bodies["photos"].get(int(request.match_info["pid"]), "{}")
    return web.Response(text=cp, content_type="application/json", headers={"Cache-Control":"no-store"})


async def handle_catalog_api(request):
    bodies = await get_catalog_bodies()
    user = verify_init_data(request.headers.get("X-Init-Data", "")) or {}
    admin = bool(is_admin_data({"user_id": user.get("id", 0), "username": user.get("username") or ""}))
    etag = '"%s"' % hashlib.md5(bodies[admin]).hexdigest()
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if request.headers.get("If-None-Match") == etag:
        return web.Response(status=304, headers=headers)
    return web.Response(body=bodies[admin], content_type="application/json",
                        headers={**headers, "Content-Encoding": "gzip"})


async def handle_favorites_api(request):
    uid=request["user"]["id"]
    async with pool.acquire() as con:
        rows=await con.fetch("SELECT product_id FROM favorites WHERE user_id=$1 ORDER BY created_at DESC",uid)
    return web.json_response({"ids":[int(r["product_id"]) for r in rows]})

async def handle_favorites_toggle(request):
    try:data=await request.json()
    except Exception:return web.json_response({"ok":False,"error":"bad json"},status=400)
    uid=request["user"]["id"]; pid=int(data.get("product_id") or 0); enabled=bool(data.get("enabled"))
    if not uid or not pid:return web.json_response({"ok":False,"error":"bad params"},status=400)
    async with pool.acquire() as con:
        exists=await con.fetchval("SELECT 1 FROM products WHERE id=$1 AND active=1",pid)
        if not exists:return web.json_response({"ok":False,"error":"not found"},status=404)
        if enabled:await con.execute("INSERT INTO favorites(user_id,product_id) VALUES($1,$2) ON CONFLICT DO NOTHING",uid,pid)
        else:await con.execute("DELETE FROM favorites WHERE user_id=$1 AND product_id=$2",uid,pid)
    return web.json_response({"ok":True,"enabled":enabled})

async def handle_admin_bulk_products(request):
    try:data=await request.json()
    except Exception:return web.json_response({"ok":False,"error":"bad json"},status=400)
    if not is_admin_data(data):return web.json_response({"ok":False,"error":"forbidden"},status=403)
    ids=[]
    try:ids=list(dict.fromkeys(int(x) for x in (data.get("ids") or []) if int(x)>0))
    except Exception:return web.json_response({"ok":False,"error":"invalid ids"},status=400)
    if not ids or len(ids)>500:return web.json_response({"ok":False,"error":"invalid selection"},status=400)
    action=str(data.get("action") or "")
    async with pool.acquire() as con:
        if action=="delete":
            result=await con.execute("DELETE FROM products WHERE id=ANY($1::bigint[])",ids)
        elif action=="move":
            category=str(data.get("category") or "")
            if category not in CATEGORIES:return web.json_response({"ok":False,"error":"invalid category"},status=400)
            result=await con.execute("UPDATE products SET category=$1,category_manual=TRUE WHERE id=ANY($2::bigint[])",category,ids)
        else:return web.json_response({"ok":False,"error":"invalid action"},status=400)
    try:affected=int(result.split()[-1])
    except Exception:affected=0
    return web.json_response({"ok":True,"affected":affected})

async def handle_my_orders_api(request):
    uid = request["user"]["id"]
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,items,total,status,created_at FROM orders WHERE user_id=$1 ORDER BY id DESC LIMIT 30", uid)
    out = []
    for r in rows:
        pb = price_bundle(r["total"], 0)
        items = json.loads(r["items"])
        for item in items:
            if "price_mdl" not in item:
                item_pb = price_bundle(item.get("price", 0), 0)
                item.update({"price_mdl":item_pb["price_mdl"],"price_usd":item_pb["price_usd"],"price_eur":item_pb["price_eur"]})
        mdl, usd, eur = order_totals(items)
        items = [{k: (public_name(v) if k == "name" else v) for k, v in i.items() if k not in ("link", "yupoo")} for i in items]
        out.append({"id":r["id"],"total":r["total"],"total_mdl":mdl,"total_usd":usd,"total_eur":eur,"status":r["status"],"created_at":r["created_at"],"items":items,"eta":ETA_TEXT})
    return web.json_response(out)


def is_size_chart(body):
    """Conservative test for a bright striped table with repeated text columns."""
    from statistics import median
    try:
        with Image.open(io.BytesIO(body)) as source:
            if source.width * source.height > 4000000:
                return False
            source.draft("RGB", (224,224))
            im = source.convert("RGB").resize((112,112))
    except Exception:
        return False
    gray = im.convert("L")
    if sum(gray.histogram()[214:]) < 0.62 * 112 * 112:
        return False
    rgb = im.tobytes()
    pale = sum(1 for px in zip(rgb[0::3], rgb[1::3], rgb[2::3])
               if min(px)>213 and max(px)-min(px)<16)
    if pale < 0.62 * 112 * 112:
        return False
    grid = gray.tobytes()
    last = stripes = runs = 0
    previous_text = False
    for i in range(0,len(grid),112):
        line = grid[i:i+112]
        level = median(line)
        if level > 218 and sum(abs(n-level)<8 for n in line) >= 88:
            if last and abs(level-last)>9:
                stripes += 1
            last = level
        columns = sum(min(line[j:j+28]) < level-32 for j in range(0,112,28))
        text = level>220 and columns>=3 and sum(x<level-32 for x in line)<=38
        if text and not previous_text:
            runs += 1
        previous_text = text
    return stripes >= 3 and runs >= 3


async def catalog_thumbnail(pid, cover, response):
    bodies = catalog_cache["bodies"] or {}
    if pid not in bodies.get("auto_covers", ()) or bodies["covers"].get(pid) != cover:
        return response
    # Work only on thumbnails already requested for the grid. Do not touch gallery or DB.
    loop = asyncio.get_running_loop()
    if not await loop.run_in_executor(None, is_size_chart, response.body):
        return response
    groups = json.loads(bodies["photos"][pid])
    key = photo_key(cover)
    for group in groups.values():
        if not isinstance(group,list) or not any(isinstance(u,str) and photo_key(u)==key for u in group):
            continue
        candidates = [u for u in group if isinstance(u,str) and photo_key(u)!=key
                      and vision_source(u).startswith("https://photo.yupoo.com/")]
        for url in candidates[:2]:
            try:
                other = await asyncio.wait_for(yupoo_small(vision_source(url)), 2.5)
            except asyncio.TimeoutError:
                break
            if other is not None and not await loop.run_in_executor(None, is_size_chart, other.body):
                return other
        break
    return response


async def handle_img(request):
    pid = int(request.match_info["pid"])
    cached = (catalog_cache["bodies"] or {}).get("covers", {}).get(pid)
    if cached:
        row = {"photo_url": cached}
    else:
        async with pool.acquire() as con:
            row = await con.fetchrow("SELECT photo_id, photo_url FROM products WHERE id=$1", pid)
    if row and row["photo_url"]:
        if request.query.get("w"):
            small = await yupoo_small(row["photo_url"])
            if small is None:
                small = await proxy_image_response(row["photo_url"], 360)
            return await catalog_thumbnail(pid, row["photo_url"], small)
        return await proxy_image_response(row["photo_url"], 800)

    photo_id = row["photo_id"] if row else None
    if not photo_id:
        raise web.HTTPNotFound()
    try:
        if photo_id in img_cache:
            body, ctype = img_cache[photo_id]
        else:
            tg_file = await bot.get_file(photo_id)
            url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}"
            async with ClientSession() as session:
                async with session.get(url) as resp:
                    body = await resp.read()
                    ctype = resp.content_type or "image/jpeg"
                    img_cache[photo_id] = (body, ctype)
        return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
    except Exception:
        raise web.HTTPBadGateway(text="Image unavailable")


async def handle_admin_move_category(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    if not is_admin_data(data):
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    pid = int(data.get("product_id") or 0)
    category = str(data.get("category") or "")
    if not pid or category not in CATEGORIES:
        return web.json_response({"ok": False, "error": "invalid product/category"}, status=400)
    async with pool.acquire() as con:
        result = await con.execute("UPDATE products SET category=$1, category_manual=TRUE WHERE id=$2", category, pid)
    if result.endswith("0"):
        return web.json_response({"ok": False, "error": "product not found"}, status=404)
    return web.json_response({"ok": True, "category": category})


async def handle_admin_delete_product(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    if not is_admin_data(data):
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    pid = int(data.get("product_id") or 0)
    if not pid:
        return web.json_response({"ok": False, "error": "no id"}, status=400)
    async with pool.acquire() as con:
        await con.execute("DELETE FROM products WHERE id=$1", pid)
    return web.json_response({"ok": True})


async def handle_admin_delete_photo(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    if not is_admin_data(data):
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    pid = int(data.get("product_id") or 0)
    color = str(data.get("color") or "")
    idx = int(data.get("index", -1))
    if not pid or not color or idx < 0:
        return web.json_response({"ok": False, "error": "bad params"}, status=400)
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT color_photos FROM products WHERE id=$1", pid)
        if not row or not row["color_photos"]:
            return web.json_response({"ok": False, "error": "not found"}, status=404)
        cp = json.loads(row["color_photos"])
        if color not in cp or idx >= len(cp[color]):
            return web.json_response({"ok": False, "error": "bad index"}, status=400)
        cp[color].pop(idx)
        if not cp[color]:
            del cp[color]
        new_cover = ""
        for arr in cp.values():
            if arr:
                new_cover = arr[0]
                break
        colors_str = ",".join(cp.keys())
        await con.execute(
            "UPDATE products SET color_photos=$1, photo_url=$2, colors=$3, photos_manual=TRUE WHERE id=$4",
            json.dumps(cp, ensure_ascii=False), new_cover, colors_str, pid
        )
    return web.json_response({"ok": True, "color_photos": cp, "photo_url": new_cover, "colors": colors_str})


async def handle_admin_delete_cover(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    if not is_admin_data(data):
        return web.json_response({"ok": False, "error": "forbidden"}, status=403)
    pid = int(data.get("product_id") or 0)
    if not pid:
        return web.json_response({"ok": False, "error": "no id"}, status=400)
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT color_photos, photo_url FROM products WHERE id=$1", pid)
        if not row:
            return web.json_response({"ok": False, "error": "not found"}, status=404)
        cp = json.loads(row["color_photos"]) if row["color_photos"] else {}
        if cp:
            first_color = next(iter(cp.keys()))
            if cp[first_color]:
                cp[first_color].pop(0)
                if not cp[first_color]:
                    del cp[first_color]
        new_cover = ""
        for arr in cp.values():
            if arr:
                new_cover = arr[0]
                break
        colors_str = ",".join(cp.keys())
        await con.execute(
            "UPDATE products SET color_photos=$1, photo_url=$2, colors=$3, photos_manual=TRUE WHERE id=$4",
            json.dumps(cp, ensure_ascii=False), new_cover, colors_str, pid
        )
    return web.json_response({"ok": True})


async def admin_json(request):
    try:
        data = await request.json()
        pid = int(data.get("product_id") or 0)
    except Exception:
        return None, 0
    return (data, pid) if is_admin_data(data) else (None, 0)


def fail(text: str):
    return web.json_response({"ok": False, "error": text}, status=400)


async def handle_admin_add_photo(request):
    data, pid = await admin_json(request)
    if not pid:
        return fail("Нет доступа или товара")
    try:
        body = base64.b64decode(str(data.get("image") or "").split(",", 1)[-1])
    except Exception:
        body = b""
    if not body:
        return fail("Пустой файл")
    uid = request["user"]["id"]
    try:
        msg = await bot.send_photo(uid, InputFile(io.BytesIO(body), filename="photo.jpg"), disable_notification=True)
    except Exception:
        log.exception("add_photo")
        return fail("Не удалось загрузить фото в Telegram")
    url = f"tg:{msg.photo[-1].file_id}"
    try:
        await msg.delete()
    except Exception:
        pass
    if not await append_photos(pid, str(data.get("color") or ""), [url], 20):
        return fail("Фото не добавлено: не больше 20 на цвет")
    return web.json_response({"ok": True, "added": 1})


async def handle_admin_add_album(request):
    data, pid = await admin_json(request)
    if not pid:
        return fail("Нет доступа или товара")
    url = str(data.get("url") or "").strip()
    host = urlparse(url).hostname or ""
    if not host.endswith(".x.yupoo.com") or not re.search(r"/albums/\d+", url):
        return fail("Нужна ссылка на один альбом Yupoo")
    html, _, _ = await fetch_text_parallel(url)
    photos = ordered_album_photos(html)
    if not photos:
        return fail("Сайт не отдал фото, попробуйте позже")
    added = await append_photos(pid, str(data.get("color") or ""), photos, MAX_PHOTOS_PER_COLOR)
    if not added:
        return fail("Новых фото нет или в этом цвете уже 12")
    return web.json_response({"ok": True, "added": added})


async def handle_admin_edit_product(request):
    data, _ = await admin_json(request)
    if data is None:
        return fail("Нет доступа")
    try:
        ids = [int(x) for x in data.get("ids") or []]
        eur = float(str(data.get("price_eur") or 0).replace(",", "."))
    except Exception:
        return fail("Проверьте цену")
    name = re.sub(r"[<>\"'`&]", "", str(data.get("name") or "")).strip()[:120]
    if not ids or not (name or 0 < eur < 100000):
        return fail("Нечего менять")
    async with pool.acquire() as con:
        if name:
            await con.execute("UPDATE products SET title=$1 WHERE id=ANY($2::bigint[])", name, ids)
        if 0 < eur < 100000:
            hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
            rows = await con.fetch(f"SELECT id,name,title,{hint} FROM products WHERE id=ANY($1::bigint[])", ids)
            for suit in (False, True):
                group = [r["id"] for r in rows if is_tracksuit(r) == suit]
                if group:
                    await con.execute("UPDATE products SET fixed_eur=$1 WHERE id=ANY($2::bigint[])",
                                      eur / (RETAIL_FACTOR * (1.30 if suit else 1)), group)
    return web.json_response({"ok": True})


async def _send_file_get_id(chat_id: int, file_bytes: bytes, filename: str, mime: str, caption: str = ""):
    bio = io.BytesIO(file_bytes); bio.name = filename
    if mime.startswith("image/"):
        try:
            msg = await bot.send_photo(chat_id, InputFile(bio, filename=filename), caption=caption)
            return msg, msg.photo[-1].file_id, "photo"
        except Exception:
            bio = io.BytesIO(file_bytes); bio.name = filename
    msg = await bot.send_document(chat_id, InputFile(bio, filename=filename), caption=caption)
    return msg, msg.document.file_id, "document"


async def handle_checkout_api(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)
    user = request["user"]
    uid = user["id"]
    data.update(user_id=uid, username=user.get("username", ""), first_name=user.get("first_name", ""))
    if time.time() - LAST_ORDER.get(uid, 0) < 30:
        return web.json_response({"ok": False, "error": "Подождите 30 секунд и повторите"}, status=429)
    if len(data.get("items") or []) > 30:
        return web.json_response({"ok": False, "error": "Не больше 30 товаров в заказе"}, status=400)
    full_name = str(data.get("full_name") or "").strip()[:150]
    phone = str(data.get("phone") or "").strip()[:30]
    address = str(data.get("address") or "").strip()[:200]
    comment = str(data.get("comment") or "").strip()[:1000]
    receipt_b64 = str(data.get("receipt_base64") or "")
    receipt_mime = str(data.get("receipt_mime") or "image/jpeg")
    receipt_name = str(data.get("receipt_filename") or "receipt.jpg")
    if len(full_name) < 5 or not 8 <= len(re.sub(r"\D","",phone)) <= 15 or len(address) < 3:
        return web.json_response({"ok": False, "error": "Проверьте поля"}, status=400)
    street = str(data.get("street") or "").strip()[:200]
    postcode = str(data.get("postcode") or "").strip()[:20]
    if len(street) < 3 or len(postcode) < 4:
        return web.json_response({"ok": False, "error": "Укажите улицу и индекс"}, status=400)
    if "," in receipt_b64:
        receipt_b64 = receipt_b64.split(",", 1)[1]
    try:
        file_bytes = base64.b64decode(receipt_b64)
    except Exception:
        return web.json_response({"ok": False, "error": "Битый чек"}, status=400)

    LAST_ORDER[uid] = time.time()
    valid_items, total = [], 0
    async with pool.acquire() as con:
        await con.execute("INSERT INTO users(user_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name", uid, data.get("username") or "", data.get("first_name") or "")
        hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
        for it in data.get("items") or []:
            pid = int(it.get("product_id") or 0)
            size, color = (re.sub(r"[<>\"'`&]", "", str(it.get(k, ""))).strip()[:30] for k in ("size", "color"))
            p = await con.fetchrow(f"SELECT id,category_manual,category,name,description,price,price_cny,source,album_id,photo_url,title,fixed_eur,sizes,photo_id,color_photos,photos_manual,{hint} FROM products WHERE id=$1 AND active=1", pid)
            if p and size and color:
                p, model, pb = auto_display(p)
                valid_items.append({"product_id":p["id"],"name":order_item_name(p, (p, model)),"price":pb["price"],"price_mdl":pb["price_mdl"],"price_usd":pb["price_usd"],"price_eur":pb["price_eur"],"size":size,"color":color,"link":product_link(p["id"], color),"yupoo":yupoo_link(p["album_id"], p["photo_url"])})
                total += pb["price"]
    if not valid_items:
        return web.json_response({"ok": False, "error": "Пустая корзина"}, status=400)

    async with pool.acquire() as con:
        found = await con.fetch("SELECT user_id FROM admins UNION SELECT user_id FROM users WHERE lower(username)=$1", ADMIN_USERNAME)
    admin_ids = set(ADMIN_IDS) | {int(x["user_id"]) for x in found} | ({ADMIN_ID} if ADMIN_ID else set())

    receipt_file_id, receipt_type, first_admin = "", "photo", None
    first_msg = None
    for aid in admin_ids:
        try:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(aid, file_bytes, receipt_name, receipt_mime, caption="🧾 Чек нового заказа")
            first_admin, first_msg = aid, msg.message_id
            break
        except Exception:
            log.exception(f"Чек админу {aid}")
    if not receipt_file_id:
        try:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(uid, file_bytes, receipt_name, receipt_mime)
            await bot.delete_message(uid, msg.message_id)
        except Exception:
            log.exception("Ошибка чека")

    async with pool.acquire() as con:
        order_id = await con.fetchval("""
            INSERT INTO orders(user_id,items,total,full_name,phone,address,comment,receipt_file_id,receipt_type,status,created_at,postcode,street)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'Принят',$10,$11,$12) RETURNING id
        """, uid, json.dumps(valid_items, ensure_ascii=False), total, full_name, phone, address, comment, receipt_file_id, receipt_type, datetime.now(MD_TZ).strftime("%Y-%m-%d %H:%M:%S"), postcode, street)
        row = await con.fetchrow(ORDER_SQL, order_id)

    for aid in admin_ids:
        try:
            await send_order_card(aid, row, receipt_msg_id=first_msg if aid == first_admin else None)
        except Exception:
            log.exception(f"Заказ админу {aid}")

    try:
        await send_rich(uid, f"✅ <b>Заказ #{order_id} принят</b>. Срок доставки: <b>{ETA_TEXT}</b>.\n\n" + HELP_TEXT)
    except Exception:
        pass
    return web.json_response({"ok": True, "order_id": order_id})


async def start_web_server():
    app = web.Application(client_max_size=15 * 1024 * 1024, middlewares=[auth_middleware, catalog_reset_middleware])
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/custom_emoji", handle_custom_emoji)
    app.router.add_get("/api/catalog", handle_catalog_api)
    app.router.add_get("/api/product/{pid}", handle_product_api)
    app.router.add_get("/api/favorites", handle_favorites_api)
    app.router.add_post("/api/favorites/toggle", handle_favorites_toggle)
    app.router.add_post("/api/admin/bulk_products", handle_admin_bulk_products)
    app.router.add_get("/api/my_orders", handle_my_orders_api)
    app.router.add_post("/api/checkout", handle_checkout_api)
    app.router.add_get("/api/img/{pid}", handle_img)
    app.router.add_get("/api/gimg", handle_gimg)
    app.router.add_post("/api/admin/move_category", handle_admin_move_category)
    app.router.add_post("/api/admin/delete_product", handle_admin_delete_product)
    app.router.add_post("/api/admin/delete_photo", handle_admin_delete_photo)
    app.router.add_post("/api/admin/delete_cover", handle_admin_delete_cover)
    app.router.add_post("/api/admin/add_photo", handle_admin_add_photo)
    app.router.add_post("/api/admin/add_album", handle_admin_add_album)
    app.router.add_post("/api/admin/edit_product", handle_admin_edit_product)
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


def five_photo_sneaker(row):
    """Count the cover once across all colours of one stored product."""
    if row["category"] not in ("Обувь", "Кроссовки"):
        return False
    if storefront_section(row) not in ("Обувь", "Кроссовки"):
        return False
    label = " ".join(row[k] or "" for k in ("title", "name", "supplier_hint"))
    if re.search(r"\b(?:boots?|loafers?|sandals?|slides?|slippers?|clogs?|mules?|heels?|"
                 r"ugg|crocs|foam\s*runner|cloudrock|ботин\w*|сапог\w*|лофер\w*|сандал\w*|"
                 r"туфл\w*|шл[её]п\w*|тапк\w*|угги|сланц\w*)\b|靴|拖鞋|凉鞋", label, re.I):
        return False
    if row["category"] != "Кроссовки" and not (
        re.search(r"\b(?:sneakers?|trainers?|running shoes?|basketball shoes?|skate shoes?|"
                  r"кросс(?:ов\w*|ы)|кеды|gats?|kayano|pegasus|zoomx)\b|运动鞋|板鞋|跑鞋|篮球鞋", label, re.I)
        or shoe_model(label) or on_card_model(row)
    ):
        return False
    try:
        groups = photo_groups(row)
    except (ValueError, TypeError):
        return False
    images = {photo_key(u.strip()) for urls in groups.values() for u in urls if u.strip()}
    if row["photo_url"]:
        images.add(photo_key(row["photo_url"].strip()))
    if row["photo_id"] and row["photo_id"] != DEFAULT_PHOTO_ID:
        images.add(row["photo_id"])
    images.discard("")
    return len(images) == 5


async def archive_five_photo_sneakers_once():
    # A committed table (even empty) marks completion. Rollback removes it too.
    async with pool.acquire() as con, con.transaction():
        await con.execute("SELECT pg_advisory_xact_lock(20270102, 505)")
        if await con.fetchval("SELECT to_regclass('shop_sneakers_five_once_20270102') IS NOT NULL"):
            return
        await con.execute("CREATE TABLE shop_sneakers_five_once_20270102(pid bigint PRIMARY KEY)")
        hint = "supplier_hint" if await has_supplier_hint(con) else "NULL::text AS supplier_hint"
        ids = []
        async for row in con.cursor(f"""
            SELECT id, name, title, category, category_manual, description, {hint},
                   photo_url, photo_id, color_photos
            FROM products WHERE active=1 AND category IN ('Обувь','Кроссовки')
            ORDER BY id FOR UPDATE
        """, prefetch=250):
            if five_photo_sneaker(row):
                ids.append(row["id"])
        count = await con.fetchval("""
            WITH archived AS (
                UPDATE products SET active=0 WHERE active=1 AND id=ANY($1::bigint[]) RETURNING id
            ), saved AS (
                INSERT INTO shop_sneakers_five_once_20270102(pid) SELECT id FROM archived RETURNING pid
            ) SELECT count(*) FROM saved
        """, ids)
        if count != len(ids):
            raise RuntimeError("Не все выбранные карточки отправлены в архив")
    log.info("Снято с витрины кроссовок с 5 фото: %s", count)


async def main():
    global pool
    if not BOT_TOKEN or not DATABASE_URL:
        raise RuntimeError("Нет BOT_TOKEN или DATABASE_URL")

    runner = await start_web_server()
    asyncio.create_task(fetch_fx_rates())

    pool = await asyncpg.create_pool(
        DATABASE_URL.strip().strip('"').strip("'"),
        min_size=1, max_size=5,
        max_inactive_connection_lifetime=60,
        statement_cache_size=0
    )
    await init_db()
    try:
        await archive_five_photo_sneakers_once()
    except Exception:
        log.exception("Ошибка архивации кроссовок с 5 фото")
    refresh_catalog()
    auto_task = asyncio.create_task(auto_loop())
    await bot.delete_webhook(drop_pending_updates=True)

    full_url = webapp_full_url()
    if full_url.startswith("https://"):
        await setup_menu_button(full_url)

    while True:
        try:
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling()
        except Exception as e:
            log.error(f"Polling error: {e}")
            await asyncio.sleep(5)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        logging.exception(f"Fatal: {e}")
        raise
