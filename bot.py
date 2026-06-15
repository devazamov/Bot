"""
A'ZAMOV ACADEMY — TELEGRAM BOT
Bitta fayl, hech qanday tashqi modul kerak emas (firebase_admin yo'q)
Faqat: pip install aiogram groq python-dotenv requests
"""

import asyncio, logging, os, re, json
import requests
from dotenv import load_dotenv
from groq import Groq
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message, CallbackQuery,
    InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
)

# ═══════════════════════════════════════════════════════
#  1. .env FAYLNI TO'LDIRING (pastdagi yo'riqnoma)
# ═══════════════════════════════════════════════════════
load_dotenv()

BOT_TOKEN    = os.getenv("BOT_TOKEN", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
APP_URL      = os.getenv("APP_URL", "https://azamov-web.web.app").strip()
FB_API_KEY   = "AIzaSyC1gvNUmUyk4Mt7KfiRyG-A6pU-goDQbEY"   # Firebase API key (o'zgartirmang)
FB_PROJECT   = "azamov-web"                                   # Firebase Project ID (o'zgartirmang)

# Admin Telegram ID larini o'qish
ADMIN_IDS: list[int] = []
for x in os.getenv("ADMIN_IDS", "").split(","):
    x = x.strip()
    if x.lstrip("-").isdigit():
        ADMIN_IDS.append(int(x))

# ── Tekshirish ──────────────────────────────────────────
ERRORS = []
if not BOT_TOKEN or not BOT_TOKEN.startswith(("bot", "7", "6", "5", "8")):
    ERRORS.append("BOT_TOKEN noto'g'ri yoki bo'sh")
if not ADMIN_IDS:
    ERRORS.append("ADMIN_IDS bo'sh (t.me/userinfobot dan ID oling)")

if ERRORS:
    print("\n" + "═"*55)
    print("  ❌  .env FAYLI TO'G'RI TO'LDIRILMAGAN!")
    print("═"*55)
    for e in ERRORS:
        print(f"  ✗  {e}")
    print("\n  .env faylini Notepad da oching va to'ldiring:")
    print("  ─────────────────────────────────────────────")
    print("  BOT_TOKEN=7123456789:AAFxxxxxxxxxxx")
    print("  ADMIN_IDS=123456789")
    print("  GROQ_API_KEY=gsk_xxxxxx   (ixtiyoriy, AI uchun)")
    print("  APP_URL=https://azamov-web.web.app")
    print("  ─────────────────────────────────────────────")
    print("  BOT_TOKEN:  t.me/BotFather → /newbot")
    print("  ADMIN_IDS:  t.me/userinfobot → /start → Id")
    print("═"*55 + "\n")
    raise SystemExit(1)

# ── Logging ─────────────────────────────────────────────
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
log = logging.getLogger(__name__)

# ── Bot ─────────────────────────────────────────────────
bot    = Bot(token=BOT_TOKEN, parse_mode="HTML")
dp     = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)
groq_client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

# ═══════════════════════════════════════════════════════
#  FIREBASE — REST API (firebase_admin kerak emas!)
# ═══════════════════════════════════════════════════════
FS_URL = f"https://firestore.googleapis.com/v1/projects/{FB_PROJECT}/databases/(default)/documents"

def _to_fs(val):
    """Python → Firestore field"""
    if isinstance(val, bool):   return {"booleanValue": val}
    if isinstance(val, int):    return {"integerValue": str(val)}
    if isinstance(val, float):  return {"doubleValue": val}
    if isinstance(val, str):    return {"stringValue": val}
    if val is None:             return {"nullValue": None}
    if isinstance(val, dict):
        return {"mapValue": {"fields": {k: _to_fs(v) for k, v in val.items()}}}
    if isinstance(val, list):
        return {"arrayValue": {"values": [_to_fs(i) for i in val]}}
    return {"stringValue": str(val)}

def _from_fs(f):
    """Firestore field → Python"""
    if "stringValue"   in f: return f["stringValue"]
    if "integerValue"  in f: return int(f["integerValue"])
    if "doubleValue"   in f: return f["doubleValue"]
    if "booleanValue"  in f: return f["booleanValue"]
    if "nullValue"     in f: return None
    if "timestampValue"in f: return f["timestampValue"]
    if "mapValue"      in f:
        return {k: _from_fs(v) for k, v in f["mapValue"].get("fields", {}).items()}
    if "arrayValue"    in f:
        return [_from_fs(v) for v in f["arrayValue"].get("values", [])]
    return None

