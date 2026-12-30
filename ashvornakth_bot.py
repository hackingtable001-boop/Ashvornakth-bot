"""Ashvornakth | chat manager.  pip install "aiogram>=3.7"  →  python bot.py"""
import asyncio, html, logging, os, random, re, sqlite3, time
from collections import defaultdict, deque

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart
from aiogram.types import (CallbackQuery, ChatPermissions, Message,
                           InlineKeyboardButton as Btn, InlineKeyboardMarkup as Kb)

TOKEN = os.getenv("BOT_TOKEN") or "ВСТАВЬ_ТОКЕН_СЮДА"
CHANNELS = ["Ashvornakth_Entrance"]      # можно добавить ещё юзернеймы
WARN_LIMIT = 3

db = sqlite3.connect("ashvornakth.db")
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users(chat INT, id INT, name TEXT, username TEXT, msgs INT DEFAULT 0,
 warns INT DEFAULT 0, rep INT DEFAULT 0, coins INT DEFAULT 0, bonus INT DEFAULT 0,
 nick TEXT, about TEXT, spouse INT, PRIMARY KEY(chat,id));
CREATE TABLE IF NOT EXISTS chats(chat INT PRIMARY KEY, welcome TEXT, rules TEXT,
 nolinks INT DEFAULT 0, noflood INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS words(chat INT, word TEXT, PRIMARY KEY(chat,word));
""")

def q(sql, *a):
    cur = db.execute(sql, a); db.commit(); return cur.fetchall()

def user(chat, uid):
    q("INSERT OR IGNORE INTO users(chat,id) VALUES(?,?)", chat, uid)
    return q("SELECT * FROM users WHERE chat=? AND id=?", chat, uid)[0]

def setu(chat, uid, field, value):
    user(chat, uid); q(f"UPDATE users SET {field}=? WHERE chat=? AND id=?", value, chat, uid)

def cfg(chat):
    q("INSERT OR IGNORE INTO chats(chat) VALUES(?)", chat)
    return q("SELECT * FROM chats WHERE chat=?", chat)[0]

def setc(chat, field, value):
    cfg(chat); q(f"UPDATE chats SET {field}=? WHERE chat=?", value, chat)

def link(chat, uid):
    u = user(chat, uid)
    return f'<a href="tg://user?id={uid}">{html.escape(u["nick"] or u["name"] or str(uid))}</a>'

dp = Dispatcher()

# ---------- подписка и меню ----------
async def subscribed(bot, uid):
    for ch in CHANNELS:
        try:
            m = await bot.get_chat_member("@" + ch, uid)
        except Exception as e:
            logging.warning("Не могу проверить @%s: %s (бот там админ?)", ch, e)
            return None                      # проверить не получилось
        if m.status in ("left", "kicked") or (m.status == "restricted" and not m.is_member):
            return False
    return True

def sub_kb():
    rows = [[Btn(text=f"📢 {c}", url=f"https://t.me/{c}")] for c in CHANNELS]
    return Kb(inline_keyboard=rows + [[Btn(text="✅ Проверить", callback_data="check")]])

PAGES = {
 "about": "🤖 <b>Ashvornakth</b> — чат-менеджер: модерация, защита, статистика и развлечения.",
 "mod": "🛡 <b>Модерация</b> (ответом, @юзер или ID)\nбан [срок] · разбан · кик · мут [10м/2ч/1д] · размут\n"
        "варн · снять варн · варны · сброс варнов\n+админ · -админ · пин · анпин · дел · чистка 20\n-чат · +чат",
 "set": "⚙️ <b>Настройки</b> (только админы)\n+приветствие текст ({name}) · -приветствие\n+правила текст · -правила\n"
        "+антиссылки · -антиссылки\n+антиспам · -антиспам\n+фильтр слово · -фильтр слово · фильтры",
 "info": "📊 <b>Инфо</b>\nпомощь · пинг · ид · профиль · топ · топ репы · админы · чат · правила · репорт\n"
         "+ник имя · +осебе текст · + / - (репутация, ответом)",
 "fun": "🎲 <b>Развлечения</b>\nмонетка · кубик · рандом 1 100 · выбери чай или кофе · инфа текст · шар вопрос\n"
        "бонус · баланс · перевести 50\nбрак · брак да · развод\n"
        "обнять · поцеловать · погладить · ударить · укусить · пожать · накормить · похвалить",
}

def menu_kb(bot_username):
    b = lambda t, d: Btn(text=t, callback_data=d)
    return Kb(inline_keyboard=[
        [b("ℹ️ О боте", "about"), b("🛡 Модерация", "mod")],
        [b("⚙️ Настройки", "set"), b("📊 Инфо", "info")],
        [b("🎲 Развлечения", "fun")],
        [Btn(text="➕ Добавить в чат", url=f"https://t.me/{bot_username}?startgroup=true")]])

@dp.message(CommandStart(), F.chat.type == "private")
async def start(m: Message, bot: Bot):
    if await subscribed(bot, m.from_user.id):
        await m.answer("🏠 <b>Главное меню</b>", reply_markup=menu_kb((await bot.me()).username))
    else:
        await m.answer("Подпишись на канал и нажми «Проверить» 👇", reply_markup=sub_kb())

@dp.callback_query()
async def buttons(c: CallbackQuery, bot: Bot):
    ok = await subscribed(bot, c.from_user.id)
    if ok is None:
        return await c.answer("⚠️ Не могу проверить подписку: добавьте бота админом в канал.", show_alert=True)
    if not ok:
        return await c.answer("❌ Сначала подпишись на канал!", show_alert=True)
    text = PAGES.get(c.data, "🏠 <b>Главное меню</b>")
    try:
        await c.message.edit_text(text, reply_markup=menu_kb((await bot.me()).username))
    except Exception:
        pass
    await c.answer()

# ---------- помощники ----------
async def is_admin(m, right=None, uid=None):
    if uid is None and m.sender_chat and m.sender_chat.id == m.chat.id:
        return True                                   # анонимный админ
    x = await m.bot.get_chat_member(m.chat.id, uid or m.from_user.id)
    if x.status == "creator":
        return True
    return x.status == "administrator" and (right is None or getattr(x, right, False))

def target(m, args):
    """Возвращает (id, остаток аргументов)."""
    if args:
        first, rest = args[0], args[1:]
        if first.startswith("@"):
            r = q("SELECT id FROM users WHERE chat=? AND lower(username)=?", m.chat.id, first[1:].lower())
            return (r[0]["id"] if r else None), rest
        if first.isdigit() and len(first) > 6:
            return int(first), rest
    r = m.reply_to_message
    if r and r.from_user and not r.sender_chat:
        u = r.from_user
        setu(m.chat.id, u.id, "name", u.full_name)
        return u.id, args
    return None, args

def duration(args):
    r = re.match(r"(\d+)\s*(м|ч|д|н)", " ".join(args).lower())
    if not r:
        return None
    sec = int(r[1]) * {"м": 60, "ч": 3600, "д": 86400, "н": 604800}[r[2]]
    return int(time.time()) + max(60, min(sec, 365 * 86400))

def perms(on):
    return ChatPermissions(**{f: on for f in (
        "can_send_messages", "can_send_audios", "can_send_documents", "can_send_photos",
        "can_send_videos", "can_send_video_notes", "can_send_voice_notes", "can_send_polls",
        "can_send_other_messages", "can_add_web_page_previews", "can_invite_users")})

# ---------- модерация ----------
MOD = {"бан": "can_restrict_members", "разбан": "can_restrict_members", "кик": "can_restrict_members",
       "мут": "can_restrict_members", "размут": "can_restrict_members", "варн": "can_restrict_members",
       "снять варн": "can_restrict_members", "сброс варнов": "can_restrict_members",
       "+админ": "can_promote_members", "-админ": "can_promote_members"}

async def moderate(m, cmd, args):
    if not await is_admin(m, MOD[cmd]):
        return await m.reply("⛔ У тебя нет прав.")
    uid, rest = target(m, args)
    if not uid:
        return await m.reply("Ответь на сообщение человека или укажи @юзер / ID.")
    cid, bot = m.chat.id, m.bot
    if cmd in ("бан", "кик", "мут", "варн") and await is_admin(m, uid=uid):
        return await m.reply("Админа наказать нельзя.")
    who, until = link(cid, uid), duration(rest)
    if cmd == "бан":
        await bot.ban_chat_member(cid, uid, until_date=until)
        text = f"🔨 {who} забанен."
    elif cmd == "разбан":
        await bot.unban_chat_member(cid, uid, only_if_banned=True); text = f"✅ {who} разбанен."
    elif cmd == "кик":
        await bot.ban_chat_member(cid, uid); await bot.unban_chat_member(cid, uid)
        text = f"👢 {who} кикнут."
    elif cmd == "мут":
        await bot.restrict_chat_member(cid, uid, perms(False), until_date=until)
        text = f"🔇 {who} в муте" + (" на время." if until else " навсегда.")
    elif cmd == "размут":
        await bot.restrict_chat_member(cid, uid, perms(True)); text = f"🔊 {who} снова может писать."
    elif cmd == "варн":
        n = user(cid, uid)["warns"] + 1
        if n >= WARN_LIMIT:
            await bot.restrict_chat_member(cid, uid, perms(False), until_date=int(time.time()) + 86400)
            n, text = 0, f"🔇 {who}: {WARN_LIMIT} варна, мут на сутки."
        else:
            text = f"⚠️ {who}: варн {n}/{WARN_LIMIT}."
        setu(cid, uid, "warns", n)
    elif cmd in ("снять варн", "сброс варнов"):
        n = 0 if cmd == "сброс варнов" else max(0, user(cid, uid)["warns"] - 1)
        setu(cid, uid, "warns", n); text = f"✅ {who}: варнов {n}."
    else:
        on = cmd == "+админ"
        await bot.promote_chat_member(cid, uid, can_manage_chat=on, can_delete_messages=on,
                                      can_restrict_members=on, can_pin_messages=on, can_invite_users=on)
        text = f"👮 {who} теперь админ." if on else f"{who} больше не админ."
    await m.answer(text)

async def manage(m, cmd, args, tail):
    cid, bot, r = m.chat.id, m.bot, m.reply_to_message
    right = {"пин": "can_pin_messages", "анпин": "can_pin_messages", "дел": "can_delete_messages",
             "чистка": "can_delete_messages"}.get(cmd, "can_change_info")
    if not await is_admin(m, right):
        return await m.reply("⛔ У тебя нет прав.")
    if cmd in ("пин", "дел") and not r:
        return await m.reply("Ответь этой командой на сообщение.")
    if cmd == "пин": await r.pin()
    elif cmd == "анпин": await bot.unpin_chat_message(cid)
    elif cmd == "дел": await r.delete(); return await m.delete()
    elif cmd == "чистка":
        n = min(int(args[0]), 99) if args and args[0].isdigit() else 10
        return await bot.delete_messages(cid, list(range(m.message_id, m.message_id - n - 1, -1)))
    elif cmd in ("-чат", "+чат"): await bot.set_chat_permissions(cid, perms(cmd == "+чат"))
    elif cmd in ("+приветствие", "+правила"):
        if not tail: return await m.reply("Напиши текст после команды.")
        setc(cid, "welcome" if "прив" in cmd else "rules", tail)
    elif cmd in ("-приветствие", "-правила"): setc(cid, "welcome" if "прив" in cmd else "rules", None)
    elif cmd[1:] in ("антиссылки", "антиспам"):
        setc(cid, "nolinks" if cmd[1:] == "антиссылки" else "noflood", int(cmd[0] == "+"))
    elif cmd == "+фильтр" and tail: q("INSERT OR IGNORE INTO words VALUES(?,?)", cid, tail.lower())
    elif cmd == "-фильтр": q("DELETE FROM words WHERE chat=? AND word=?", cid, tail.lower())
    await m.answer("✅ Готово.")

# ---------- инфо и развлечения ----------
RP = {"обнять": "🤗 обнимает", "поцеловать": "😘 целует", "погладить": "🥰 гладит",
      "ударить": "👊 ударяет", "укусить": "😬 кусает", "пожать": "🤝 жмёт руку",
      "накормить": "🍕 кормит", "похвалить": "👏 хвалит"}
proposals = {}

async def common(m, cmd, args, tail):
    cid, uid, r = m.chat.id, m.from_user.id, m.reply_to_message
    me, other = user(cid, uid), r.from_user if r else None
    if other: setu(cid, other.id, "name", other.full_name)
    if cmd == "помощь": text = "\n\n".join(PAGES.values())
    elif cmd == "пинг": text = "🏓 Понг!"
    elif cmd == "ид": text = f"Чат: <code>{cid}</code>\nID: <code>{(other or m.from_user).id}</code>"
    elif cmd in ("профиль", "варны"):
        t = other.id if other else uid; u = user(cid, t)
        text = (f"👤 {link(cid, t)}\n💬 Сообщений: {u['msgs']}\n⚠️ Варны: {u['warns']}/{WARN_LIMIT}\n"
                f"⭐ Репутация: {u['rep']}\n💰 Монеты: {u['coins']}\n📝 {html.escape(u['about'] or '—')}"
                + (f"\n💍 В браке с {link(cid, u['spouse'])}" if u["spouse"] else ""))
    elif cmd in ("топ", "топ репы"):
        f = "msgs" if cmd == "топ" else "rep"
        rows = q(f"SELECT id,{f} v FROM users WHERE chat=? ORDER BY {f} DESC LIMIT 10", cid)
        text = "🏆 <b>Топ</b>\n" + "\n".join(f"{i}. {link(cid, x['id'])} — {x['v']}" for i, x in enumerate(rows, 1))
    elif cmd == "админы":
        adm = await m.bot.get_chat_administrators(cid)
        text = "👮 <b>Админы</b>\n" + "\n".join(html.escape(a.user.full_name) for a in adm if not a.user.is_bot)
    elif cmd == "чат":
        text = f"💬 {html.escape(m.chat.title or '')}\n👥 Участников: {await m.bot.get_chat_member_count(cid)}"
    elif cmd == "правила": text = "📜 " + html.escape(cfg(cid)["rules"] or "Правила не заданы.")
    elif cmd == "репорт":
        adm = await m.bot.get_chat_administrators(cid)
        text = "🚨 Жалоба админам " + "".join(f'<a href="tg://user?id={a.user.id}">•</a>' for a in adm if not a.user.is_bot)
    elif cmd == "фильтры":
        text = "Фильтр: " + html.escape(", ".join(x["word"] for x in q("SELECT word FROM words WHERE chat=?", cid)) or "пусто")
    elif cmd in ("+ник", "+осебе"):
        if not tail: return await m.reply("Напиши текст после команды.")
        setu(cid, uid, "nick" if cmd == "+ник" else "about", tail[:32 if cmd == "+ник" else 200]); text = "✅ Сохранено."
    elif cmd == "монетка": text = random.choice(["🦅 Орёл", "🪙 Решка"])
    elif cmd == "кубик": return await m.answer_dice()
    elif cmd == "рандом":
        try: a, b = sorted(map(int, args[:2])); text = f"🎲 {random.randint(a, b)}"
        except ValueError: text = "Пример: рандом 1 100"
    elif cmd == "выбери": text = "🤔 " + html.escape(random.choice(tail.split(" или ")) if tail else "Напиши варианты через «или».")
    elif cmd == "инфа": text = f"🔮 Вероятность: {random.randint(0, 100)}%"
    elif cmd == "шар": text = "🎱 " + random.choice(["Да", "Нет", "Скорее всего", "Спроси позже", "Без сомнений"])
    elif cmd == "бонус":
        if time.time() - me["bonus"] < 86400: text = "⏳ Бонус уже получен, приходи позже."
        else:
            n = random.randint(20, 100)
            setu(cid, uid, "coins", me["coins"] + n); setu(cid, uid, "bonus", int(time.time()))
            text = f"🎁 +{n} монет!"
    elif cmd == "баланс": text = f"💰 {me['coins']} монет"
    elif cmd == "перевести":
        n = int(args[0]) if args and args[0].isdigit() else 0
        if not other or other.is_bot or other.id == uid or not 0 < n <= me["coins"]:
            text = "Ответь человеку: перевести 50 (монет должно хватать)."
        else:
            setu(cid, uid, "coins", me["coins"] - n); setu(cid, other.id, "coins", user(cid, other.id)["coins"] + n)
            text = f"💸 {n} монет переведено: {link(cid, other.id)}"
    elif cmd == "брак":
        if not other or other.is_bot or other.id == uid: text = "Ответь командой на сообщение человека."
        elif me["spouse"] or user(cid, other.id)["spouse"]: text = "Кто-то из вас уже в браке."
        else:
            proposals[(cid, other.id)] = uid
            text = f"💍 {link(cid, other.id)}, тебе сделали предложение! Напиши «брак да»."
    elif cmd == "брак да":
        p = proposals.pop((cid, uid), None)
        if not p or me["spouse"] or user(cid, p)["spouse"]: text = "Нет активных предложений."
        else:
            setu(cid, uid, "spouse", p); setu(cid, p, "spouse", uid)
            text = f"🎉 {link(cid, p)} и {link(cid, uid)} теперь в браке!"
    elif cmd == "развод":
        if me["spouse"]:
            setu(cid, me["spouse"], "spouse", None); setu(cid, uid, "spouse", None); text = "💔 Брак расторгнут."
        else: text = "Ты не в браке."
    elif cmd in RP:
        if not other: return
        text = f"{link(cid, uid)} {RP[cmd]} {link(cid, other.id)}"
    else: return
    await m.answer(text[:4000])

MANAGE = {"пин", "анпин", "дел", "чистка", "-чат", "+чат", "+приветствие", "-приветствие", "+правила",
          "-правила", "+антиссылки", "-антиссылки", "+антиспам", "-антиспам", "+фильтр", "-фильтр"}
WITH_ARGS = {"рандом", "выбери", "инфа", "шар", "перевести", "+ник", "+осебе", "репорт"}
COMMON = WITH_ARGS | set(RP) | {"помощь", "пинг", "ид", "профиль", "варны", "топ", "топ репы", "админы", "чат",
          "правила", "фильтры", "монетка", "кубик", "бонус", "баланс", "брак", "брак да", "развод"}
ALL = sorted(set(MOD) | MANAGE | COMMON, key=len, reverse=True)
flood = defaultdict(lambda: deque(maxlen=6))

@dp.message(F.new_chat_members)
async def welcome(m: Message):
    for u in m.new_chat_members:
        if not u.is_bot:
            setu(m.chat.id, u.id, "name", u.full_name)
            t = html.escape(cfg(m.chat.id)["welcome"] or "Добро пожаловать, {name}!")
            await m.answer(t.replace("{name}", link(m.chat.id, u.id)))

@dp.message()
@dp.edited_message()
async def on_message(m: Message, bot: Bot):
    if not m.from_user:
        return
    cid, uid = m.chat.id, m.from_user.id
    raw = (m.text or m.caption or "").strip()
    private = m.chat.type == "private"
    if not private:
        setu(cid, uid, "name", m.from_user.full_name)
        setu(cid, uid, "username", m.from_user.username)
        if not m.edit_date:
            q("UPDATE users SET msgs=msgs+1 WHERE chat=? AND id=?", cid, uid)
        c, low = cfg(cid), raw.lower()
        bad = any(x["word"] in low for x in q("SELECT word FROM words WHERE chat=?", cid))
        links = c["nolinks"] and any(e.type in ("url", "text_link") for e in (m.entities or m.caption_entities or []))
        spam = False
        if c["noflood"] and not m.edit_date:
            d = flood[(cid, uid)]; d.append(time.time())
            spam = len(d) == 6 and d[-1] - d[0] < 6
        if (bad or links or spam) and not await is_admin(m):
            await m.delete()
            if spam:
                await bot.restrict_chat_member(cid, uid, perms(False), until_date=int(time.time()) + 300)
                await m.answer(f"🔇 {link(cid, uid)}: мут 5 минут за флуд.")
            return
    if m.edit_date or not raw:
        return
    if not private and raw in ("+", "-") and m.reply_to_message:
        o = m.reply_to_message.from_user
        if o and o.id != uid and not o.is_bot:
            key = (cid, uid, o.id, "rep")
            if time.time() - proposals.get(key, 0) < 3600:
                return
            proposals[key] = time.time()
            setu(cid, o.id, "name", o.full_name)
            setu(cid, o.id, "rep", user(cid, o.id)["rep"] + (1 if raw == "+" else -1))
            await m.reply(f"⭐ Репутация {link(cid, o.id)}: {user(cid, o.id)['rep']}")
        return
    body = raw.lstrip("/!.")
    low = body.lower()
    cmd = next((c for c in ALL if low == c or low.startswith((c + " ", c + "\n", c + "@"))), None)
    if not cmd:
        return
    tail = body[len(cmd):].strip()
    if tail.startswith("@") and body[len(cmd):].startswith("@"):
        tail = tail.partition(" ")[2]                  # /команда@имябота
    args = tail.split()
    # чтобы обычные фразы не считались командами
    if args and cmd in COMMON - WITH_ARGS:
        return
    if private:
        if not await subscribed(bot, uid):
            return await m.answer("Сначала подпишись 👇", reply_markup=sub_kb())
        if cmd not in ("помощь", "пинг", "монетка", "кубик", "рандом", "выбери", "инфа", "шар"):
            return await m.answer("Эта команда работает в чатах.")
    try:
        if cmd in MOD: await moderate(m, cmd, args)
        elif cmd in MANAGE: await manage(m, cmd, args, tail)
        else: await common(m, cmd, args, tail)
    except Exception as e:
        logging.exception("Ошибка в команде %s", cmd)
        await m.reply("❌ Не получилось. Проверь, что у меня есть права админа.\n" + html.escape(str(e))[:200])

async def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    me = await bot.me()
    for ch in CHANNELS:
        try:
            st = (await bot.get_chat_member("@" + ch, me.id)).status
            if st == "administrator":
                print(f"✅ @{ch}: бот админ, подписка проверяется")
            else:
                print(f"❌ @{ch}: добавь @{me.username} в администраторы!")
        except Exception as e:
            print(f"❌ @{ch}: нет доступа ({e}). Добавь @{me.username} в администраторы!")
    await dp.start_polling(bot, allowed_updates=["message", "edited_message", "callback_query"])

if __name__ == "__main__":
    asyncio.run(main())
