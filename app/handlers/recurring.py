import logging
from datetime import datetime, date
from decimal import Decimal
from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.wallet import get_default_wallet

logger = logging.getLogger(__name__)

RECURRING_TYPES = {"recurring", "bill", "subscription"}
TYPE_LABELS = {
    "recurring": "Recurring",
    "bill": "Bill",
    "subscription": "Subscription",
}
TYPE_EMOJI = {
    "recurring": "🔁",
    "bill": "🧾",
    "subscription": "🎧",
}


def _today_wib() -> date:
    import pytz

    wib = pytz.timezone("Asia/Jakarta")
    return datetime.now(wib).date()


def _parse_day(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return max(1, min(28, int(value)))
    except ValueError:
        return None


def _parse_amount(value: str) -> int:
    raw = value.replace("_", "").replace(",", ".").lower()
    multiplier = Decimal("1")
    if raw.endswith("juta"):
        raw = raw[:-4]
        multiplier = Decimal("1000000")
    elif raw.endswith("jt"):
        raw = raw[:-2]
        multiplier = Decimal("1000000")
    elif raw.endswith("rb"):
        raw = raw[:-2]
        multiplier = Decimal("1000")
    elif raw.endswith("k"):
        raw = raw[:-1]
        multiplier = Decimal("1000")
    return int(Decimal(raw) * multiplier)


def _pop_recurring_type(tokens: list[str]) -> str | None:
    if tokens and tokens[-1].lower() in RECURRING_TYPES:
        return tokens.pop().lower()
    return None


def _infer_recurring_type(category: str | None) -> str:
    category = (category or "").lower()
    if category in {"tagihan", "bill", "bills"}:
        return "bill"
    if category in {"langganan", "subscription", "subs"}:
        return "subscription"
    return "recurring"


@with_user
async def recurring(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /recurring                                    — list all
    /recurring add <amount> <desc> <wallet> [cat] [day] — add recurring
    /recurring del <id>                           — delete
    """
    if not context.args:
        # List recurring
        with db_cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT id, flow_type, amount_idr, description, wallet,
                       category, day_of_month, recurring_type, is_active, last_executed
                FROM recurring_transactions
                WHERE user_id=%s
                ORDER BY day_of_month
                """,
                (user_id,)
            )
            rows = cur.fetchall()

        if not rows:
            await update.message.reply_text(
                "🔄 Belum ada recurring transaction.\n\n"
                "Tambah:\n"
                "`/recurring add 1500000 kos sinarmas tagihan 1 bill`\n"
                "`/recurring add 54000 spotify bca langganan 2 subscription`",
                parse_mode="Markdown"
            )
            return

        msg = "🔄 *RECURRING TRANSACTIONS*\n\n"
        for r in rows:
            status = "✅" if r["is_active"] else "⏸️"
            emoji = "💸" if r["flow_type"] == "EXPENSE" else "💰"
            recurring_type = r.get("recurring_type") or "recurring"
            type_label = f"{TYPE_EMOJI.get(recurring_type, '🔁')} {TYPE_LABELS.get(recurring_type, recurring_type)}"
            last = r["last_executed"].strftime("%d %b") if r["last_executed"] else "belum"

            msg += (
                f"{status} #{r['id']} {emoji} {r['description']}\n"
                f"   {type_label}\n"
                f"   {r['amount_idr']:,} IDR • {r['wallet']} • {r['category']}\n"
                f"   📅 Tanggal {r['day_of_month']} • Last: {last}\n\n"
            )

        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    action = context.args[0].lower()

    if action == "add":
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Format:\n"
                "`/recurring add <jumlah> <deskripsi> [wallet] [kategori] [tanggal]`\n\n"
                "Contoh:\n"
                "`/recurring add 10000 spotify 2`\n"
                "`/recurring add 1500000 kos sinarmas tagihan 1 bill`\n"
                "`/recurring add 54000 spotify bca langganan 2 subscription`\n"
                "`/recurring add 10000 admin-bca bca tagihan 20 bill`",
                parse_mode="Markdown"
            )
            return

        try:
            amount = _parse_amount(context.args[1])
        except Exception:
            await update.message.reply_text("❌ Jumlah tidak valid.")
            return

        desc = context.args[2]
        tail = list(context.args[3:])
        recurring_type = _pop_recurring_type(tail)
        default_wallet = get_default_wallet(user_id)
        wallet = (default_wallet["name"] if default_wallet else "sinarmas").lower()
        category = "lainnya"
        day_of_month = 1

        first_as_day = _parse_day(tail[0]) if tail else None
        if first_as_day is not None:
            day_of_month = first_as_day
        elif tail:
            wallet = tail[0].lower()
            if len(tail) > 1:
                second_as_day = _parse_day(tail[1])
                if second_as_day is not None:
                    day_of_month = second_as_day
                else:
                    category = tail[1].lower()
                    if len(tail) > 2:
                        day_of_month = _parse_day(tail[2]) or day_of_month

        recurring_type = recurring_type or _infer_recurring_type(category)

        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO recurring_transactions
                (user_id, flow_type, amount_idr, description, wallet, category, day_of_month, recurring_type)
                VALUES (%s, 'EXPENSE', %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, amount, desc, wallet, category, day_of_month, recurring_type)
            )
            new_id = cur.fetchone()["id"]

        await update.message.reply_text(
            f"✅ Recurring #{new_id} ditambahkan!\n\n"
            f"💸 {desc} — {amount:,} IDR\n"
            f"{TYPE_EMOJI[recurring_type]} Type: {TYPE_LABELS[recurring_type]}\n"
            f"📅 Setiap tanggal {day_of_month}\n"
            f"💼 {wallet} • {category}",
            parse_mode="Markdown"
        )
        return

    if action == "del":
        if len(context.args) < 2:
            await update.message.reply_text(
                "❌ Format: `/recurring del <id>`\n\n"
                "Contoh: `/recurring del 3`",
                parse_mode="Markdown"
            )
            return

        try:
            rec_id = int(context.args[1])
        except ValueError:
            await update.message.reply_text("❌ ID tidak valid.")
            return

        with db_cursor() as cur:
            cur.execute(
                "DELETE FROM recurring_transactions WHERE id=%s AND user_id=%s",
                (rec_id, user_id)
            )
            if cur.rowcount == 0:
                await update.message.reply_text("❌ Recurring tidak ditemukan.")
                return

        await update.message.reply_text(f"✅ Recurring #{rec_id} dihapus.")
        return

    if action == "type":
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Format: `/recurring type <id> <recurring|bill|subscription>`",
                parse_mode="Markdown"
            )
            return
        try:
            rec_id = int(context.args[1])
        except ValueError:
            await update.message.reply_text("❌ ID tidak valid.")
            return
        recurring_type = context.args[2].lower()
        if recurring_type not in RECURRING_TYPES:
            await update.message.reply_text("❌ Type harus recurring, bill, atau subscription.")
            return

        with db_cursor() as cur:
            cur.execute(
                """
                UPDATE recurring_transactions
                SET recurring_type=%s
                WHERE id=%s AND user_id=%s
                """,
                (recurring_type, rec_id, user_id)
            )
            if cur.rowcount == 0:
                await update.message.reply_text("❌ Recurring tidak ditemukan.")
                return

        await update.message.reply_text(
            f"✅ Recurring #{rec_id} ditandai sebagai {TYPE_LABELS[recurring_type]}."
        )
        return

    await update.message.reply_text(
        "❌ Format:\n"
        "`/recurring` — list\n"
        "`/recurring add <jumlah> <desc> <wallet> [kat] [tgl] [type]` — tambah\n"
        "`/recurring type <id> <recurring|bill|subscription>` — ubah type\n"
        "`/recurring del <id>` — hapus",
        parse_mode="Markdown"
    )


