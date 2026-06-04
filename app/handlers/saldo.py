from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.wallet import get_user_wallets


@with_user
async def saldo(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    wallet_list = get_user_wallets(user_id)

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT LOWER(wallet) AS wallet,
                   flow_type,
                   amount_idr,
                   original_currency,
                   original_amount
            FROM cash_flows
            WHERE user_id=%s
            """,
            (user_id,),
        )
        rows = cur.fetchall()

    balances = {}
    original_balances = {}

    for r in rows:
        wallet = r["wallet"]
        sign = 1 if r["flow_type"] == "INCOME" else -1
        balances[wallet] = balances.get(wallet, 0) + sign * r["amount_idr"]

        original_currency = r.get("original_currency")
        original_amount = r.get("original_amount")
        if original_currency and original_amount is not None:
            key = (wallet, original_currency.upper())
            original_balances[key] = original_balances.get(key, 0) + sign * original_amount

    total = 0
    lines = []
    for w in wallet_list:
        wallet_name = w["name"].lower()
        currency = w.get("currency", "IDR")
        idr_balance = balances.get(wallet_name, 0)
        total += idr_balance
        default_tag = " ⭐" if w["is_default"] else ""

        if currency == "IDR":
            lines.append(f"{w['emoji']} {w['display_name']}{default_tag} : {idr_balance:,} IDR")
            continue

        original_balance = original_balances.get((wallet_name, currency), 0)
        lines.append(
            f"{w['emoji']} {w['display_name']}{default_tag} : "
            f"{original_balance:g} {currency} (~{idr_balance:,} IDR)"
        )

    msg = "💼 *SALDO DOMPET*\n\n"
    msg += "\n".join(lines) if lines else "Belum ada dompet."
    msg += f"\n\n━━━━━━━━━━━━━━\n💰 *Total* : {total:,} IDR"

    await update.message.reply_text(msg, parse_mode="Markdown")
