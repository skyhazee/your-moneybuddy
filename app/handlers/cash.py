from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.services.price_service import get_usd_idr
from app.utils.budget_utils import get_budget_notification
from app.utils.category import detect_category
from app.utils.decorators import with_user
from app.utils.wallet import resolve_wallet, get_default_wallet


SUPPORTED_INPUT_CURRENCIES = {"IDR", "USD"}


async def _normalize_amount(amount_raw: float, wallet: dict, explicit_currency: str | None):
    """
    Store all cash_flows in IDR, while preserving original amount/currency for
    non-IDR wallets. If no explicit currency is provided, the wallet currency
    decides how to interpret the typed amount.
    """
    wallet_currency = wallet.get("currency", "IDR").upper()
    currency = (explicit_currency or wallet_currency or "IDR").upper()

    if currency not in SUPPORTED_INPUT_CURRENCIES:
        return None, None, None, f"Currency {currency} belum didukung. Saat ini baru support: IDR dan USD."

    if currency == "IDR":
        return int(amount_raw), None, None, None

    usd_idr = await get_usd_idr()
    amount_idr = int(amount_raw * float(usd_idr))
    return amount_idr, currency, amount_raw, None


def _pop_explicit_currency(args: list[str]) -> str | None:
    if args and args[-1].upper() in SUPPORTED_INPUT_CURRENCIES:
        return args.pop().upper()
    return None


def _original_line(original_amount, original_currency) -> str:
    if not original_currency:
        return ""
    return f"Original : {original_amount:g} {original_currency}\n"