def fs_add(col: str, data: dict) -> str | None:
    """Yangi hujjat qo'shish, ID qaytaradi"""
    fields = {k: _to_fs(v) for k, v in data.items()}
    try:
        r = requests.post(f"{FS_URL}/{col}", json={"fields": fields}, timeout=15)
        if r.ok:
            return r.json()["name"].split("/")[-1]
    except Exception as e:
        log.error(f"fs_add error: {e}")
    return None

def fs_set(col: str, doc_id: str, data: dict) -> bool:
    """Hujjat yaratish/to'liq yangilash"""
    fields = {k: _to_fs(v) for k, v in data.items()}
    try:
        r = requests.patch(f"{FS_URL}/{col}/{doc_id}", json={"fields": fields}, timeout=15)
        return r.ok
    except Exception as e:
        log.error(f"fs_set error: {e}")
        return False

def fs_update(col: str, doc_id: str, data: dict) -> bool:
    """Faqat ba'zi fieldlarni yangilash"""
    fields = {k: _to_fs(v) for k, v in data.items()}
    mask = "&".join(f"updateMask.fieldPaths={k}" for k in data)
    try:
        r = requests.patch(
            f"{FS_URL}/{col}/{doc_id}?{mask}",
            json={"fields": fields}, timeout=15
        )
        return r.ok
    except Exception as e:
        log.error(f"fs_update error: {e}")
        return False

def fs_get(col: str, doc_id: str) -> dict | None:
    """Hujjat o'qish"""
    try:
        r = requests.get(f"{FS_URL}/{col}/{doc_id}", timeout=10)
        if r.ok:
            return {k: _from_fs(v) for k, v in r.json().get("fields", {}).items()}
    except Exception as e:
        log.error(f"fs_get error: {e}")
    return None

def fs_query(col: str, field: str, value) -> list[dict]:
    """Oddiy where = query"""
    body = {"structuredQuery": {
        "from": [{"collectionId": col}],
        "where": {"fieldFilter": {
            "field": {"fieldPath": field},
            "op": "EQUAL",
            "value": _to_fs(value)
        }}
    }}
    try:
        r = requests.post(
            f"https://firestore.googleapis.com/v1/projects/{FB_PROJECT}/databases/(default)/documents:runQuery",
            json=body, timeout=15
        )
        results = []
        for item in r.json():
            doc = item.get("document")
            if doc:
                doc_id = doc["name"].split("/")[-1]
                fields = {k: _from_fs(v) for k, v in doc.get("fields", {}).items()}
                results.append({"id": doc_id, **fields})
        return results
    except Exception as e:
        log.error(f"fs_query error: {e}")
        return []

def fs_list(col: str, limit: int = 100) -> list[dict]:
    """Kolleksiyani ro'yxatga olish"""
    try:
        r = requests.get(f"{FS_URL}/{col}?pageSize={limit}", timeout=15)
        results = []
        for doc in r.json().get("documents", []):
            doc_id = doc["name"].split("/")[-1]
            fields = {k: _from_fs(v) for k, v in doc.get("fields", {}).items()}
            results.append({"id": doc_id, **fields})
        return results
    except Exception as e:
        log.error(f"fs_list error: {e}")
        return []

def fb_create_user(phone: str, password: str) -> tuple[str | None, str | None]:
    """Firebase Auth da user yaratish. Returns: (uid, error)"""
    email = f"998{phone}@azamovacademy.uz"
    try:
        r = requests.post(
            f"https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={FB_API_KEY}",
            json={"email": email, "password": password, "returnSecureToken": True},
            timeout=15
        )
        data = r.json()
        if "localId" in data:
            return data["localId"], None
        err = data.get("error", {}).get("message", "UNKNOWN")
        if err == "EMAIL_EXISTS":
            return None, "Bu telefon allaqachon ro'yxatda!"
        return None, f"Firebase xato: {err}"
    except Exception as e:
        return None, f"Ulanish xatosi: {e}"

# ═══════════════════════════════════════════════════════
#  YORDAMCHI FUNKSIYALAR
# ═══════════════════════════════════════════════════════
def get_reg(tg_id: int) -> dict | None:
    rows = fs_query("registrations", "telegramId", tg_id)
    return rows[0] if rows else None

def make_password(phone: str, name: str) -> str:
    c = name[0].upper() if name else "X"
    return f"Acad{phone[-4:]}@{c}"

def is_admin(tg_id: int) -> bool:
    return tg_id in ADMIN_IDS

