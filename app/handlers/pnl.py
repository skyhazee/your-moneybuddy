from telegram import Update
from telegram.ext import ContextTypes
from decimal import Decimal

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.services.price_service import get_price, get_usd_idr, SOURCE_EMOJI


@with_user
async def pnl(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """/pnl — Crypto Profit & Loss"""

    usd_idr = await get_usd_idr()

    with db_cursor(commit=False) as cur:
        # =========================
        # AMBIL POSISI + NOTE (cg)
        # =========================
        cur.execute(
            """
            SELECT
              symbol,
              MAX(note) AS note,
              location,
              SUM(
                CASE WHEN side='BUY' THEN quantity ELSE -quantity END
              ) AS qty,
              SUM(
                CASE WHEN side='BUY'
                  THEN quantity * price
                  ELSE -quantity * price
                END
              ) AS cost
            FROM investment_transactions
            WHERE user_id=%s AND asset_class='CRYPTO'
            GROUP BY symbol, location
            HAVING SUM(
              CASE WHEN side='BUY' THEN quantity ELSE -quantity END
            ) > 0
            """,
            (user_id,)
        )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text("📉 Belum ada posisi crypto")
        return

    total_value = Decimal("0")
    total_cost = Decimal("0")

    msg = "📈 *CRYPTO PnL*\n\n"

    # =========================
    # HITUNG PNL
    # =========================
    for r in rows:
        symbol = r["symbol"]
        note = r["note"]
        location = r["location"]
        qty = Decimal(r["qty"])
        cost = Decimal(r["cost"] or 0)

        cg_id = note[3:] if note and note.startswith("cg:") else None
        price_usd, source = await get_price(symbol, cg_id)
        src_emoji = SOURCE_EMOJI.get(source, "")

        if price_usd is None:
            msg += f"• {symbol}: no price\n"
            continue

        price_dec = Decimal(str(price_usd))

        value = qty * price_dec
        pnl_usd = value - cost
        pnl_idr = pnl_usd * usd_idr

        # PnL percentage
        pnl_pct = (pnl_usd / cost * 100) if cost > 0 else Decimal("0")

        total_value += value
        total_cost += cost

        sign = "🟢" if pnl_usd >= 0 else "🔴"

        # label with optional location
        label = symbol
        if location:
            label += f" ({location})"

        msg += (
            f"{sign} {label} {src_emoji}\n"
            f"Qty   : {qty}\n"
            f"Value : ${value:,.2f}\n"
            f"PnL   : ${pnl_usd:,.2f} ({pnl_pct:+.1f}%)\n"
            f"PnL   : {pnl_idr:,.0f} IDR\n\n"
        )

    total_pnl = total_value - total_cost
    total_pnl_idr = total_pnl * usd_idr
    total_pct = (total_pnl / total_cost * 100) if total_cost > 0 else Decimal("0")

    msg += (
        "━━━━━━━━━━━━━━\n"
        f"*Total PnL*: ${total_pnl:,.2f} ({total_pct:+.1f}%)\n"
        f"*Total PnL IDR*: {total_pnl_idr:,.0f} IDR\n\n"
        f"ℹ️ Kurs USD/IDR: {usd_idr:,.0f}"
    )

    await update.message.reply_text(msg, parse_mode="Markdown")
