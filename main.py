import asyncio
import json
import logging
import os
import re
from datetime import datetime
from html import escape
from pathlib import Path

import asyncpg
from aiohttp import web, ClientSession
from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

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
# =========================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("shop_bot")

bot = Bot(token=BOT_TOKEN, parse_mode=types.ParseMode.HTML)
dp = Dispatcher(bot, storage=MemoryStorage())

CATEGORIES = ["Куртки", "Кроссовки", "Кофты", "Футболки", "Джинсы", "Аксессуары"]
STATUSES = ["Новый", "В работе", "Отправлен", "Отменён"]
PAGE_SIZE = 5

pool: asyncpg.Pool = None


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
        cnt = await con.fetchval("SELECT COUNT(*) FROM products")
        if cnt == 0:
            demo = [
                ("Куртки", "Зимняя куртка Oversize", "Тёплая куртка на синтепоне, водоотталкивающая ткань.", 6490, "S,M,L,XL", "Чёрный,Хаки"),
                ("Кроссовки", "Nike Air Basic", "Универсальные кроссовки на каждый день.", 7990, "40,41,42,43,44", "Белый,Чёрный"),
                ("Кофты", "Худи Fleece Premium", "Плотное худи 340 гр, мягкий флис внутри.", 3490, "S,M,L,XL,XXL", "Серый,Чёрный,Бежевый"),
                ("Футболки", "Basic Tee Cotton", "100% хлопок, плотная посадка.", 1990, "S,M,L,XL", "Белый,Чёрный,Олива"),
                ("Джинсы", "Wide Leg Denim", "Широкие джинсы прямого кроя.", 4290, "S,M,L,XL", "Синий,Чёрный"),
                ("Аксессуары", "Кепка Classic Cap", "Регулируемый ремешок, вышивка.", 1290, "One Size", "Чёрный,Белый"),
            ]
            await con.executemany(
                "INSERT INTO products(category,name,description,price,sizes,colors) VALUES($1,$2,$3,$4,$5,$6)",
                demo
            )
        log.info("База данных PostgreSQL готова")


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
    if WEBAPP_URL.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🛍 Открыть магазин (Mini App)", web_app=WebAppInfo(url=WEBAPP_URL))])
    rows.extend([
        [InlineKeyboardButton(text="🛍 Каталог (чат)", callback_data="catalog")],
        [InlineKeyboardButton(text="⭐ Отзывы", url=REVIEWS_URL),
         InlineKeyboardButton(text="🆘 ТП", url=SUPPORT_URL)],
        [InlineKeyboardButton(text="🛒 Корзина", callback_data="cart")],
    ])
    if is_admin(user):
        rows.extend([
            [InlineKeyboardButton(text="📦 Мои заказы", callback_data="admin_orders")],
            [InlineKeyboardButton(text="➕ Добавить товар", callback_data="admin_add")],
        ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def categories_kb():
    rows = []
    for i in range(0, len(CATEGORIES), 2):
        row = [InlineKeyboardButton(text=CATEGORIES[i], callback_data=f"cat:{i}")]
        if i + 1 < len(CATEGORIES):
            row.append(InlineKeyboardButton(text=CATEGORIES[i + 1], callback_data=f"cat:{i + 1}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def products_kb(category, page=0):
    async with pool.acquire() as con:
        products = await con.fetch(
            "SELECT id,name,price FROM products WHERE category=$1 AND active=1 ORDER BY id DESC LIMIT $2 OFFSET $3",
            category, PAGE_SIZE, page * PAGE_SIZE
        )
        total = await con.fetchval(
            "SELECT COUNT(*) FROM products WHERE category=$1 AND active=1", category
        )
    rows = [
        [InlineKeyboardButton(text=f"{p['name']} — {money(p['price'])}", callback_data=f"product:{p['id']}")]
        for p in products
    ]
    nav = []
    cat_idx = CATEGORIES.index(category)
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"page:{cat_idx}:{page - 1}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(InlineKeyboardButton(text="Вперёд ➡️", callback_data=f"page:{cat_idx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="⬅️ К категориям", callback_data="catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def product_kb(pid, sizes, colors, selected_size=None, selected_color=None):
    rows = []
    size_btns = [
        InlineKeyboardButton(
            text=("✓ " if x == selected_size else "") + x,
            callback_data=f"size:{pid}:{x}"
        ) for x in sizes
    ]
    for i in range(0, len(size_btns), 3):
        rows.append(size_btns[i:i + 3])
    color_btns = [
        InlineKeyboardButton(
            text=("✓ " if x == selected_color else "") + x,
            callback_data=f"color:{pid}:{x}"
        ) for x in colors
    ]
    for i in range(0, len(color_btns), 2):
        rows.append(color_btns[i:i + 2])
    rows.append([InlineKeyboardButton(text="🛒 В корзину", callback_data=f"add:{pid}")])
    rows.append([InlineKeyboardButton(text="⬅️ К каталогу", callback_data="catalog")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def show_product(message: types.Message, product, size=None, color=None):
    sizes = [x.strip() for x in product["sizes"].split(",") if x.strip()]
    colors = [x.strip() for x in product["colors"].split(",") if x.strip()]
    caption = (
        f"<b>{escape(product['name'])}</b>\n"
        f"{escape(product['description'])}\n\n"
        f"Цена: <b>{money(product['price'])}</b>\n"
        f"Размер: <b>{escape(size or 'не выбран')}</b>\n"
        f"Цвет: <b>{escape(color or 'не выбран')}</b>\n\n"
        "Выберите размер и цвет:"
    )
    markup = product_kb(product["id"], sizes, colors, size, color)
    if product["photo_id"]:
        await message.answer_photo(product["photo_id"], caption=caption, reply_markup=markup)
    else:
        await message.answer(caption, reply_markup=markup)


async def render_cart(message: types.Message, uid: int):
    async with pool.acquire() as con:
        rows = await con.fetch("""
            SELECT ci.id, ci.size, ci.color, ci.selected, p.name, p.price, p.photo_id
            FROM cart_items ci JOIN products p ON p.id = ci.product_id
            WHERE ci.user_id = $1 ORDER BY ci.id
        """, uid)
    if not rows:
        await message.answer("Корзина пока пуста.", reply_markup=main_kb(message.from_user))
        return
    total = sum(r["price"] for r in rows if r["selected"])
    for r in rows:
        mark = "✅" if r["selected"] else "⬜"
        caption = (
            f"{mark} <b>{escape(r['name'])}</b>\n"
            f"Размер: {escape(r['size'])}\n"
            f"Цвет: {escape(r['color'])}\n"
            f"Цена: <b>{money(r['price'])}</b>"
        )
        markup = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ / ⬜ Выбрать", callback_data=f"toggle:{r['id']}"),
            InlineKeyboardButton(text="🗑 Удалить", callback_data=f"remove:{r['id']}")
        ]])
        if r["photo_id"]:
            await message.answer_photo(r["photo_id"], caption=caption, reply_markup=markup)
        else:
            await message.answer(caption, reply_markup=markup)
    markup = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Перейти к оплате · {money(total)}", callback_data="checkout_preview")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="home")]
    ])
    await message.answer("Отметьте нужные позиции ✅ и переходите к оформлению:", reply_markup=markup)


async def get_selected_cart(uid: int):
    async with pool.acquire() as con:
        return await con.fetch("""
            SELECT ci.id, ci.size, ci.color, p.id AS product_id, p.name, p.price
            FROM cart_items ci JOIN products p ON p.id = ci.product_id
            WHERE ci.user_id = $1 AND ci.selected = 1 ORDER BY ci.id
        """, uid)


class Checkout(StatesGroup):
    full_name = State()
    phone = State()
    address = State()
    comment = State()
    receipt = State()
    confirm = State()


class AddProduct(StatesGroup):
    details = State()
    photo = State()


@dp.message_handler(commands=["start"], state="*")
async def cmd_start(message: types.Message, state: FSMContext):
    await state.finish()
    await save_user(message.from_user)
    text = "Добро пожаловать в магазин одежды!\n"
    if WEBAPP_URL.startswith("https://"):
        text += "Нажмите кнопку ниже или синюю кнопку меню слева, чтобы открыть Mini App 🛍"
    else:
        text += "Используйте каталог в чате."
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
    await call.message.answer("Главное меню:", reply_markup=main_kb(call.from_user))


@dp.callback_query_handler(lambda c: c.data == "catalog", state="*")
async def cb_catalog(call: types.CallbackQuery, state: FSMContext):
    await state.finish()
    await call.answer()
    await call.message.answer("Выберите категорию:", reply_markup=categories_kb())


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("cat:"))
async def cb_category(call: types.CallbackQuery):
    idx = int(call.data.split(":")[1])
    if not 0 <= idx < len(CATEGORIES):
        await call.answer("Категория не найдена.", show_alert=True)
        return
    cat = CATEGORIES[idx]
    await call.answer()
    kb = await products_kb(cat)
    await call.message.answer(f"<b>{escape(cat)}</b>\nВыберите товар:", reply_markup=kb)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("page:"))