# ═══════════════════════════════════════════════════════
#  FSM STATES
# ═══════════════════════════════════════════════════════
class Reg(StatesGroup):
    name  = State()
    phone = State()
    goal  = State()

class AI(StatesGroup):
    chat = State()

class Bcast(StatesGroup):
    text = State()

ai_history: dict[int, list] = {}

# ═══════════════════════════════════════════════════════
#  KLAVIATURALAR
# ═══════════════════════════════════════════════════════
def start_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✍️ Ro'yxatdan o'tish", callback_data="reg")],
        [InlineKeyboardButton(text="ℹ️ Platform haqida",   callback_data="about")],
        [InlineKeyboardButton(text="🤖 AI bilan gaplash",  callback_data="ai")],
    ])

def approved_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 App ga kirish",    url=APP_URL)],
        [InlineKeyboardButton(text="📋 Login ma'lumotim", callback_data="mylogin")],
        [InlineKeyboardButton(text="🤖 AI bilan gaplash", callback_data="ai")],
    ])

def admin_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📋 So'rovlar"),    KeyboardButton(text="👥 Foydalanuvchilar")],
        [KeyboardButton(text="📊 Statistika"),   KeyboardButton(text="📢 Xabar yuborish")],
    ], resize_keyboard=True)

# ═══════════════════════════════════════════════════════
#  /START
# ═══════════════════════════════════════════════════════
@router.message(CommandStart())
async def cmd_start(msg: Message, state: FSMContext):
    await state.clear()
    ai_history.pop(msg.from_user.id, None)
    tg_id = msg.from_user.id

    if is_admin(tg_id):
        await msg.answer("👑 <b>Admin panelga xush kelibsiz!</b>", reply_markup=admin_kb())
        return

    reg = get_reg(tg_id)
    if reg:
        status = reg.get("status", "pending")
        if status == "approved":
            await msg.answer(
                f"✅ <b>Xush kelibsiz, {reg.get('name', '')}!</b>\n\n"
                "Platformaga kirishingiz mumkin:",
                reply_markup=approved_kb()
            )
        elif status == "pending":
            await msg.answer(
                "⏳ <b>So'rovingiz ko'rib chiqilmoqda.</b>\n\n"
                "Admin tasdiqlashi bilanoq login va parol yuboriladi. 🙏"
            )
        else:
            await msg.answer(
                "❌ So'rovingiz rad etilgan.\nQayta urinib ko'ring:",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="✍️ Qayta ro'yxatdan o'tish", callback_data="reg")
                ]])
            )
        return

    await msg.answer(
        "🎓 <b>A'zamov Academy</b>ga xush kelibsiz!\n\n"
        "📚 <b>Kurslar:</b>\n"
        "🌐 Web dasturlash\n"
        "📱 Mobile dasturlash\n"
        "🤖 Sun'iy intellekt\n"
        "🔤 Ingliz tili\n"
        "🎨 Grafik dizayn\n"
        "✈️ Telegram bot\n"
        "➗ Matematika\n\n"
        "📹 Video · ⚡ Amaliy · 🏆 Reyting · 🤖 AI\n\n"
        "👇 Boshlash:",
        reply_markup=start_kb()
    )

# ═══════════════════════════════════════════════════════
#  ABOUT
# ═══════════════════════════════════════════════════════
@router.callback_query(F.data == "about")
async def cb_about(cb: CallbackQuery):
    await cb.message.edit_text(
        "📖 <b>A'zamov Academy haqida</b>\n\n"
        "🏆 Zamonaviy online ta'lim platformasi.\n\n"
        "<b>Qanday ishlaydi:</b>\n"
        "1️⃣ Ro'yxatdan o'ting\n"
        "2️⃣ Admin akk ochadi (1–24 soat)\n"
        "3️⃣ Login va parol yuboriladi\n"
        "4️⃣ App ga kirib o'rganishni boshlang!\n\n"
        "<b>Nimalar bor:</b>\n"
        "📹 Video darsliklar\n"
        "⚡ Amaliy mashqlar\n"
        "📋 Uyga vazifalar\n"
        "🎯 Testlar\n"
        "🏆 Reyting tizimi\n"
        "🤖 AI yordamchi\n"
        "🪙 Coin va sovrinlar\n\n"
        f"🌐 {APP_URL}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✍️ Ro'yxatdan o'tish", callback_data="reg")],
            [InlineKeyboardButton(text="⬅️ Orqaga", callback_data="back")],
        ])
    )
    await cb.answer()

