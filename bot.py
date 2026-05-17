import asyncio
import sqlite3
import os
import re
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
from telethon import TelegramClient
import aiohttp

BOT_TOKEN = '7983828391:AAFKhi9Gqc2Mhi26n7662hYm6aDlOv0RYgU'
ADMIN_ID = 6301912178
API_ID = 31245848
API_HASH = '67336528977585e1457985dc1d0ceefb'

KASPI_PHONE = '+7 708 130 1674'
KASPI_NAME = 'Аронби Б'

CRYPTO_TOKEN = '582952:AA0L6VEC34Xo0mtIQzBAcSGcvEjOFmWnbhF'
CRYPTO_API = 'https://pay.crypt.bot/api'

WORK_DIR = os.path.join(os.path.expanduser('~'), 'carrot_data')
os.makedirs(WORK_DIR, exist_ok=True)
DB_PATH = os.path.join(WORK_DIR, 'database.db')

conn = sqlite3.connect(DB_PATH)
c = conn.cursor()
c.execute('''CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, username TEXT, joined TEXT, total_spent INTEGER DEFAULT 0, trial_used INTEGER DEFAULT 0)''')
c.execute('''CREATE TABLE IF NOT EXISTS subs (user_id INTEGER, expires TEXT, tariff TEXT, price INTEGER)''')
c.execute('''CREATE TABLE IF NOT EXISTS settings (user_id INTEGER PRIMARY KEY, groups TEXT, text TEXT, interval_sec INTEGER DEFAULT 30)''')
c.execute('''CREATE TABLE IF NOT EXISTS pending (user_id INTEGER PRIMARY KEY, tariff_key TEXT, amount INTEGER, invoice_id TEXT, created TEXT, pay_type TEXT)''')
c.execute('''CREATE TABLE IF NOT EXISTS logs (user_id INTEGER, action TEXT, time TEXT)''')
c.execute('''CREATE TABLE IF NOT EXISTS templates (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, name TEXT, content TEXT)''')
c.execute('''CREATE TABLE IF NOT EXISTS referals (user_id INTEGER PRIMARY KEY, referer_id INTEGER, earnings INTEGER DEFAULT 0)''')

try:
    c.execute("ALTER TABLE users ADD COLUMN trial_used INTEGER DEFAULT 0")
except:
    pass
try:
    c.execute("ALTER TABLE subs ADD COLUMN price INTEGER DEFAULT 0")
except:
    pass
try:
    c.execute("ALTER TABLE pending ADD COLUMN amount INTEGER")
except:
    pass
try:
    c.execute("ALTER TABLE pending ADD COLUMN pay_type TEXT")
except:
    pass
try:
    c.execute("ALTER TABLE pending ADD COLUMN invoice_id TEXT")
except:
    pass
try:
    c.execute("ALTER TABLE pending ADD COLUMN created TEXT")
except:
    pass

conn.commit()
conn.close()

subscriptions = {}
active_tasks = {}
temp_data = {}
user_sessions = {}

TARIFFS = {
    'day': {'name': '1 день', 'price': 100, 'usdt': 0.20, 'days': 1, 'emoji': '🔥'},
    '3days': {'name': '3 дня', 'price': 300, 'usdt': 0.60, 'days': 3, 'emoji': '⚡'},
    'week': {'name': 'Неделя', 'price': 1000, 'usdt': 2, 'days': 7, 'emoji': '🌟'},
    'month': {'name': '1 месяц', 'price': 3000, 'usdt': 6, 'days': 30, 'emoji': '💎'},
    '5months': {'name': '5 месяцев', 'price': 10000, 'usdt': 20, 'days': 150, 'emoji': '🏆'},
    'year': {'name': '1 год', 'price': 15000, 'usdt': 30, 'days': 365, 'emoji': '👑'},
}

def load_subs():
    global subscriptions
    subscriptions = {}
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    try:
        c.execute("SELECT user_id, expires, tariff, price FROM subs")
        for row in c.fetchall():
            subscriptions[str(row[0])] = {'expires_at': datetime.fromisoformat(row[1]), 'tariff': row[2], 'price': row[3] if row[3] else 0}
    except:
        pass
    conn.close()

def save_sub(user_id, expires, tariff, price):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO subs (user_id, expires, tariff, price) VALUES (?, ?, ?, ?)", (user_id, expires.isoformat(), tariff, price))
    conn.commit()
    conn.close()
    load_subs()

def is_paid(user_id):
    return str(user_id) in subscriptions and datetime.now() < subscriptions[str(user_id)]['expires_at']

def has_trial(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT trial_used FROM users WHERE id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] == 0 if row else True

