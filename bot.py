from http.server import HTTPServer, BaseHTTPRequestHandler
import threading
import time
import json
import sqlite3
from pathlib import Path
import random
import os
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
import urllib.request
import socket
import subprocess

# ===== НАСТРОЙКИ =====
PORT = 8080
MUSIC_FOLDER = "music"
PENDING_FOLDER = "pending"
TOKEN = "8726694308:AAF5_WwE1Tu9csG7ZKjwgG50n-1A5nByM4Q"
ADMIN_IDS = []  # Добавьте ваш Telegram ID


# =====================

def get_real_local_ip():
    """Получение РЕАЛЬНОГО локального IP (не Docker)"""
    try:
        # Получаем список всех IP
        hostname = socket.gethostname()
        addresses = socket.gethostbyname_ex(hostname)[2]

        # Фильтруем Docker и виртуальные IP
        for ip in addresses:
            # Пропускаем Docker IP (172.x.x.x, 192.168.x.x для Docker)
            if not ip.startswith('172.') and not ip.startswith('192.168.'):
                # Предпочитаем 192.168.x.x для локальной сети
                if ip.startswith('192.168.'):
                    return ip
                elif ip != '127.0.0.1':
                    return ip

        # Альтернативный способ через ipconfig
        try:
            result = subprocess.run(['ipconfig'], capture_output=True, text=True)
            lines = result.stdout.split('\n')
            for i, line in enumerate(lines):
                if 'IPv4' in line and '192.168' in line:
                    ip = line.split(':')[-1].strip()
                    if ip:
                        return ip
        except:
            pass

        return '127.0.0.1'
    except:
        return '127.0.0.1'


def get_public_ip():
    """Получение реального внешнего IP"""
    try:
        ip = urllib.request.urlopen('https://api.ipify.org', timeout=5).read().decode()
        return ip
    except:
        try:
            ip = urllib.request.urlopen('https://icanhazip.com', timeout=5).read().decode().strip()
            return ip
        except:
            return None


# Получаем IP
REAL_LOCAL_IP = get_real_local_ip()
PUBLIC_IP = get_public_ip()

print("=" * 50)
print("ОПРЕДЕЛЕНИЕ IP АДРЕСОВ")
print("=" * 50)
print(f"💻 РЕАЛЬНЫЙ ЛОКАЛЬНЫЙ IP: {REAL_LOCAL_IP}")
print(f"🌍 ВНЕШНИЙ IP: {PUBLIC_IP}")
print("=" * 50)

# Ссылка для друзей (используем внешний IP)
FRIENDS_URL = f"http://{PUBLIC_IP}:{PORT}/stream.mp3" if PUBLIC_IP else f"http://{REAL_LOCAL_IP}:{PORT}/stream.mp3"

# Создаем папки
os.makedirs(MUSIC_FOLDER, exist_ok=True)
os.makedirs(PENDING_FOLDER, exist_ok=True)


# База данных
def init_db():
    conn = sqlite3.connect('radio.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (user_id INTEGER PRIMARY KEY, username TEXT, approved INTEGER DEFAULT 1)''')
    c.execute('''CREATE TABLE IF NOT EXISTS pending_songs
                 (id INTEGER PRIMARY KEY, filename TEXT, user_id INTEGER, user_name TEXT, date TEXT)''')
    conn.commit()
    conn.close()


init_db()

# Глобальные переменные для радио
playlist = []
current_song = None
current_file = None
current_position = 0
listeners = 0


def load_playlist():
    global playlist, current_song
    playlist = []
    for mp3 in Path(MUSIC_FOLDER).rglob("*.mp3"):
        playlist.append(mp3)
    if playlist:
        random.shuffle(playlist)
        current_song = playlist[0]
        print(f"📀 Загружено {len(playlist)} песен")
    else:
        print(f"⚠️ Нет MP3 в папке '{MUSIC_FOLDER}'")


