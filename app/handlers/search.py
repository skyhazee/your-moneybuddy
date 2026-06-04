from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.time import format_wib


@with_user
async def cari(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /cari <keyword>
    /cari <keyword> <YYYY-MM>
    """
    if not context.args:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/cari <keyword>`\n"
            "`/cari <keyword> <YYYY-MM>`\n\n"
            "Contoh:\n"
            "`/cari grab`\n"
            "`/cari makan 2025-12`",
            parse_mode="Markdown"
        )
        return

    keyword = context.args[0].lower()
    month_filter = None

    if len(context.args) > 1:
        month_filter = context.args[1]  # YYYY-MM

    with db_cursor(commit=False) as cur:
        if month_filter:
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, wallet, category,
                       description, created_at
                FROM cash_flows
                WHERE user_id=%s
                  AND LOWER(description) LIKE %s
                  AND to_char(created_at, 'YYYY-MM') = %s
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (user_id, f"%{keyword}%", month_filter)
            )
        else:
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, wallet, category,
                       description, created_at
                FROM cash_flows
                WHERE user_id=%s
                  AND LOWER(description) LIKE %s
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (user_id, f"%{keyword}%")
            )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text(f"📭 Tidak ada hasil untuk `{keyword}`", parse_mode="Markdown")
        return

    total = sum(r["amount_idr"] for r in rows)
    msg = f"🔍 *Hasil pencarian: {keyword}*\n"
    if month_filter:
        msg += f"📅 {month_filter}\n"
    msg += f"📊 {len(rows)} transaksi, total: {total:,} IDR\n\n"

    for r in rows:
        emoji = "💸" if r["flow_type"] == "EXPENSE" else "💰"
        msg += (
            f"#{r['id']} {emoji} {r['description']}\n"
            f"    {r['amount_idr']:,} IDR • {r['wallet']} • {r['category']}\n"
            f"    {format_wib(r['created_at'])}\n\n"
        )

    await update.message.reply_text(msg, parse_mode="Markdown")


@with_user
async def filter_tx(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /filter <kategori>
    /filter <kategori> <wallet>
    """
    if not context.args:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/filter <kategori>`\n"
            "`/filter <kategori> <wallet>`\n\n"
            "Contoh:\n"
            "`/filter makan`\n"
            "`/filter transport cash`",
            parse_mode="Markdown"
        )
        return

    category = context.args[0].lower()
    wallet = context.args[1].lower() if len(context.args) > 1 else None

    with db_cursor(commit=False) as cur:
        if wallet:
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, wallet, category,
                       description, created_at
                FROM cash_flows
                WHERE user_id=%s AND LOWER(category)=%s AND LOWER(wallet)=%s
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (user_id, category, wallet)
            )
        else:
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, wallet, category,
                       description, created_at
                FROM cash_flows
                WHERE user_id=%s AND LOWER(category)=%s
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (user_id, category)
            )
        rows = cur.fetchall()

    if not rows:
        label = f"{category}"
        if wallet:
            label += f" ({wallet})"
        await update.message.reply_text(f"📭 Tidak ada transaksi `{label}`", parse_mode="Markdown")
        return

    total = sum(r["amount_idr"] for r in rows)
    label = category.capitalize()
    if wallet:
        label += f" ({wallet})"

    msg = (
        f"📂 *Filter: {label}*\n"
        f"📊 {len(rows)} transaksi, total: {total:,} IDR\n\n"
    )

    for r in rows:
        emoji = "💸" if r["flow_type"] == "EXPENSE" else "💰"
        msg += (
            f"#{r['id']} {emoji} {r['description']}\n"
            f"    {r['amount_idr']:,} IDR • {r['wallet']}\n"
            f"    {format_wib(r['created_at'])}\n\n"
        )

    await update.message.reply_text(msg, parse_mode="Markdown")
