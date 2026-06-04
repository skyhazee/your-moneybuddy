import logging
from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user

logger = logging.getLogger(__name__)


def get_user_settings(user_id: int) -> dict:
    """Get or create user settings."""
    with db_cursor() as cur:
        cur.execute("SELECT * FROM user_settings WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
        if not row:
            cur.execute(
                "INSERT INTO user_settings (user_id) VALUES (%s) RETURNING *",
                (user_id,)
            )
            row = cur.fetchone()
        return row


@with_user
async def reminder(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /reminder          — status
    /reminder on       — enable reminder (21:00 WIB)
    /reminder off      — disable
    /reminder 20:30    — set custom time
    """
    settings = get_user_settings(user_id)

    if not context.args:
        status = "aktif ✅" if settings["reminder_enabled"] else "nonaktif ❌"
        msg = (
            f"⏰ *REMINDER*\n\n"
            f"Status: {status}\n"
            f"Jam: {settings['reminder_time']} WIB\n\n"
            f"`/reminder on` — aktifkan\n"
            f"`/reminder off` — nonaktifkan\n"
            f"`/reminder 20:30` — ubah jam"
        )
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    arg = context.args[0].lower()

    if arg == "on":
        with db_cursor() as cur:
            cur.execute(
                "UPDATE user_settings SET reminder_enabled=TRUE WHERE user_id=%s",
                (user_id,)
            )
        await update.message.reply_text(
            f"✅ Reminder diaktifkan!\n⏰ Setiap hari jam {settings['reminder_time']} WIB"
        )
        return

    if arg == "off":
        with db_cursor() as cur:
            cur.execute(
                "UPDATE user_settings SET reminder_enabled=FALSE WHERE user_id=%s",
                (user_id,)
            )
        await update.message.reply_text("❌ Reminder dinonaktifkan.")
        return

    # Custom time: HH:MM
    if ":" in arg:
        try:
            parts = arg.split(":")
            h, m = int(parts[0]), int(parts[1])
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError
            time_str = f"{h:02d}:{m:02d}"
        except (ValueError, IndexError):
            await update.message.reply_text("❌ Format jam tidak valid. Contoh: `20:30`", parse_mode="Markdown")
            return

        with db_cursor() as cur:
            cur.execute(
                "UPDATE user_settings SET reminder_time=%s, reminder_enabled=TRUE WHERE user_id=%s",
                (time_str, user_id)
            )

        await update.message.reply_text(f"✅ Reminder diset jam {time_str} WIB")
        return

    await update.message.reply_text(
        "❌ Format:\n"
        "`/reminder on` / `off`\n"
        "`/reminder 20:30`",
        parse_mode="Markdown"
    )


async def send_reminders(context):
    """
    Callback for JobQueue — sends daily reminders.
    Checks user_settings for enabled reminders matching current time.
    """
    from datetime import datetime
    import pytz

    wib = pytz.timezone("Asia/Jakarta")
    now = datetime.now(wib)
    current_time = now.strftime("%H:%M")

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT us.user_id, u.chat_id
            FROM user_settings us
            JOIN users u ON u.id = us.user_id
            WHERE us.reminder_enabled = TRUE
              AND us.reminder_time = %s
              AND u.chat_id IS NOT NULL
            """,
            (current_time,)
        )
        rows = cur.fetchall()

    for r in rows:
        try:
            await context.bot.send_message(
                chat_id=r["chat_id"],
                text=(
                    "⏰ *Reminder MoneyBuddy*\n\n"
                    "Sudah catat pengeluaran hari ini?\n\n"
                    "💸 `/beli <jumlah> <desc> <wallet>`\n"
                    "📊 Cek budget: `/budget`"
                ),
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning("Failed to send reminder to chat %s: %s", r["chat_id"], e)


@with_user
async def payday(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /payday       — lihat tanggal gajian
    /payday 26    — set tanggal gajian
    """
    settings = get_user_settings(user_id)

    if not context.args:
        current = settings.get("pay_day", 1)
        await update.message.reply_text(
            f"💰 *Tanggal Gajian: {current}*\n\n"
            f"Budget dihitung per periode gajian.\n"
            f"`/payday <tanggal>` — ubah (1-28)",
            parse_mode="Markdown"
        )
        return

    try:
        day = int(context.args[0])
        if not (1 <= day <= 28):
            raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Tanggal harus 1-28.")
        return

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO user_settings (user_id, pay_day)
            VALUES (%s, %s)
            ON CONFLICT (user_id)
            DO UPDATE SET pay_day = EXCLUDED.pay_day
            """,
            (user_id, day)
        )

    await update.message.reply_text(
        f"✅ Tanggal gajian diset: *{day}*\n"
        f"Budget dihitung per periode tanggal {day}.",
        parse_mode="Markdown"
    )

