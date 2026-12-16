import os
import time
from threading import Thread
from flask import Flask
import telebot
import yt_dlp

# سيرفر ويب بسيط لكي يبقى منفذ Render المفتوح نشطاً
app = Flask(__name__)


@app.route("/")
def home():
    return "OK", 200


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)


# 1. توكن البوت (يستخدم BOT_TOKEN من البيئة إذا كان غير فارغ، وإلا يستخدم التوكن المباشر)
env_token = (os.getenv("BOT_TOKEN") or "").strip()
FALLBACK_TOKEN = "8654140402:AAFvykJpwFp16IyCohIcNmj6_vvPGghWeLA"
"

TOKEN = env_token if ":" in env_token else FALLBACK_TOKEN

bot = telebot.TeleBot(TOKEN)

SUPPORTED_DOMAINS = (
    "instagram.com",
    "facebook.com",
    "fb.watch",
    "tiktok.com",
    "vm.tiktok.com",
    "snapchat.com",
    "pin.it",
    "pinterest.com",
)


# 2. أمر البداية /start
@bot.message_handler(commands=["start"])
def send_welcome(message):
    welcome_text = (
        "أهلاً بك يا غالي في بوت التحميل الشامل ✨\n"
        "أرسل رابط فيديو أو ريلز أو منشور عام، وسأحاول تحميله وإرساله لك فوراً."
    )
    bot.reply_to(message, welcome_text)


# 3. استقبال ومعالجة الروابط
@bot.message_handler(func=lambda message: True)
def handle_links(message):
    text = (message.text or "").strip()
    url = None

    for part in text.split():
        clean_part = part.strip("<>\"'()[]")
        if clean_part.startswith(("http://", "https://")):
            url = clean_part
            break

    if not url or not any(domain in url.lower() for domain in SUPPORTED_DOMAINS):
        bot.reply_to(
            message,
            "أرسل رابطاً مباشراً وصحيحاً من منصة مدعومة (إنستغرام، فيسبوك، تيك توك، سناب شات، أو بينترست).",
        )
        return

    sent_msg = bot.reply_to(message, "⏳ جاري التحميل، انتظر لحظات...")
    filename = None

    try:
        ydl_opts = {
            "format": "best",
            "outtmpl": f"media_{message.chat.id}_{message.message_id}.%(ext)s",
            "quiet": True,
            "no_warnings": True,
        }

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)

        if not filename or not os.path.exists(filename):
            raise FileNotFoundError("Downloaded file was not found.")

        bot.edit_message_text(
            "✅ تم التحميل بنجاح، جاري إرسال الملف...",
            chat_id=message.chat.id,
            message_id=sent_msg.message_id,
        )

        with open(filename, "rb") as media_file:
            if filename.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                bot.send_photo(message.chat.id, media_file)
            else:
                bot.send_video(message.chat.id, media_file)

        try:
            bot.delete_message(message.chat.id, sent_msg.message_id)
        except Exception:
            pass

    except Exception as e:
        print(f"[DOWNLOAD ERROR] url={url} | error={repr(e)}", flush=True)
        try:
            bot.edit_message_text(
                "❌ لم أتمكن من تحميل هذا الرابط. قد يكون الحساب خاصاً، أو المحتوى مقيداً، أو الرابط غير متاح حالياً.",
                chat_id=message.chat.id,
                message_id=sent_msg.message_id,
            )
        except Exception:
            pass

    finally:
        if filename and os.path.exists(filename):
            try:
                os.remove(filename)
            except Exception:
                pass


if __name__ == "__main__":
    Thread(target=run_web, daemon=True).start()
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=20, long_polling_timeout=20)
        except Exception as e:
            print(f"[POLLING ERROR] {repr(e)}", flush=True)
            time.sleep(5)
