from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.time import format_wib


def _parse_tx_ref(args: list[str]) -> tuple[str | None, int | None]:
    if not args:
        return None, None

    if len(args) >= 2 and args[0].lower() in {"cash", "c", "invest", "investment", "i"}:
        source = "INVEST" if args[0].lower().startswith("i") else "CASH"
        try:
            return source, int(args[1])
        except ValueError:
            return source, None

    raw = args[0].strip().upper()
    if raw.startswith("#"):
        raw = raw[1:]

    source = None
    for prefix, mapped_source in (
        ("INVEST", "INVEST"),
        ("INV", "INVEST"),
        ("I", "INVEST"),
        ("CASH", "CASH"),
        ("C", "CASH"),
    ):
        if raw.startswith(prefix):
            source = mapped_source
            raw = raw[len(prefix):]
            break

    try:
        return source, int(raw)
    except ValueError:
        return source, None


def _cash_detail(row: dict) -> str:
    emoji = "💸" if row["flow_type"] == "EXPENSE" else "💰"
    tag = ""
    if row.get("method") == "bill":
        tag = "\n🧾 Bill"
    elif row.get("method") == "subscription":
        tag = "\n🎧 Subscription"
    return (
        f"{emoji} {row['description']}\n"
        f"{row['amount_idr']:,} {row['wallet']}\n"
        f"{format_wib(row['created_at'])}{tag}"
    )


def _invest_detail(row: dict) -> str:
    symbol = row.get("symbol") or row["asset_class"]
    qty = row.get("quantity")
    location = f"\n📍 {row['location']}" if row.get("location") else ""
    return (
        f"🪙 {row['asset_class']} {row['side']}\n"
        f"{qty} {symbol} @ {row['price']} {row['currency']}{location}\n"
        f"{format_wib(row['created_at'])}"
    )


@with_user
async def last(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    limit = 5
    if context.args:
        try:
            limit = min(int(context.args[0]), 20)
        except ValueError:
            pass

    with db_cursor(commit=False) as cur:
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
                    category,
                    method,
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
                    NULL AS category,
                    NULL AS method,
                    created_at
                FROM investment_transactions
                WHERE user_id=%s
            ) t
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (user_id, user_id, limit)
        )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text("📭 Belum ada transaksi.")
        return

    msg = f"🧾 *{limit} Transaksi Terakhir*\n\n"

    for r in rows:
        if r["source"] == "CASH":
            emoji = "💸" if r["type"] == "EXPENSE" else "💰"
        else:
            emoji = "🪙"

        msg += f"#{'C' if r['source'] == 'CASH' else 'I'}{r['id']}  {emoji} {r['description']}\n"
        msg += f"    {r['amount']} {r['unit']}\n"
        if r.get("method") == "bill":
            msg += "    🧾 Bill\n"
        elif r.get("method") == "subscription":
            msg += "    🎧 Subscription\n"
        msg += f"    {format_wib(r['created_at'])}\n\n"

    msg += "💡 _Hapus: /hapus C10 atau /hapus I2_"

    await update.message.reply_text(msg, parse_mode="Markdown")


