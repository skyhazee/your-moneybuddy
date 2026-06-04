from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.handlers.cash import _normalize_amount
from app.utils.decorators import with_user
from app.utils.wallet import resolve_wallet

@with_user
async def adjust(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Format:\n"
            "/adjust <wallet> <saldo_aktual>\n\n"
            "Contoh:\n"
            "`/adjust bca 450000`\n"
            "`/adjust redotpay 12.5`",
            parse_mode="Markdown",
        )
        return

    wallet_name = context.args[0].lower()
    try:
        target_raw = float(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ Saldo aktual tidak valid.")
        return

    wallet = resolve_wallet(user_id, wallet_name)
    if not wallet:
        await update.message.reply_text(
            f"❌ Dompet `{wallet_name}` tidak ditemukan.\n"
            "Cek dompetmu: /wallets",
            parse_mode="Markdown",
        )
        return

    currency = wallet.get("currency", "IDR").upper()
    is_credit = wallet.get("is_credit", False)

    if is_credit:
        await update.message.reply_text("❌ Command /adjust belum mendukung Credit Card.")
        return

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT 
                COALESCE(SUM(CASE WHEN flow_type='INCOME' THEN amount_idr WHEN flow_type='EXPENSE' THEN -amount_idr END), 0) AS current_idr,
                COALESCE(SUM(CASE WHEN flow_type='INCOME' THEN original_amount WHEN flow_type='EXPENSE' THEN -original_amount END), 0) AS current_orig
            FROM cash_flows
            WHERE user_id=%s AND LOWER(wallet)=LOWER(%s)
            """,
            (user_id, wallet["name"])
        )
        row = cur.fetchone()
        current_idr = float(row["current_idr"]) if row["current_idr"] is not None else 0.0
        current_orig = float(row["current_orig"]) if row["current_orig"] is not None else 0.0

    if currency == "IDR":
        current_display = current_idr
        diff = target_raw - current_idr
    else:
        current_display = current_orig
        diff = target_raw - current_orig

    if abs(diff) < 0.001:  # Handling float precision issues
        await update.message.reply_text("✅ Saldo aktual sudah sama dengan saldo sistem.")
        return

    # Calculate equivalent diff in IDR and original currency
    diff_idr, original_currency, diff_orig, error = await _normalize_amount(
        abs(diff), wallet, explicit_currency=None
    )
    if error:
        await update.message.reply_text(f"❌ {error}")
        return

    flow_type = "INCOME" if diff > 0 else "EXPENSE"
    category = "penyesuaian"
    description = f"Penyesuaian saldo (Sistem: {current_display:g}, Aktual: {target_raw:g})"

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                user_id,
                flow_type,
                diff_idr,
                category,
                wallet["name"],
                description,
                wallet["name"],
                original_currency,
                diff_orig,
            ),
        )

    action_str = "Pemasukan" if flow_type == "INCOME" else "Pengeluaran"
    msg = (
        f"⚖️ *Penyesuaian Saldo Berhasil*\n\n"
        f"Dompet   : {wallet['emoji']} {wallet['display_name']} ({currency})\n"
        f"Sistem   : {current_display:g}\n"
        f"Aktual   : {target_raw:g}\n"
        f"Selisih  : {diff:g}\n\n"
        f"✅ Transaksi *{action_str}* otomatis ditambahkan."
    )

    await update.message.reply_text(msg, parse_mode="Markdown")