def process_recurring_transactions():
    """
    Check and execute pending recurring transactions.
    Called on bot startup. Returns list of executed transactions.
    """
    today = _today_wib()
    executed = []

    with db_cursor() as cur:
        # Find recurring that should execute today
        cur.execute(
            """
            SELECT id, user_id, flow_type, amount_idr, category, description, wallet,
                   recurring_type
            FROM recurring_transactions
            WHERE is_active = TRUE
              AND day_of_month = %s
              AND (last_executed IS NULL OR last_executed < %s)
            """,
            (today.day, today)
        )
        rows = cur.fetchall()

        for r in rows:
            # Insert the transaction
            cur.execute(
                """
                INSERT INTO cash_flows
                (user_id, flow_type, amount_idr, category, method, description, wallet)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (r["user_id"], r["flow_type"], r["amount_idr"],
                 r["category"], r.get("recurring_type") or "recurring",
                 r["description"], r["wallet"])
            )

            # Update last_executed
            cur.execute(
                "UPDATE recurring_transactions SET last_executed=%s WHERE id=%s",
                (today, r["id"])
            )

            executed.append(r)

            logger.info(
                "Recurring #%s executed: %s %s IDR for user %s",
                r["id"], r["description"], r["amount_idr"], r["user_id"]
            )

    return executed


async def check_recurring_daily(context):
    """
    Daily job to check and execute recurring transactions.
    Sends notifications to users via Telegram.
    """
    import pytz

    wib = pytz.timezone("Asia/Jakarta")
    now = datetime.now(wib)

    # Only run once per day at 00:01-00:02 WIB
    if now.hour != 0 or now.minute > 1:
        return

    today = now.date()
    executed = []

    with db_cursor() as cur:
        # Find recurring that should execute today
        cur.execute(
            """
            SELECT rt.id, rt.user_id, rt.flow_type, rt.amount_idr,
                   rt.category, rt.description, rt.wallet, rt.recurring_type,
                   u.chat_id
            FROM recurring_transactions rt
            JOIN users u ON u.id = rt.user_id
            WHERE rt.is_active = TRUE
              AND rt.day_of_month = %s
              AND (rt.last_executed IS NULL OR rt.last_executed < %s)
              AND u.chat_id IS NOT NULL
            """,
            (today.day, today)
        )
        rows = cur.fetchall()

        for r in rows:
            # Insert the transaction
            cur.execute(
                """
                INSERT INTO cash_flows
                (user_id, flow_type, amount_idr, category, method, description, wallet)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (r["user_id"], r["flow_type"], r["amount_idr"],
                 r["category"], r.get("recurring_type") or "recurring",
                 r["description"], r["wallet"])
            )

            # Update last_executed
            cur.execute(
                "UPDATE recurring_transactions SET last_executed=%s WHERE id=%s",
                (today, r["id"])
            )

            executed.append(r)

            logger.info(
                "Recurring #%s executed: %s %s IDR for user %s",
                r["id"], r["description"], r["amount_idr"], r["user_id"]
            )

    if not executed:
        return

    # Group by user for notification
    user_transactions = {}
    for r in executed:
        uid = r["chat_id"]
        if uid not in user_transactions:
            user_transactions[uid] = []
        user_transactions[uid].append(r)

    # Send notifications
    for chat_id, txns in user_transactions.items():
        try:
            msg = "🔄 *Recurring Otomatis*\n\n"
            total_amount = 0

            for t in txns:
                emoji = "💸" if t["flow_type"] == "EXPENSE" else "💰"
                recurring_type = t.get("recurring_type") or "recurring"
                msg += (
                    f"{emoji} {TYPE_EMOJI.get(recurring_type, '🔁')} {t['description']} — {t['amount_idr']:,} IDR\n"
                    f"   {t['wallet']} • {t['category']}\n\n"
                )
                total_amount += t["amount_idr"]

            msg += f"📊 Total: {len(txns)} transaksi, {total_amount:,} IDR"

            await context.bot.send_message(
                chat_id=chat_id,
                text=msg,
                parse_mode="Markdown"
            )
        except Exception as e:
            logger.warning("Failed to send recurring notification to chat %s: %s", chat_id, e)
