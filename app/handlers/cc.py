from telegram import Update
from telegram.ext import ContextTypes
from decimal import Decimal

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.wallet import resolve_wallet
from app.utils.credit_card import (
    get_user_credit_cards,
    resolve_credit_card,
    add_credit_card,
    delete_credit_card,
    set_credit_limit,
    get_cc_balance,
)


def _parse_amount(raw: str) -> int:
    value = raw.replace("_", "").replace(",", ".").lower()
    multiplier = Decimal("1")
    if value.endswith("juta"):
        value = value[:-4]
        multiplier = Decimal("1000000")
    elif value.endswith("jt"):
        value = value[:-2]
        multiplier = Decimal("1000000")
    elif value.endswith("rb"):
        value = value[:-2]
        multiplier = Decimal("1000")
    elif value.endswith("k"):
        value = value[:-1]
        multiplier = Decimal("1000")
    return int(Decimal(value) * multiplier)


def _allocate_cc_payment(cur, user_id: int, cc_name: str, amount: int):
    remaining = amount
    cur.execute(
        """
        SELECT id, total_amount, amount_paid, remaining_months
        FROM cc_installments
        WHERE user_id=%s
          AND LOWER(cc_name)=LOWER(%s)
          AND is_active=TRUE
          AND amount_paid < total_amount
        ORDER BY started_at, id
        """,
        (user_id, cc_name),
    )
    for row in cur.fetchall():
        if remaining <= 0:
            break
        unpaid = int(row["total_amount"]) - int(row["amount_paid"])
        paid = min(unpaid, remaining)
        new_paid = int(row["amount_paid"]) + paid
        is_lunas = new_paid >= int(row["total_amount"])
        next_remaining_months = 0 if is_lunas else max(1, int(row["remaining_months"]) - 1)
        cur.execute(
            """
            UPDATE cc_installments
            SET amount_paid=%s,
                remaining_months=%s,
                is_active=%s,
                updated_at=now()
            WHERE id=%s AND user_id=%s
            """,
            (new_paid, next_remaining_months, not is_lunas, row["id"], user_id),
        )
        remaining -= paid


@with_user
async def cc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /cc              — list all credit cards with balances
    /cc <name>       — detail charges on a CC
    """
    if context.args:
        # Detail view for specific CC
        cc_name = context.args[0].lower()
        card = resolve_credit_card(user_id, cc_name)
        if not card:
            await update.message.reply_text(
                f"❌ CC `{cc_name}` tidak ditemukan.\nCek: /cc",
                parse_mode="Markdown"
            )
            return

        balance = get_cc_balance(user_id, cc_name)
        outstanding = abs(balance) if balance < 0 else 0

        msg = f"💳 *CC {card['display_name']}*\n\n"

        if card["credit_limit"] > 0:
            pct = (outstanding / card["credit_limit"]) * 100
            msg += (
                f"📊 Limit     : {card['credit_limit']:,} IDR\n"
                f"💸 Terpakai  : {outstanding:,} IDR ({pct:.1f}%)\n"
                f"✅ Tersisa   : {card['credit_limit'] - outstanding:,} IDR\n\n"
            )
        else:
            msg += f"💸 Outstanding: {outstanding:,} IDR\n\n"

        # Get recent charges (expenses on this CC, excluding cc-payment)
        with db_cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT id, amount_idr, description, category,
                       to_char(created_at, 'DD Mon') AS tgl
                FROM cash_flows
                WHERE user_id=%s
                  AND LOWER(wallet)=LOWER(%s)
                  AND flow_type='EXPENSE'
                  AND COALESCE(category, '') != 'cc-payment'
                ORDER BY created_at DESC
                LIMIT 20
                """,
                (user_id, cc_name)
            )
            charges = cur.fetchall()

            cur.execute(
                """
                SELECT id, description, category, total_amount, tenor_months,
                       remaining_months, monthly_amount, amount_paid, started_at
                FROM cc_installments
                WHERE user_id=%s
                  AND LOWER(cc_name)=LOWER(%s)
                  AND is_active=TRUE
                ORDER BY started_at, id
                """,
                (user_id, cc_name),
            )
            installments = cur.fetchall()

        if installments:
            msg += "🧩 *Cicilan Aktif*\n"
            for item in installments:
                remaining = int(item["total_amount"]) - int(item["amount_paid"])
                remaining_months = max(1, int(item["remaining_months"]))
                next_due = (remaining + remaining_months - 1) // remaining_months
                elapsed_months = int(item["tenor_months"]) - int(item["remaining_months"])
                msg += (
                    f"• #{item['id']} {item['description']}\n"
                    f"  Sisa {remaining:,} / {item['total_amount']:,} IDR\n"
                    f"  {elapsed_months}/{item['tenor_months']} bulan · "
                    f"alokasi berikutnya {next_due:,} IDR\n"
                )
            msg += "\n"

        if charges:
            msg += "🧾 *Tagihan Terakhir*\n"
            for c in charges:
                msg += (
                    f"• {c['description']} — {c['amount_idr']:,} IDR\n"
                    f"  {c['category']} • {c['tgl']}\n"
                )
        else:
            msg += "✨ Tidak ada tagihan"

        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    # List all credit cards
    cards = get_user_credit_cards(user_id)

    if not cards:
        await update.message.reply_text(
            "💳 Belum ada credit card.\n\n"
            "Tambah:\n"
            "`/addcc bri`\n"
            "`/addcc spaylater`",
            parse_mode="Markdown"
        )
        return

    msg = "💳 *CREDIT CARDS*\n\n"
    for card in cards:
        balance = get_cc_balance(user_id, card["name"])
        outstanding = abs(balance) if balance < 0 else 0

        if card["credit_limit"] > 0:
            pct = (outstanding / card["credit_limit"]) * 100
            limit_txt = f" / {card['credit_limit']:,}"
            pct_txt = f" ({pct:.0f}%)"
        else:
            limit_txt = ""
            pct_txt = ""

        status = "🔴" if outstanding > 0 else "🟢"
        msg += (
            f"{status} {card['emoji']} {card['display_name']}\n"
            f"   Tagihan: {outstanding:,}{limit_txt} IDR{pct_txt}\n\n"
        )

    msg += "Detail: `/cc <nama>`"
    await update.message.reply_text(msg, parse_mode="Markdown")


