import asyncio
import base64
import io
import json
import logging
import os
import re
from datetime import datetime
from html import escape

import asyncpg
from aiohttp import web, ClientSession
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo, InputFile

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
<text x="300" y="460" text-anchor="middle" fill="#8d8d98" font-family="Arial" font-size="22" letter-spacing="5">CATALOG</text>
</svg>"""


def webapp_full_url() -> str:
    if not WEBAPP_URL:
        return ""
    sep = "&" if "?" in WEBAPP_URL else "?"
    return f"{WEBAPP_URL}{sep}v=16"


async def init_db():
    async with pool.acquire() as con:
        await con.execute("""
        CREATE TABLE IF NOT EXISTS users(
            user_id BIGINT PRIMARY KEY,
            username TEXT,
            first_name TEXT
        );
        CREATE TABLE IF NOT EXISTS products(
            id BIGSERIAL PRIMARY KEY,
            category TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            price INTEGER NOT NULL,
            photo_id TEXT,
            sizes TEXT NOT NULL,
            colors TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS cart_items(
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            product_id BIGINT NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            size TEXT NOT NULL,
            color TEXT NOT NULL,
            selected INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS orders(
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(user_id),
            items TEXT NOT NULL,
            total INTEGER NOT NULL,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            address TEXT NOT NULL,
            comment TEXT,
            receipt_file_id TEXT NOT NULL,
            receipt_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Новый',
            created_at TEXT NOT NULL
        );
        """)
        existing = {r["name"] for r in await con.fetch("SELECT name FROM products")}
        added = 0
        for item in DEMO_PRODUCTS:
            if item[1] not in existing:
                await con.execute(
                    "INSERT INTO products(category,name,description,price,sizes,colors) VALUES($1,$2,$3,$4,$5,$6)",
                    *item
                )
                added += 1
        log.info(f"База готова. Добавлено новых товаров: {added}")


async def save_user(user: types.User):
    async with pool.acquire() as con:
        await con.execute("""
            INSERT INTO users(user_id, username, first_name) VALUES($1,$2,$3)
            ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name
        """, user.id, user.username or "", user.first_name or "")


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
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_status_kb(order_id: int, current_status: str):
    btns = []
    for i, s in enumerate(STATUSES):
        prefix = "● " if s == current_status else ""
        btns.append(InlineKeyboardButton(text=f"{prefix}{s}", callback_data=f"status:{order_id}:{i}"))
    rows = [btns[i:i + 2] for i in range(0, len(btns), 2)]
    rows.append([InlineKeyboardButton(text="🔄 Обновить карточку", callback_data=f"order:{order_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_order_text(row, items, for_admin=True):
    lines = [
        f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}"
        for x in items
    ]
    text = (
        f"📦 <b>Заказ #{row['id']}</b>\n"
        f"Дата: {row['created_at']}\n"
        f"Статус: <b>{escape(row['status'])}</b>\n"
        f"ФИО: {escape(row['full_name'])}\n"
        f"Телефон: {escape(row['phone'])}\n"
        f"Адрес: {escape(row['address'])}\n"
        f"Комментарий: {escape(row['comment'] or '—')}\n"
        f"Срок доставки: {ETA_TEXT}\n\n"
        + "\n".join(lines) +
        f"\n\n<b>Итого: {money(row['total'])}</b>"
    )
    return text


class AddProduct(StatesGroup):
    details = State()
    photo = State()


class AdminFindOrder(StatesGroup):
    order_id = State()


@dp.message_handler(commands=["start"], state="*")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.finish()
    await save_user(message.from_user)
    text = "Добро пожаловать в SHOP.\n"
    if WEBAPP_URL.startswith("https://"):
        text += "Каталог, корзина, оформление и отслеживание заказов — в приложении по кнопке ниже."
    await message.answer(text, reply_markup=main_kb(message.from_user))


@dp.message_handler(commands=["id"])
async def cmd_id(message: types.Message):
    await message.answer(
        f"Ваш ID: <code>{message.from_user.id}</code>\n"
        f"Username: @{message.from_user.username or 'нет'}"
    )


@dp.message_handler(commands=["cancel"], state="*")
async def cmd_cancel(message: types.Message, state: FSMContext):
    await state.finish()
    await message.answer("Действие отменено.", reply_markup=main_kb(message.from_user))


@dp.callback_query_handler(lambda c: c.data == "home", state="*")
async def cb_home(call: types.CallbackQuery, state: FSMContext):
    await state.finish()
    await call.answer()
    await call.message.answer("Меню:", reply_markup=main_kb(call.from_user))


# ==================== АДМИНКА ====================

async def send_admin_orders_menu(message: types.Message):
    async with pool.acquire() as con:
        rows = await con.fetch(
            "SELECT id,total,status,full_name FROM orders ORDER BY id DESC LIMIT 8"
        )
    if not rows:
        await message.answer("Заказов пока нет.")
        return
    btns = []
    for r in rows:
        btns.append([InlineKeyboardButton(
            text=f"#{r['id']} · {money(r['total'])} · {r['status']} — {r['full_name'][:18]}",
            callback_data=f"order:{r['id']}"
        )])
    btns.append([InlineKeyboardButton(text="🔎 Ввести номер заказа", callback_data="admin_find_order")])
    btns.append([InlineKeyboardButton(text="🔄 Обновить список", callback_data="admin_orders")])
    await message.answer(
        "📦 <b>Последние заказы</b>\nНажмите на заказ, чтобы открыть карточку и сменить статус:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=btns)
    )


@dp.message_handler(commands=["orders"])
async def cmd_orders(message: types.Message):
    if not is_admin(message.from_user):
        return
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
        await call.answer("Нет доступа.", show_alert=True)
        return
    await state.set_state(AdminFindOrder.order_id)
    await call.answer()
    await call.message.answer("Введите номер заказа, который хотите открыть (например: 12):")


@dp.message_handler(state=AdminFindOrder.order_id)
async def step_find_order(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    text = (message.text or "").strip().lstrip("#")
    if not text.isdigit():
        await message.answer("Нужно число. Введите номер заказа или /cancel")
        return
    oid = int(text)
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    if not row:
        await message.answer(f"Заказ #{oid} не найден. Введите другой номер или /cancel")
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
            log.warning("Не удалось отправить карточку с чеком, отправляю текстом")
    await bot.send_message(chat_id, text, reply_markup=kb)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("order:"))
async def cb_order_detail(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    oid = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    await call.answer()
    if not row:
        await call.message.answer("Заказ не найден.")
        return
    await send_order_card(call.from_user.id, row)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("status:"))
async def cb_change_status(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    _, oid_txt, idx_txt = call.data.split(":")
    oid, idx = int(oid_txt), int(idx_txt)
    if not 0 <= idx < len(STATUSES):
        await call.answer("Неизвестный статус.", show_alert=True)
        return
    status = STATUSES[idx]
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
        if not row:
            await call.answer("Заказ не найден.", show_alert=True)
            return
        await con.execute("UPDATE orders SET status=$1 WHERE id=$2", status, oid)
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    await call.answer(f"Статус: {status}")
    items = json.loads(row["items"])
    text = format_order_text(row, items)
    kb = order_status_kb(oid, status)
    try:
        if call.message.caption is not None:
            await call.message.edit_caption(caption=text, reply_markup=kb)
        else:
            await call.message.edit_text(text, reply_markup=kb)
    except Exception:
        pass
    try:
        await bot.send_message(
            row["user_id"],
            f"🔔 Заказ #{oid}: статус изменён на <b>{status}</b>.\n"
            f"Отследить можно в приложении → «Мои заказы»."
        )
    except Exception:
        pass


@dp.callback_query_handler(lambda c: c.data == "admin_add")
async def cb_admin_add(call: types.CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    await state.set_state(AddProduct.details)
    await call.answer()
    await call.message.answer(
        "Отправьте товар одной строкой:\n"
        "<code>Категория | Название | Описание | Цена | Размеры | Цвета</code>\n\n"
        "Пример:\n<code>Футболки | Basic Tee | Хлопок 100% | 1990 | S,M,L,XL | Белый,Чёрный</code>"
    )


@dp.message_handler(commands=["addproduct"])
async def cmd_addproduct(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        return
    await state.set_state(AddProduct.details)
    await message.answer("Категория | Название | Описание | Цена | Размеры | Цвета")


@dp.message_handler(state=AddProduct.details)
async def step_add_details(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user):
        await state.finish()
        return
    parts = [x.strip() for x in (message.text or "").split("|")]
    if len(parts) != 6:
        await message.answer("Нужно ровно 6 полей через |. Повторите.")
        return
    category, name, desc, price, sizes, colors = parts
    if category not in CATEGORIES or not price.isdigit() or int(price) <= 0:
        await message.answer("Проверьте категорию и цену.")
        return
    await state.update_data(category=category, name=name, description=desc, price=int(price), sizes=sizes, colors=colors)
    await state.set_state(AddProduct.photo)
    await message.answer("Отправьте фото товара или команду /skipphoto.")


@dp.message_handler(commands=["skipphoto"], state=AddProduct.photo)
async def step_skip_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, None)


@dp.message_handler(state=AddProduct.photo, content_types=types.ContentType.PHOTO)
async def step_product_photo(message: types.Message, state: FSMContext):
    await save_new_product(message, state, message.photo[-1].file_id)


async def save_new_product(message: types.Message, state: FSMContext, photo_id):
    data = await state.get_data()
    async with pool.acquire() as con:
        pid = await con.fetchval(
            "INSERT INTO products(category,name,description,price,photo_id,sizes,colors) VALUES($1,$2,$3,$4,$5,$6,$7) RETURNING id",
            data["category"], data["name"], data["description"], data["price"], photo_id, data["sizes"], data["colors"]
        )
    await state.finish()
    await message.answer(f"✅ Товар добавлен (ID: {pid})\n{escape(data['name'])} — {money(data['price'])}")


@dp.message_handler(state=AddProduct.photo, content_types=types.ContentType.ANY)
async def step_wrong_photo(message: types.Message):
    await message.answer("Отправьте фото или /skipphoto.")


# ==================== MINI APP HTML ====================

MINI_APP_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>SHOP</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root {
    --bg: #0b0b0e;
    --surface: #141418;
    --surface-2: #1c1c22;
    --border: #272730;
    --text: #f5f5f7;
    --muted: #8e8e98;
    --red: #e11d2e;
    --red-soft: rgba(225, 29, 46, 0.14);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; -webkit-tap-highlight-color: transparent; }
  body {
    background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    padding-bottom: 30px; min-height: 100vh;
  }
  button, input, textarea { font-family: inherit; }

  .top {
    position: sticky; top: 0; z-index: 30;
    background: rgba(11,11,14,0.94); backdrop-filter: blur(14px);
    border-bottom: 1px solid var(--border);
    padding: 10px 14px; display: flex; align-items: center; justify-content: space-between; gap: 10px;
    height: 56px;
  }
  .top-left { display: flex; align-items: center; gap: 12px; }
  .burger {
    width: 38px; height: 38px; border-radius: 10px; border: 1px solid var(--border);
    background: var(--surface); display: flex; flex-direction: column;
    align-items: center; justify-content: center; gap: 4px; cursor: pointer;
  }
  .burger span { display: block; width: 17px; height: 2px; border-radius: 2px; background: #e6e6eb; }
  .brand { font-weight: 800; letter-spacing: 2px; font-size: 17px; }
  .brand span { color: var(--red); }

  .cart-btn {
    background: var(--red); border: none; color: #fff; font-weight: 700;
    padding: 8px 12px; border-radius: 10px; font-size: 13px; cursor: pointer;
    display: flex; align-items: center; gap: 7px;
  }
  .cart-count {
    background: #000; color: #fff; font-size: 11px; font-weight: 800;
    min-width: 19px; height: 19px; border-radius: 999px;
    display: inline-flex; align-items: center; justify-content: center; padding: 0 5px;
  }

  .drawer-overlay {
    position: fixed; inset: 0; background: rgba(0,0,0,0.65); z-index: 70;
    opacity: 0; pointer-events: none; transition: opacity .2s ease;
  }
  .drawer-overlay.open { opacity: 1; pointer-events: auto; }
  .drawer {
    position: fixed; top: 0; left: 0; bottom: 0; width: 80%; max-width: 320px;
    background: #121216; border-right: 1px solid var(--border); z-index: 80;
    transform: translateX(-100%); transition: transform .22s ease;
    display: flex; flex-direction: column;
  }
  .drawer.open { transform: translateX(0); }
  .drawer-head {
    padding: 18px 16px 14px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
  }
  .drawer-brand { font-weight: 800; letter-spacing: 1.8px; font-size: 17px; }
  .drawer-brand span { color: var(--red); }
  .drawer-close {
    background: var(--surface-2); border: 1px solid var(--border); color: var(--muted);
    width: 30px; height: 30px; border-radius: 8px; cursor: pointer; font-size: 15px;
  }
  .drawer-menu { padding: 10px; display: flex; flex-direction: column; gap: 4px; }
  .drawer-item {
    display: flex; align-items: center; gap: 12px; width: 100%;
    background: transparent; border: none; color: var(--text);
    padding: 12px 12px; border-radius: 11px; font-size: 14.5px; font-weight: 600;
    text-align: left; cursor: pointer;
  }
  .drawer-item:active, .drawer-item:hover { background: var(--surface-2); }
  .drawer-item svg { width: 19px; height: 19px; flex-shrink: 0; stroke: #c9c9d2; }
  .drawer-badge {
    margin-left: auto; background: var(--red); color: #fff; font-size: 11px; font-weight: 800;
    padding: 2px 7px; border-radius: 99px;
  }
  .drawer-foot {
    margin-top: auto; padding: 14px 16px; border-top: 1px solid var(--border);
    color: #55555f; font-size: 11.5px;
  }

  .view { display: none; padding: 14px 14px 30px; max-width: 720px; margin: 0 auto; }
  .view.active { display: block; }

  .cats { display: flex; gap: 8px; overflow-x: auto; padding: 2px 0 12px; scrollbar-width: none; }
  .cats::-webkit-scrollbar { display: none; }
  .cat-pill {
    white-space: nowrap; background: var(--surface); color: var(--muted);
    border: 1px solid var(--border); padding: 8px 14px; border-radius: 999px;
    font-size: 13px; font-weight: 600; cursor: pointer;
  }
  .cat-pill.active { background: var(--red); color: #fff; border-color: var(--red); }

  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    overflow: hidden; display: flex; flex-direction: column; cursor: pointer;
  }
  .card-img-wrap { position: relative; width: 100%; aspect-ratio: 1/1.08; background: #17171c; overflow: hidden; }
  .card-img { width: 100%; height: 100%; object-fit: cover; display: block; }
  .card-cat {
    position: absolute; left: 8px; top: 8px; background: rgba(0,0,0,0.68);
    backdrop-filter: blur(6px); color: #ddd; font-size: 10px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .6px; padding: 4px 7px; border-radius: 6px;
  }
  .card-body { padding: 10px 11px 12px; display: flex; flex-direction: column; gap: 6px; flex: 1; }
  .card-title { font-size: 13.5px; font-weight: 650; line-height: 1.3; color: #f2f2f5; }
  .card-foot { display: flex; align-items: center; justify-content: space-between; margin-top: auto; }
  .card-price { font-size: 14.5px; font-weight: 800; color: #fff; }

  .footer-note { text-align: center; color: #4f4f58; font-size: 11px; padding: 20px 0 10px; }

  .sheet-bg {
    position: fixed; inset: 0; background: rgba(0,0,0,0.78); backdrop-filter: blur(3px);
    display: none; align-items: flex-end; z-index: 60;
  }
  .sheet-bg.open { display: flex; }
  .sheet {
    background: var(--surface); width: 100%; max-width: 720px; margin: 0 auto;
    max-height: 92vh; overflow-y: auto; border-radius: 22px 22px 0 0;
    border-top: 1px solid var(--border); padding: 14px 16px 22px;
    display: flex; flex-direction: column; gap: 13px;
  }
  .sheet-handle { width: 40px; height: 4px; border-radius: 99px; background: #3a3a44; margin: 0 auto 2px; }
  .sheet-img { width: 100%; height: 230px; object-fit: cover; border-radius: 14px; background: #1b1b20; }
  .sheet-title { font-size: 19px; font-weight: 750; }
  .sheet-desc { color: var(--muted); font-size: 13.5px; line-height: 1.45; }
  .sheet-price { font-size: 21px; font-weight: 800; color: #fff; }
  .label { font-size: 11.5px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: .6px; margin-bottom: 7px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip {
    padding: 8px 14px; border-radius: 10px; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text); font-size: 13.5px; font-weight: 600; cursor: pointer;
  }
  .chip.active { background: var(--red); border-color: var(--red); color: #fff; }
  .btn-primary {
    width: 100%; padding: 14px; border-radius: 13px; border: none;
    background: var(--red); color: #fff; font-size: 15px; font-weight: 750; cursor: pointer;
  }
  .btn-primary:disabled { opacity: .55; }
  .btn-ghost {
    background: var(--surface-2); border: 1px solid var(--border); color: var(--text);
    padding: 10px 13px; border-radius: 11px; font-weight: 600; font-size: 13px; cursor: pointer;
  }

  .view-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 14px; }
  .view-title { font-size: 20px; font-weight: 800; }

  .cart-row {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
    padding: 10px; display: flex; gap: 11px; align-items: center; margin-bottom: 10px;
  }
  .cart-thumb { width: 66px; height: 74px; border-radius: 10px; object-fit: cover; background: #1b1b20; flex-shrink: 0; }
  .cart-mid { flex: 1; min-width: 0; }
  .cart-name { font-size: 14px; font-weight: 650; margin-bottom: 3px; }
  .cart-meta { font-size: 12px; color: var(--muted); }
  .cart-price { font-size: 14px; font-weight: 750; margin-top: 5px; }
  .cart-controls { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
  .check { width: 22px; height: 22px; accent-color: var(--red); cursor: pointer; }
  .del-x {
    background: transparent; border: 1px solid var(--border); color: var(--muted);
    width: 28px; height: 28px; border-radius: 8px; cursor: pointer; font-size: 13px;
  }

  .summary-card {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 14px; padding: 14px; margin: 14px 0;
  }
  .summary-line { display: flex; justify-content: space-between; gap: 10px; font-size: 13.5px; margin-bottom: 7px; color: #ddd; }
  .summary-line span:last-child { white-space: nowrap; font-weight: 650; }
  .summary-total { display: flex; justify-content: space-between; font-size: 17px; font-weight: 800; padding-top: 9px; border-top: 1px solid var(--border); }
  .eta-line { margin-top: 10px; padding-top: 10px; border-top: 1px dashed var(--border); font-size: 12.5px; color: var(--muted); }
  .eta-line b { color: #ddd; }

  .steps { display: flex; align-items: center; gap: 8px; margin-bottom: 16px; }
  .step-pill {
    flex: 1; padding: 9px 10px; border-radius: 10px; background: var(--surface);
    border: 1px solid var(--border); font-size: 12.5px; font-weight: 650; color: var(--muted);
    text-align: center;
  }
  .step-pill.active { background: var(--red-soft); border-color: rgba(225,29,46,0.5); color: #fff; }

  .form-card {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 16px; padding: 14px; margin-bottom: 14px;
  }
  .field { margin-bottom: 12px; }
  .field:last-child { margin-bottom: 0; }
  .field label { display: block; font-size: 12px; color: var(--muted); font-weight: 600; margin-bottom: 6px; }
  .input {
    width: 100%; background: var(--surface-2); border: 1px solid var(--border);
    border-radius: 11px; padding: 12px 13px; color: #fff; font-size: 14.5px; outline: none;
  }
  .input:focus { border-color: var(--red); }
  textarea.input { min-height: 70px; resize: vertical; }

  .pay-box {
    background: linear-gradient(145deg, #1b0d10, #141417);
    border: 1px solid rgba(225,29,46,0.45); border-radius: 14px; padding: 14px;
    margin-bottom: 14px;
  }
  .pay-title { font-size: 11.5px; text-transform: uppercase; letter-spacing: .7px; color: var(--red); font-weight: 800; margin-bottom: 6px; }
  .pay-text { font-size: 14px; line-height: 1.45; white-space: pre-wrap; margin-bottom: 11px; }
  .copy-btn {
    background: rgba(225,29,46,0.18); border: 1px solid var(--red); color: #fff;
    padding: 8px 13px; border-radius: 9px; font-size: 12.5px; font-weight: 650; cursor: pointer;
  }

  .upload-box {
    border: 1.5px dashed #3a3a44; border-radius: 14px; padding: 16px;
    text-align: center; background: var(--surface); margin-bottom: 14px;
  }
  .upload-box input { display: none; }
  .upload-label {
    display: inline-block; background: var(--surface-2); border: 1px solid var(--border);
    padding: 10px 16px; border-radius: 10px; font-size: 13.5px; font-weight: 650; cursor: pointer;
  }
  .upload-hint { color: var(--muted); font-size: 12px; margin-top: 8px; }
  .receipt-preview {
    margin-top: 12px; display: none; align-items: center; gap: 10px;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px; padding: 8px 10px;
  }
  .receipt-preview img { width: 42px; height: 42px; border-radius: 6px; object-fit: cover; }
  .receipt-preview .pdf-ico {
    width: 42px; height: 42px; border-radius: 6px; background: rgba(225,29,46,0.18);
    color: var(--red); font-size: 11px; font-weight: 800; display: flex; align-items: center; justify-content: center;
  }
  .receipt-preview-meta { flex: 1; min-width: 0; text-align: left; font-size: 12.5px; }
  .receipt-preview-meta small { display: block; color: var(--muted); font-size: 11px; margin-top: 2px; }
  .receipt-remove { background: transparent; border: none; color: #ff5c5c; font-size: 14px; cursor: pointer; }

  .checkout-actions { display: flex; gap: 10px; margin-top: 14px; }
  .checkout-actions .btn-ghost { flex: 0 0 36%; }
  .checkout-actions .btn-primary { flex: 1; }

  .success-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 18px;
    padding: 28px 18px; text-align: center; margin-top: 20px;
  }
  .success-icon {
    width: 64px; height: 64px; border-radius: 50%; background: rgba(46,204,113,0.14);
    color: #2ecc71; font-size: 32px; display: flex; align-items: center; justify-content: center;
    margin: 0 auto 14px;
  }
  .success-title { font-size: 20px; font-weight: 800; margin-bottom: 6px; }
  .success-sub { color: var(--muted); font-size: 14px; line-height: 1.45; margin-bottom: 16px; }
  .success-eta {
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 12px;
    padding: 11px 13px; font-size: 13.5px; margin-bottom: 16px;
  }
  .success-eta b { color: #fff; }
  .success-actions { display: flex; gap: 10px; }
  .success-actions .btn-ghost, .success-actions .btn-primary { flex: 1; }
  .empty { text-align: center; color: var(--muted); padding: 40px 20px; font-size: 14px; }

  .contact-row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    background: var(--surface-2); border: 1px solid var(--border);
    padding: 12px 13px; border-radius: 12px; margin-bottom: 10px;
  }
  .contact-row b { font-size: 14px; }
  .contact-row small { display: block; color: var(--muted); font-size: 12px; margin-top: 2px; }

  /* Orders cards */
  .order-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
    padding: 13px; margin-bottom: 12px;
  }
  .order-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px; }
  .order-id { font-size: 15.5px; font-weight: 800; }
  .status-badge {
    padding: 4px 9px; border-radius: 99px; font-size: 11px; font-weight: 800; color: #fff;
    white-space: nowrap;
  }
  .order-date { font-size: 11.5px; color: var(--muted); margin-bottom: 10px; }
  .order-item-line {
    display: flex; justify-content: space-between; gap: 10px; font-size: 13px;
    padding: 5px 0; border-bottom: 1px solid #1e1e25;
  }
  .order-item-line:last-child { border-bottom: none; }
  .order-item-line span:last-child { white-space: nowrap; color: #ddd; font-weight: 650; }
  .order-item-meta { color: var(--muted); font-size: 11.5px; }
  .order-foot {
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--border);
    font-size: 13px;
  }
  .order-foot b { font-size: 15px; }
  .order-eta { color: var(--muted); font-size: 12px; }
  .refresh-btn { margin-bottom: 12px; }
</style>
</head>
<body>

<header class="top">
  <div class="top-left">
    <button class="burger" onclick="openMenu()" aria-label="Меню">
      <span></span><span></span><span></span>
    </button>
    <div class="brand">SHO<span>P</span></div>
  </div>
  <button class="cart-btn" onclick="showView('cartView')">
    🛒 <span class="cart-count" id="cartCount">0</span>
  </button>
</header>

<div class="drawer-overlay" id="drawerOverlay" onclick="closeMenu()"></div>
<aside class="drawer" id="drawer">
  <div class="drawer-head">
    <div class="drawer-brand">SHO<span>P</span></div>
    <button class="drawer-close" onclick="closeMenu()">✕</button>
  </div>
  <div class="drawer-menu">
    <button class="drawer-item" onclick="goFromMenu('catalogView')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7"></rect><rect x="14" y="3" width="7" height="7"></rect><rect x="14" y="14" width="7" height="7"></rect><rect x="3" y="14" width="7" height="7"></rect></svg>
      Каталог
    </button>
    <button class="drawer-item" onclick="goFromMenu('cartView')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="21" r="1"></circle><circle cx="20" cy="21" r="1"></circle><path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"></path></svg>
      Корзина
      <span class="drawer-badge" id="drawerCartCount">0</span>
    </button>
    <button class="drawer-item" onclick="goFromMenu('ordersView')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"></path><polyline points="3.27 6.96 12 12.01 20.73 6.96"></polyline><line x1="12" y1="22.08" x2="12" y2="12"></line></svg>
      Мои заказы
    </button>
    <button class="drawer-item" onclick="openLink('__REVIEWS_URL__')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>
      Отзывы
    </button>
    <button class="drawer-item" onclick="openLink('__SUPPORT_URL__')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 18v-6a9 9 0 0 1 18 0v6"></path><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"></path></svg>
      Техподдержка
    </button>
    <button class="drawer-item" onclick="goFromMenu('contacts')">
      <svg viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"></path><circle cx="12" cy="7" r="4"></circle></svg>
      Контакты
    </button>
  </div>
  <div class="drawer-foot">SHOP · Одежда и аксессуары</div>
</aside>

<!-- Catalog -->
<div id="catalogView" class="view active">
  <div class="cats" id="catsBar"></div>
  <div class="grid" id="productsGrid"></div>
  <div class="footer-note">SHOP © 2026</div>
</div>

<!-- Cart -->
<div id="cartView" class="view">
  <div class="view-head">
    <div class="view-title">Корзина</div>
    <button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button>
  </div>
  <div id="cartList"></div>
  <div class="summary-card" id="cartSummary" style="display:none;">
    <div class="summary-total"><span>Итого</span><span id="cartTotal">0 ₽</span></div>
    <div class="eta-line">Примерный срок доставки: <b>__ETA_TEXT__</b></div>
  </div>
  <button class="btn-primary" id="toCheckoutBtn" onclick="goCheckout()" style="display:none;">Перейти к оформлению</button>
</div>

<!-- Checkout -->
<div id="checkoutView" class="view">
  <div class="view-head">
    <div class="view-title">Оформление</div>
    <button class="btn-ghost" id="checkoutBackBtn" onclick="checkoutBack()">← Назад</button>
  </div>

  <div class="steps">
    <div class="step-pill active" id="stepPill1">1. Данные</div>
    <div class="step-pill" id="stepPill2">2. Оплата</div>
  </div>

  <div id="checkoutStep1">
    <div class="form-card">
      <div class="field">
        <label>ФИО *</label>
        <input class="input" id="fio" placeholder="Иванов Иван Иванович" autocomplete="name">
      </div>
      <div class="field">
        <label>Телефон *</label>
        <input class="input" id="phone" placeholder="+7 999 123-45-67" inputmode="tel" autocomplete="tel">
      </div>
      <div class="field">
        <label>Город и адрес / пункт выдачи *</label>
        <input class="input" id="address" placeholder="Москва, ул. Ленина, 1 или ПВЗ">
      </div>
      <div class="field">
        <label>Комментарий</label>
        <textarea class="input" id="comment" placeholder="Необязательно"></textarea>
      </div>
    </div>
    <div class="summary-card">
      <div id="checkoutStep1Items"></div>
      <div class="summary-total"><span>Сумма заказа</span><span id="checkoutStep1Total">0 ₽</span></div>
      <div class="eta-line">Примерный срок ожидания: <b>__ETA_TEXT__</b></div>
    </div>
    <button class="btn-primary" onclick="goPaymentStep()">Далее — к оплате</button>
  </div>

  <div id="checkoutStep2" style="display:none;">
    <div class="pay-box">
      <div class="pay-title">Реквизиты для оплаты</div>
      <div class="pay-text" id="payDetails"></div>
      <button class="copy-btn" onclick="copyPay()">Скопировать реквизиты</button>
    </div>

    <div class="upload-box">
      <div class="label" style="margin-bottom:10px;">Подтверждение оплаты *</div>
      <label class="upload-label" for="receiptInput">📎 Прикрепить чек (фото / PDF)</label>
      <input type="file" id="receiptInput" accept="image/*,.pdf" onchange="onReceiptSelected(this)">
      <div class="upload-hint">Скриншот перевода или PDF, до 8 МБ</div>
      <div class="receipt-preview" id="receiptPreview">
        <div id="receiptPreviewMedia"></div>
        <div class="receipt-preview-meta">
          <span id="receiptFileName">receipt</span>
          <small>Файл прикреплён</small>
        </div>
        <button class="receipt-remove" type="button" onclick="removeReceipt()">✕</button>
      </div>
    </div>

    <div class="summary-card">
      <div class="summary-total"><span>К оплате</span><span id="checkoutTotal">0 ₽</span></div>
      <div class="eta-line">Примерный срок ожидания: <b>__ETA_TEXT__</b></div>
    </div>

    <div class="checkout-actions">
      <button class="btn-ghost" onclick="showCheckoutStep(1)">← Назад</button>
      <button class="btn-primary" id="submitOrderBtn" onclick="submitOrder(this)">Подтвердить заказ</button>
    </div>
  </div>
</div>

<!-- Success -->
<div id="successView" class="view">
  <div class="success-box">
    <div class="success-icon">✓</div>
    <div class="success-title">Заказ <span id="successOrderId"></span> принят</div>
    <div class="success-sub">Мы получили ваш заказ и чек. Статус будет обновляться — следите в разделе «Мои заказы».</div>
    <div class="success-eta">Примерный срок ожидания: <b>__ETA_TEXT__</b></div>
    <div class="success-actions">
      <button class="btn-ghost" onclick="afterSuccess()">В каталог</button>
      <button class="btn-primary" onclick="openOrdersFromSuccess()">Мои заказы</button>
    </div>
  </div>
</div>

<!-- My Orders -->
<div id="ordersView" class="view">
  <div class="view-head">
    <div class="view-title">Мои заказы</div>
    <button class="btn-ghost" onclick="showView('catalogView')">← В каталог</button>
  </div>
  <button class="btn-ghost refresh-btn" onclick="loadMyOrders()">🔄 Обновить статусы</button>
  <div id="ordersList"></div>
</div>

<!-- Product Sheet -->
<div class="sheet-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <img id="mImg" class="sheet-img" src="" alt="">
    <div class="sheet-title" id="mName"></div>
    <div class="sheet-desc" id="mDesc"></div>
    <div class="sheet-price" id="mPrice"></div>
    <div>
      <div class="label">Размер</div>
      <div class="chips" id="mSizes"></div>
    </div>
    <div>
      <div class="label">Цвет</div>
      <div class="chips" id="mColors"></div>
    </div>
    <button class="btn-primary" onclick="addToCartFromModal()">Добавить в корзину</button>
  </div>
</div>

<!-- Contacts Sheet -->
<div class="sheet-bg" id="contactsModal" onclick="if(event.target===this)closeContacts()">
  <div class="sheet">
    <div class="sheet-handle"></div>
    <div class="sheet-title">Контакты</div>
    <div class="sheet-desc">Связь с магазином SHOP</div>
    <div class="contact-row">
      <div>
        <b>Telegram</b>
        <small>@Gtey65</small>
      </div>
      <button class="btn-ghost" onclick="openLink('__CONTACTS_URL__')">Написать</button>
    </div>
    <div class="contact-row">
      <div>
        <b>Техподдержка</b>
        <small>Вопросы по заказам и доставке</small>
      </div>
      <button class="btn-ghost" onclick="openLink('__SUPPORT_URL__')">Открыть</button>
    </div>
    <button class="btn-primary" onclick="closeContacts()">Закрыть</button>
  </div>
</div>

<script>
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

const PAYMENT_DETAILS = __PAYMENT_JSON__;
const ETA_TEXT = "__ETA_TEXT__";
let products = [];
let cart = JSON.parse(localStorage.getItem("shop_cart_v3") || "[]");
let activeCat = "Все";
let currentProduct = null;
let selectedSize = null;
let selectedColor = null;
let checkoutStep = 1;

let receiptBase64 = "";
let receiptMime = "";
let receiptName = "";

function fmt(n) { return Number(n).toLocaleString("ru-RU") + " ₽"; }
function saveCart() {
  localStorage.setItem("shop_cart_v3", JSON.stringify(cart));
  updateCartBadge();
}
function updateCartBadge() {
  const count = cart.length;
  document.getElementById("cartCount").textContent = count;
  document.getElementById("drawerCartCount").textContent = count;
}

function openLink(url) {
  closeMenu();
  if (tg.openLink) tg.openLink(url); else window.open(url, "_blank");
}

function openMenu() {
  document.getElementById("drawer").classList.add("open");
  document.getElementById("drawerOverlay").classList.add("open");
}
function closeMenu() {
  document.getElementById("drawer").classList.remove("open");
  document.getElementById("drawerOverlay").classList.remove("open");
}
function goFromMenu(target) {
  closeMenu();
  if (target === "contacts") {
    document.getElementById("contactsModal").classList.add("open");
    return;
  }
  showView(target);
  if (target === "ordersView") loadMyOrders();
}
function closeContacts() {
  document.getElementById("contactsModal").classList.remove("open");
}

function showView(id) {
  ["catalogView", "cartView", "checkoutView", "successView", "ordersView"].forEach(v => {
    const el = document.getElementById(v);
    if (el) el.classList.toggle("active", v === id);
  });
  if (id === "cartView") renderCart();
  if (id === "checkoutView") {
    showCheckoutStep(1);
    renderCheckout();
  }
  window.scrollTo(0, 0);
}

async function loadCatalog() {
  const res = await fetch("/api/catalog?v=" + Date.now());
  products = await res.json();
  renderCats();
  renderGrid();
  updateCartBadge();
}

function renderCats() {
  const cats = ["Все", ...new Set(products.map(p => p.category))];
  document.getElementById("catsBar").innerHTML = cats.map(c =>
    `<button class="cat-pill ${c === activeCat ? 'active' : ''}" onclick="setCat('${c}')">${c}</button>`
  ).join("");
}

function setCat(c) { activeCat = c; renderCats(); renderGrid(); }

function renderGrid() {
  const grid = document.getElementById("productsGrid");
  const list = activeCat === "Все" ? products : products.filter(p => p.category === activeCat);
  if (!list.length) {
    grid.innerHTML = `<div class="empty" style="grid-column:1/-1;">В этой категории пока нет товаров</div>`;
    return;
  }
  grid.innerHTML = list.map(p => `
    <div class="card" onclick="openProduct(${p.id})">
      <div class="card-img-wrap">
        <img class="card-img" src="${p.photo_url}" loading="lazy" alt="">
        <div class="card-cat">${p.category}</div>
      </div>
      <div class="card-body">
        <div class="card-title">${p.name}</div>
        <div class="card-foot">
          <div class="card-price">${fmt(p.price)}</div>
        </div>
      </div>
    </div>
  `).join("");
}

function openProduct(id) {
  const p = products.find(x => x.id === id);
  if (!p) return;
  currentProduct = p;
  selectedSize = null;
  selectedColor = null;
  document.getElementById("mImg").src = p.photo_url;
  document.getElementById("mName").textContent = p.name;
  document.getElementById("mDesc").textContent = p.description;
  document.getElementById("mPrice").textContent = fmt(p.price);
  const sizes = p.sizes.split(",").map(s => s.trim()).filter(Boolean);
  const colors = p.colors.split(",").map(s => s.trim()).filter(Boolean);
  document.getElementById("mSizes").innerHTML = sizes.map(s =>
    `<button class="chip" data-val="${s}" onclick="pickSize('${s}')">${s}</button>`
  ).join("");
  document.getElementById("mColors").innerHTML = colors.map(c =>
    `<button class="chip" data-val="${c}" onclick="pickColor('${c}')">${c}</button>`
  ).join("");
  document.getElementById("modalBg").classList.add("open");
}

function pickSize(val) {
  selectedSize = val;
  document.querySelectorAll("#mSizes .chip").forEach(b => b.classList.toggle("active", b.dataset.val === val));
}
function pickColor(val) {
  selectedColor = val;
  document.querySelectorAll("#mColors .chip").forEach(b => b.classList.toggle("active", b.dataset.val === val));
}
function closeModal() { document.getElementById("modalBg").classList.remove("open"); }

function addToCartFromModal() {
  if (!currentProduct) return;
  if (!selectedSize || !selectedColor) { tg.showAlert("Выберите размер и цвет"); return; }
  cart.push({
    product_id: currentProduct.id,
    name: currentProduct.name,
    price: currentProduct.price,
    photo_url: currentProduct.photo_url,
    size: selectedSize,
    color: selectedColor,
    selected: true
  });
  saveCart();
  closeModal();
  tg.HapticFeedback?.notificationOccurred("success");
}

function renderCart() {
  const box = document.getElementById("cartList");
  const summary = document.getElementById("cartSummary");
  const btn = document.getElementById("toCheckoutBtn");
  if (!cart.length) {
    box.innerHTML = `<div class="empty">Корзина пуста. Добавьте товары из каталога.</div>`;
    summary.style.display = "none";
    btn.style.display = "none";
    return;
  }
  box.innerHTML = cart.map((it, idx) => `
    <div class="cart-row">
      <img class="cart-thumb" src="${it.photo_url}" alt="">
      <div class="cart-mid">
        <div class="cart-name">${it.name}</div>
        <div class="cart-meta">Размер: ${it.size} · Цвет: ${it.color}</div>
        <div class="cart-price">${fmt(it.price)}</div>
      </div>
      <div class="cart-controls">
        <input class="check" type="checkbox" ${it.selected ? "checked" : ""} onchange="toggleItem(${idx})">
        <button class="del-x" onclick="removeItem(${idx})">✕</button>
      </div>
    </div>
  `).join("");
  const total = cart.filter(x => x.selected).reduce((s, x) => s + x.price, 0);
  document.getElementById("cartTotal").textContent = fmt(total);
  summary.style.display = "block";
  btn.style.display = "block";
}

function toggleItem(idx) { cart[idx].selected = !cart[idx].selected; saveCart(); renderCart(); }
function removeItem(idx) { cart.splice(idx, 1); saveCart(); renderCart(); }

function goCheckout() {
  const selected = cart.filter(x => x.selected);
  if (!selected.length) { tg.showAlert("Отметьте хотя бы один товар галочкой"); return; }
  showView("checkoutView");
}

function showCheckoutStep(step) {
  checkoutStep = step;
  document.getElementById("checkoutStep1").style.display = step === 1 ? "block" : "none";
  document.getElementById("checkoutStep2").style.display = step === 2 ? "block" : "none";
  document.getElementById("stepPill1").classList.toggle("active", step === 1);
  document.getElementById("stepPill2").classList.toggle("active", step === 2);
  document.getElementById("checkoutBackBtn").onclick = step === 2 ? () => showCheckoutStep(1) : () => showView("cartView");
  window.scrollTo(0, 0);
}

function renderCheckout() {
  const selected = cart.filter(x => x.selected);
  document.getElementById("checkoutStep1Items").innerHTML = selected.map(x =>
    `<div class="summary-line"><span>${x.name} (${x.size}, ${x.color})</span><span>${fmt(x.price)}</span></div>`
  ).join("");
  const total = selected.reduce((s, x) => s + x.price, 0);
  document.getElementById("checkoutStep1Total").textContent = fmt(total);
  document.getElementById("checkoutTotal").textContent = fmt(total);
  document.getElementById("payDetails").textContent = PAYMENT_DETAILS;
}

function checkoutBack() {
  if (checkoutStep === 2) showCheckoutStep(1); else showView("cartView");
}

function goPaymentStep() {
  const full_name = document.getElementById("fio").value.trim();
  const phone = document.getElementById("phone").value.trim();
  const address = document.getElementById("address").value.trim();
  if (full_name.length < 5) { tg.showAlert("Введите ФИО полностью"); return; }
  const digits = phone.replace(/\D/g, "");
  if (digits.length < 10 || digits.length > 15) { tg.showAlert("Неверный номер телефона"); return; }
  if (address.length < 5) { tg.showAlert("Введите адрес или пункт выдачи"); return; }
  showCheckoutStep(2);
}

function copyPay() {
  if (navigator.clipboard) {
    navigator.clipboard.writeText(PAYMENT_DETAILS).then(() => tg.showAlert("Реквизиты скопированы"));
  } else {
    tg.showAlert(PAYMENT_DETAILS);
  }
}

function onReceiptSelected(input) {
  const file = input.files[0];
  if (!file) return;
  if (file.size > 8 * 1024 * 1024) { tg.showAlert("Файл больше 8 МБ"); input.value = ""; return; }
  receiptName = file.name || "receipt";
  receiptMime = file.type || "image/jpeg";
  const reader = new FileReader();
  reader.onload = () => {
    receiptBase64 = reader.result;
    const prev = document.getElementById("receiptPreview");
    const media = document.getElementById("receiptPreviewMedia");
    document.getElementById("receiptFileName").textContent = receiptName;
    if (receiptMime.startsWith("image/")) {
      media.innerHTML = `<img src="${receiptBase64}" alt="">`;
    } else {
      media.innerHTML = `<div class="pdf-ico">PDF</div>`;
    }
    prev.style.display = "flex";
  };
  reader.readAsDataURL(file);
}

function removeReceipt() {
  receiptBase64 = "";
  receiptMime = "";
  receiptName = "";
  document.getElementById("receiptInput").value = "";
  document.getElementById("receiptPreview").style.display = "none";
}

async function submitOrder(btn) {
  const selected = cart.filter(x => x.selected);
  if (!selected.length) { tg.showAlert("Корзина пуста"); return; }
  const full_name = document.getElementById("fio").value.trim();
  const phone = document.getElementById("phone").value.trim();
  const address = document.getElementById("address").value.trim();
  const comment = document.getElementById("comment").value.trim();
  if (!receiptBase64) { tg.showAlert("Прикрепите чек об оплате"); return; }
  const user = tg.initDataUnsafe && tg.initDataUnsafe.user ? tg.initDataUnsafe.user : null;
  if (!user) { tg.showAlert("Закройте и откройте магазин заново из бота"); return; }
  if (btn) { btn.disabled = true; btn.textContent = "Отправляем..."; }
  try {
    const res = await fetch("/api/checkout?v=" + Date.now(), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: user.id,
        username: user.username || "",
        first_name: user.first_name || "",
        full_name, phone, address, comment,
        items: selected.map(x => ({ product_id: x.product_id, size: x.size, color: x.color })),
        receipt_base64: receiptBase64,
        receipt_mime: receiptMime,
        receipt_filename: receiptName
      })
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      if (btn) { btn.disabled = false; btn.textContent = "Подтвердить заказ"; }
      tg.showAlert("Ошибка: " + (data.error || res.status));
      return;
    }
    cart = cart.filter(x => !x.selected);
    saveCart();
    document.getElementById("successOrderId").textContent = "#" + data.order_id;
    showView("successView");
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "Подтвердить заказ"; }
    tg.showAlert("Ошибка сети: " + e);
  }
}

function afterSuccess() {
  removeReceipt();
  document.getElementById("fio").value = "";
  document.getElementById("phone").value = "";
  document.getElementById("address").value = "";
  document.getElementById("comment").value = "";
  showView("catalogView");
}
function openOrdersFromSuccess() {
  removeReceipt();
  showView("ordersView");
  loadMyOrders();
}

function statusColor(st) {
  switch (st) {
    case "Новый": return "#3b82f6";
    case "В работе": return "#eab308";
    case "Отправлен": return "#06b6d4";
    case "Едет в ПВЗ": return "#f97316";
    case "Доставлен": return "#22c55e";
    case "Отменён": return "#ef4444";
    default: return "#8e8e98";
  }
}

async function loadMyOrders() {
  const box = document.getElementById("ordersList");
  const user = tg.initDataUnsafe && tg.initDataUnsafe.user ? tg.initDataUnsafe.user : null;
  if (!user) {
    box.innerHTML = `<div class="empty">Не удалось определить пользователя. Откройте магазин из бота.</div>`;
    return;
  }
  box.innerHTML = `<div class="empty">Загружаем заказы...</div>`;
  try {
    const res = await fetch(`/api/my_orders?user_id=${user.id}&v=${Date.now()}`);
    const orders = await res.json();
    if (!orders.length) {
      box.innerHTML = `<div class="empty">У вас пока нет заказов.</div>`;
      return;
    }
    box.innerHTML = orders.map(o => `
      <div class="order-card">
        <div class="order-head">
          <div class="order-id">Заказ #${o.id}</div>
          <div class="status-badge" style="background:${statusColor(o.status)}">${o.status}</div>
        </div>
        <div class="order-date">${o.created_at}</div>
        ${o.items.map(it => `
          <div class="order-item-line">
            <div>
              <div>${it.name}</div>
              <div class="order-item-meta">Размер: ${it.size} · Цвет: ${it.color}</div>
            </div>
            <span>${fmt(it.price)}</span>
          </div>
        `).join("")}
        <div class="order-foot">
          <div>
            <div class="order-eta">Срок доставки: ${o.eta}</div>
          </div>
          <b>${fmt(o.total)}</b>
        </div>
      </div>
    `).join("");
  } catch (e) {
    box.innerHTML = `<div class="empty">Ошибка загрузки: ${e}</div>`;
  }
}

loadCatalog();
</script>
</body>
</html>
"""


# ==================== ВЕБ-СЕРВЕР ДЛЯ RENDER ====================

async def handle_index(request):
    html = (
        MINI_APP_HTML
        .replace("__REVIEWS_URL__", REVIEWS_URL)
        .replace("__SUPPORT_URL__", SUPPORT_URL)
        .replace("__CONTACTS_URL__", CONTACTS_URL)
        .replace("__PAYMENT_JSON__", json.dumps(PAYMENT_DETAILS, ensure_ascii=False))
        .replace("__ETA_TEXT__", ETA_TEXT)
    )
    return web.Response(
        text=html,
        content_type="text/html",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}
    )


async def handle_health(request):
    return web.Response(text="ok")


async def handle_catalog_api(request):
    async with pool.acquire() as con:
        rows = await con.fetch(
            "SELECT id,category,name,description,price,sizes,colors FROM products WHERE active=1 ORDER BY id DESC"
        )
    data = []
    for r in rows:
        data.append({
            "id": r["id"],
            "category": r["category"],
            "name": r["name"],
            "description": r["description"],
            "price": r["price"],
            "sizes": r["sizes"],
            "colors": r["colors"],
            "photo_url": f"/api/img/{r['id']}"
        })
    return web.json_response(data)


async def handle_my_orders_api(request):
    try:
        uid = int(request.query.get("user_id") or 0)
    except Exception:
        uid = 0
    if not uid:
        return web.json_response([], status=400)
    async with pool.acquire() as con:
        rows = await con.fetch(
            "SELECT id,items,total,status,created_at FROM orders WHERE user_id=$1 ORDER BY id DESC LIMIT 30",
            uid
        )
    out = []
    for r in rows:
        out.append({
            "id": r["id"],
            "total": r["total"],
            "status": r["status"],
            "created_at": r["created_at"],
            "items": json.loads(r["items"]),
            "eta": ETA_TEXT
        })
    return web.json_response(out)


async def _get_photo_bytes(photo_id: str):
    if photo_id in img_cache:
        return img_cache[photo_id]
    tg_file = await bot.get_file(photo_id)
    url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}"
    async with ClientSession() as session:
        async with session.get(url) as resp:
            if resp.status != 200:
                raise RuntimeError(f"Telegram file status {resp.status}")
            body = await resp.read()
            ctype = resp.content_type or "image/jpeg"
            img_cache[photo_id] = (body, ctype)
            return body, ctype