def next_song():
    global current_song, current_file, current_position
    if not playlist:
        return
    if current_file:
        current_file.close()
        current_file = None
    if current_song in playlist:
        idx = playlist.index(current_song)
        current_song = playlist[(idx + 1) % len(playlist)]
    else:
        current_song = playlist[0]
    current_position = 0
    print(f"🎵 Сейчас: {current_song.name}")


def approve_song(filename):
    src = Path(PENDING_FOLDER) / filename
    dst = Path(MUSIC_FOLDER) / filename
    if src.exists():
        src.rename(dst)
        load_playlist()
        return True
    return False


def reject_song(filename):
    src = Path(PENDING_FOLDER) / filename
    if src.exists():
        src.unlink()
        return True
    return False


# ===== HTTP РАДИО СЕРВЕР =====
class RadioHandler(BaseHTTPRequestHandler):

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        global listeners, current_file, current_position, current_song, playlist

        if self.path == '/stream.mp3' or self.path == '/stream':
            self.send_response(200)
            self.send_header('Content-Type', 'audio/mpeg')
            self.send_header('Content-Disposition', 'attachment; filename="stream.mp3"')
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()

            listeners += 1
            print(f"🔊 Слушатель: {self.client_address[0]} (всего: {listeners})")

            try:
                while True:
                    if not playlist:
                        time.sleep(1)
                        continue

                    if not current_song and playlist:
                        current_song = playlist[0]

                    if not current_file and current_song:
                        current_file = open(current_song, 'rb')
                        current_position = 0

                    if current_file:
                        current_file.seek(current_position)
                        data = current_file.read(8192)

                        if data:
                            current_position += len(data)
                            self.wfile.write(data)
                            self.wfile.flush()
                        else:
                            current_file.close()
                            current_file = None
                            next_song()

                    time.sleep(0.05)
            except:
                pass
            finally:
                listeners -= 1
                print(f"🔇 Слушатель ушел (всего: {listeners})")

        elif self.path == '/':
            info = {'title': current_song.stem if current_song else 'Нет', 'listeners': listeners,
                    'songs': len(playlist)}
            html = f'''<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>🎵 Мое Радио</title>
    <style>
        body{{font-family:Arial;text-align:center;padding:50px;background:linear-gradient(135deg,#667eea,#764ba2);color:white}}
        .player{{background:rgba(255,255,255,0.1);padding:30px;border-radius:20px;max-width:500px;margin:0 auto}}
        audio{{width:100%;margin:20px 0}}
        button{{background:#ff6b6b;color:white;border:none;padding:10px 20px;margin:5px;border-radius:5px;cursor:pointer}}
        .download-btn{{background:#4ecdc4}}
        .info{{margin-top:20px}}
    </style>
</head>
<body>
    <div class="player">
        <h1>🎵 Мое Радио</h1>
        <audio controls autoplay><source src="/stream" type="audio/mpeg"></audio>
        <br>
        <a href="/stream.mp3" download><button class="download-btn">📥 СКАЧАТЬ STREAM.MP3</button></a>
        <div class="info">
            🎵 {info['title']}<br>
            👥 {info['listeners']} слушателей<br>
            📀 {info['songs']} песен
        </div>
        <p><small>Ссылка для друзей: {FRIENDS_URL}</small></p>
    </div>
</body>
</html>'''
            self.send_response(200)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            self.wfile.write(html.encode())

        elif self.path == '/status':
            import json
            data = {
                'title': current_song.stem if current_song else 'Нет',
                'listeners': listeners,
                'songs': len(playlist)
            }
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == '/next':
            next_song()
            self.send_response(200)
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


def run_radio_server():
    server = HTTPServer(('0.0.0.0', PORT), RadioHandler)
    print(f"✅ Радио сервер запущен на порту {PORT}")
    server.serve_forever()