@router.callback_query(F.data == "back")
async def cb_back(cb: CallbackQuery):
    await cb.message.edit_text(
        "🎓 <b>A'zamov Academy</b>ga xush kelibsiz!\n\n"
        "📚 Web · Mobile · AI · English · Dizayn · Bot · Math\n\n"
        "👇 Boshlash:",
        reply_markup=start_kb()
    )
    await cb.answer()

# ═══════════════════════════════════════════════════════
#  RO'YXATDAN O'TISH
# ═══════════════════════════════════════════════════════
@router.callback_query(F.data == "reg")
async def cb_reg(cb: CallbackQuery, state: FSMContext):
    tg_id = cb.from_user.id
    if is_admin(tg_id):
        await cb.answer("Siz adminsiz!", show_alert=True)
        return
    reg = get_reg(tg_id)
    if reg and reg.get("status") == "pending":
        await cb.answer("Allaqachon so'rov yuborgansiz!", show_alert=True)
        return
    if reg and reg.get("status") == "approved":
        await cb.answer("Allaqachon ro'yxatdan o'tgansiz!", show_alert=True)
        return

    await cb.message.edit_text(
        "✍️ <b>Ro'yxatdan o'tish</b>\n\n"
        "<b>1-qadam:</b> Ism-Familiyangizni yozing\n"
        "<i>Masalan: Jasur Toshmatov</i>"
    )
    await state.set_state(Reg.name)
    await cb.answer()

@router.message(Reg.name)
async def reg_name(msg: Message, state: FSMContext):
    name = (msg.text or "").strip()
    if len(name) < 3 or len(name) > 60:
        await msg.answer("❌ Ism 3–60 belgi bo'lsin. Qayta kiriting:")
        return
    await state.update_data(name=name)
    await msg.answer(
        f"✅ Ism: <b>{name}</b>\n\n"
        "<b>2-qadam:</b> Telefon raqamingizni yozing\n"
        "<i>Masalan: 901234567</i>",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="📱 Raqamni yuborish", request_contact=True)]],
            resize_keyboard=True, one_time_keyboard=True
        )
    )
    await state.set_state(Reg.phone)

@router.message(Reg.phone)
async def reg_phone(msg: Message, state: FSMContext):
    if msg.contact:
        phone = re.sub(r"\D", "", msg.contact.phone_number)
    else:
        phone = re.sub(r"\D", "", msg.text or "")
    if phone.startswith("998"):
        phone = phone[3:]
    if len(phone) != 9:
        await msg.answer(
            "❌ Noto'g'ri! 9 ta raqam kiriting.\n"
            "<i>Masalan: 901234567</i>",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    # Allaqachon bormi?
    existing = fs_query("registrations", "phone", phone)
    if any(e.get("status") == "approved" for e in existing):
        await msg.answer(
            "❌ Bu telefon allaqachon ro'yxatda!\nBoshqa raqam kiriting.",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    await state.update_data(phone=phone)
    await msg.answer(
        f"✅ Tel: <b>+998{phone}</b>\n\n"
        "<b>3-qadam:</b> Nima o'rganmoqchisiz?",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[
                [KeyboardButton(text="🌐 Web dasturlash"),   KeyboardButton(text="📱 Mobile")],
                [KeyboardButton(text="🤖 Sun'iy intellekt"), KeyboardButton(text="🔤 Ingliz tili")],
                [KeyboardButton(text="🎨 Grafik dizayn"),    KeyboardButton(text="✈️ Telegram bot")],
                [KeyboardButton(text="➗ Matematika"),       KeyboardButton(text="💻 Barchasi")],
            ],
            resize_keyboard=True, one_time_keyboard=True
        )
    )
    await state.set_state(Reg.goal)

@router.message(Reg.goal)
async def reg_goal(msg: Message, state: FSMContext):
    goal = (msg.text or "").strip()
    if not goal:
        await msg.answer("❌ Maqsadingizni kiriting:")
        return

    data  = await state.get_data()
    name  = data["name"]
    phone = data["phone"]
    tg_id = msg.from_user.id
    tg_un = msg.from_user.username or ""
    await state.clear()

    # Firestore ga saqlash
    reg_id = fs_add("registrations", {
        "telegramId": tg_id, "telegramUsername": tg_un,
        "name": name, "phone": phone,
        "goal": goal, "status": "pending",
    })

    if not reg_id:
        await msg.answer(
            "❌ Xatolik yuz berdi. Internetni tekshiring va /start ni qayta bosing.",
            reply_markup=ReplyKeyboardRemove()
        )
        return

    await msg.answer(
        "🎉 <b>So'rovingiz yuborildi!</b>\n\n"
        "━━━━━━━━━━━━━━━\n"
        f"👤 Ism:    <b>{name}</b>\n"
        f"📱 Tel:    <b>+998{phone}</b>\n"
        f"🎯 Maqsad: <b>{goal}</b>\n"
        "━━━━━━━━━━━━━━━\n\n"
        "⏳ Admin ko'rib chiqadi.\n"
        "Tasdiqlangach <b>login va parol</b> yuboriladi!\n"
        "Odatda <b>1–24 soat</b> ichida javob. 🙏",
        reply_markup=ReplyKeyboardRemove()
    )

    # Adminga xabar
    text = (
        "🆕 <b>Yangi ro'yxatdan o'tish!</b>\n\n"
        "━━━━━━━━━━━━━━━\n"
        f"👤 Ism:    <b>{name}</b>\n"
        f"📱 Tel:    <b>+998{phone}</b>\n"
        f"🎯 Maqsad: <b>{goal}</b>\n"
        f"💬 TG:    @{tg_un or '—'}\n"
        f"🆔 ID:    <code>{tg_id}</code>\n"
        "━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Qabul qilish", callback_data=f"approve:{reg_id}"),
        InlineKeyboardButton(text="❌ Rad etish",    callback_data=f"reject:{reg_id}"),
    ]])
    for aid in ADMIN_IDS:
        try:
            await bot.send_message(aid, text, reply_markup=kb)
        except Exception as e:
            log.error(f"Admin {aid} ga xabar kelmadi: {e}")

