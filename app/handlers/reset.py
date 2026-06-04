from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user


@with_user
async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    # STEP 1: Show warning with inline keyboard
    if not context.args:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⚠️ Ya, Reset", callback_data=f"reset_confirm_{user_id}"),
                InlineKeyboardButton("❌ Batal", callback_data="reset_cancel"),
            ]
        ])

        await update.message.reply_text(
            "⚠️ *PERINGATAN RESET DATA*\n\n"
            "Ini akan *MENGHAPUS SEMUA*:\n"
            "• pemasukan\n"
            "• pengeluaran\n"
            "• investasi (crypto, obligasi, pasar uang)\n"
            "• budgets, allocation, goals, recurring, cicilan CC\n"
            "• net worth history\n\n"
            "📌 Data *TIDAK BISA DIKEMBALIKAN*.\n\n"
            "Lakukan /backup terlebih dahulu!",
            parse_mode="Markdown",
            reply_markup=keyboard
        )
        return

    # Fallback text confirm
    if context.args[0].lower() != "confirm":
        await update.message.reply_text(
            "❌ Reset dibatalkan.\n\n"
            "Jika ingin reset, gunakan:\n"
            "`/reset confirm`",
            parse_mode="Markdown"
        )
        return

    # EXECUTE RESET
    _do_reset(user_id)

    await update.message.reply_text(
        "✅ *RESET BERHASIL*\n\n"
        "Semua transaksi kamu sudah dihapus.\n"
        "MoneyBuddy siap dipakai dari awal 🚀",
        parse_mode="Markdown"
    )


def _do_reset(user_id: int):
    """Execute the actual reset."""
    with db_cursor() as cur:
        cur.execute("DELETE FROM cash_flows WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM investment_transactions WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM budgets WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM cc_installments WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM allocation_items WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM allocation_settings WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM goals WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM recurring_transactions WHERE user_id = %s", (user_id,))
        cur.execute("DELETE FROM networth_snapshots WHERE user_id = %s", (user_id,))


async def handle_reset_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard callbacks for reset confirmation."""
    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "reset_cancel":
        await query.edit_message_text("❌ Reset dibatalkan.")
        return

    if data.startswith("reset_confirm_"):
        user_id = int(data.split("_")[-1])
        _do_reset(user_id)
        await query.edit_message_text(
            "✅ *RESET BERHASIL*\n\n"
            "Semua transaksi kamu sudah dihapus.\n"
            "MoneyBuddy siap dipakai dari awal 🚀",
            parse_mode="Markdown"
        )