@with_user
async def hapus(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/hapus <id>`\n\n"
            "Contoh:\n"
            "`/hapus C10` untuk cash\n"
            "`/hapus I2` untuk investasi\n\n"
            "💡 Cek ID via /last",
            parse_mode="Markdown"
        )
        return

    requested_source, tx_id = _parse_tx_ref(context.args)
    if not tx_id:
        await update.message.reply_text("❌ ID tidak valid.")
        return

    candidates = []
    with db_cursor(commit=False) as cur:
        if requested_source in (None, "CASH"):
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, wallet, method, description, created_at
                FROM cash_flows
                WHERE id=%s AND user_id=%s
                """,
                (tx_id, user_id)
            )
            row = cur.fetchone()
            if row:
                candidates.append(("CASH", row))

        if requested_source in (None, "INVEST"):
            cur.execute(
                """
                SELECT id, asset_class, side, quantity, price, currency, symbol, location, created_at
                FROM investment_transactions
                WHERE id=%s AND user_id=%s
                """,
                (tx_id, user_id)
            )
            row = cur.fetchone()
            if row:
                candidates.append(("INVEST", row))

    if not candidates:
        await update.message.reply_text("❌ Transaksi tidak ditemukan.")
        return

    if requested_source is None and len(candidates) > 1:
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("💰 Cash", callback_data=f"del_CASH_{tx_id}"),
            InlineKeyboardButton("🪙 Investasi", callback_data=f"del_INVEST_{tx_id}"),
        ], [
            InlineKeyboardButton("❌ Batal", callback_data="del_cancel"),
        ]])
        details = []
        for source, row in candidates:
            label = "Cash" if source == "CASH" else "Investasi"
            detail = _cash_detail(row) if source == "CASH" else _invest_detail(row)
            details.append(f"*{label} #{source[0]}{tx_id}*\n{detail}")
        await update.message.reply_text(
            "⚠️ *ID ini ada di Cash dan Investasi.*\n\n"
            + "\n\n".join(details)
            + "\n\nPilih transaksi yang mau dihapus:",
            parse_mode="Markdown",
            reply_markup=keyboard,
        )
        return

    source, row = candidates[0]
    detail = _cash_detail(row) if source == "CASH" else _invest_detail(row)

    # Inline keyboard for confirmation
    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Hapus", callback_data=f"del_{source}_{tx_id}"),
            InlineKeyboardButton("❌ Batal", callback_data="del_cancel"),
        ]
    ])

    await update.message.reply_text(
        "⚠️ *Konfirmasi Hapus Transaksi*\n\n"
        f"ID: *#{source[0]}{tx_id}*\n"
        f"{detail}",
        parse_mode="Markdown",
        reply_markup=keyboard
    )


@with_user
async def edit(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /edit <id> <field> <value>
    Fields: amount, category, wallet, desc
    """
    if len(context.args) < 3:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/edit <id> <field> <value>`\n\n"
            "Fields:\n"
            "• `amount` — ubah jumlah\n"
            "• `category` — ubah kategori\n"
            "• `wallet` — pindah wallet\n"
            "• `desc` — ubah deskripsi\n\n"
            "Contoh:\n"
            "`/edit 42 amount 25000`\n"
            "`/edit 42 category makan`\n\n"
            "💡 Cek ID via /last",
            parse_mode="Markdown"
        )
        return

    try:
        tx_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("❌ ID tidak valid.")
        return

    field = context.args[1].lower()
    value = " ".join(context.args[2:])

    allowed_fields = {
        "amount": "amount_idr",
        "category": "category",
        "wallet": "wallet",
        "desc": "description",
    }

    if field not in allowed_fields:
        await update.message.reply_text(
            f"❌ Field `{field}` tidak dikenali.\n"
            "Pilihan: `amount`, `category`, `wallet`, `desc`",
            parse_mode="Markdown"
        )
        return

    db_field = allowed_fields[field]

    # Validate amount
    if field == "amount":
        try:
            value = int(value)
        except ValueError:
            await update.message.reply_text("❌ Jumlah harus angka.")
            return

    with db_cursor() as cur:
        # check exists
        cur.execute(
            "SELECT id FROM cash_flows WHERE id=%s AND user_id=%s",
            (tx_id, user_id)
        )
        if not cur.fetchone():
            await update.message.reply_text("❌ Transaksi tidak ditemukan.")
            return

        cur.execute(
            f"UPDATE cash_flows SET {db_field}=%s WHERE id=%s AND user_id=%s",
            (value, tx_id, user_id)
        )

    await update.message.reply_text(
        f"✅ Transaksi #{tx_id} berhasil diupdate.\n"
        f"Field: `{field}` → `{value}`",
        parse_mode="Markdown"
    )


