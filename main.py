import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from html import escape
from urllib.parse import quote, urlparse, unquote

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
YUPOO_FIXED_CNY = float(os.getenv("YUPOO_FIXED_CNY", "200"))
DEFAULT_PHOTO_ID = os.getenv("DEFAULT_PHOTO_ID", "AgACAgIAAxkBAAIEHWsj9329GUqMdb7OmZrGeQEuf5ZUAAIiLGsbEYAgSScXgeEwGRKpAQADAgADeAADPQQ").strip()

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("shop_bot")
bot = Bot(token=BOT_TOKEN, parse_mode=types.ParseMode.HTML)
dp = Dispatcher(bot, storage=MemoryStorage())

CATEGORIES = ["Куртки", "Кроссовки", "Кофты", "Футболки", "Джинсы", "Аксессуары"]
STATUSES = ["Новый", "В работе", "Отправлен", "Едет в ПВЗ", "Доставлен", "Отменён"]
pool: asyncpg.Pool = None
img_cache: dict = {}
FX = {"CNY": 1.0, "RUB": 11.9, "EUR": 0.128, "USD": 0.138}
FALLBACK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="600"><rect width="600" height="600" fill="#141418"/><text x="300" y="310" text-anchor="middle" fill="#e11d2e" font-family="Arial" font-size="42" font-weight="bold">SHOP</text></svg>"""


def webapp_full_url() -> str:
    if not WEBAPP_URL:
        return ""
    sep = "&" if "?" in WEBAPP_URL else "?"
    return f"{WEBAPP_URL}{sep}v=35"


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
        async with ClientSession() as s:
            async with s.get("https://open.er-api.com/v6/latest/CNY", timeout=10) as r:
                d = (await r.json()).get("rates") or {}
                if d.get("RUB") and d.get("EUR") and d.get("USD"):
                    FX = {"CNY": 1.0, "RUB": float(d["RUB"]), "EUR": float(d["EUR"]), "USD": float(d["USD"])}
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


def normalize_img(u: str) -> str:
    if not u:
        return ""
    u = unquote(str(u).strip().strip('"\''))
    u = u.replace("\\/", "/").replace("\\u002f", "/").replace("\\u002F", "/").replace("&amp;", "&")
    if u.startswith("//"):
        u = "https:" + u
    u = re.sub(r"/(?:small|square|big|thumb)\.(jpg|jpeg|png|webp)(\?.*)?$", r"/medium.\1", u, flags=re.I)
    return u


def expand_sizes(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return "S,M,L,XL,2XL,3XL"
    if "," in s:
        return ",".join(x.strip() for x in s.split(",") if x.strip())
    if "-" in s.lower():
        order = ["xs", "s", "m", "l", "xl", "2xl", "3xl", "4xl", "5xl"]
        norm = lambda x: {"xxl": "2xl", "xxxl": "3xl"}.get(x.strip().lower(), x.strip().lower())
        a, b = re.split(r"-", s.lower(), 1)
        a, b = norm(a), norm(b)
        if a in order and b in order:
            i, j = order.index(a), order.index(b)
            return ",".join(x.upper() for x in order[i:j + 1])
    return s


def parse_price_cny(v) -> float:
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or "").replace(",", "."))
    if m:
        return float(m.group(0))
    return YUPOO_FIXED_CNY


def parse_xlsx(raw_bytes: bytes):
    rows = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as z:
            shared = []
            ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
            if "xl/sharedStrings.xml" in z.namelist():
                root = ET.fromstring(z.read("xl/sharedStrings.xml"))
                for si in root.findall("m:si", ns):
                    shared.append("".join(t.text or "" for t in si.findall(".//m:t", ns)))
            sheets = [n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
            if not sheets:
                return []
            root = ET.fromstring(z.read(sheets[0]))
            for row in root.findall(".//m:row", ns):
                vals = {}
                for c in row.findall("m:c", ns):
                    ref = c.attrib.get("r", "")
                    col = re.sub(r"\d+", "", ref)
                    t = c.attrib.get("t", "")
                    v = c.find("m:v", ns)
                    val = ""
                    if v is not None and v.text:
                        val = shared[int(v.text)] if t == "s" and int(v.text) < len(shared) else v.text
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.findall(".//m:t", ns))
                    vals[col] = val.strip()
                max_col = max([ord(k[0]) - 64 for k in vals.keys()] or [0])
                rows.append([vals.get(chr(64 + i), "") for i in range(1, max_col + 1)])
    except Exception as e:
        log.warning(f"xlsx parse error: {e}")
    return rows


def is_admin(user: types.User) -> bool:
    if ADMIN_ID and user.id == ADMIN_ID:
        return True
    return bool(ADMIN_USERNAME and (user.username or "").lstrip("@").lower() == ADMIN_USERNAME)


def money(amount) -> str:
    return f"{int(amount):,}".replace(",", " ") + " ₽"


def main_kb(user: types.User):
    rows = []
    u = webapp_full_url()
    if u.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🛍 Открыть магазин", web_app=WebAppInfo(url=u))])
    rows.append([InlineKeyboardButton(text="⭐ Отзывы", url=REVIEWS_URL), InlineKeyboardButton(text="🆘 Техподдержка", url=SUPPORT_URL)])
    if is_admin(user):
        rows.append([InlineKeyboardButton(text="📦 Заказы", callback_data="admin_orders"), InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class AddProduct(StatesGroup):
    details = State()
    photo = State()


@dp.message_handler(commands=["start"], state="*")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.finish()
    async with pool.acquire() as con:
        await con.execute("INSERT INTO users(user_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username", message.from_user.id, message.from_user.username or "", message.from_user.first_name or "")
    await message.answer("Добро пожаловать в SHOP.", reply_markup=main_kb(message.from_user))


@dp.message_handler(commands=["id"])
async def cmd_id(message: types.Message):
    await message.answer(f"Ваш ID: <code>{message.from_user.id}</code>")


@dp.message_handler(commands=["cancel"], state="*")
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.finish()
    await message.answer("Отменено.", reply_markup=main_kb(message.from_user))


@dp.message_handler(content_types=types.ContentType.DOCUMENT)
async def admin_import_file(message: types.Message):
    if not is_admin(message.from_user):
        return
    fname = (message.document.file_name or "").lower()
    if not fname.endswith((".xlsx", ".json", ".txt")):
        await message.reply("Кинь .xlsx (таблицу с кофтами), .json или .txt")
        return
    await message.answer("⏳ Читаю таблицу...")
    file = await bot.get_file(message.document.file_id)
    raw_bytes = (await bot.download_file(file.file_path)).read()
    added = 0
    skipped_dup = 0
    seen_urls = set()

    async with pool.acquire() as con:
        existing_ids = {r["album_id"] for r in await con.fetch("SELECT album_id FROM products WHERE album_id IS NOT NULL")}

    if fname.endswith(".xlsx"):
        rows = parse_xlsx(raw_bytes)
        for row in rows[1:]:
            if not row or not any(row):
                continue
            photo_cell = row[0] if len(row) > 0 else ""
            sizes_cell = row[1] if len(row) > 1 else ""
            colors_cell = row[2] if len(row) > 2 else ""
            price_cell = row[3] if len(row) > 3 else ""
            cat_cell = row[4] if len(row) > 4 else ""

            # Разбиваем склеенные URL без пробелов
            urls = [u.strip() for u in re.split(r"(?=https?://)", str(photo_cell)) if u.strip().startswith("http")]
            urls = [normalize_img(u) for u in urls]
            urls = [u for u in urls if u.startswith("http")]
            if not urls:
                continue

            color = (colors_cell or "Чёрный").strip()
            category = cat_cell if cat_cell in CATEGORIES else "Кофты"
            sizes = expand_sizes(sizes_cell)
            cny = parse_price_cny(price_cell)
            rub = int(round(cny * FX["RUB"]))

            idx_color = 1
            for img_url in urls:
                if img_url in seen_urls:
                    skipped_dup += 1
                    continue
                seen_urls.add(img_url)
                key = "xlsx:" + hashlib.md5(img_url.encode()).hexdigest()
                if key in existing_ids:
                    skipped_dup += 1
                    continue
                name = f"Кофта ({color})" if len(urls) == 1 else f"Кофта ({color}) #{idx_color}"
                idx_color += 1
                try:
                    async with pool.acquire() as con:
                        await con.execute(
                            """INSERT INTO products(category,name,description,price,price_cny,photo_url,sizes,colors,source,album_id)
                               VALUES($1,$2,$3,$4,$5,$6,$7,$8,'yupoo',$9)
                               ON CONFLICT (album_id) DO NOTHING""",
                            category, name[:250], "", rub, cny, img_url, sizes, color, key
                        )
                    added += 1
                except Exception as e:
                    log.warning(f"xlsx insert: {e}")

    await message.answer(f"✅ Готово. Добавлено товаров: <b>{added}</b>, пропущено дублей: <b>{skipped_dup}</b> (цена: {YUPOO_FIXED_CNY:g}¥)")


@dp.callback_query_handler(lambda c: c.data == "admin_add")
async def cb_admin_add(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        return
    await state.set_state(AddProduct.details)
    await call.answer()
    await call.message.answer("Отправь: <code>Категория | Название | Описание | Цена ₽ | Размеры | Цвета</code> или просто скинь .xlsx с товарами.")


@dp.message_handler(state=AddProduct.details)
async def step_add_details(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    parts = [x.strip() for x in (message.text or "").split("|")]
    if len(parts) != 6:
        await message.answer("Нужно 6 полей через | или скинь файл .xlsx.")
        return
    category, name, desc, price, sizes, colors = parts
    await state.update_data(category=category, name=name, description=desc, price=int(price), sizes=sizes, colors=colors)
    await state.set_state(AddProduct.photo)
    await message.answer("Отправь фото или /skipphoto.")


@dp.message_handler(commands=["skipphoto"], state=AddProduct.photo)
async def step_skip_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, None)


@dp.message_handler(state=AddProduct.photo, content_types=types.ContentType.PHOTO)
async def step_product_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, message.photo[-1].file_id)


async def save_new_product(message: types.Message, state: FSMContext, photo_id):
    d = await state.get_data()
    cny = round(d["price"] / FX["RUB"], 1)
    async with pool.acquire() as con:
        pid = await con.fetchval("INSERT INTO products(category,name,description,price,price_cny,photo_id,sizes,colors,source) VALUES($1,$2,$3,$4,$5,$6,$7,$8,'local') RETURNING id", d["category"], d["name"], d["description"], d["price"], cny, photo_id, d["sizes"], d["colors"])
    await state.finish()
    await message.answer(f"✅ Товар добавлен (ID: {pid})")


# ==================== MINI APP ====================
MINI_APP_HTML = r"""<!DOCTYPE html><html lang="ru"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"><title>SHOP</title><script src="https://telegram.org/js/telegram-web-app.js"></script><style>
:root{--bg:#0b0b0e;--surface:#141418;--surface-2:#1c1c22;--border:#272730;--text:#f5f5f7;--muted:#8e8e98;--red:#e11d2e}*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}body{background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding-bottom:30px}.top{position:sticky;top:0;z-index:30;background:rgba(11,11,14,.94);backdrop-filter:blur(14px);border-bottom:1px solid var(--border);padding:10px 14px;display:flex;align-items:center;justify-content:space-between;height:56px}.brand{font-weight:800;letter-spacing:2px;font-size:17px}.brand span{color:var(--red)}.cart-btn{background:var(--red);border:none;color:#fff;font-weight:700;padding:8px 12px;border-radius:10px;font-size:13px;cursor:pointer}.cart-count{background:#000;color:#fff;font-size:11px;font-weight:800;min-width:19px;height:19px;border-radius:999px;display:inline-flex;align-items:center;justify-content:center;padding:0 5px}.view{display:none;padding:14px 14px 30px;max-width:720px;margin:0 auto}.view.active{display:block}.cats{display:flex;gap:8px;overflow-x:auto;padding:2px 0 12px}.cat-pill{white-space:nowrap;background:var(--surface);color:var(--muted);border:1px solid var(--border);padding:8px 14px;border-radius:999px;font-size:13px;font-weight:600;cursor:pointer}.cat-pill.active{background:var(--red);color:#fff;border-color:var(--red)}.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.card{background:var(--surface);border:1px solid var(--border);border-radius:16px;overflow:hidden;display:flex;flex-direction:column;cursor:pointer}.card-img-wrap{position:relative;width:100%;aspect-ratio:1/1.08;background:#17171c;overflow:hidden}.card-img{width:100%;height:100%;object-fit:cover;display:block}.card-cat{position:absolute;left:8px;top:8px;background:rgba(0,0,0,.68);color:#ddd;font-size:10px;font-weight:700;text-transform:uppercase;padding:4px 7px;border-radius:6px}.card-body{padding:10px 11px 12px;display:flex;flex-direction:column;gap:6px;flex:1}.card-title{font-size:13.5px;font-weight:650;line-height:1.3}.card-price{font-size:14.5px;font-weight:800}.card-alt{font-size:11px;color:var(--muted);margin-top:2px}.sheet-bg{position:fixed;inset:0;background:rgba(0,0,0,.78);display:none;align-items:flex-end;z-index:60}.sheet-bg.open{display:flex}.sheet{background:var(--surface);width:100%;max-width:720px;margin:0 auto;max-height:92vh;overflow-y:auto;border-radius:22px 22px 0 0;padding:14px 16px 22px;display:flex;flex-direction:column;gap:13px}.sheet-img{width:100%;height:240px;object-fit:cover;border-radius:14px;background:#1b1b20}.sheet-title{font-size:19px;font-weight:750}.price-grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}.price-box{background:var(--surface-2);border:1px solid var(--border);border-radius:10px;padding:8px;font-size:13px;font-weight:700;text-align:center}.price-box small{display:block;font-size:10px;color:var(--muted)}.label{font-size:11.5px;font-weight:700;color:var(--muted);text-transform:uppercase;margin-bottom:7px}.chips{display:flex;flex-wrap:wrap;gap:8px}.chip{padding:8px 14px;border-radius:10px;border:1px solid var(--border);background:var(--surface-2);color:var(--text);font-size:13.5px;font-weight:600;cursor:pointer}.chip.active{background:var(--red);border-color:var(--red);color:#fff}.btn-primary{width:100%;padding:14px;border-radius:13px;border:none;background:var(--red);color:#fff;font-size:15px;font-weight:750;cursor:pointer}.btn-ghost{background:var(--surface-2);border:1px solid var(--border);color:var(--text);padding:10px 13px;border-radius:11px;font-weight:600;font-size:13px;cursor:pointer}.view-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px}.view-title{font-size:20px;font-weight:800}.cart-row{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:10px;display:flex;gap:11px;align-items:center;margin-bottom:10px}.cart-thumb{width:66px;height:74px;border-radius:10px;object-fit:cover;background:#1b1b20}.cart-mid{flex:1;min-width:0}.cart-name{font-size:14px;font-weight:650}.cart-meta{font-size:12px;color:var(--muted)}.summary-card{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:14px;margin:14px 0}.summary-total{display:flex;justify-content:space-between;font-size:17px;font-weight:800;padding-top:9px;border-top:1px solid var(--border)}.empty{text-align:center;color:var(--muted);padding:40px 20px;font-size:14px}.load-more{display:block;width:100%;margin:14px auto 0;padding:12px;border-radius:12px;border:1px solid var(--border);background:var(--surface);color:var(--text);font-weight:650;cursor:pointer}
</style></head><body>
<header class="top"><div class="brand">SHO<span>P</span></div><button class="cart-btn" onclick="showView('cartView')">🛒 <span class="cart-count" id="cartCount">0</span></button></header>
<div id="catalogView" class="view active"><div class="cats" id="catsBar"></div><div class="grid" id="productsGrid"></div><button class="load-more" id="loadMoreBtn" onclick="loadMore()" style="display:none;">Показать ещё</button></div>
<div id="cartView" class="view"><div class="view-head"><div class="view-title">Корзина</div><button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button></div><div id="cartList"></div><div class="summary-card" id="cartSummary" style="display:none;"><div class="summary-total"><span>Итого</span><span id="cartTotal">0 ₽</span></div></div><button class="btn-primary" id="toCheckoutBtn" onclick="showView('checkoutView')" style="display:none;">Оформить</button></div>
<div id="checkoutView" class="view"><div class="view-head"><div class="view-title">Оформление</div><button class="btn-ghost" onclick="showView('cartView')">← Назад</button></div><div class="summary-card"><div id="checkoutItems"></div><div class="summary-total"><span>К оплате</span><span id="checkoutTotal">0 ₽</span></div></div><button class="btn-primary" onclick="submitOrder(this)">Подтвердить заказ</button></div>
<div class="sheet-bg" id="modalBg" onclick="if(event.target===this)closeModal()"><div class="sheet"><img id="mImg" class="sheet-img"><div class="sheet-title" id="mName"></div><div class="price-grid"><div class="price-box"><small>Юани</small><span id="pCny"></span></div><div class="price-box"><small>Рубли</small><span id="pRub"></span></div></div><div><div class="label">Размер</div><div class="chips" id="mSizes"></div></div><div><div class="label">Цвет</div><div class="chips" id="mColors"></div></div><button class="btn-primary" onclick="addToCart()">Добавить в корзину</button></div></div>
<script>
const tg=window.Telegram.WebApp;tg.ready();tg.expand();
let products=[],cart=JSON.parse(localStorage.getItem("shop_cart_v3")||"[]"),activeCat="Все",currentProduct=null,selectedSize=null,selectedColor=null,visibleCount=60;
function fmt(n){return Number(n).toLocaleString("ru-RU")+" ₽"}
function saveCart(){localStorage.setItem("shop_cart_v3",JSON.stringify(cart));document.getElementById("cartCount").textContent=cart.length}
function showView(id){["catalogView","cartView","checkoutView"].forEach(v=>document.getElementById(v).classList.toggle("active",v===id));if(id==="cartView")renderCart();if(id==="checkoutView")renderCheckout();window.scrollTo(0,0)}
async function loadCatalog(){const r=await fetch("/api/catalog?v="+Date.now());products=await r.json();visibleCount=60;renderCats();renderGrid();saveCart()}
function renderCats(){const cats=["Все",...new Set(products.map(p=>p.category))];document.getElementById("catsBar").innerHTML=cats.map(c=>`<button class="cat-pill ${c===activeCat?'active':''}" onclick="activeCat='${c}';visibleCount=60;renderCats();renderGrid()">${c}</button>`).join("")}
function renderGrid(){const g=document.getElementById("productsGrid");const list=activeCat==="Все"?products:products.filter(p=>p.category===activeCat);if(!list.length){g.innerHTML='<div class="empty" style="grid-column:1/-1;">Пусто</div>';return}const shown=list.slice(0,visibleCount);g.innerHTML=shown.map(p=>`<div class="card" onclick="openProduct(${p.id})"><div class="card-img-wrap"><img class="card-img" src="${p.photo_url}" loading="lazy"><div class="card-cat">${p.category}</div></div><div class="card-body"><div class="card-title">${p.name}</div><div><div class="card-price">¥${p.price_cny} · ${fmt(p.price_rub)}</div><div class="card-alt">€${p.price_eur} · $${p.price_usd}</div></div></div></div>`).join("");document.getElementById("loadMoreBtn").style.display=list.length>visibleCount?"block":"none"}
function loadMore(){visibleCount+=60;renderGrid()}
function openProduct(id){const p=products.find(x=>x.id===id);if(!p)return;currentProduct=p;selectedSize=null;selectedColor=null;document.getElementById("mImg").src=p.photo_url;document.getElementById("mName").textContent=p.name;document.getElementById("pCny").textContent="¥ "+p.price_cny;document.getElementById("pRub").textContent=fmt(p.price_rub);const sizes=(p.sizes||"S,M,L,XL").split(",").map(s=>s.trim()).filter(Boolean);const colors=(p.colors||"Чёрный").split(",").map(s=>s.trim()).filter(Boolean);document.getElementById("mSizes").innerHTML=sizes.map(s=>`<button class="chip" onclick="selectedSize='${s}';this.parentNode.querySelectorAll('.chip').forEach(b=>b.classList.remove('active'));this.classList.add('active')">${s}</button>`).join("");document.getElementById("mColors").innerHTML=colors.map(c=>`<button class="chip" onclick="selectedColor='${c}';this.parentNode.querySelectorAll('.chip').forEach(b=>b.classList.remove('active'));this.classList.add('active')">${c}</button>`).join("");document.getElementById("modalBg").classList.add("open")}
function closeModal(){document.getElementById("modalBg").classList.remove("open")}
function addToCart(){if(!currentProduct)return;if(!selectedSize||!selectedColor){tg.showAlert("Выбери размер и цвет");return}cart.push({product_id:currentProduct.id,name:currentProduct.name,price:currentProduct.price,photo_url:currentProduct.photo_url,size:selectedSize,color:selectedColor});saveCart();closeModal()}
function renderCart(){const box=document.getElementById("cartList");if(!cart.length){box.innerHTML='<div class="empty">Корзина пуста</div>';document.getElementById("cartSummary").style.display="none";document.getElementById("toCheckoutBtn").style.display="none";return}box.innerHTML=cart.map((it,i)=>`<div class="cart-row"><img class="cart-thumb" src="${it.photo_url}"><div class="cart-mid"><div class="cart-name">${it.name}</div><div class="cart-meta">${it.size} · ${it.color}</div></div><button class="btn-ghost" onclick="cart.splice(${i},1);saveCart();renderCart()">✕</button></div>`).join("");document.getElementById("cartTotal").textContent=fmt(cart.reduce((s,x)=>s+x.price,0));document.getElementById("cartSummary").style.display="block";document.getElementById("toCheckoutBtn").style.display="block"}
function renderCheckout(){document.getElementById("checkoutItems").innerHTML=cart.map(x=>`<div>${x.name} (${x.size}, ${x.color}) — ${fmt(x.price)}</div>`).join("");document.getElementById("checkoutTotal").textContent=fmt(cart.reduce((s,x)=>s+x.price,0))}
async function submitOrder(btn){const u=tg.initDataUnsafe?.user;if(!u||!cart.length){tg.showAlert("Нет товаров или открой из бота");return}btn.disabled=true;const res=await fetch("/api/checkout",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({user_id:u.id,username:u.username||"",first_name:u.first_name||"",items:cart.map(x=>({product_id:x.product_id,size:x.size,color:x.color}))})});const d=await res.json();btn.disabled=false;if(d.ok){cart=[];saveCart();showView("catalogView");tg.showAlert("Заказ #"+d.order_id+" принят")}else tg.showAlert("Ошибка: "+(d.error||res.status))}
loadCatalog();
</script></body></html>"""


async def handle_index(request):
    return web.Response(text=MINI_APP_HTML, content_type="text/html", headers={"Cache-Control": "no-store"})


async def handle_catalog_api(request):
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,category,name,description,price,price_cny,sizes,colors,source FROM products WHERE active=1 ORDER BY id DESC")
    data = []
    for r in rows:
        pb = price_bundle(r["price"], r["price_cny"] or 0)
        data.append({"id": r["id"], "category": r["category"], "name": r["name"], "description": r["description"], **pb, "sizes": r["sizes"], "colors": r["colors"], "photo_url": f"/api/img/{r['id']}"})
    return web.json_response(data)


async def handle_img(request):
    pid = int(request.match_info["pid"])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT photo_id, photo_url FROM products WHERE id=$1", pid)
    if row and row["photo_url"]:
        img_url = normalize_img(row["photo_url"])
        for proxied in (
            f"https://images.weserv.nl/?url={quote(img_url.replace('https://','').replace('http://',''))}&w=600",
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
    return web.Response(text=FALLBACK_SVG, content_type="image/svg+xml")


async def handle_checkout_api(request):
    data = await request.json()
    uid = int(data.get("user_id") or 0)
    if not uid:
        return web.json_response({"ok": False, "error": "no user"}, status=400)
    valid_items, total = [], 0
    async with pool.acquire() as con:
        for it in data.get("items") or []:
            p = await con.fetchrow("SELECT id,name,price FROM products WHERE id=$1 AND active=1", int(it.get("product_id") or 0))
            if p:
                valid_items.append({"product_id": p["id"], "name": p["name"], "price": p["price"], "size": it.get("size") or "M", "color": it.get("color") or "Чёрный"})
                total += p["price"]
        if not valid_items:
            return web.json_response({"ok": False, "error": "Пустая корзина"}, status=400)
        oid = await con.fetchval("INSERT INTO orders(user_id,items,total,full_name,phone,address,comment,receipt_file_id,receipt_type,status,created_at) VALUES($1,$2,$3,'Покупатель','','','','','photo','Новый',$4) RETURNING id", uid, json.dumps(valid_items, ensure_ascii=False), total, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, f"📦 <b>Новый заказ #{oid}</b>\nСумма: {money(total)}")
        except Exception:
            pass
    return web.json_response({"ok": True, "order_id": oid})


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", lambda r: web.Response(text="ok"))
    app.router.add_get("/api/catalog", handle_catalog_api)
    app.router.add_get("/api/img/{pid}", handle_img)
    app.router.add_post("/api/checkout", handle_checkout_api)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    return runner


async def main():
    global pool
    await fetch_fx_rates()
    pool = await asyncpg.create_pool(DATABASE_URL.strip().strip('"').strip("'"), min_size=1, max_size=5, statement_cache_size=0)
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    runner = await start_web_server()
    u = webapp_full_url()
    if u.startswith("https://"):
        try:
            await bot.set_chat_menu_button(menu_button=types.MenuButtonWebApp(text="🛍 Магазин", web_app=WebAppInfo(url=u)))
        except Exception:
            pass
    while True:
        try:
            await bot.delete_webhook(drop_pending_updates=True)
            await dp.start_polling()
        except Exception as e:
            log.error(f"Polling error: {e}")
            await asyncio.sleep(6)


if __name__ == "__main__":
    asyncio.run(main())