@with_user
async def cicilancc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /cicilancc <cc> <jumlah> <tenor> <deskripsi>
    Records the full CC liability and tracks the installment plan.
    """
    if len(context.args) < 4:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/cicilancc <cc> <jumlah> <tenor> <deskripsi>`\n\n"
            "Contoh:\n"
            "`/cicilancc ccbri 1jt 6 laptop`\n"
            "`/cicilancc spaylater 600rb 3 sepatu`",
            parse_mode="Markdown",
        )
        return

    cc_name = context.args[0].lower()
    card = resolve_credit_card(user_id, cc_name)
    if not card:
        await update.message.reply_text(
            f"❌ CC `{cc_name}` tidak ditemukan.\nCek: /cc",
            parse_mode="Markdown",
        )
        return

    try:
        amount = _parse_amount(context.args[1])
        tenor = int(context.args[2])
    except Exception:
        await update.message.reply_text("❌ Jumlah atau tenor tidak valid.")
        return

    if amount <= 0 or tenor <= 0:
        await update.message.reply_text("❌ Jumlah dan tenor harus lebih dari 0.")
        return

    description = " ".join(context.args[3:])
    monthly = (amount + tenor - 1) // tenor

    if card["credit_limit"] and card["credit_limit"] > 0:
        outstanding = abs(get_cc_balance(user_id, cc_name))
        if outstanding + amount > card["credit_limit"]:
            await update.message.reply_text(
                f"⚠️ *Limit CC tidak cukup*\n\n"
                f"Terpakai sekarang: {outstanding:,} IDR\n"
                f"Transaksi cicilan: {amount:,} IDR\n"
                f"Limit: {card['credit_limit']:,} IDR",
                parse_mode="Markdown",
            )
            return

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet)
            VALUES (%s, 'EXPENSE', %s, 'cicilan', 'cc-installment', %s, %s)
            RETURNING id
            """,
            (user_id, amount, description, cc_name),
        )
        cash_flow_id = cur.fetchone()["id"]

        cur.execute(
            """
            INSERT INTO cc_installments
            (user_id, cc_name, cash_flow_id, description, category,
             total_amount, tenor_months, remaining_months, monthly_amount)
            VALUES (%s, %s, %s, %s, 'cicilan', %s, %s, %s, %s)
            RETURNING id
            """,
            (user_id, cc_name, cash_flow_id, description, amount, tenor, tenor, monthly),
        )
        installment_id = cur.fetchone()["id"]

    await update.message.reply_text(
        f"✅ *CICILAN CC TERCATAT*\n\n"
        f"💳 CC       : {card['emoji']} {card['display_name']}\n"
        f"🧾 Item     : {description}\n"
        f"💰 Total    : {amount:,} IDR\n"
        f"📆 Tenor    : {tenor} bulan\n"
        f"📌 Estimasi : {monthly:,} IDR/bulan\n\n"
        f"ID cicilan: #{installment_id}\n"
        f"Bayar parsial/lunas tetap pakai:\n"
        f"`/bayarcc {cc_name} <wallet> [jumlah]`\n"
        f"Detail cicilan: `/cc {cc_name}`",
        parse_mode="Markdown",
    )