# ═══════════════════════════════════════════════════════
#  ADMIN — QABUL QILISH ✅
# ═══════════════════════════════════════════════════════
@router.callback_query(F.data.startswith("approve:"))
async def cb_approve(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("❌ Ruxsat yo'q!", show_alert=True)
        return

    reg_id = cb.data.split(":", 1)[1]
    reg    = fs_get("registrations", reg_id)

    if not reg:
        await cb.answer("So'rov topilmadi!", show_alert=True)
        return
    if reg.get("status") != "pending":
        await cb.answer("Allaqachon ko'rib chiqilgan!", show_alert=True)
        return

    name      = reg["name"]
    phone     = reg["phone"]
    user_tgid = int(reg["telegramId"])
    password  = make_password(phone, name)

    # Xabarni yangilash
    await cb.message.edit_text(cb.message.text + "\n\n⏳ <i>Akk yaratilmoqda...</i>")

    # Firebase Auth da user yaratish
    uid, err = fb_create_user(phone, password)

    if err:
        await cb.message.edit_text(
            cb.message.text.replace("\n\n⏳ <i>Akk yaratilmoqda...</i>", "") +
            f"\n\n❌ <b>Xatolik:</b> {err}\n"
            f"Login: +998{phone} | Parol: {password}"
        )
        await cb.answer(f"❌ {err}", show_alert=True)
        return

    # Firestore users ga saqlash
    fs_set("users", uid, {
        "name": name, "phone": phone,
        "email": f"998{phone}@azamovacademy.uz",
        "role": "student", "group": "",
        "xp": 0, "coins": 0, "hearts": 3, "streak": 0, "status": "active",
    })

    # Registration yangilash
    fs_update("registrations", reg_id, {
        "status": "approved", "uid": uid, "password": password,
    })

    await cb.message.edit_text(
        cb.message.text.replace("\n\n⏳ <i>Akk yaratilmoqda...</i>", "") +
        f"\n\n✅ <b>QABUL QILINDI!</b>\n"
        f"🔐 Parol: <code>{password}</code>\n"
        f"🆔 UID: <code>{uid}</code>"
    )
    await cb.answer("✅ Qabul qilindi!")

    # O'quvchiga login/parol yuborish
    try:
        await bot.send_message(
            user_tgid,
            f"🎉 <b>Tabriklaymiz, {name}!</b>\n\n"
            f"✅ So'rovingiz <b>tasdiqlandi!</b>\n\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📱 <b>Login:</b>  <code>+998{phone}</code>\n"
            f"🔐 <b>Parol:</b>  <code>{password}</code>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n\n"
            f"<b>Qanday kirish:</b>\n"
            f"1️⃣ Quyidagi tugmani bosing\n"
            f"2️⃣ Telefon: <code>{phone}</code>\n"
            f"3️⃣ Parol: <code>{password}</code>\n"
            f"4️⃣ Kirish tugmasini bosing ✅\n\n"
            f"🚀 O'rganishni boshlang! 💪",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🌐 App ga kirish", url=APP_URL)],
                [InlineKeyboardButton(text="📋 Login ma'lumotim", callback_data="mylogin")],
            ])
        )
    except Exception as e:
        log.error(f"O'quvchi {user_tgid} ga xabar kelmadi: {e}")
        for aid in ADMIN_IDS:
            await bot.send_message(
                aid,
                f"⚠️ O'quvchiga xabar kelmadi (ID: {user_tgid})\n"
                f"Qo'lda xabardor qiling:\n"
                f"Login: +998{phone}\nParol: <code>{password}</code>"
            )