async def cb_page(call: types.CallbackQuery):
    _, idx, page_num = call.data.split(":")
    idx, page_num = int(idx), int(page_num)
    if not 0 <= idx < len(CATEGORIES) or page_num < 0:
        await call.answer("Страница не найдена.", show_alert=True)
        return
    cat = CATEGORIES[idx]
    await call.answer()
    kb = await products_kb(cat, page_num)
    await call.message.answer(f"<b>{escape(cat)}</b>\nВыберите товар:", reply_markup=kb)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("product:"))
async def cb_product(call: types.CallbackQuery, state: FSMContext):
    pid = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        p = await con.fetchrow("SELECT * FROM products WHERE id=$1 AND active=1", pid)
    await call.answer()
    if not p:
        await call.message.answer("Товар недоступен.")
        return
    await state.update_data(product_id=pid, size=None, color=None)
    await show_product(call.message, p)


async def update_choice(call: types.CallbackQuery, state: FSMContext, field: str, value: str):
    pid = int(call.data.split(":")[1])
    data = await state.get_data()
    if data.get("product_id") != pid:
        await state.update_data(product_id=pid, size=None, color=None)
    await state.update_data(**{field: value})
    data = await state.get_data()
    async with pool.acquire() as con:
        p = await con.fetchrow("SELECT * FROM products WHERE id=$1 AND active=1", pid)
    await call.answer()
    if p:
        await show_product(call.message, p, data.get("size"), data.get("color"))


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("size:"))
async def cb_size(call: types.CallbackQuery, state: FSMContext):
    _, pid, value = call.data.split(":", 2)
    await update_choice(call, state, "size", value)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("color:"))