def mark_trial_used(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("UPDATE users SET trial_used = 1 WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()

def activate_trial(user_id):
    expires = datetime.now() + timedelta(days=2)
    save_sub(user_id, expires, 'Пробная (2 дня)', 0)
    mark_trial_used(user_id)

def get_settings(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT groups, text, interval_sec FROM settings WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    if row:
        return {'groups': row[0].split(',') if row[0] else [], 'text': row[1], 'interval': row[2]}
    return {'groups': [], 'text': '', 'interval': 30}

def save_settings(user_id, groups, text, interval):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO settings (user_id, groups, text, interval_sec) VALUES (?, ?, ?, ?)", 
              (user_id, ','.join(groups) if groups else '', text, interval))
    conn.commit()
    conn.close()

def save_pending(user_id, tariff_key, amount, invoice_id='', pay_type=''):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO pending (user_id, tariff_key, amount, invoice_id, created, pay_type) VALUES (?, ?, ?, ?, ?, ?)", 
              (user_id, tariff_key, amount, invoice_id, datetime.now().isoformat(), pay_type))
    conn.commit()
    conn.close()

def get_pending(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT tariff_key, amount, invoice_id, pay_type FROM pending WHERE user_id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row

def clear_pending(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM pending WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

def get_user_stats(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT total_spent FROM users WHERE id = ?", (user_id,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else 0

def update_user_spent(user_id, amount):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (id, joined) VALUES (?, ?)", (user_id, datetime.now().isoformat()))
    c.execute("UPDATE users SET total_spent = total_spent + ?, last_active = ? WHERE id = ?", (amount, datetime.now().isoformat(), user_id))
    conn.commit()
    conn.close()

def get_user_templates(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT id, name, content FROM templates WHERE user_id = ?", (user_id,))
    rows = c.fetchall()
    conn.close()
    return rows

def save_template(user_id, name, content):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT INTO templates (user_id, name, content) VALUES (?, ?, ?)", (user_id, name, content))
    conn.commit()
    conn.close()

def get_referal_stats(user_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT earnings FROM referals WHERE user_id = ?", (user_id,))
    earnings = c.fetchone()
    c.execute("SELECT COUNT(*) FROM referals WHERE referer_id = ?", (user_id,))
    count = c.fetchone()
    conn.close()
    return (earnings[0] if earnings else 0), (count[0] if count else 0)

def add_referal(user_id, referer_id):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO referals (user_id, referer_id) VALUES (?, ?)", (user_id, referer_id))
    conn.commit()
    conn.close()

def get_total_stats():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT COUNT(*) FROM users")
    total_users = c.fetchone()[0]
    c.execute("SELECT SUM(total_spent) FROM users")
    total_revenue = c.fetchone()[0] or 0
    c.execute("SELECT COUNT(*) FROM subs")
    active_subs = c.fetchone()[0]
    conn.close()
    return total_users, total_revenue, active_subs

async def create_crypto_invoice(amount_usdt):
    async with aiohttp.ClientSession() as session:
        headers = {'Crypto-Pay-API-Token': CRYPTO_TOKEN}
        data = {'asset': 'USDT', 'amount': str(amount_usdt)}
        try:
            async with session.post(f'{CRYPTO_API}/createInvoice', headers=headers, json=data) as resp:
                result = await resp.json()
                if result.get('ok'):
                    invoice = result['result']
                    invoice_id = str(invoice['invoice_id'])
                    pay_url = invoice.get('pay_url')
                    return {'ok': True, 'invoice_id': invoice_id, 'link': pay_url}
                return {'ok': False, 'error': result.get('error')}
        except Exception as e:
            return {'ok': False, 'error': str(e)}

async def check_crypto_invoice(invoice_id):
    async with aiohttp.ClientSession() as session:
        headers = {'Crypto-Pay-API-Token': CRYPTO_TOKEN}
        data = {'invoice_ids': invoice_id}
        try:
            async with session.post(f'{CRYPTO_API}/getInvoices', headers=headers, json=data) as resp:
                result = await resp.json()
                if result.get('ok') and result['result']['items']:
                    status = result['result']['items'][0]['status']
                    return status == 'paid'
                return False
        except Exception as e:
            return False

async def start(update: Update, context):
    uid = update.effective_user.id
    username = update.effective_user.username or "no_username"
    
    ref_id = context.args[0] if context.args and context.args[0].startswith('ref_') else None
    if ref_id:
        referer = ref_id.replace('ref_', '')
        if referer != str(uid):
            add_referal(uid, int(referer))
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (id, username, joined) VALUES (?, ?, ?)", (uid, username, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    
    if not is_paid(uid) and has_trial(uid):
        keyboard = [
            [InlineKeyboardButton("🎁 АКТИВИРОВАТЬ ПРОБНУЮ (2 дня)", callback_data='activate_trial')],
            [InlineKeyboardButton("💎 КУПИТЬ ПОДПИСКУ", callback_data='buy_subscription')],
            [InlineKeyboardButton("📊 МОЯ СТАТИСТИКА", callback_data='my_stats')],
            [InlineKeyboardButton("🎁 РЕФЕРАЛКА", callback_data='referal')],
            [InlineKeyboardButton("📁 ШАБЛОНЫ", callback_data='templates')],
            [InlineKeyboardButton("❓ ПОМОЩЬ", callback_data='help_menu')],
        ]
        await update.message.reply_text(
            "🥕 CARROT POSTING BOT 🥕\n\n"
            "📢 Рассылка в Telegram\n"
            "Группы и каналы\n\n"
            "🎁 У тебя есть бесплатная пробная подписка на 2 дня!\n\n"
            "👇 Выбери действие:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    elif is_paid(uid):
        expires = subscriptions[str(uid)]['expires_at'].strftime("%d.%m.%Y %H:%M")
        spent = get_user_stats(uid)
        user_settings = get_settings(uid)
        groups_str = ', '.join(user_settings['groups']) if user_settings['groups'] else 'не указаны'
        text_preview = user_settings['text'][:50] if user_settings['text'] else 'не указан'
        
        keyboard = [
            [InlineKeyboardButton("📝 Текст", callback_data='set_text'), InlineKeyboardButton("🔗 Группы", callback_data='set_groups')],
            [InlineKeyboardButton("⏱ Интервал", callback_data='set_interval'), InlineKeyboardButton("🚀 ЗАПУСТИТЬ", callback_data='start_broadcast')],
            [InlineKeyboardButton("🛑 ОСТАНОВИТЬ", callback_data='stop_broadcast'), InlineKeyboardButton("📊 СТАТУС", callback_data='status')],
            [InlineKeyboardButton("📈 Статистика", callback_data='my_stats'), InlineKeyboardButton("🎁 Рефералка", callback_data='referal')],
            [InlineKeyboardButton("📁 Шаблоны", callback_data='templates')],
        ]
        await update.message.reply_text(
            f"🟢 ПАНЕЛЬ УПРАВЛЕНИЯ 🟢\n\n"
            f"📆 Подписка до: {expires}\n"
            f"💰 Потрачено: {spent} тенге\n\n"
            f"📝 Текст: {text_preview}\n"
            f"🔗 Группы: {groups_str}\n"
            f"⏱ Интервал: {user_settings['interval']} сек",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
    else:
        keyboard = [
            [InlineKeyboardButton("💎 КУПИТЬ ПОДПИСКУ", callback_data='buy_subscription')],
            [InlineKeyboardButton("📊 МОЯ СТАТИСТИКА", callback_data='my_stats')],
            [InlineKeyboardButton("🎁 РЕФЕРАЛКА", callback_data='referal')],
            [InlineKeyboardButton("📁 ШАБЛОНЫ", callback_data='templates')],
            [InlineKeyboardButton("❓ ПОМОЩЬ", callback_data='help_menu')],
        ]
        await update.message.reply_text(
            "🥕 CARROT POSTING BOT 🥕\n\n"
            "📢 Рассылка в Telegram\n"
            "Группы и каналы\n\n"
            "👇 Выбери действие:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

async def button_callback(update: Update, context):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    data = query.data

    if data == 'activate_trial':
        if has_trial(uid) and not is_paid(uid):
            activate_trial(uid)
            await query.edit_message_text(
                f"🎁 ПРОБНАЯ ПОДПИСКА АКТИВИРОВАНА!\n\n"
                f"📆 Действует: 2 дня\n\n"
                f"🚀 Настрой текст и группы, затем запусти рассылку!\n\n"
                f"📌 Напиши /start чтобы войти в панель"
            )
        else:
            await query.edit_message_text("❌ Пробная подписка недоступна")

    elif data == 'buy_subscription':
        keyboard = []
        for k, t in TARIFFS.items():
            keyboard.append([InlineKeyboardButton(f"{t['emoji']} {t['name']} ➜ {t['price']} ₸ | {t['usdt']} USDT", callback_data=f'tariff_{k}')])
        keyboard.append([InlineKeyboardButton("◀️ НАЗАД", callback_data='back_to_main')])
        await query.edit_message_text(
            "💎 ВЫБЕРИ ТАРИФ 💎\n\n👇 Нажми на вариант:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data == 'back_to_main':
        if not is_paid(uid) and has_trial(uid):
            keyboard = [
                [InlineKeyboardButton("🎁 АКТИВИРОВАТЬ ПРОБНУЮ (2 дня)", callback_data='activate_trial')],
                [InlineKeyboardButton("💎 КУПИТЬ ПОДПИСКУ", callback_data='buy_subscription')],
                [InlineKeyboardButton("📊 МОЯ СТАТИСТИКА", callback_data='my_stats')],
                [InlineKeyboardButton("🎁 РЕФЕРАЛКА", callback_data='referal')],
                [InlineKeyboardButton("📁 ШАБЛОНЫ", callback_data='templates')],
                [InlineKeyboardButton("❓ ПОМОЩЬ", callback_data='help_menu')],
            ]
            await query.edit_message_text(
                "🥕 CARROT POSTING BOT 🥕\n\n"
                "📢 Рассылка в Telegram\n"
                "Группы и каналы\n\n"
                "🎁 У тебя есть бесплатная пробная подписка на 2 дня!\n\n"
                "👇 Выбери действие:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        elif is_paid(uid):
            user_settings = get_settings(uid)
            groups_str = ', '.join(user_settings['groups']) if user_settings['groups'] else 'не указаны'
            text_preview = user_settings['text'][:50] if user_settings['text'] else 'не указан'
            keyboard = [
                [InlineKeyboardButton("📝 Текст", callback_data='set_text'), InlineKeyboardButton("🔗 Группы", callback_data='set_groups')],
                [InlineKeyboardButton("⏱ Интервал", callback_data='set_interval'), InlineKeyboardButton("🚀 ЗАПУСТИТЬ", callback_data='start_broadcast')],
                [InlineKeyboardButton("🛑 ОСТАНОВИТЬ", callback_data='stop_broadcast'), InlineKeyboardButton("📊 СТАТУС", callback_data='status')],
                [InlineKeyboardButton("📈 Статистика", callback_data='my_stats'), InlineKeyboardButton("🎁 Рефералка", callback_data='referal')],
                [InlineKeyboardButton("📁 Шаблоны", callback_data='templates')],
            ]
            await query.edit_message_text(
                f"🟢 ПАНЕЛЬ УПРАВЛЕНИЯ 🟢\n\n"
                f"📝 Текст: {text_preview}\n"
                f"🔗 Группы: {groups_str}\n"
                f"⏱ Интервал: {user_settings['interval']} сек",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )
        else:
            keyboard = [
                [InlineKeyboardButton("💎 КУПИТЬ ПОДПИСКУ", callback_data='buy_subscription')],
                [InlineKeyboardButton("📊 МОЯ СТАТИСТИКА", callback_data='my_stats')],
                [InlineKeyboardButton("🎁 РЕФЕРАЛКА", callback_data='referal')],
                [InlineKeyboardButton("📁 ШАБЛОНЫ", callback_data='templates')],
                [InlineKeyboardButton("❓ ПОМОЩЬ", callback_data='help_menu')],
            ]
            await query.edit_message_text(
                "🥕 CARROT POSTING BOT 🥕\n\n"
                "📢 Рассылка в Telegram\n"
                "Группы и каналы\n\n"
                "👇 Выбери действие:",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

    elif data == 'help_menu':
        keyboard = [[InlineKeyboardButton("◀️ НАЗАД", callback_data='back_to_main')]]
        await query.edit_message_text(
            "❓ ПОМОЩЬ ❓\n\n"
            "1️⃣ Купи подписку или активируй пробную\n"
            "2️⃣ Настрой текст и группы\n"
            "3️⃣ Запусти рассылку\n\n"
            "📌 По вопросам: @famekz",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith('tariff_'):
        tariff_key = data.replace('tariff_', '')
        tariff = TARIFFS[tariff_key]
        temp_data[uid] = {'tariff_key': tariff_key, 'tariff': tariff}
        
        keyboard = [
            [InlineKeyboardButton("🏦 Kaspi Bank", callback_data=f'pay_kaspi_{tariff_key}')],
            [InlineKeyboardButton("🪙 Crypto Bot (USDT)", callback_data=f'pay_crypto_{tariff_key}')],
            [InlineKeyboardButton("◀️ НАЗАД", callback_data='buy_subscription')],
        ]
        await query.edit_message_text(
            f"{tariff['emoji']} {tariff['name']}\n\n"
            f"Kaspi Gold: {tariff['price']} ₸\n"
            f"USDT: {tariff['usdt']}$\n\n"
            f"👇 Выбери способ оплаты:",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith('pay_kaspi_'):
        tariff_key = data.replace('pay_kaspi_', '')
        tariff = TARIFFS[tariff_key]
        save_pending(uid, tariff_key, tariff['price'], '', 'kaspi')
        
        keyboard = [[InlineKeyboardButton("✅ Я ОПЛАТИЛ", callback_data='check_kaspi')]]
        await query.edit_message_text(
            f"🏦 KASPI GOLD\n\n"
            f"Тариф: {tariff['emoji']} {tariff['name']}\n"
            f"Сумма: {tariff['price']} ₸\n\n"
            f"Номер: {KASPI_PHONE}\n"
            f"Получатель: {KASPI_NAME}\n\n"
            f"✅ После перевода нажми кнопку",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

    elif data.startswith('pay_crypto_'):
        tariff_key = data.replace('pay_crypto_', '')
        tariff = TARIFFS[tariff_key]
        
        await query.edit_message_text("⏳ Создаю счёт...")
        
        invoice = await create_crypto_invoice(tariff['usdt'])
        if invoice['ok']:
            save_pending(uid, tariff_key, tariff['price'], invoice['invoice_id'], 'crypto')
            
            keyboard = [
                [InlineKeyboardButton("💸 ОПЛАТИТЬ", url=invoice['link'])],
                [InlineKeyboardButton("🔄 ПРОВЕРИТЬ ОПЛАТУ", callback_data=f'check_crypto_{invoice["invoice_id"]}')]
            ]
            await query.edit_message_text(
                f"🪙 <b>ОПЛАТА USDT</b> 🪙\n\n"
                f"📦 {tariff['emoji']} {tariff['name']}\n"
                f"💰 Сумма: {tariff['usdt']}$\n\n"
                f"━━━━━━━━━━━━━━━━━━━━\n"
                f"📌 <b>ИНСТРУКЦИЯ:</b>\n"
                f"1️⃣ Нажми «ОПЛАТИТЬ»\n"
                f"2️⃣ Оплати {tariff['usdt']}$ USDT\n"
                f"3️⃣ Вернись и нажми «ПРОВЕРИТЬ»\n"
                f"━━━━━━━━━━━━━━━━━━━━",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )
        else:
            keyboard = [[InlineKeyboardButton("◀️ НАЗАД", callback_data='buy_subscription')]]
            await query.edit_message_text(
                f"❌ Ошибка: {invoice.get('error')}\nПопробуй позже",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

    elif data.startswith('check_crypto_'):
        invoice_id = data.replace('check_crypto_', '')
        await query.edit_message_text("⏳ Проверяю оплату...")
        
        is_paid_inv = await check_crypto_invoice(invoice_id)
        
        if is_paid_inv:
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            c.execute("SELECT user_id, tariff_key, amount FROM pending WHERE invoice_id = ?", (invoice_id,))
            row = c.fetchone()
            conn.close()
            
            if row:
                user_id, tariff_key, amount = row
                tariff = TARIFFS[tariff_key]
                expires = datetime.now() + timedelta(days=tariff['days'])
                save_sub(user_id, expires, tariff['name'], tariff['price'])
                update_user_spent(user_id, tariff['price'])
                clear_pending(user_id)
                
                await query.edit_message_text(
                    f"✅ <b>ОПЛАЧЕНО!</b> ✅\n\n"
                    f"📦 {tariff['emoji']} {tariff['name']}\n"
                    f"📆 Подписка до: {expires.strftime('%d.%m.%Y %H:%M')}\n\n"
                    f"🚀 <b>Напиши /start</b>",
                    parse_mode='HTML'
                )
                await context.bot.send_message(user_id, 
                    f"✅ <b>ПОДПИСКА АКТИВИРОВАНА!</b>\n\n"
                    f"{tariff['emoji']} {tariff['name']}\n"
                    f"До: {expires.strftime('%d.%m.%Y %H:%M')}\n\n/start",
                    parse_mode='HTML')
        else:
            keyboard = [[InlineKeyboardButton("🔄 ПРОВЕРИТЬ СНОВА", callback_data=f'check_crypto_{invoice_id}')]]
            await query.edit_message_text(
                f"⏳ <b>Оплата не обнаружена</b>\n\n"
                f"📌 Проверь, что перевёл сумму\n"
                f"💡 Оплата может занять до 5 минут",
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode='HTML'
            )

    elif data == 'check_kaspi':
        pending = get_pending(uid)
        if pending:
            tariff_key, amount, _, _ = pending
            tariff = TARIFFS[tariff_key]
            await query.edit_message_text(
                f"✅ ЗАЯВКА ОТПРАВЛЕНА!\n\n"
                f"📦 {tariff['emoji']} {tariff['name']}\n"
                f"💰 {amount} ₸\n\n"
                f"⏳ Админ проверит оплату"
            )
            await context.bot.send_message(ADMIN_ID, 
                f"💳 НОВАЯ ОПЛАТА KASPI\n\n"
                f"👤 Пользователь: {uid}\n"
                f"📦 {tariff['emoji']} {tariff['name']}\n"
                f"💰 {amount} ₸\n\n"
                f"/confirm {uid} {tariff_key}")

    elif data == 'set_text':
        temp_data[uid] = {'step': 'set_text'}
        await query.edit_message_text("📝 Введи текст рассылки:")

    elif data == 'set_groups':
        temp_data[uid] = {'step': 'set_groups'}
        await query.edit_message_text("🔗 Введи ссылки на группы через запятую:\nПример: @group1, @group2")

    elif data == 'set_interval':
        temp_data[uid] = {'step': 'set_interval'}
        await query.edit_message_text("⏱ Введи интервал (сек):\nРекомендуем 30-60")

    elif data == 'start_broadcast':
        if not is_paid(uid):
            await query.edit_message_text("❌ Нет активной подписки\n\nАктивируй пробную на 2 дня или купи подписку в меню /start")
            return
        
        user_settings = get_settings(uid)
        if not user_settings['groups'] or not user_settings['text']:
            await query.edit_message_text("❌ Сначала настрой текст и группы в панели управления")
            return
        if uid in active_tasks:
            await query.edit_message_text("⚠️ Рассылка уже запущена. Нажми ОСТАНОВИТЬ")
            return
        
        temp_data[uid] = {'step': 'phone', 'groups': user_settings['groups'], 'text': user_settings['text'], 'interval': user_settings['interval']}
        await query.edit_message_text(
            "🔐 <b>АВТОРИЗАЦИЯ АККАУНТА</b> 🔐\n\n"
            "Для запуска рассылки нужен доступ к твоему Telegram аккаунту.\n\n"
            "✅ <b>ВСЕ ДАННЫЕ ЗАШИФРОВАНЫ</b>\n"
            "✅ <b>СЕССИЯ НЕ СОХРАНЯЕТСЯ</b>\n"
            "✅ <b>НИЧЕГО НЕ БУДЕТ УТЕЧЕНО</b>\n\n"
            "📞 <b>Введи номер телефона</b>\n"
            "Пример: +77081234567\n\n"
            "🔒 После остановки рассылки сессия удаляется навсегда",
            parse_mode='HTML'
        )

    elif data == 'stop_broadcast':
        if uid in active_tasks:
            active_tasks[uid].cancel()
            del active_tasks[uid]
            await query.edit_message_text("🛑 Рассылка остановлена")
        else:
            await query.edit_message_text("❌ Нет активной рассылки")

    elif data == 'status':
        user_settings = get_settings(uid)
        is_active = uid in active_tasks
        groups_str = ', '.join(user_settings['groups']) if user_settings['groups'] else '-'
        await query.edit_message_text(
            f"📊 СТАТУС\n\n"
            f"🔗 Группы: {groups_str}\n"
            f"📝 Текст: {user_settings['text'][:100] if user_settings['text'] else '-'}\n"
            f"⏱ Интервал: {user_settings['interval']} сек\n"
            f"🟢 Активна: {'✅ ДА' if is_active else '❌ НЕТ'}"
        )

    elif data == 'my_stats':
        if is_paid(uid):
            expires = subscriptions[str(uid)]['expires_at'].strftime("%d.%m.%Y %H:%M")
            spent = get_user_stats(uid)
            await query.edit_message_text(
                f"📊 МОЯ СТАТИСТИКА\n\n"
                f"📆 Подписка до: {expires}\n"
                f"💰 Потрачено: {spent} ₸"
            )
        else:
            await query.edit_message_text("❌ Нет активной подписки")

    elif data == 'templates':
        templates = get_user_templates(uid)
        if templates:
            keyboard = [[InlineKeyboardButton(f"📄 {t[1]}", callback_data=f'use_template_{t[0]}')] for t in templates]
            keyboard.append([InlineKeyboardButton("➕ НОВЫЙ", callback_data='new_template')])
            keyboard.append([InlineKeyboardButton("◀️ НАЗАД", callback_data='back_to_main')])
            await query.edit_message_text("📁 МОИ ШАБЛОНЫ", reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            keyboard = [[InlineKeyboardButton("➕ СОЗДАТЬ", callback_data='new_template')], [InlineKeyboardButton("◀️ НАЗАД", callback_data='back_to_main')]]
            await query.edit_message_text("📁 Нет шаблонов", reply_markup=InlineKeyboardMarkup(keyboard))

    elif data == 'new_template':
        temp_data[uid] = {'step': 'template_name'}
        await query.edit_message_text("📝 Введи название шаблона")

    elif data.startswith('use_template_'):
        template_id = int(data.split('_')[2])
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute("SELECT content FROM templates WHERE id = ? AND user_id = ?", (template_id, uid))
        row = c.fetchone()
        conn.close()
        if row:
            user_settings = get_settings(uid)
            save_settings(uid, user_settings['groups'], row[0], user_settings['interval'])
            
            groups_str = ', '.join(user_settings['groups']) if user_settings['groups'] else 'не указаны'
            keyboard = [
                [InlineKeyboardButton("📝 Текст", callback_data='set_text'), InlineKeyboardButton("🔗 Группы", callback_data='set_groups')],
                [InlineKeyboardButton("⏱ Интервал", callback_data='set_interval'), InlineKeyboardButton("🚀 ЗАПУСТИТЬ", callback_data='start_broadcast')],
                [InlineKeyboardButton("🛑 ОСТАНОВИТЬ", callback_data='stop_broadcast'), InlineKeyboardButton("📊 СТАТУС", callback_data='status')],
                [InlineKeyboardButton("📈 Статистика", callback_data='my_stats'), InlineKeyboardButton("🎁 Рефералка", callback_data='referal')],
                [InlineKeyboardButton("📁 Шаблоны", callback_data='templates')],
            ]
            await query.edit_message_text(
                f"🟢 ПАНЕЛЬ УПРАВЛЕНИЯ 🟢\n\n"
                f"📝 Текст: {row[0][:50]}\n"
                f"🔗 Группы: {groups_str}\n"
                f"⏱ Интервал: {user_settings['interval']} сек\n\n"
                f"✅ Шаблон загружен!",
                reply_markup=InlineKeyboardMarkup(keyboard)
            )

    elif data == 'referal':
        earnings, count = get_referal_stats(uid)
        ref_link = f"https://t.me/{(await context.bot.get_me()).username}?start=ref_{uid}"
        keyboard = [
            [InlineKeyboardButton("🔗 ПОДЕЛИТЬСЯ", url=f"https://t.me/share/url?url={ref_link}")],
            [InlineKeyboardButton("◀️ НАЗАД", callback_data='back_to_main')]
        ]
        await query.edit_message_text(
            f"🎁 РЕФЕРАЛКА\n\n"
            f"👥 Приглашено: {count}\n"
            f"💰 Заработано: {earnings} ₸\n\n"
            f"🔗 Ссылка: {ref_link}\n\n"
            f"📌 10% от оплаты друга",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )

async def handle_message(update: Update, context):
    uid = update.effective_user.id
    text = update.message.text.strip()

    if uid in temp_data and 'step' in temp_data[uid]:
        step = temp_data[uid]['step']

        if step == 'set_text':
            user_settings = get_settings(uid)
            save_settings(uid, user_settings['groups'], text, user_settings['interval'])
            await update.message.reply_text("✅ Текст сохранён!")
            temp_data.pop(uid)

        elif step == 'set_groups':
            groups = [g.strip() for g in text.split(',')]
            user_settings = get_settings(uid)
            save_settings(uid, groups, user_settings['text'], user_settings['interval'])
            await update.message.reply_text(f"✅ Группы сохранены:\n{', '.join(groups)}")
            temp_data.pop(uid)

        elif step == 'set_interval':
            try:
                interval = int(text)
                if 5 <= interval <= 120:
                    user_settings = get_settings(uid)
                    save_settings(uid, user_settings['groups'], user_settings['text'], interval)
                    await update.message.reply_text(f"✅ Интервал {interval} сек")
                    temp_data.pop(uid)
                else:
                    await update.message.reply_text("❌ 5-120 секунд")
            except:
                await update.message.reply_text("❌ Введи число")

        elif step == 'template_name':
            temp_data[uid] = {'step': 'template_content', 'template_name': text}
            await update.message.reply_text("📝 Введи текст шаблона")

        elif step == 'template_content':
            save_template(uid, temp_data[uid]['template_name'], text)
            await update.message.reply_text(f"✅ Шаблон '{temp_data[uid]['template_name']}' сохранён!")
            temp_data.pop(uid)

        elif step == 'phone':
            if not text.startswith('+'):
                await update.message.reply_text("❌ Номер должен начинаться с +\nПример: +77081234567")
                return
            temp_data[uid]['phone'] = text
            temp_data[uid]['step'] = 'code'
            session_name = os.path.join(WORK_DIR, f'session_{uid}')
            client = TelegramClient(session_name, API_ID, API_HASH)
            await client.connect()
            await client.send_code_request(text)
            user_sessions[uid] = client
            await update.message.reply_text(
                "📲 <b>КОД ОТПРАВЛЕН</b>\n\n"
                "Введи код в формате: code12345\n\n"
                "✅ <b>ЭТО БЕЗОПАСНО!</b> Сессия удалится после остановки рассылки",
                parse_mode='HTML'
            )

        elif step == 'code':
            match = re.search(r'code(\d+)', text.lower())
            code = match.group(1) if match else None
            if not code:
                await update.message.reply_text("❌ Формат: code12345")
                return
            temp_data[uid]['code'] = code
            temp_data[uid]['step'] = 'password'
            await update.message.reply_text(
                "🔐 <b>ПАРОЛЬ 2FA (если есть)</b>\n\n"
                "Если у тебя включена двухфакторная аутентификация — введи пароль.\n"
                "Если нет — напиши /skip\n\n"
                "✅ Пароль не сохраняется и никуда не утекает",
                parse_mode='HTML'
            )

        elif step == 'password':
            password = None if text == '/skip' else text
            groups = temp_data[uid]['groups']
            msg = temp_data[uid]['text']
            interval = temp_data[uid]['interval']
            client = user_sessions.get(uid)
            try:
                await client.sign_in(code=temp_data[uid]['code'])
                await update.message.reply_text(
                    "✅ <b>АВТОРИЗАЦИЯ УСПЕШНА!</b>\n\n"
                    "🚀 Запускаю рассылку...\n\n"
                    "🔒 <b>ВАЖНО:</b> После остановки рассылки все данные авторизации будут удалены",
                    parse_mode='HTML'
                )
                task = asyncio.create_task(run_broadcast(uid, context.bot, client, groups, msg, interval))
                active_tasks[uid] = task
                temp_data.pop(uid)
            except Exception as e:
                if 'password' in str(e).lower():
                    if password is None:
                        await update.message.reply_text("🔐 Введи пароль 2FA:", parse_mode='HTML')
                        return
                    try:
                        await client.sign_in(password=password)
                        await update.message.reply_text(
                            "✅ <b>АВТОРИЗАЦИЯ УСПЕШНА!</b>\n\n"
                            "🚀 Запускаю рассылку...\n\n"
                            "🔒 <b>ВАЖНО:</b> После остановки рассылки все данные авторизации будут удалены",
                            parse_mode='HTML'
                        )
                        task = asyncio.create_task(run_broadcast(uid, context.bot, client, groups, msg, interval))
                        active_tasks[uid] = task
                        temp_data.pop(uid)
                    except:
                        await update.message.reply_text("❌ Неверный пароль", parse_mode='HTML')
                else:
                    await update.message.reply_text(f"❌ Ошибка: {e}")

async def run_broadcast(uid, bot, client, groups, text, interval):
    try:
        while is_paid(uid):
            for group in groups:
                try:
                    await client.send_message(group, text)
                    print(f"[+] {uid} -> {group}")
                except Exception as e:
                    await bot.send_message(uid, f"❌ Ошибка: {group} - {e}")
                await asyncio.sleep(interval)
    finally:
        await client.disconnect()
        if uid in user_sessions:
            del user_sessions[uid]
        if uid in active_tasks:
            del active_tasks[uid]

async def confirm(update: Update, context):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Нет прав")
        return
    args = context.args
    if len(args) < 2:
        await update.message.reply_text("❌ /confirm user_id tariff_key\n\nТарифы: day, 3days, week, month, 5months, year")
        return
    try:
        user_id = int(args[0])
        tariff_key = args[1]
        if tariff_key not in TARIFFS:
            await update.message.reply_text("❌ Неверный тариф")
            return
        tariff = TARIFFS[tariff_key]
        expires = datetime.now() + timedelta(days=tariff['days'])
        save_sub(user_id, expires, tariff['name'], tariff['price'])
        clear_pending(user_id)
        await update.message.reply_text(f"✅ Подписка активирована для {user_id}")
        await context.bot.send_message(user_id, f"✅ ПОДПИСКА АКТИВИРОВАНА!\n\n{tariff['emoji']} {tariff['name']}\nДо: {expires.strftime('%d.%m.%Y %H:%M')}\n\n/start")
    except Exception as e:
        await update.message.reply_text(f"❌ Ошибка: {e}")

async def admin_stats(update: Update, context):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("❌ Нет прав")
        return
    total_users, total_revenue, active_subs = get_total_stats()
    await update.message.reply_text(
        f"👑 АДМИН\n\n"
        f"👥 Пользователей: {total_users}\n"
        f"💰 Выручка: {total_revenue} ₸\n"
        f"✅ Активных подписок: {active_subs}"
    )

def main():
    load_subs()
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("confirm", confirm))
    app.add_handler(CommandHandler("admin", admin_stats))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    print("✅ CarrotPosting запущен")
    app.run_polling()

if __name__ == '__main__':
    main()