# ═══════════════════════════════════════════════════════
#  ADMIN — RAD ETISH ❌
# ═══════════════════════════════════════════════════════
@router.callback_query(F.data.startswith("reject:"))
async def cb_reject(cb: CallbackQuery):
    if not is_admin(cb.from_user.id):
        await cb.answer("❌ Ruxsat yo'q!", show_alert=True)
        return

    reg_id = cb.data.split(":", 1)[1]
    reg    = fs_get("registrations", reg_id)

    if not reg:
        await cb.answer("So'rov topilmadi!", show_alert=True)
        return
    if reg.get("status") != "pending":
        await cb.answer("Allaqachon ko'rib chiqilgan!", show_alert=True)
        return

    user_tgid = int(reg["telegramId"])
    name      = reg["name"]

    fs_update("registrations", reg_id, {"status": "rejected"})
    await cb.message.edit_text(cb.message.text + "\n\n❌ <b>RAD ETILDI</b>")
    await cb.answer("❌ Rad etildi")

    try:
        await bot.send_message(
            user_tgid,
            f"😔 <b>{name},</b>\n\n"
            "Afsuski, so'rovingiz <b>rad etildi.</b>\n\n"
            "Qayta urinib ko'ring: /start"
        )
    except Exception as e:
        log.error(f"O'quvchi {user_tgid} ga xabar kelmadi: {e}")

# ═══════════════════════════════════════════════════════
#  LOGIN MA'LUMOTLARI
# ═══════════════════════════════════════════════════════
@router.callback_query(F.data == "mylogin")
async def cb_mylogin(cb: CallbackQuery):
    reg = get_reg(cb.from_user.id)
    if not reg or reg.get("status") != "approved":
        await cb.answer("Ma'lumot topilmadi. Admin bilan bog'laning.", show_alert=True)
        return
    await cb.message.answer(
        f"🔑 <b>Login ma'lumotlaringiz:</b>\n\n"
        f"📱 Telefon: <code>+998{reg['phone']}</code>\n"
        f"🔐 Parol:   <code>{reg.get('password', '—')}</code>\n\n"
        f"🌐 App: {APP_URL}\n\n"
        f"⚠️ <i>Parolni hech kimga bermang!</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🌐 App ga kirish", url=APP_URL)],
        ])
    )
    await cb.answer()

# ═══════════════════════════════════════════════════════
#  ADMIN TUGMALARI
# ═══════════════════════════════════════════════════════
@router.message(F.text == "📋 So'rovlar")
async def admin_pending(msg: Message):
    if not is_admin(msg.from_user.id):
        return
    regs    = fs_list("registrations", 200)
    pending = [r for r in regs if r.get("status") == "pending"]
    if not pending:
        await msg.answer("✅ Kutayotgan so'rov yo'q!")
        return
    await msg.answer(f"📋 <b>Kutayotgan so'rovlar: {len(pending)} ta</b>")
    for reg in pending[:10]:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Qabul", callback_data=f"approve:{reg['id']}"),
            InlineKeyboardButton(text="❌ Rad",   callback_data=f"reject:{reg['id']}"),
        ]])
        await msg.answer(
            f"━━━━━━━━━━━━━━━\n"
            f"👤 <b>{reg.get('name','—')}</b>\n"
            f"📱 +998{reg.get('phone','—')}\n"
            f"🎯 {reg.get('goal','—')}\n"
            f"💬 @{reg.get('telegramUsername','—')}",
            reply_markup=kb
        )