async def cb_color(call: types.CallbackQuery, state: FSMContext):
    _, pid, value = call.data.split(":", 2)
    await update_choice(call, state, "color", value)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("add:"))
async def cb_add(call: types.CallbackQuery, state: FSMContext):
    pid = int(call.data.split(":")[1])
    data = await state.get_data()
    if data.get("product_id") != pid or not data.get("size") or not data.get("color"):
        await call.answer("Сначала выберите размер и цвет.", show_alert=True)
        return
    await save_user(call.from_user)
    async with pool.acquire() as con:
        exists = await con.fetchval("SELECT id FROM products WHERE id=$1 AND active=1", pid)
        if not exists:
            await call.answer("Товар недоступен.", show_alert=True)
            return
        await con.execute(
            "INSERT INTO cart_items(user_id,product_id,size,color,selected) VALUES($1,$2,$3,$4,1)",
            call.from_user.id, pid, data["size"], data["color"]
        )
    await call.answer("Добавлено в корзину!")
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🛒 Корзина", callback_data="cart"),
        InlineKeyboardButton(text="🛍 Каталог", callback_data="catalog")
    ]])
    await call.message.answer("Товар добавлен в корзину.", reply_markup=markup)


@dp.callback_query_handler(lambda c: c.data == "cart", state="*")
async def cb_cart(call: types.CallbackQuery, state: FSMContext):
    await state.finish()
    await call.answer()
    await render_cart(call.message, call.from_user.id)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("toggle:"))
async def cb_toggle(call: types.CallbackQuery):
    item_id = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        row = await con.fetchrow(
            "SELECT selected FROM cart_items WHERE id=$1 AND user_id=$2",
            item_id, call.from_user.id
        )
        if row:
            await con.execute(
                "UPDATE cart_items SET selected=$1 WHERE id=$2 AND user_id=$3",
                0 if row["selected"] else 1, item_id, call.from_user.id
            )
    await call.answer("Обновлено.")
    await render_cart(call.message, call.from_user.id)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("remove:"))
async def cb_remove(call: types.CallbackQuery):
    item_id = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        await con.execute("DELETE FROM cart_items WHERE id=$1 AND user_id=$2", item_id, call.from_user.id)
    await call.answer("Удалено.")
    await render_cart(call.message, call.from_user.id)


@dp.callback_query_handler(lambda c: c.data == "checkout_preview")
async def cb_checkout_preview(call: types.CallbackQuery):
    items = await get_selected_cart(call.from_user.id)
    if not items:
        await call.answer("Сначала отметьте товары галочками.", show_alert=True)
        return
    total = sum(x["price"] for x in items)
    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in items]
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Да, оформить", callback_data="checkout_yes"),
        InlineKeyboardButton(text="Нет", callback_data="cart")
    ]])
    await call.answer()
    await call.message.answer(
        "Проверьте заказ:\n\n" + "\n".join(lines) +
        f"\n\n<b>Итого: {money(total)}</b>\n\nПродолжить?",
        reply_markup=markup
    )


@dp.callback_query_handler(lambda c: c.data == "checkout_yes")
async def cb_checkout_yes(call: types.CallbackQuery, state: FSMContext):
    items = await get_selected_cart(call.from_user.id)
    if not items:
        await call.answer("Выбранных товаров нет.", show_alert=True)
        return
    await state.update_data(
        items=[dict(x) for x in items],
        total=sum(x["price"] for x in items)
    )
    await state.set_state(Checkout.full_name)
    await call.answer()
    await call.message.answer("Шаг 1/4. Введите ФИО полностью:")