async def handle_img(request):
    pid = int(request.match_info["pid"])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT photo_id FROM products WHERE id=$1", pid)
    photo_id = (row["photo_id"] if row and row["photo_id"] else DEFAULT_PHOTO_ID)
    try:
        body, ctype = await _get_photo_bytes(photo_id)
        return web.Response(body=body, content_type=ctype, headers={"Cache-Control": "public, max-age=86400"})
    except Exception as e:
        log.warning(f"Фото {photo_id} не загрузилось: {e}")
        return web.Response(text=FALLBACK_SVG, content_type="image/svg+xml")


async def _send_file_get_id(chat_id: int, file_bytes: bytes, filename: str, mime: str, caption: str = ""):
    bio = io.BytesIO(file_bytes)
    bio.name = filename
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

    if len(full_name) < 5:
        return web.json_response({"ok": False, "error": "Введите ФИО полностью"}, status=400)
    digits = re.sub(r"\D", "", phone)
    if not 10 <= len(digits) <= 15:
        return web.json_response({"ok": False, "error": "Неверный формат телефона"}, status=400)
    if len(address) < 5:
        return web.json_response({"ok": False, "error": "Введите адрес"}, status=400)
    if "," in receipt_b64:
        receipt_b64 = receipt_b64.split(",", 1)[1]
    try:
        file_bytes = base64.b64decode(receipt_b64)
    except Exception:
        return web.json_response({"ok": False, "error": "Битый файл чека"}, status=400)
    if len(file_bytes) > 8 * 1024 * 1024:
        return web.json_response({"ok": False, "error": "Файл чека слишком большой"}, status=400)

    raw_items = data.get("items") or []
    valid_items = []
    total = 0
    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO users(user_id, username, first_name) VALUES($1,$2,$3)
               ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name""",
            uid, data.get("username") or "", data.get("first_name") or ""
        )
        for it in raw_items:
            pid = int(it.get("product_id") or it.get("id") or 0)
            size = str(it.get("size", "")).strip()
            color = str(it.get("color", "")).strip()
            p = await con.fetchrow("SELECT id,name,price FROM products WHERE id=$1 AND active=1", pid)
            if p and size and color:
                valid_items.append({
                    "product_id": p["id"],
                    "name": p["name"],
                    "price": p["price"],
                    "size": size,
                    "color": color
                })
                total += p["price"]

    if not valid_items:
        return web.json_response({"ok": False, "error": "Корзина пуста"}, status=400)

    target_admin_id = ADMIN_ID
    if not target_admin_id and ADMIN_USERNAME:
        async with pool.acquire() as con:
            target_admin_id = await con.fetchval(
                "SELECT user_id FROM users WHERE lower(username)=$1", ADMIN_USERNAME
            )

    receipt_file_id = ""
    receipt_type = "photo" if receipt_mime.startswith("image/") else "document"
    receipt_msg_id = None
    try:
        if target_admin_id:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(
                target_admin_id, file_bytes, receipt_name, receipt_mime, caption="⏳ Обработка заказа..."
            )
            receipt_msg_id = msg.message_id
        else:
            msg, receipt_file_id, receipt_type = await _send_file_get_id(
                uid, file_bytes, receipt_name, receipt_mime, caption=""
            )
            try:
                await bot.delete_message(uid, msg.message_id)
            except Exception:
                pass
    except Exception:
        log.exception("Не удалось загрузить чек в Telegram")

    async with pool.acquire() as con:
        order_id = await con.fetchval("""
            INSERT INTO orders(user_id,items,total,full_name,phone,address,comment,
            receipt_file_id,receipt_type,status,created_at)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'Новый',$10)
            RETURNING id
        """,
            uid,
            json.dumps(valid_items, ensure_ascii=False),
            total,
            full_name,
            phone,
            address,
            comment,
            receipt_file_id,
            receipt_type,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", order_id)

    if target_admin_id:
        uname = f"@{data.get('username')}" if data.get("username") else "нет username"
        lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in valid_items]
        admin_text = (
            f"📦 <b>Новый заказ #{order_id}</b>\n"
            f"ФИО: {escape(full_name)}\n"
            f"Телефон: {escape(phone)}\n"
            f"Адрес: {escape(address)}\n"
            f"Комментарий: {escape(comment or '—')}\n"
            f"Покупатель: {uname} / <code>{uid}</code>\n"
            f"Срок доставки: {ETA_TEXT}\n\n"
            + "\n".join(lines) +
            f"\n\n<b>Сумма: {money(total)}</b>"
        )
        kb = order_status_kb(order_id, row["status"])
        sent = False
        if receipt_msg_id:
            try:
                await bot.edit_message_caption(
                    chat_id=target_admin_id,
                    message_id=receipt_msg_id,
                    caption=admin_text,
                    reply_markup=kb
                )
                sent = True
            except Exception:
                log.warning("Не удалось отредактировать подпись чека, отправляю отдельно")
        if not sent:
            try:
                if receipt_file_id and receipt_type == "photo":
                    await bot.send_photo(target_admin_id, receipt_file_id, caption=admin_text, reply_markup=kb)
                elif receipt_file_id and receipt_type == "document":
                    await bot.send_document(target_admin_id, receipt_file_id, caption=admin_text, reply_markup=kb)
                else:
                    await bot.send_message(target_admin_id, admin_text, reply_markup=kb)
            except Exception:
                log.exception("Не удалось отправить карточку заказа админу")

    # Уведомление пользователю в чат
    try:
        await bot.send_message(
            uid,
            f"✅ <b>Заказ #{order_id} принят</b>.\n"
            f"Примерный срок ожидания: <b>{ETA_TEXT}</b>.\n"
            f"Отследить статус можно в приложении → «Мои заказы»."
        )
    except Exception:
        pass

    return web.json_response({"ok": True, "order_id": order_id, "eta": ETA_TEXT})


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
    log.info(f"Веб-сервер Mini App запущен на порту {PORT}")
    return runner


async def setup_menu_button(url: str):
    try:
        await bot.set_chat_menu_button(
            menu_button=types.MenuButtonWebApp(
                text="🛍 Магазин",
                web_app=WebAppInfo(url=url)
            )
        )
        log.info(f"Кнопка меню Mini App установлена: {url}")
    except Exception as e:
        log.warning(f"Не удалось установить кнопку меню: {e}")


async def main():
    global pool
    if not BOT_TOKEN:
        raise RuntimeError("Не задан BOT_TOKEN в Environment Variables Render")
    if not DATABASE_URL:
        raise RuntimeError("Не задан DATABASE_URL (строка подключения Neon)")

    pool = await asyncpg.create_pool(
        DATABASE_URL.strip().strip('"').strip("'"),
        min_size=1,
        max_size=5,
        max_inactive_connection_lifetime=60
    )
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)

    runner = await start_web_server()
    full_url = webapp_full_url()
    if full_url.startswith("https://"):
        await setup_menu_button(full_url)

    log.info(f"Бот запущен. Mini App URL: {full_url}")
    try:
        await dp.start_polling()
    finally:
        await runner.cleanup()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
