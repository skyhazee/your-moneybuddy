from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.services.price_service import get_usd_idr
from app.utils.decorators import with_user
from app.utils.wallet import resolve_wallet


async def _convert_to_idr(amount: float, currency: str) -> int:
    if currency == "IDR":
        return int(amount)
    if currency == "USD":
        usd_idr = await get_usd_idr()
        return int(amount * float(usd_idr))
    raise ValueError(f"Currency {currency} belum didukung")


async def _original_for_destination(amount_idr: int, amount: float, src_currency: str, dst_currency: str):
    if dst_currency == "IDR":
        return None, None
    if dst_currency == src_currency:
        return dst_currency, amount
    if dst_currency == "USD":
        usd_idr = await get_usd_idr()
        return "USD", amount_idr / float(usd_idr)
    raise ValueError(f"Currency {dst_currency} belum didukung")


@with_user
async def transfer(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) != 3:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/transfer <dari> <ke> <jumlah>`\n\n"
            "Jumlah dibaca dalam currency dompet asal.\n\n"
            "Contoh:\n"
            "`/transfer bca cash 50000`\n"
            "`/transfer redotpay bca 10` untuk 10 USD jika redotpay wallet USD",
            parse_mode="Markdown",
        )
        return

    src_name = context.args[0].lower()
    dst_name = context.args[1].lower()

    try:
        amount_raw = float(context.args[2])
    except ValueError:
        await update.message.reply_text("❌ Jumlah harus angka.")
        return

    if src_name == dst_name:
        await update.message.reply_text("❌ Dompet asal dan tujuan tidak boleh sama.")
        return

    src = resolve_wallet(user_id, src_name)
    if not src:
        await update.message.reply_text(
            f"❌ Dompet `{src_name}` tidak ditemukan.\nCek: /wallets",
            parse_mode="Markdown",
        )
        return

    dst = resolve_wallet(user_id, dst_name)
    if not dst:
        await update.message.reply_text(
            f"❌ Dompet `{dst_name}` tidak ditemukan.\nCek: /wallets",
            parse_mode="Markdown",
        )
        return

    src_currency = src.get("currency", "IDR").upper()
    dst_currency = dst.get("currency", "IDR").upper()

    try:
        amount_idr = await _convert_to_idr(amount_raw, src_currency)
        src_original_currency = src_currency if src_currency != "IDR" else None
        src_original_amount = amount_raw if src_currency != "IDR" else None
        dst_original_currency, dst_original_amount = await _original_for_destination(
            amount_idr, amount_raw, src_currency, dst_currency
        )
    except ValueError as exc:
        await update.message.reply_text(f"❌ {exc}")
        return

    with db_cursor() as cur:
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN flow_type='INCOME' THEN amount_idr
                    WHEN flow_type='EXPENSE' THEN -amount_idr
                END
            ),0) saldo
            FROM cash_flows
            WHERE user_id=%s AND LOWER(wallet)=LOWER(%s)
            """,
            (user_id, src["name"]),
        )

        saldo = cur.fetchone()["saldo"]

        if saldo < amount_idr:
            await update.message.reply_text(
                f"⚠️ *Saldo {src['display_name']} tidak cukup*\n\n"
                f"Sisa: {saldo:,} IDR\n"
                f"Transfer: {amount_idr:,} IDR",
                parse_mode="Markdown",
            )
            return

        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,'EXPENSE',%s,'transfer','internal','transfer',%s,%s,%s)
            """,
            (user_id, amount_idr, src["name"], src_original_currency, src_original_amount),
        )

        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,'INCOME',%s,'transfer','internal','transfer',%s,%s,%s)
            """,
            (user_id, amount_idr, dst["name"], dst_original_currency, dst_original_amount),
        )

    original_line = ""
    if src_currency != "IDR":
        original_line = f"Original: {amount_raw:g} {src_currency}\n"

    await update.message.reply_text(
        f"🔄 *TRANSFER BERHASIL*\n\n"
        f"Dari   : {src['emoji']} {src['display_name']} ({src_currency})\n"
        f"Ke     : {dst['emoji']} {dst['display_name']} ({dst_currency})\n"
        f"Jumlah : {amount_idr:,} IDR\n"
        f"{original_line}",
        parse_mode="Markdown",
    )
