from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.handlers.menu import MAIN_KEYBOARD
from app.utils.decorators import with_user


@with_user
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    chat_id = update.effective_chat.id

    with db_cursor() as cur:
        cur.execute(
            "UPDATE users SET chat_id=%s WHERE id=%s",
            (chat_id, user_id),
        )

    await update.message.reply_text(
        "👋 Halo! Aku *MoneyBuddy v3* 💰\n\n"
        "Aku siap bantu catat keuangan kamu.\n\n"
        "✨ *Fitur utama:*\n"
        "• Cashflow, saldo awal, transfer, dan multi-wallet\n"
        "• Credit card: hutang/tagihan, limit, dan pembayaran\n"
        "• Budget, goals, recurring, reminder\n"
        "• Statistik, chart, portofolio, PnL, export, backup\n"
        "• Conversation mode untuk input natural\n\n"
        "Gunakan tombol menu di bawah. Banyak aksi bisa dipakai tanpa ingat command.",
        parse_mode="Markdown",
        reply_markup=MAIN_KEYBOARD,
    )
