import os
import re
import time
import urllib.request 
from urllib.parse import parse_qs, unquote, urlparse

from threading import Thread
from flask import Flask
import telebot
import yt_dlp

app = Flask(__name__)


@app.route("/")
def home():
    return "OK", 200


def run_web():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)


env_token = (os.getenv("BOT_TOKEN") or "").strip()
FALLBACK_TOKEN = "8654140402:AAFvykJpwFp16IyCohIcNmj6_vvPGghWeLA"
TOKEN = env_token if ":" in env_token else FALLBACK_TOKEN

bot = telebot.TeleBot(TOKEN)
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


def extract_any_url(text: str):
    if not text:
        return None
    match = re.search(r"https?://\S+", text.strip())
    if not match:
        return None
    return match.group(0).rstrip(").,!?\"'")


def expand_short_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            expanded = resp.geturl()
            print(f"[EXPANDED URL] {url} -> {expanded}")
            return expanded
    except Exception as e:
        print(f"[EXPAND ERROR] {url} -> {e}")
        return url
def normalize_pinterest_url(url: str) -> str:
  if not url:
    return url

  if "pinterest.com" in url and "/login" in url:
    parsed = urlparse(url)
    next_vals = parse_qs(parsed.query).get("next")
    if next_vals:
      decoded_next = unquote(next_vals[0])
      match = re.search(r"/pin/(\d+)", decoded_next)
      if match:
        return f"https://www.pinterest.com/pin/{match.group(1)}/"

  if "pinterest.com" in url:
    match = re.search(r"/pin/(\d+)", url)
    if match:
      return f"https://www.pinterest.com/pin/{match.group(1)}/"

  return url
    

def try_direct_mp4_fallback(page_url: str, out_file: str) -> bool:
    try:
        req = urllib.request.Request(
            page_url,
            headers={
                "User-Agent": BROWSER_UA,
                "Referer": "https://www.pinterest.com/",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            html = resp.read().decode("utf-8", errors="ignore")

        candidates = re.findall(r"https?://[^\s\"'<>\\]+\.mp4[^\s\"'<>\\]*", html)
        print(f"[FALLBACK] found {len(candidates)} mp4 candidates for {page_url}")
        for cand in candidates:
            clean_url = cand.replace("\\u002F", "/").replace("\\/", "/")
            if ".mp4" in clean_url:
                v_req = urllib.request.Request(
                    clean_url,
                    headers={"User-Agent": BROWSER_UA, "Referer": "https://www.pinterest.com/"},
                )
                with urllib.request.urlopen(v_req, timeout=20) as v_resp, open(out_file, "wb") as out:
                    data = v_resp.read()
                    if len(data) > 50000:
                        out.write(data)
                        return True
        return False
    except Exception as e:
        print(f"[FALLBACK ERROR] {page_url} -> {e}")
        return False


def send_downloaded_file(chat_id: int, file_path: str, caption: str = ""):
    ext = os.path.splitext(file_path)[1].lower()
    with open(file_path, "rb") as f:
        if ext in [".mp4", ".mov", ".mkv", ".webm", ".m4v"]:
            bot.send_video(chat_id, f, caption=caption[:1024], supports_streaming=True)
        elif ext in [".jpg", ".jpeg", ".png", ".webp"]:
            bot.send_photo(chat_id, f, caption=caption[:1024])
        else:
            bot.send_document(chat_id, f, caption=caption[:1024])


@bot.message_handler(commands=["start"])
def send_welcome(message):
    welcome_text = (
        "👋 أهلاً بك في بوت التحميل!\n"
        "أرسل أي رابط فيديو أو صورة عام، وسأحاول تحميله وإرساله لك."
    )
    bot.reply_to(message, welcome_text)


@bot.message_handler(func=lambda message: True)
def handle_links(message):
    url = extract_any_url(message.text or "")
    if not url:
        bot.reply_to(message, "أرسل رابطاً صحيحاً يبدأ بـ http:// أو https://")
        return

    sent_msg = bot.reply_to(message, "⏳ جاري التحميل، انتظر لحظات...")
    target_url = expand_short_url(url)
    out_prefix = f"/tmp/media_{message.chat.id}_{message.message_id}"
    downloaded_file = None

    ydl_opts = {
        "outtmpl": f"{out_prefix}.%(ext)s",
        "format": "best[ext=mp4]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
        "http_headers": {"User-Agent": BROWSER_UA},
    }

    try:
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(target_url, download=True)
                candidate = ydl.prepare_filename(info)
                mp4_candidate = os.path.splitext(candidate)[0] + ".mp4"
                if os.path.exists(mp4_candidate):
                    downloaded_file = mp4_candidate
                elif os.path.exists(candidate):
                    downloaded_file = candidate
        except Exception as ydl_err:
            print(f"[YTDLP ERROR] {ydl_err}")
            fallback_mp4 = f"{out_prefix}_fb.mp4"
            if try_direct_mp4_fallback(target_url, fallback_mp4):
                downloaded_file = fallback_mp4
            else:
                raise ydl_err

        if not downloaded_file or not os.path.exists(downloaded_file):
            for fname in os.listdir("/tmp"):
                full_path = os.path.join("/tmp", fname)
                if fname.startswith(os.path.basename(out_prefix)) and os.path.isfile(full_path):
                    downloaded_file = full_path
                    break

        if not downloaded_file or not os.path.exists(downloaded_file):
            raise FileNotFoundError("لم يتم العثور على الملف بعد التحميل.")

        file_size_mb = os.path.getsize(downloaded_file) / (1024 * 1024)
        if file_size_mb > 49:
            bot.edit_message_text(
                "⚠️ حجم الملف كبير جداً (أكثر من 49MB) ولا يمكن إرساله عبر البوت.",
                chat_id=sent_msg.chat.id,
                message_id=sent_msg.message_id,
            )
            return

        send_downloaded_file(message.chat.id, downloaded_file, caption="")
        try:
            bot.delete_message(sent_msg.chat.id, sent_msg.message_id)
        except Exception:
            pass

    except Exception as e:
        print(f"[DOWNLOAD ERROR] url={url} target={target_url} error={e}")
        bot.edit_message_text(
            "❌ تعذر تحميل هذا الرابط. قد يكون خاصاً، أو محظوراً من المنصة، أو يتطلب تسجيل دخول.",
            chat_id=sent_msg.chat.id,
            message_id=sent_msg.message_id,
        )
    finally:
        for fname in os.listdir("/tmp"):
            if fname.startswith(os.path.basename(out_prefix)):
                try:
                    os.remove(os.path.join("/tmp", fname))
                except Exception:
                    pass


if __name__ == "__main__":
    Thread(target=run_web, daemon=True).start()
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=20, long_polling_timeout=20)
        except Exception as e:
            print(f"[POLLING ERROR] {e}")
            time.sleep(5)