from decimal import Decimal

@with_user
async def adjustinv(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /adjustinv <id> <nab_baru> [unit_baru]
    Adjust NAB and/or unit of a mutual fund/investment transaction.
    """
    if len(context.args) < 2:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/adjustinv <id> <nab_baru> [unit_baru]`\n\n"
            "Jika unit tidak diisi, otomatis disesuaikan agar modal tetap.\n\n"
            "Contoh:\n"
            "`/adjustinv I12 1250`\n"
            "`/adjustinv I12 1250 800`\n\n"
            "💡 Cek ID via /last",
            parse_mode="Markdown"
        )
        return

    requested_source, tx_id = _parse_tx_ref([context.args[0]])
    if not tx_id or requested_source == "CASH":
        await update.message.reply_text("❌ ID tidak valid. Gunakan format I<angka> (contoh I12).")
        return

    try:
        new_nab = Decimal(context.args[1].replace(",", "."))
        new_unit = Decimal(context.args[2].replace(",", ".")) if len(context.args) > 2 else None
    except Exception:
        await update.message.reply_text("❌ NAB/unit harus angka.")
        return

    if new_nab <= 0:
        await update.message.reply_text("❌ NAB harus lebih dari 0.")
        return

    with db_cursor() as cur:
        cur.execute(
            """
            SELECT id, asset_class, symbol, note, side, quantity, price, currency
            FROM investment_transactions
            WHERE id=%s AND user_id=%s
            """,
            (tx_id, user_id)
        )
        row = cur.fetchone()
        if not row:
            await update.message.reply_text("❌ Transaksi investasi tidak ditemukan.")
            return

        old_nab = row["price"]
        old_unit = row["quantity"]
        total_amount = old_nab * old_unit

        if new_unit is None:
            new_unit = total_amount / new_nab

        cur.execute(
            """
            UPDATE investment_transactions 
            SET price=%s, quantity=%s 
            WHERE id=%s AND user_id=%s
            """,
            (new_nab, new_unit, tx_id, user_id)
        )

    sym = row['symbol'] or row['asset_class']
    note = row.get('note') or ""
    if note.startswith("bibit:"):
        sym = note[6:]
    elif note:
        sym = note

    await update.message.reply_text(
        f"✅ *Penyesuaian Investasi #I{tx_id} Berhasil*\n\n"
        f"Aset   : {sym} ({row['side']})\n"
        f"Modal  : {total_amount:,.2f} {row['currency']}\n\n"
        f"⬇️ *Sebelum*\n"
        f"NAB    : {old_nab:,.4f}\n"
        f"Unit   : {old_unit:,.6f}\n\n"
        f"⬆️ *Sesudah*\n"
        f"NAB    : {new_nab:,.4f}\n"
        f"Unit   : {new_unit:,.6f}",
        parse_mode="Markdown"
    )


async def handle_delete_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle inline keyboard callbacks for delete confirmation."""
    query = update.callback_query
    await query.answer()

    data = query.data

    if data == "del_cancel":
        await query.edit_message_text("❌ Penghapusan dibatalkan.")
        return

    if data.startswith("del_"):
        parts = data.split("_")
        if len(parts) != 3:
            return

        source = parts[1]
        tx_id = int(parts[2])

        user_id = get_or_create_user_from_callback(query.from_user)

        with db_cursor() as cur:
            if source == "CASH":
                cur.execute(
                    "DELETE FROM cash_flows WHERE id=%s AND user_id=%s",
                    (tx_id, user_id)
                )
            else:
                cur.execute(
                    "DELETE FROM investment_transactions WHERE id=%s AND user_id=%s",
                    (tx_id, user_id)
                )

        await query.edit_message_text(f"✅ Transaksi #{tx_id} berhasil dihapus.")


def get_or_create_user_from_callback(user):
    """Helper to get user_id from callback query user."""
    from app.db.users import get_or_create_user
    return get_or_create_user(user.id, user.username)
