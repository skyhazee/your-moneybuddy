import logging
from decimal import Decimal

from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.services.networth_service import calculate_networth, save_networth_snapshot
from app.utils.decorators import with_user

logger = logging.getLogger(__name__)


def _fmt_idr(value) -> str:
    value = Decimal(str(value or 0))
    if value < 0:
        return f"-{abs(value):,.0f} IDR"
    return f"{value:,.0f} IDR"


def _fmt_delta(value) -> str:
    value = Decimal(str(value or 0))
    sign = "+" if value >= 0 else "-"
    return f"{sign}{abs(value):,.0f} IDR"


def _usage() -> str:
    return (
        "📈 *NET WORTH*\n\n"
        "`/networth` — snapshot hari ini + ringkasan\n"
        "`/networth history` — histori 10 snapshot terakhir\n"
        "`/networth history 20` — histori lebih panjang"
    )


@with_user
async def networth(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    action = context.args[0].lower() if context.args else "snap"

    if action in {"history", "hist"}:
        limit = 10
        if len(context.args) > 1:
            try:
                limit = max(3, min(30, int(context.args[1])))
            except ValueError:
                pass
        await _show_history(update, user_id, limit)
        return

    if action in {"snap", "snapshot", "now"}:
        await _save_and_show_snapshot(update, user_id)
        return

    await update.message.reply_text(_usage(), parse_mode="Markdown")


async def _save_and_show_snapshot(update: Update, user_id: int):
    data = await calculate_networth(user_id)
    save_networth_snapshot(user_id, data)

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT snapshot_date, net_worth
            FROM networth_snapshots
            WHERE user_id=%s AND snapshot_date < %s
            ORDER BY snapshot_date DESC
            LIMIT 1
            """,
            (user_id, data["snapshot_date"]),
        )
        prev = cur.fetchone()

    msg = "📈 *NET WORTH SNAPSHOT*\n\n"
    msg += f"📅 Tanggal: {data['snapshot_date']}\n"
    msg += f"💼 Dompet: {_fmt_idr(data['wallet_total'])}\n"
    msg += f"🏦 Obligasi: {_fmt_idr(data['obligasi_total'])}\n"
    msg += f"💧 Pasar uang: {_fmt_idr(data['pasar_uang_total'])}\n"
    msg += f"🪙 Crypto manual: {_fmt_idr(data['crypto_total'])}\n"
    msg += f"🏦 Exchange: {_fmt_idr(data['exchange_total'])}\n"
    msg += f"💳 Utang CC: {_fmt_idr(-data['liabilities_total'])}\n\n"
    msg += f"📊 Aset: *{_fmt_idr(data['assets_total'])}*\n"
    msg += f"🔢 Net worth: *{_fmt_idr(data['net_worth'])}*\n"

    if prev:
        delta = Decimal(data["net_worth"]) - Decimal(prev["net_worth"])
        msg += f"📉 vs {prev['snapshot_date']}: *{_fmt_delta(delta)}*\n"

    msg += "\nHistori: `/networth history`"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def _show_history(update: Update, user_id: int, limit: int):
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT snapshot_date, assets_total, liabilities_total, net_worth
            FROM networth_snapshots
            WHERE user_id=%s
            ORDER BY snapshot_date DESC
            LIMIT %s
            """,
            (user_id, limit),
        )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text(
            "📭 Belum ada histori net worth.\n\nKetik `/networth` untuk membuat snapshot pertama.",
            parse_mode="Markdown",
        )
        return

    msg = "📈 *NET WORTH HISTORY*\n\n"
    for idx, row in enumerate(rows):
        delta_text = ""
        if idx + 1 < len(rows):
            older = rows[idx + 1]
            delta = Decimal(row["net_worth"]) - Decimal(older["net_worth"])
            delta_text = f" ({_fmt_delta(delta)})"
        msg += f"• {row['snapshot_date']}: *{_fmt_idr(row['net_worth'])}*{delta_text}\n"
        msg += f"  Aset {_fmt_idr(row['assets_total'])} · Utang {_fmt_idr(row['liabilities_total'])}\n"

    msg += "\nSnapshot baru: `/networth`"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def snapshot_networth_job(context: ContextTypes.DEFAULT_TYPE):
    with db_cursor(commit=False) as cur:
        cur.execute("SELECT id FROM users")
        users = cur.fetchall()

    for user in users:
        try:
            data = await calculate_networth(user["id"])
            save_networth_snapshot(user["id"], data)
        except Exception as exc:
            logger.warning("Failed to save networth snapshot for user %s: %s", user["id"], exc)