@dp.message_handler(content_types=types.ContentType.WEB_APP_DATA, state="*")
async def handle_webapp_data(message: types.Message, state: FSMContext):
    await save_user(message.from_user)
    raw = message.web_app_data.data
    try:
        payload = json.loads(raw)
        raw_items = payload.get("items", [])
    except Exception:
        await message.answer("Ошибка данных из Mini App.")
        return
    if not raw_items:
        await message.answer("Корзина в Mini App пуста.")
        return

    valid_items = []
    total = 0
    async with pool.acquire() as con:
        for it in raw_items:
            pid = int(it.get("product_id") or it.get("id") or 0)
            size = str(it.get("size", "")).strip()
            color = str(it.get("color", "")).strip()
            p = await con.fetchrow("SELECT id,name,price FROM products WHERE id=$1 AND active=1", pid)
            if p and size and color:
                valid_items.append({
                    "id": None,
                    "product_id": p["id"],
                    "name": p["name"],
                    "price": p["price"],
                    "size": size,
                    "color": color
                })
                total += p["price"]

    if not valid_items:
        await message.answer("Не удалось распознать товары. Выберите размер и цвет.")
        return

    await state.update_data(items=valid_items, total=total)
    await state.set_state(Checkout.full_name)
    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in valid_items]
    await message.answer(
        "🛍 <b>Заказ из Mini App:</b>\n" + "\n".join(lines) +
        f"\n<b>Итого: {money(total)}</b>\n\nШаг 1/4. Введите ФИО полностью:"
    )


@dp.message_handler(state=Checkout.full_name)
async def step_name(message: types.Message, state: FSMContext):
    value = (message.text or "").strip()
    if len(value) < 5:
        await message.answer("Введите ФИО полностью (минимум 5 символов).")
        return
    await state.update_data(full_name=value)
    await state.set_state(Checkout.phone)
    await message.answer("Шаг 2/4. Введите номер телефона с кодом страны (например +79991234567):")


@dp.message_handler(state=Checkout.phone)
async def step_phone(message: types.Message, state: FSMContext):
    value = (message.text or "").strip()
    digits = re.sub(r"\D", "", value)
    if not 10 <= len(digits) <= 15:
        await message.answer("Неверный формат телефона. Пример: +79991234567")
        return
    await state.update_data(phone=value)
    await state.set_state(Checkout.address)
    await message.answer("Шаг 3/4. Введите город и адрес или пункт выдачи:")


@dp.message_handler(state=Checkout.address)
async def step_address(message: types.Message, state: FSMContext):
    value = (message.text or "").strip()
    if len(value) < 5:
        await message.answer("Адрес слишком короткий. Уточните адрес:")
        return
    await state.update_data(address=value)
    await state.set_state(Checkout.comment)
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Пропустить", callback_data="skip_comment")
    ]])
    await message.answer("Шаг 4/4. Комментарий к заказу (или нажмите «Пропустить»):", reply_markup=markup)


async def ask_receipt(message: types.Message):
    await message.answer(
        f"💳 <b>Реквизиты для оплаты:</b>\n{escape(PAYMENT_DETAILS)}\n\n"
        "После оплаты прикрепите скриншот или PDF-документ чека."
    )


@dp.callback_query_handler(lambda c: c.data == "skip_comment", state=Checkout.comment)
async def cb_skip_comment(call: types.CallbackQuery, state: FSMContext):
    await state.update_data(comment="")
    await state.set_state(Checkout.receipt)
    await call.answer()
    await ask_receipt(call.message)


@dp.message_handler(state=Checkout.comment)
async def step_comment(message: types.Message, state: FSMContext):
    await state.update_data(comment=(message.text or "").strip()[:1000])
    await state.set_state(Checkout.receipt)
    await ask_receipt(message)


@dp.message_handler(state=Checkout.receipt, content_types=types.ContentType.PHOTO)
async def step_receipt_photo(message: types.Message, state: FSMContext):
    await state.update_data(receipt_file_id=message.photo[-1].file_id, receipt_type="photo")
    await state.set_state(Checkout.confirm)
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Далее — отправить заказ", callback_data="receipt_done")
    ]])
    await message.answer("Скриншот получен. Нажмите «Далее», чтобы зафиксировать заказ.", reply_markup=markup)


@dp.message_handler(state=Checkout.receipt, content_types=types.ContentType.DOCUMENT)
async def step_receipt_doc(message: types.Message, state: FSMContext):
    await state.update_data(receipt_file_id=message.document.file_id, receipt_type="document")
    await state.set_state(Checkout.confirm)
    markup = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Далее — отправить заказ", callback_data="receipt_done")
    ]])
    await message.answer("Документ получен. Нажмите «Далее», чтобы зафиксировать заказ.", reply_markup=markup)


@dp.message_handler(state=Checkout.receipt, content_types=types.ContentType.ANY)
async def step_receipt_wrong(message: types.Message):
    await message.answer("Прикрепите фото или документ с подтверждением оплаты.")