@with_user
async def addcc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """/addcc <name> [emoji]"""
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/addcc <nama>`\n\n"
            "Contoh:\n"
            "`/addcc bri`\n"
            "`/addcc spaylater 🛒`",
            parse_mode="Markdown"
        )
        return

    name = context.args[0].lower()
    emoji = context.args[1] if len(context.args) > 1 else "💳"

    success = add_credit_card(user_id, name, emoji=emoji)

    if success:
        await update.message.reply_text(
            f"✅ Credit card `{name}` berhasil ditambahkan!\n\n"
            f"Set limit: `/limitcc {name} 15000000`",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(
            f"❌ Credit card `{name}` sudah ada.",
            parse_mode="Markdown"
        )


@with_user
async def delcc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """/delcc <name>"""
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/delcc <nama>`\n\n"
            "Contoh: `/delcc bri`",
            parse_mode="Markdown"
        )
        return

    name = context.args[0].lower()
    result = delete_credit_card(user_id, name)

    messages = {
        "ok": f"✅ Credit card `{name}` berhasil dihapus.",
        "not_found": f"❌ Credit card `{name}` tidak ditemukan.",
        "has_balance": f"❌ CC `{name}` masih ada tagihan.\nLunasi dulu via /bayarcc.",
    }

    await update.message.reply_text(
        messages.get(result, "❌ Error."),
        parse_mode="Markdown"
    )


@with_user
async def limitcc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """/limitcc <name> <amount>"""
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Format: `/limitcc <nama> <jumlah>`\n\n"
            "Contoh: `/limitcc bri 15000000`",
            parse_mode="Markdown"
        )
        return

    name = context.args[0].lower()
    try:
        amount = int(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ Jumlah tidak valid.")
        return

    card = resolve_credit_card(user_id, name)
    if not card:
        await update.message.reply_text(
            f"❌ CC `{name}` tidak ditemukan.\nCek: /cc",
            parse_mode="Markdown"
        )
        return

    set_credit_limit(user_id, name, amount)

    await update.message.reply_text(
        f"✅ Limit CC {card['display_name']} diset:\n\n"
        f"💳 {card['emoji']} {card['display_name']}\n"
        f"📊 Limit: {amount:,} IDR",
        parse_mode="Markdown"
    )


@with_user
async def bayarcc(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /bayarcc <cc_name> <wallet> [jumlah]
    Pay CC from wallet. If no amount, pay full outstanding.
    """
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/bayarcc <cc> <wallet> [jumlah]`\n\n"
            "Contoh:\n"
            "`/bayarcc bri bca 224000`\n"
            "`/bayarcc bri bca` (lunasin semua)",
            parse_mode="Markdown"
        )
        return

    cc_name = context.args[0].lower()
    wallet_name = context.args[1].lower()

    # Validate CC
    card = resolve_credit_card(user_id, cc_name)
    if not card:
        await update.message.reply_text(
            f"❌ CC `{cc_name}` tidak ditemukan.\nCek: /cc",
            parse_mode="Markdown"
        )
        return

    # Validate wallet
    wallet = resolve_wallet(user_id, wallet_name)
    if not wallet:
        await update.message.reply_text(
            f"❌ Dompet `{wallet_name}` tidak ditemukan.\nCek: /wallets",
            parse_mode="Markdown"
        )
        return

    # Determine amount
    balance = get_cc_balance(user_id, cc_name)
    outstanding = abs(balance) if balance < 0 else 0

    if outstanding == 0:
        await update.message.reply_text(
            f"✅ CC {card['display_name']} sudah lunas! Tidak ada tagihan."
        )
        return

    if len(context.args) >= 3:
        try:
            amount = _parse_amount(context.args[2])
        except Exception:
            await update.message.reply_text("❌ Jumlah tidak valid.")
            return
        if amount > outstanding:
            amount = outstanding  # cap at outstanding
    else:
        amount = outstanding  # pay full

    # Check wallet balance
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
            (user_id, wallet["name"])
        )
        saldo = cur.fetchone()["saldo"]

        if saldo < amount:
            await update.message.reply_text(
                f"⚠️ *Saldo {wallet['display_name']} tidak cukup*\n\n"
                f"Sisa: {saldo:,} IDR\n"
                f"Bayar: {amount:,} IDR",
                parse_mode="Markdown"
            )
            return

        desc = f"bayar cc {card['display_name']}"

        # EXPENSE from wallet (deduct wallet balance)
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet)
            VALUES (%s,'EXPENSE',%s,'cc-payment','internal',%s,%s)
            """,
            (user_id, amount, desc, wallet["name"])
        )

        # INCOME to CC (reduce CC outstanding)
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet)
            VALUES (%s,'INCOME',%s,'cc-payment','internal',%s,%s)
            """,
            (user_id, amount, desc, cc_name)
        )
        _allocate_cc_payment(cur, user_id, cc_name, amount)

    remaining = outstanding - amount
    status = "🟢 Lunas!" if remaining == 0 else f"Sisa: {remaining:,} IDR"

    await update.message.reply_text(
        f"✅ *PEMBAYARAN CC BERHASIL*\n\n"
        f"💳 CC       : {card['emoji']} {card['display_name']}\n"
        f"💼 Dari     : {wallet['emoji']} {wallet['display_name']}\n"
        f"💰 Jumlah   : {amount:,} IDR\n"
        f"📊 {status}",
        parse_mode="Markdown"
    )