# ===== TELEGRAM БОТ =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "No username"

    conn = sqlite3.connect('radio.db')
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO users (user_id, username) VALUES (?, ?)", (user_id, username))
    conn.commit()
    conn.close()

    keyboard = [
        [InlineKeyboardButton("🎵 Слушать радио", url=FRIENDS_URL)],
        [InlineKeyboardButton("📥 Скачать поток", url=FRIENDS_URL)],
        [InlineKeyboardButton("📤 Отправить трек", callback_data="upload")],
        [InlineKeyboardButton("📊 Статус", callback_data="status")]
    ]

    if user_id in ADMIN_IDS:
        keyboard.append([InlineKeyboardButton("🔧 Админ панель", callback_data="admin")])

    await update.message.reply_text(
        f"🎵 *РАДИО БОТ*\n\n"
        f"🌍 *ССЫЛКА ДЛЯ ДРУЗЕЙ:*\n"
        f"`{FRIENDS_URL}`\n\n"
        f"📊 *Статус:*\n"
        f"🎵 Сейчас: *{current_song.stem if current_song else 'Нет'}*\n"
        f"👥 Слушателей: *{listeners}*\n"
        f"📀 Песен: *{len(playlist)}*\n\n"
        f"💡 *Как добавить трек:*\n"
        f"Нажмите 'Отправить трек' и загрузите MP3\n\n"
        f"🔗 *Прямая ссылка для скачивания:*\n"
        f"`{FRIENDS_URL}`",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id

    if query.data == "upload":
        await query.edit_message_text(
            "📤 *Отправьте MP3 файл*\n\n"
            "Просто отправьте MP3 файл, он уйдет на модерацию.\n"
            "После одобрения появится в эфире!\n\n"
            "✅ Максимальный размер: 50MB",
            parse_mode='Markdown'
        )

    elif query.data == "status":
        await query.edit_message_text(
            f"📊 *СТАТУС РАДИО*\n\n"
            f"🎵 Сейчас играет: *{current_song.stem if current_song else 'Нет'}*\n"
            f"👥 Слушателей онлайн: *{listeners}*\n"
            f"📀 Песен в плейлисте: *{len(playlist)}*\n"
            f"🎚️ Работоспособность: ✅ Активен\n\n"
            f"🔗 Ссылка для друзей:\n`{FRIENDS_URL}`",
            parse_mode='Markdown'
        )

    elif query.data == "admin" and user_id in ADMIN_IDS:
        await show_admin_panel(update, context)

    elif query.data.startswith("approve_"):
        song_id = int(query.data.split("_")[1])
        conn = sqlite3.connect('radio.db')
        c = conn.cursor()
        c.execute("SELECT filename FROM pending_songs WHERE id = ?", (song_id,))
        song = c.fetchone()
        if song:
            approve_song(song[0])
            c.execute("DELETE FROM pending_songs WHERE id = ?", (song_id,))
            await query.edit_message_text(f"✅ Трек одобрен! Он уже в эфире")
        else:
            await query.edit_message_text(f"❌ Трек не найден")
        conn.commit()
        conn.close()
        await show_admin_panel(update, context)

    elif query.data.startswith("reject_"):
        song_id = int(query.data.split("_")[1])
        conn = sqlite3.connect('radio.db')
        c = conn.cursor()
        c.execute("SELECT filename FROM pending_songs WHERE id = ?", (song_id,))
        song = c.fetchone()
        if song:
            reject_song(song[0])
            c.execute("DELETE FROM pending_songs WHERE id = ?", (song_id,))
            await query.edit_message_text(f"❌ Трек отклонен")
        else:
            await query.edit_message_text(f"❌ Трек не найден")
        conn.commit()
        conn.close()
        await show_admin_panel(update, context)


async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query

    conn = sqlite3.connect('radio.db')
    c = conn.cursor()
    c.execute("SELECT id, filename, user_name, date FROM pending_songs ORDER BY date DESC")
    pending = c.fetchall()
    conn.close()

    keyboard = []

    if pending:
        keyboard.append([InlineKeyboardButton("📀 ТРЕКИ НА МОДЕРАЦИИ:", callback_data="none")])
        for song_id, filename, user_name, date in pending:
            keyboard.append([
                InlineKeyboardButton(f"✅ {filename[:25]}", callback_data=f"approve_{song_id}"),
                InlineKeyboardButton(f"❌", callback_data=f"reject_{song_id}")
            ])
    else:
        keyboard.append([InlineKeyboardButton("✅ Нет треков на модерации", callback_data="none")])

    keyboard.append([InlineKeyboardButton("◀️ Назад", callback_data="back")])

    await query.edit_message_text(
        "🔧 *АДМИН ПАНЕЛЬ*\n\n"
        f"📀 Треков ожидают: {len(pending)}\n\n"
        "Управление треками:",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )


async def handle_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username or "No username"

    if update.message.audio:
        file = update.message.audio
        file_name = file.file_name

        if file.file_size > 50 * 1024 * 1024:
            await update.message.reply_text("❌ Файл слишком большой! Максимум 50MB")
            return

        status_msg = await update.message.reply_text(f"📥 Загружаю {file_name}...")

        try:
            new_file = await context.bot.get_file(file.file_id)
            file_path = Path(PENDING_FOLDER) / file_name
            await new_file.download_to_drive(file_path)

            conn = sqlite3.connect('radio.db')
            c = conn.cursor()
            c.execute("INSERT INTO pending_songs (filename, user_id, user_name, date) VALUES (?, ?, ?, ?)",
                      (file_name, user_id, username, datetime.now().isoformat()))
            conn.commit()
            conn.close()

            for admin_id in ADMIN_IDS:
                try:
                    await context.bot.send_message(
                        admin_id,
                        f"📀 *НОВЫЙ ТРЕК!*\n\n"
                        f"От: {username}\n"
                        f"Файл: {file_name}\n"
                        f"Размер: {file.file_size / 1024 / 1024:.2f} MB",
                        parse_mode='Markdown'
                    )
                except:
                    pass

            await status_msg.edit_text(
                f"✅ *Трек отправлен на модерацию!*\n\n"
                f"📀 {file_name}\n"
                f"После одобрения трек появится в эфире",
                parse_mode='Markdown'
            )
        except Exception as e:
            await status_msg.edit_text(f"❌ Ошибка: {str(e)}")


async def get_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"🔗 *ССЫЛКА ДЛЯ ДРУЗЕЙ*\n\n"
        f"📥 *Скачать/слушать поток:*\n"
        f"`{FRIENDS_URL}`\n\n"
        f"💡 *Инструкция:*\n"
        f"1. Отправьте эту ссылку другу\n"
        f"2. Он откроет ее в браузере\n"
        f"3. Начнется скачивание/прослушивание\n\n"
        f"🎵 Поток бесконечный - песни идут по кругу!",
        parse_mode='Markdown'
    )