@dp.callback_query_handler(lambda c: c.data == "receipt_done", state=Checkout.confirm)
async def cb_receipt_done(call: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    items = data.get("items", [])
    if not items or not data.get("receipt_file_id"):
        await call.answer("Не хватает данных заказа.", show_alert=True)
        return

    async with pool.acquire() as con:
        order_id = await con.fetchval("""
            INSERT INTO orders(user_id,items,total,full_name,phone,address,comment,
            receipt_file_id,receipt_type,status,created_at)
            VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'Новый',$10)
            RETURNING id
        """,
            call.from_user.id,
            json.dumps(items, ensure_ascii=False),
            data["total"],
            data["full_name"],
            data["phone"],
            data["address"],
            data.get("comment", ""),
            data["receipt_file_id"],
            data["receipt_type"],
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        )
        for x in items:
            if x.get("id"):
                await con.execute(
                    "DELETE FROM cart_items WHERE id=$1 AND user_id=$2",
                    int(x["id"]), call.from_user.id
                )

    await state.finish()
    await call.answer("Заказ отправлен!")
    await call.message.answer(
        f"✅ <b>Заказ #{order_id} принят</b>, ожидайте подтверждения.",
        reply_markup=main_kb(call.from_user)
    )

    user = call.from_user
    uname = f"@{user.username}" if user.username else "нет username"
    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in items]
    admin_text = (
        f"📦 <b>Новый заказ #{order_id}</b>\n"
        f"ФИО: {escape(data['full_name'])}\n"
        f"Телефон: {escape(data['phone'])}\n"
        f"Адрес: {escape(data['address'])}\n"
        f"Комментарий: {escape(data.get('comment') or '—')}\n"
        f"Покупатель: {uname} / <code>{user.id}</code>\n\n"
        + "\n".join(lines) +
        f"\n\n<b>Сумма: {money(data['total'])}</b>"
    )

    target_admin_id = ADMIN_ID
    if not target_admin_id and ADMIN_USERNAME:
        async with pool.acquire() as con:
            target_admin_id = await con.fetchval(
                "SELECT user_id FROM users WHERE lower(username)=$1", ADMIN_USERNAME
            )

    if target_admin_id:
        try:
            await bot.send_message(target_admin_id, admin_text)
            if data["receipt_type"] == "photo":
                await bot.send_photo(target_admin_id, data["receipt_file_id"], caption=f"Чек к заказу #{order_id}")
            else:
                await bot.send_document(target_admin_id, data["receipt_file_id"], caption=f"Чек к заказу #{order_id}")
            await bot.send_message(
                target_admin_id,
                "Управление заказами:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="📦 Мои заказы", callback_data="admin_orders")
                ]])
            )
        except Exception:
            log.exception("Не удалось отправить уведомление админу")


async def send_admin_orders(message: types.Message):
    async with pool.acquire() as con:
        rows = await con.fetch("SELECT id,total,status,created_at,full_name FROM orders ORDER BY id DESC LIMIT 25")
    if not rows:
        await message.answer("Заказов пока нет.")
        return
    for row in rows:
        markup = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="Открыть заказ", callback_data=f"order:{row['id']}")
        ]])
        await message.answer(
            f"<b>Заказ #{row['id']}</b>\n{escape(row['full_name'])}\n"
            f"{money(row['total'])} · Статус: {escape(row['status'])}\n{row['created_at']}",
            reply_markup=markup
        )


@dp.message_handler(commands=["orders"])
async def cmd_orders(message: types.Message):
    if not is_admin(message.from_user):
        return
    await send_admin_orders(message)