# ======================
# GAJI
# ======================
@with_user
async def gaji(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/gaji <jumlah> [wallet]`\n\n"
            "Contoh:\n"
            "`/gaji 5000000`\n"
            "`/gaji 5000000 bca`\n"
            "`/gaji 100 redotpay` untuk wallet USD",
            parse_mode="Markdown",
        )
        return

    args = list(context.args)
    explicit_currency = _pop_explicit_currency(args)

    try:
        amount_raw = float(args[0])
    except ValueError:
        await update.message.reply_text("❌ Jumlah tidak valid")
        return

    if len(args) >= 2:
        wallet_name = args[1].lower()
        wallet = resolve_wallet(user_id, wallet_name)
        if not wallet:
            await update.message.reply_text(
                f"❌ Dompet `{wallet_name}` tidak ditemukan.\n"
                "Cek dompetmu: /wallets",
                parse_mode="Markdown",
            )
            return
    else:
        wallet = get_default_wallet(user_id)
        if not wallet:
            await update.message.reply_text(
                "❌ Belum ada default wallet.\n"
                "Set dulu: `/defaultwallet <nama>`",
                parse_mode="Markdown",
            )
            return

    amount, original_currency, original_amount, error = await _normalize_amount(
        amount_raw, wallet, explicit_currency
    )
    if error:
        await update.message.reply_text(f"❌ {error}")
        return

    wallet_name = wallet["name"]
    emoji = wallet["emoji"]

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,'INCOME',%s,'gaji',%s,'gaji',%s,%s,%s)
            """,
            (user_id, amount, wallet_name, wallet_name, original_currency, original_amount),
        )

    await update.message.reply_text(
        f"💰 *Gaji tercatat*\n\n"
        f"Jumlah   : {amount:,} IDR\n"
        f"{_original_line(original_amount, original_currency)}"
        f"Dompet   : {emoji} {wallet['display_name']} ({wallet.get('currency', 'IDR')})\n"
        f"Kategori : gaji",
        parse_mode="Markdown",
    )


# ======================
# PEMASUKAN LAIN
# ======================
@with_user
async def pemasukan(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 3:
        await update.message.reply_text(
            "❌ Format:\n"
            "/pemasukan <jumlah> <keterangan> <wallet> [kategori]\n\n"
            "Contoh:\n"
            "`/pemasukan 500000 freelance desain sinarmas`\n"
            "`/pemasukan 100000 bonus bca bonus`\n"
            "`/pemasukan 100 freelance redotpay` jika redotpay wallet USD",
            parse_mode="Markdown",
        )
        return

    args = list(context.args)
    explicit_currency = _pop_explicit_currency(args)

    try:
        amount_raw = float(args[0])
    except ValueError:
        await update.message.reply_text("❌ Jumlah tidak valid")
        return

    remaining_args = args[1:]

    wallet = None
    wallet_idx = None
    for i in range(len(remaining_args) - 1, -1, -1):
        w = resolve_wallet(user_id, remaining_args[i])
        if w:
            wallet = w
            wallet_idx = i
            break

    if not wallet:
        await update.message.reply_text(
            "❌ Wallet tidak ditemukan di perintah.\n"
            "Pastikan ada nama dompet (cek /wallets)\n\n"
            "Contoh: `/pemasukan 500000 freelance sinarmas`",
            parse_mode="Markdown",
        )
        return

    amount, original_currency, original_amount, error = await _normalize_amount(
        amount_raw, wallet, explicit_currency
    )
    if error:
        await update.message.reply_text(f"❌ {error}")
        return

    description = " ".join(remaining_args[:wallet_idx])
    after_wallet = remaining_args[wallet_idx + 1:]
    manual_category = after_wallet[0].lower() if after_wallet else None
    category = manual_category or detect_category(description, is_income=True, user_id=user_id)

    wallet_name = wallet["name"]
    emoji = wallet["emoji"]

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,'INCOME',%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                user_id,
                amount,
                category,
                wallet_name,
                description,
                wallet_name,
                original_currency,
                original_amount,
            ),
        )

    msg = (
        f"💰 *Pemasukan tercatat*\n\n"
        f"Jumlah   : {amount:,} IDR\n"
        f"{_original_line(original_amount, original_currency)}"
        f"Dompet   : {emoji} {wallet['display_name']} ({wallet.get('currency', 'IDR')})\n"
        f"Kategori : {category}"
    )

    await update.message.reply_text(msg, parse_mode="Markdown")


# ======================
# PENGELUARAN / BELI
# ======================
@with_user
async def beli(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 3:
        await update.message.reply_text(
            "❌ Format:\n"
            "/beli <jumlah> <deskripsi> <wallet> [kategori]\n\n"
            "Contoh:\n"
            "`/beli 20000 nasi padang cash makan`\n"
            "`/beli 50000 skincare sinarmas belanja`\n"
            "`/beli 10 coffee redotpay` jika redotpay wallet USD",
            parse_mode="Markdown",
        )
        return

    args = list(context.args)
    explicit_currency = _pop_explicit_currency(args)

    try:
        amount_raw = float(args[0])
    except ValueError:
        await update.message.reply_text("❌ Jumlah tidak valid")
        return

    remaining_args = args[1:]

    wallet = None
    wallet_idx = None
    for i in range(len(remaining_args) - 1, -1, -1):
        w = resolve_wallet(user_id, remaining_args[i])
        if w:
            wallet = w
            wallet_idx = i
            break

    if not wallet:
        await update.message.reply_text(
            "❌ Wallet tidak ditemukan di perintah.\n"
            "Pastikan ada nama dompet (cek /wallets)\n\n"
            "Contoh: `/beli 20000 makan siang cash`",
            parse_mode="Markdown",
        )
        return

    amount, original_currency, original_amount, error = await _normalize_amount(
        amount_raw, wallet, explicit_currency
    )
    if error:
        await update.message.reply_text(f"❌ {error}")
        return

    description = " ".join(remaining_args[:wallet_idx])
    after_wallet = remaining_args[wallet_idx + 1:]
    manual_category = after_wallet[0].lower() if after_wallet else None
    category = manual_category or detect_category(description, user_id=user_id)

    wallet_name = wallet["name"]
    emoji = wallet["emoji"]
    is_credit = wallet.get("is_credit", False)

    with db_cursor() as cur:
        if not is_credit:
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
                (user_id, wallet_name),
            )

            saldo = cur.fetchone()["saldo"]

            if saldo < amount:
                await update.message.reply_text(
                    f"⚠️ *Saldo {wallet['display_name']} tidak cukup*\n\n"
                    f"Sisa {emoji} {wallet['display_name']}: {saldo:,} IDR",
                    parse_mode="Markdown",
                )
                return

        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s,'EXPENSE',%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                user_id,
                amount,
                category,
                wallet_name,
                description,
                wallet_name,
                original_currency,
                original_amount,
            ),
        )

    msg = (
        f"💸 *Pengeluaran tercatat*\n\n"
        f"Jumlah   : {amount:,} IDR\n"
        f"{_original_line(original_amount, original_currency)}"
    )

    if is_credit:
        msg += f"💳 CC     : {emoji} {wallet['display_name']}\n"
        cc_limit = wallet.get("credit_limit", 0)
        if cc_limit > 0:
            from app.utils.credit_card import get_cc_balance

            cc_bal = get_cc_balance(user_id, wallet_name)
            outstanding = abs(cc_bal) if cc_bal < 0 else 0
            pct = (outstanding / cc_limit) * 100
            msg += f"📊 Limit  : {outstanding:,} / {cc_limit:,} IDR ({pct:.0f}%)\n"
            if pct >= 80:
                msg += "⚠️ Mendekati limit!\n"
    else:
        msg += f"Dompet   : {emoji} {wallet['display_name']} ({wallet.get('currency', 'IDR')})\n"

    msg += f"Kategori : {category}"

    budget_notif = get_budget_notification(user_id, category)
    if budget_notif:
        msg += f"\n{budget_notif}"

    await update.message.reply_text(msg, parse_mode="Markdown")