def main():
    # Запускаем радио сервер
    radio_thread = threading.Thread(target=run_radio_server, daemon=True)
    radio_thread.start()

    time.sleep(2)
    load_playlist()

    # Запускаем бота
    application = Application.builder().token(TOKEN).build()

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("link", get_link))
    application.add_handler(CallbackQueryHandler(handle_callback))
    application.add_handler(MessageHandler(filters.AUDIO, handle_audio))

    print("\n" + "=" * 50)
    print("✅ БОТ ЗАПУЩЕН!")
    print("=" * 50)
    print(f"\n🔗 ССЫЛКА ДЛЯ ДРУЗЕЙ:")
    print(f"   {FRIENDS_URL}")
    print(f"\n🌍 ВНЕШНИЙ IP: {PUBLIC_IP}")
    print(f"💻 ЛОКАЛЬНЫЙ IP: {REAL_LOCAL_IP}")
    print(f"📡 ПОРТ: {PORT}")
    print("\n⚠️ ПРОВЕРЬТЕ:")
    print("   1. Порт 8080 открыт в брандмауэре")
    print("   2. Настроен проброс порта на роутере")
    print("\n🎵 Радио работает! Друзья могут слушать по ссылке выше")
    print("=" * 50 + "\n")

    application.run_polling()


if __name__ == '__main__':
    main()