@dp.callback_query_handler(lambda c: c.data == "admin_orders")
async def cb_admin_orders(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    await call.answer()
    await send_admin_orders(call.message)


@dp.callback_query_handler(lambda c: c.data and c.data.startswith("order:"))
async def cb_order_detail(call: types.CallbackQuery):
    if not is_admin(call.from_user):
        await call.answer("Нет доступа.", show_alert=True)
        return
    oid = int(call.data.split(":")[1])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT * FROM orders WHERE id=$1", oid)
    if not row:
        await call.answer("Заказ не найден.", show_alert=True)
        return
    items = json.loads(row["items"])
    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in items]
    text = (
        f"📦 <b>Заказ #{oid}</b>\nДата: {row['created_at']}\nСтатус: <b>{escape(row['status'])}</b>\n"
        f"ФИО: {escape(row['full_name'])}\nТелефон: {escape(row['phone'])}\nАдрес: {escape(row['address'])}\n"
        f"Комментарий: {escape(row['comment'] or '—')}\n\n" + "\n".join(lines) +
        f"\n\n<b>Итого: {money(row['total'])}</b>"
    )
    btns = [InlineKeyboardButton(text=s, callback_data=f"status:{oid}:{i}") for i, s in enumerate(STATUSES)]
    markup = InlineKeyboardMarkup(inline_keyboard=[btns[:2], btns[2:]])
    await call.answer()
    await call.message.answer(text, reply_markup=markup)
    if row["receipt_type"] == "photo":
        await bot.send_photo(call.from_user.id, row["receipt_file_id"], caption=f"Чек к заказу #{oid}")
    else:
        await bot.send_document(call.from_user.id, row["receipt_file_id"], caption=f"Чек к заказу #{oid}")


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
        row = await con.fetchrow("SELECT user_id FROM orders WHERE id=$1", oid)
        if not row:
            await call.answer("Заказ не найден.", show_alert=True)
            return
        await con.execute("UPDATE orders SET status=$1 WHERE id=$2", status, oid)
    await call.answer("Статус обновлён.")
    await call.message.answer(f"Статус заказа #{oid}: <b>{status}</b>")
    try:
        await bot.send_message(row["user_id"], f"🔔 Статус заказа #{oid} изменён: <b>{status}</b>")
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
<title>Магазин одежды</title>
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
  :root {
    --bg: var(--tg-theme-bg-color, #121212);
    --card: var(--tg-theme-secondary-bg-color, #1e1e1e);
    --text: var(--tg-theme-text-color, #ffffff);
    --hint: var(--tg-theme-hint-color, #999999);
    --btn: var(--tg-theme-button-color, #2ea6ff);
    --btn-text: var(--tg-theme-button-text-color, #ffffff);
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, sans-serif; }
  body { background: var(--bg); color: var(--text); padding-bottom: 90px; }
  header { position: sticky; top: 0; background: var(--bg); z-index: 10; padding: 12px 14px 8px; border-bottom: 1px solid rgba(255,255,255,0.08); display: flex; justify-content: space-between; align-items: center; }
  header h1 { font-size: 19px; font-weight: 700; }
  .cart-badge { background: var(--btn); color: var(--btn-text); border: none; padding: 8px 14px; border-radius: 20px; font-weight: 600; font-size: 14px; cursor: pointer; }
  .cats { display: flex; gap: 8px; overflow-x: auto; padding: 10px 14px; scrollbar-width: none; }
  .cats::-webkit-scrollbar { display: none; }
  .cat-btn { white-space: nowrap; background: var(--card); color: var(--text); border: 1px solid rgba(255,255,255,0.1); padding: 8px 14px; border-radius: 20px; font-size: 14px; cursor: pointer; }
  .cat-btn.active { background: var(--btn); color: var(--btn-text); border-color: transparent; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; padding: 8px 14px; }
  .card { background: var(--card); border-radius: 14px; overflow: hidden; display: flex; flex-direction: column; cursor: pointer; }
  .card-img { width: 100%; aspect-ratio: 1/1; object-fit: cover; background: linear-gradient(135deg, #2b2b2b, #3d3d3d); display: flex; align-items: center; justify-content: center; font-size: 42px; }
  .card-body { padding: 10px; display: flex; flex-direction: column; gap: 4px; }
  .card-title { font-size: 14px; font-weight: 600; line-height: 1.25; }
  .card-price { font-size: 15px; font-weight: 700; color: #4cd964; }
  .modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.7); display: none; align-items: flex-end; z-index: 50; }
  .modal-bg.open { display: flex; }
  .modal { background: var(--card); width: 100%; max-height: 90vh; overflow-y: auto; border-radius: 18px 18px 0 0; padding: 16px; display: flex; flex-direction: column; gap: 12px; }
  .modal-img { width: 100%; max-height: 260px; min-height: 180px; object-fit: cover; border-radius: 12px; background: linear-gradient(135deg, #2b2b2b, #3d3d3d); display: flex; align-items: center; justify-content: center; font-size: 64px; }
  .modal h2 { font-size: 18px; }
  .modal .desc { color: var(--hint); font-size: 14px; line-height: 1.4; }
  .modal .price { font-size: 20px; font-weight: 700; color: #4cd964; }
  .section-label { font-size: 13px; color: var(--hint); margin-bottom: 6px; }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { padding: 8px 14px; border-radius: 10px; border: 1px solid rgba(255,255,255,0.2); background: transparent; color: var(--text); font-size: 14px; cursor: pointer; }
  .chip.active { background: var(--btn); color: var(--btn-text); border-color: transparent; font-weight: 600; }
  .primary-btn { width: 100%; padding: 14px; border-radius: 12px; border: none; background: var(--btn); color: var(--btn-text); font-size: 16px; font-weight: 700; cursor: pointer; margin-top: 6px; }
  .cart-item { background: var(--card); border-radius: 12px; padding: 12px; display: flex; gap: 10px; align-items: center; margin-bottom: 10px; }
  .cart-item input[type=checkbox] { width: 22px; height: 22px; accent-color: var(--btn); }
  .cart-info { flex: 1; font-size: 14px; }
  .cart-info small { color: var(--hint); display: block; margin-top: 2px; }
  .del-btn { background: rgba(255,59,48,0.15); color: #ff3b30; border: none; padding: 8px 10px; border-radius: 8px; cursor: pointer; }
  .bottom-bar { position: fixed; left: 0; right: 0; bottom: 0; background: var(--bg); border-top: 1px solid rgba(255,255,255,0.1); padding: 12px 14px; display: flex; gap: 10px; align-items: center; z-index: 20; }
  .bottom-total { flex: 1; font-size: 16px; font-weight: 700; }
  .bottom-bar button { padding: 12px 18px; border-radius: 12px; border: none; background: var(--btn); color: var(--btn-text); font-weight: 700; font-size: 15px; cursor: pointer; }
  .empty { text-align: center; color: var(--hint); padding: 40px 20px; }
</style>
</head>
<body>
<header>
  <h1>🛍 Магазин одежды</h1>
  <button class="cart-badge" onclick="showCart()">Корзина (<span id="cartCount">0</span>)</button>
</header>

<div id="catalogView">
  <div class="cats" id="catsBar"></div>
  <div class="grid" id="productsGrid"></div>
</div>

<div id="cartView" style="display:none; padding: 12px 14px;">
  <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
    <h2>🛒 Корзина</h2>
    <button class="cat-btn" onclick="showCatalog()">⬅️ В каталог</button>
  </div>
  <div id="cartList"></div>
</div>

<div class="bottom-bar" id="cartBottomBar" style="display:none;">
  <div class="bottom-total">Итого: <span id="cartTotal">0 ₽</span></div>
  <button onclick="checkoutMiniApp()">Оформить заказ</button>
</div>

<div class="modal-bg" id="modalBg" onclick="if(event.target===this)closeModal()">
  <div class="modal">
    <div id="mImgBox" class="modal-img">🛍</div>
    <h2 id="mName"></h2>
    <div class="desc" id="mDesc"></div>
    <div class="price" id="mPrice"></div>
    <div>
      <div class="section-label">Размер:</div>
      <div class="chips" id="mSizes"></div>
    </div>
    <div>
      <div class="section-label">Цвет:</div>
      <div class="chips" id="mColors"></div>
    </div>
    <button class="primary-btn" onclick="addToCartFromModal()">Добавить в корзину</button>
  </div>
</div>

<script>
const tg = window.Telegram.WebApp;
tg.ready();
tg.expand();

let products = [];
let cart = JSON.parse(localStorage.getItem("shop_cart") || "[]");
let activeCat = "Все";
let currentProduct = null;
let selectedSize = null;
let selectedColor = null;

function fmt(n) { return Number(n).toLocaleString("ru-RU") + " ₽"; }
function saveCart() { localStorage.setItem("shop_cart", JSON.stringify(cart)); updateCartBadge(); }
function updateCartBadge() { document.getElementById("cartCount").textContent = cart.length; }

async function loadCatalog() {
  const res = await fetch("/api/catalog");
  products = await res.json();
  renderCats();
  renderGrid();
  updateCartBadge();
}

function renderCats() {
  const cats = ["Все", ...new Set(products.map(p => p.category))];
  document.getElementById("catsBar").innerHTML = cats.map(c =>
    `<button class="cat-btn ${c === activeCat ? 'active' : ''}" onclick="setCat('${c}')">${c}</button>`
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
      ${p.photo_url
        ? `<img class="card-img" src="${p.photo_url}" onerror="this.outerHTML='<div class=\\'card-img\\'>🛍</div>'">`
        : `<div class="card-img">🛍</div>`}
      <div class="card-body">
        <div class="card-title">${p.name}</div>
        <div class="card-price">${fmt(p.price)}</div>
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

  const imgBox = document.getElementById("mImgBox");
  if (p.photo_url) {
    imgBox.outerHTML = `<img id="mImgBox" class="modal-img" src="${p.photo_url}" onerror="this.outerHTML='<div id=\\'mImgBox\\' class=\\'modal-img\\'>🛍</div>'">`;
  } else {
    imgBox.outerHTML = `<div id="mImgBox" class="modal-img">🛍</div>`;
  }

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
    size: selectedSize,
    color: selectedColor,
    selected: true
  });
  saveCart();
  closeModal();
  tg.HapticFeedback?.notificationOccurred("success");
}

function showCart() {
  document.getElementById("catalogView").style.display = "none";
  document.getElementById("cartView").style.display = "block";
  document.getElementById("cartBottomBar").style.display = "flex";
  renderCart();
}
function showCatalog() {
  document.getElementById("cartView").style.display = "none";
  document.getElementById("cartBottomBar").style.display = "none";
  document.getElementById("catalogView").style.display = "block";
}

function renderCart() {
  const box = document.getElementById("cartList");
  if (!cart.length) {
    box.innerHTML = `<div class="empty">Корзина пуста. Вернитесь в каталог!</div>`;
  } else {
    box.innerHTML = cart.map((it, idx) => `
      <div class="cart-item">
        <input type="checkbox" ${it.selected ? "checked" : ""} onchange="toggleItem(${idx})">
        <div class="cart-info">
          <b>${it.name}</b>
          <small>Размер: ${it.size} · Цвет: ${it.color}</small>
          <div style="color:#4cd964;font-weight:700;margin-top:4px;">${fmt(it.price)}</div>
        </div>
        <button class="del-btn" onclick="removeItem(${idx})">✕</button>
      </div>
    `).join("");
  }
  const total = cart.filter(x => x.selected).reduce((s, x) => s + x.price, 0);
  document.getElementById("cartTotal").textContent = fmt(total);
}

function toggleItem(idx) { cart[idx].selected = !cart[idx].selected; saveCart(); renderCart(); }
function removeItem(idx) { cart.splice(idx, 1); saveCart(); renderCart(); }

async function checkoutMiniApp() {
  const selected = cart.filter(x => x.selected);
  if (!selected.length) { tg.showAlert("Отметьте хотя бы один товар галочкой"); return; }
  const user = tg.initDataUnsafe && tg.initDataUnsafe.user ? tg.initDataUnsafe.user : null;
  if (!user) { tg.showAlert("Не удалось определить пользователя"); return; }
  try {
    const res = await fetch("/api/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        user_id: user.id,
        username: user.username || "",
        first_name: user.first_name || "",
        items: selected.map(x => ({ product_id: x.product_id, size: x.size, color: x.color }))
      })
    });
    if (!res.ok) {
      tg.showAlert("Ошибка при оформлении заказа");
      return;
    }
    cart = cart.filter(x => !x.selected);
    saveCart();
    tg.close();
  } catch (e) {
    tg.showAlert("Ошибка сети, попробуйте ещё раз");
  }
}

loadCatalog();
</script>
</body>
</html>
"""


# ==================== ВЕБ-СЕРВЕР ДЛЯ RENDER ====================

async def handle_index(request):
    return web.Response(text=MINI_APP_HTML, content_type="text/html")


async def handle_health(request):
    return web.Response(text="ok")


async def handle_catalog_api(request):
    async with pool.acquire() as con:
        rows = await con.fetch(
            "SELECT id,category,name,description,price,sizes,colors,photo_id FROM products WHERE active=1 ORDER BY id DESC"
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
            "photo_url": f"/api/img/{r['id']}" if r["photo_id"] else ""
        })
    return web.json_response(data)


async def handle_checkout_api(request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "bad json"}, status=400)

    uid = int(data.get("user_id") or 0)
    if not uid:
        return web.json_response({"ok": False, "error": "no user"}, status=400)

    async with pool.acquire() as con:
        await con.execute(
            """INSERT INTO users(user_id, username, first_name) VALUES($1,$2,$3)
               ON CONFLICT(user_id) DO UPDATE SET username=EXCLUDED.username, first_name=EXCLUDED.first_name""",
            uid,
            data.get("username") or "",
            data.get("first_name") or ""
        )

    raw_items = data.get("items") or []
    valid_items = []
    total = 0
    async with pool.acquire() as con:
        for it in raw_items:
            pid = int(it.get("product_id") or it.get("id") or 0)
            size = str(it.get("size", "")).strip()
            color = str(it.get("color", "")).strip()
            p = await con.fetchrow("SELECT id,name,price FROM products WHERE id=$1 AND active=1", pid)
            if p and size and color:
                valid_items.append({
                    "id": None,
                    "product_id": p["id"],
                    "name": p["name"],
                    "price": p["price"],
                    "size": size,
                    "color": color
                })
                total += p["price"]

    if not valid_items:
        return web.json_response({"ok": False, "error": "empty"}, status=400)

    state = dp.current_state(chat=uid, user=uid)
    await state.set_state(Checkout.full_name)
    await state.set_data({"items": valid_items, "total": total})

    lines = [f"• {escape(x['name'])} ({escape(x['size'])}, {escape(x['color'])}) — {money(x['price'])}" for x in valid_items]
    try:
        await bot.send_message(
            uid,
            "🛍 <b>Заказ из Mini App:</b>\n" + "\n".join(lines) +
            f"\n<b>Итого: {money(total)}</b>\n\nШаг 1/4. Введите ФИО полностью:"
        )
    except Exception:
        log.exception("Не удалось отправить сообщение после Mini App")

    return web.json_response({"ok": True})


async def handle_img(request):
    pid = int(request.match_info["pid"])
    async with pool.acquire() as con:
        row = await con.fetchrow("SELECT photo_id FROM products WHERE id=$1", pid)
    if not row or not row["photo_id"]:
        raise web.HTTPNotFound()
    try:
        tg_file = await bot.get_file(row["photo_id"])
        url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{tg_file.file_path}"
        async with ClientSession() as session:
            async with session.get(url) as resp:
                body = await resp.read()
                return web.Response(body=body, content_type=resp.content_type)
    except Exception:
        raise web.HTTPNotFound()


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/catalog", handle_catalog_api)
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
        DATABASE_URL,
        min_size=1,
        max_size=5,
        max_inactive_connection_lifetime=60
    )
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)

    runner = await start_web_server()
    if WEBAPP_URL.startswith("https://"):
        await setup_menu_button(WEBAPP_URL)

    log.info(f"Бот запущен. Mini App URL: {WEBAPP_URL}")
    try:
        await dp.start_polling()
    finally:
        await runner.cleanup()
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