@router.message(F.text == "👥 Foydalanuvchilar")
async def admin_users(msg: Message):
    if not is_admin(msg.from_user.id):
        return
    regs     = fs_list("registrations", 500)
    approved = [r for r in regs if r.get("status") == "approved"]
    if not approved:
        await msg.answer("👥 Hali qabul qilingan foydalanuvchi yo'q.")
        return
    text = f"👥 <b>Foydalanuvchilar ({len(approved)} ta):</b>\n\n"
    for r in approved[:30]:
        text += f"✅ <b>{r.get('name','—')}</b> · +998{r.get('phone','—')}\n"
    if len(approved) > 30:
        text += f"\n<i>...va yana {len(approved)-30} ta</i>"
    await msg.answer(text)

@router.message(F.text == "📊 Statistika")
async def admin_stats(msg: Message):
    if not is_admin(msg.from_user.id):
        return
    regs = fs_list("registrations", 1000)
    total    = len(regs)
    approved = sum(1 for r in regs if r.get("status") == "approved")
    pending  = sum(1 for r in regs if r.get("status") == "pending")
    rejected = sum(1 for r in regs if r.get("status") == "rejected")
    await msg.answer(
        f"📊 <b>Statistika</b>\n\n"
        f"📋 Jami so'rovlar:  <b>{total}</b>\n"
        f"✅ Qabul qilingan: <b>{approved}</b>\n"
        f"⏳ Kutayotgan:     <b>{pending}</b>\n"
        f"❌ Rad etilgan:    <b>{rejected}</b>"
    )

@router.message(F.text == "📢 Xabar yuborish")
async def bcast_start(msg: Message, state: FSMContext):
    if not is_admin(msg.from_user.id):
        return
    await msg.answer(
        "📢 <b>Barcha foydalanuvchilarga xabar</b>\n\n"
        "Xabar matnini yozing:",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="❌ Bekor qilish")]],
            resize_keyboard=True
        )
    )
    await state.set_state(Bcast.text)

@router.message(Bcast.text, F.text == "❌ Bekor qilish")
async def bcast_cancel(msg: Message, state: FSMContext):
    await state.clear()
    await msg.answer("❌ Bekor qilindi.", reply_markup=admin_kb())

@router.message(Bcast.text)
async def bcast_send(msg: Message, state: FSMContext):
    await state.clear()
    txt = msg.text or ""
    if not txt:
        await msg.answer("❌ Matn bo'sh!", reply_markup=admin_kb())
        return
    proc = await msg.answer("⏳ Yuborilmoqda...", reply_markup=admin_kb())
    regs     = fs_list("registrations", 1000)
    approved = [r for r in regs if r.get("status") == "approved"]
    sent = failed = 0
    for r in approved:
        tg_id = r.get("telegramId")
        if tg_id:
            try:
                await bot.send_message(int(tg_id), f"📢 <b>A'zamov Academy:</b>\n\n{txt}")
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                failed += 1
    await proc.delete()
    await msg.answer(
        f"✅ <b>Yuborildi!</b>\n\n"
        f"✅ Muvaffaqiyatli: <b>{sent}</b>\n"
        f"❌ Xatolik:       <b>{failed}</b>"
    )

# ═══════════════════════════════════════════════════════
#  GROQ AI CHAT
# ═══════════════════════════════════════════════════════
AI_SYSTEM = (
    "Sen 'A'zamov Academy' platformasining AI yordamchisisna. "
    "Sening isming 'A'zamov AI'. "
    "Dasturlash, ingliz tili, matematika va platforma haqida yordam berasan. "
    "Har doim O'zbek tilida, qisqa va foydali javob ber. "
    "O'zingni hech qachon 'Groq' yoki 'LLaMA' deb tanishtirma."
)

@router.callback_query(F.data == "ai")
async def cb_ai(cb: CallbackQuery, state: FSMContext):
    ai_history[cb.from_user.id] = []
    await cb.message.answer(
        "🤖 <b>A'zamov AI</b>\n\n"
        "💬 Savolingizni yozing!\n"
        "❌ Chiqish tugmasini bosing:",
        reply_markup=ReplyKeyboardMarkup(
            keyboard=[[KeyboardButton(text="❌ AI dan chiqish")]],
            resize_keyboard=True
        )
    )
    await state.set_state(AI.chat)
    await cb.answer()

@router.message(AI.chat, F.text == "❌ AI dan chiqish")
async def ai_stop(msg: Message, state: FSMContext):
    ai_history.pop(msg.from_user.id, None)
    await state.clear()
    if is_admin(msg.from_user.id):
        await msg.answer("✅ Chiqildi.", reply_markup=admin_kb())
    else:
        reg = get_reg(msg.from_user.id)
        kb  = approved_kb() if reg and reg.get("status") == "approved" else start_kb()
        await msg.answer("✅ Chiqildi.", reply_markup=ReplyKeyboardRemove())
        await msg.answer("Bosh menyu:", reply_markup=kb)

