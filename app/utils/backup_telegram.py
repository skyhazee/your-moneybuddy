import os
import subprocess
import asyncio
from datetime import datetime

from dotenv import load_dotenv
from telegram import Bot

from app.db.connection import db_cursor


# =========================
# LOAD ENV
# =========================
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

BOT_TOKEN = os.getenv("BOT_TOKEN")

DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_NAME = os.getenv("DB_NAME")
DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN missing")

BACKUP_DIR = os.path.join(BASE_DIR, "backups")
os.makedirs(BACKUP_DIR, exist_ok=True)


# =========================
# BACKUP DB
# =========================
def dump_db():
    today = datetime.now().strftime("%Y-%m-%d")
    filename = f"moneybuddy_{today}.sql"
    path = os.path.join(BACKUP_DIR, filename)

    env = os.environ.copy()
    env["PGPASSWORD"] = DB_PASSWORD

    subprocess.run(
        [
            "pg_dump",
            "-h", DB_HOST,
            "-p", DB_PORT,
            "-U", DB_USER,
            "-d", DB_NAME,
            "-f", path
        ],
        env=env,
        check=True
    )

    return path, filename


# =========================
# GET CHAT IDS
# =========================
def get_chat_ids():
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT DISTINCT chat_id
            FROM users
            WHERE chat_id IS NOT NULL
            """
        )
        return [r["chat_id"] for r in cur.fetchall()]


# =========================
# SEND TO TELEGRAM (ASYNC)
# =========================
async def send_to_telegram(path, filename):
    bot = Bot(token=BOT_TOKEN)
    chat_ids = get_chat_ids()

    for chat_id in chat_ids:
        with open(path, "rb") as f:
            await bot.send_document(
                chat_id=chat_id,
                document=f,
                filename=filename,
                caption=f"🗄️ Backup MoneyBuddy v3\n📅 {filename}"
            )


# =========================
# MAIN
# =========================
async def main():
    path, filename = dump_db()
    await send_to_telegram(path, filename)
    print(f"✅ Backup sent to Telegram: {filename}")


if __name__ == "__main__":
    asyncio.run(main())
