from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.time import format_wib


@with_user
async def undo(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    with db_cursor(commit=False) as cur:
        # Ambil transaksi terakhir (cash + investasi)
        cur.execute(
            """
            SELECT * FROM (
                SELECT
                    'CASH' AS source,
                    id,
                    flow_type AS type,
                    amount_idr::text AS amount,
                    wallet AS unit,
                    description,
                    created_at
                FROM cash_flows
                WHERE user_id=%s

                UNION ALL

                SELECT
                    'INVEST' AS source,
                    id,
                    asset_class || ' ' || side AS type,
                    price::text AS amount,
                    currency AS unit,
                    COALESCE(symbol, asset_class) AS description,
                    created_at
                FROM investment_transactions
                WHERE user_id=%s
            ) t
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (user_id, user_id)
        )
        tx = cur.fetchone()

    if not tx:
        await update.message.reply_text("📭 Tidak ada transaksi untuk di-undo.")
        return

    if tx["source"] == "CASH":
        emoji = "💸" if tx["type"] == "EXPENSE" else "💰"
    else:
        emoji = "🪙"

    # Inline keyboard for confirmation
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Undo", callback_data=f"del_{tx['source']}_{tx['id']}"),
            InlineKeyboardButton("❌ Batal", callback_data="del_cancel"),
        ]
    ])

    await update.message.reply_text(
        "⚠️ *Undo Transaksi Terakhir*\n\n"
        f"{emoji} {tx['description']}\n"
        f"{tx['amount']} {tx['unit']}\n"
        f"{format_wib(tx['created_at'])}",
        parse_mode="Markdown",
        reply_markup=keyboard
    )