@router.message(AI.chat)
async def ai_chat(msg: Message):
    if not msg.text:
        await msg.answer("Faqat matn yuboring 📝")
        return
    if not groq_client:
        await msg.answer(
            "❌ AI sozlanmagan.\n"
            ".env faylida GROQ_API_KEY ni to'ldiring.\n"
            "Bepul kalit: console.groq.com"
        )
        return
    tg_id = msg.from_user.id
    if tg_id not in ai_history:
        ai_history[tg_id] = []
    typing = await msg.answer("🤖 <i>Yozmoqda...</i>")
    ai_history[tg_id].append({"role": "user", "content": msg.text})
    if len(ai_history[tg_id]) > 20:
        ai_history[tg_id] = ai_history[tg_id][-20:]
    try:
        resp = groq_client.chat.completions.create(
            model="llama3-8b-8192",
            messages=[{"role": "system", "content": AI_SYSTEM}] + ai_history[tg_id],
            max_tokens=700, temperature=0.7
        )
        answer = resp.choices[0].message.content.strip()
        ai_history[tg_id].append({"role": "assistant", "content": answer})
        await typing.delete()
        if len(answer) > 4000:
            for chunk in [answer[i:i+4000] for i in range(0, len(answer), 4000)]:
                await msg.answer(chunk)
        else:
            await msg.answer(answer)
    except Exception as e:
        await typing.delete()
        log.error(f"Groq: {e}")
        await msg.answer("❌ AI vaqtincha ishlamayapti. Qayta urinib ko'ring.")

# ═══════════════════════════════════════════════════════
#  COMMANDS
# ═══════════════════════════════════════════════════════
@router.message(Command("admin"))
async def cmd_admin(msg: Message):
    if not is_admin(msg.from_user.id):
        await msg.answer("❌ Ruxsat yo'q!")
        return
    await msg.answer("👑 Admin panel:", reply_markup=admin_kb())

@router.message(Command("cancel"))
async def cmd_cancel(msg: Message, state: FSMContext):
    await state.clear()
    ai_history.pop(msg.from_user.id, None)
    if is_admin(msg.from_user.id):
        await msg.answer("✅ Bekor qilindi.", reply_markup=admin_kb())
    else:
        await msg.answer("✅ Bekor qilindi.", reply_markup=ReplyKeyboardRemove())

@router.message(Command("help"))
async def cmd_help(msg: Message):
    if is_admin(msg.from_user.id):
        text = (
            "👑 <b>Admin buyruqlari:</b>\n\n"
            "📋 So'rovlar — kutayotganlar\n"
            "👥 Foydalanuvchilar — qabul qilinganlar\n"
            "📊 Statistika — raqamlar\n"
            "📢 Xabar yuborish — broadcast\n\n"
            "/cancel — bekor qilish"
        )
    else:
        text = (
            "❓ <b>Yordam:</b>\n\n"
            "/start — Boshiga qaytish\n"
            "/cancel — Amalni bekor qilish\n"
            "/help — Yordam"
        )
    await msg.answer(text)

# ═══════════════════════════════════════════════════════
#  NOMA'LUM XABARLAR
# ═══════════════════════════════════════════════════════
@router.message()
async def unknown(msg: Message, state: FSMContext):
    cur = await state.get_state()
    if cur:
        return
    if is_admin(msg.from_user.id):
        await msg.answer("Menyudan tanlang:", reply_markup=admin_kb())
        return
    reg = get_reg(msg.from_user.id)
    if reg and reg.get("status") == "approved":
        await msg.answer("👇", reply_markup=approved_kb())
    else:
        await msg.answer("/start ni bosing 👆")

# ═══════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════
async def main():
    log.info("=" * 45)
    log.info("  ✅ A'zamov Academy Bot ishga tushdi!")
    log.info(f"  👑 Admin IDs: {ADMIN_IDS}")
    log.info(f"  🌐 App URL:   {APP_URL}")
    log.info(f"  🤖 Groq AI:   {'✅ Ulangan' if groq_client else '❌ Sozlanmagan (ixtiyoriy)'}")
    log.info("=" * 45)
    await dp.start_polling(bot, skip_updates=True)

if __name__ == "__main__":
    asyncio.run(main())
