from datetime import timedelta
from decimal import Decimal

from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.budget_utils import get_budget_period, get_pay_day, _progress_bar
from app.utils.decorators import with_user

VALID_TYPES = {"budget", "bill", "subscription", "investment", "saving", "other"}
TYPE_LABELS = {
    "budget": "Budget",
    "bill": "Tagihan",
    "subscription": "Subscription",
    "investment": "Investasi",
    "saving": "Tabungan",
    "other": "Lainnya",
}
TYPE_EMOJI = {
    "budget": "🧺",
    "bill": "🧾",
    "subscription": "🔁",
    "investment": "📈",
    "saving": "🏦",
    "other": "📌",
}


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


def _fmt_idr(value) -> str:
    return f"{int(value):,} IDR"


def _fmt_pct_plain(value: int, total: int) -> str:
    if total <= 0:
        return "0%"
    return f"{value / total * 100:.0f}%"


def _parse_day(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return max(1, min(28, int(raw)))
    except ValueError:
        return None


def _usage() -> str:
    return (
        "📌 *ALLOCATION*\n\n"
        "`/allocation` — lihat rencana\n"
        "`/allocation set income 10000000` — fallback kalau belum ada /gaji\n"
        "`/allocation add <nama> <jumlah> <type> [kategori] [wallet] [tanggal]`\n"
        "`/allocation del <nama>`\n\n"
        "Type: `budget`, `bill`, `subscription`, `investment`, `saving`, `other`\n\n"
        "Contoh:\n"
        "`/allocation add nikah 4jt investment`\n"
        "`/allocation add makan 1jt budget makan`\n"
        "`/allocation add kos 1.1jt bill kos sinarmas 1`\n"
        "`/allocation add wifi 224k subscription internet bca 1`"
    )


def _sync_budget(cur, user_id: int, category: str, amount: int):
    cur.execute(
        """
        UPDATE budgets
        SET amount=%s
        WHERE user_id=%s AND category=%s AND month IS NULL
        """,
        (amount, user_id, category),
    )
    if cur.rowcount == 0:
        cur.execute(
            """
            INSERT INTO budgets (user_id, category, amount, month)
            VALUES (%s, %s, %s, NULL)
            """,
            (user_id, category, amount),
        )


def _sync_recurring(cur, user_id: int, item: dict):
    if not item.get("wallet") or not item.get("day_of_month"):
        return

    cur.execute(
        """
        SELECT id
        FROM recurring_transactions
        WHERE user_id=%s
          AND description=%s
        LIMIT 1
        """,
        (user_id, item["name"]),
    )

    category = item.get("category") or item["name"]
    existing = cur.fetchone()
    if existing:
        cur.execute(
            """
            UPDATE recurring_transactions
            SET amount_idr=%s, category=%s, wallet=%s, day_of_month=%s,
                recurring_type=%s, is_active=TRUE
            WHERE id=%s AND user_id=%s
            """,
            (
                item["amount"],
                category,
                item["wallet"],
                item["day_of_month"],
                item["item_type"],
                existing["id"],
                user_id,
            ),
        )
        return

    cur.execute(
        """
        INSERT INTO recurring_transactions
        (user_id, flow_type, amount_idr, category, description, wallet, day_of_month, recurring_type)
        VALUES (%s, 'EXPENSE', %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            item["amount"],
            category,
            item["name"],
            item["wallet"],
            item["day_of_month"],
            item["item_type"],
        ),
    )


def _delete_synced_budget(cur, user_id: int, name: str):
    cur.execute(
        "DELETE FROM budgets WHERE user_id=%s AND category=%s AND month IS NULL",
        (user_id, name),
    )


def _get_cycle_income(cur, user_id: int, start, end):
    """
    Income allocation follows real salary entries. We include salary entries up
    to 7 days before the configured pay-day cycle so early payroll because of
    weekends/holidays still counts for the new cycle.
    """
    income_start = start - timedelta(days=7)
    cur.execute(
        """
        SELECT COALESCE(SUM(amount_idr), 0) AS total,
               COUNT(*) AS count,
               MIN(created_at::date) AS first_date,
               MAX(created_at::date) AS last_date
        FROM cash_flows
        WHERE user_id=%s
          AND flow_type='INCOME'
          AND LOWER(COALESCE(category, ''))='gaji'
          AND created_at::date >= %s
          AND created_at::date <= %s
        """,
        (user_id, income_start, end),
    )
    row = cur.fetchone()
    total = int(row["total"] or 0)
    return {
        "amount": total,
        "count": int(row["count"] or 0),
        "first_date": row["first_date"],
        "last_date": row["last_date"],
        "includes_early": bool(row["first_date"] and row["first_date"] < start),
    }


def _get_auto_allocation(cur, user_id: int, allocation_names: set[str]):
    auto_total = 0
    recurring_total = 0
    cc_total = 0
    recurring_lines = []
    cc_lines = []

    cur.execute(
        """
        SELECT description, amount_idr, category, wallet, day_of_month, recurring_type
        FROM recurring_transactions
        WHERE user_id=%s
          AND is_active=TRUE
          AND recurring_type IN ('bill', 'subscription')
        ORDER BY day_of_month, description
        """,
        (user_id,),
    )
    for row in cur.fetchall():
        desc = (row["description"] or "").lower()
        if desc in allocation_names:
            continue
        amount = int(row["amount_idr"])
        auto_total += amount
        recurring_total += amount
        kind = "Bill" if row["recurring_type"] == "bill" else "Subscription"
        recurring_lines.append(
            f"• *{row['description']}* — {_fmt_idr(amount)}\n"
            f"  _{kind} · {row['wallet']} · tgl {row['day_of_month']}_"
        )

    cur.execute(
        """
        SELECT cc_name, description, total_amount, amount_paid, remaining_months
        FROM cc_installments
        WHERE user_id=%s
          AND is_active=TRUE
          AND amount_paid < total_amount
        ORDER BY started_at, id
        """,
        (user_id,),
    )
    installments = cur.fetchall()
    installment_remaining_by_cc = {}
    for row in installments:
        remaining = int(row["total_amount"]) - int(row["amount_paid"])
        months = max(1, int(row["remaining_months"]))
        due = (remaining + months - 1) // months
        cc_name = row["cc_name"].lower()
        installment_remaining_by_cc[cc_name] = installment_remaining_by_cc.get(cc_name, 0) + remaining
        auto_total += due
        cc_total += due
        cc_lines.append(
            f"• *{row['description']}* — {_fmt_idr(due)}\n"
            f"  _Cicilan {row['cc_name']} · sisa {_fmt_idr(remaining)} · {months} bulan lagi_"
        )

    cur.execute(
        """
        SELECT cc.name,
               COALESCE(SUM(
                   CASE
                       WHEN cf.flow_type='INCOME' THEN cf.amount_idr
                       WHEN cf.flow_type='EXPENSE' THEN -cf.amount_idr
                   END
               ), 0) AS balance
        FROM credit_cards cc
        LEFT JOIN cash_flows cf
          ON cf.user_id=cc.user_id
         AND LOWER(cf.wallet)=LOWER(cc.name)
        WHERE cc.user_id=%s
        GROUP BY cc.name
        ORDER BY cc.name
        """,
        (user_id,),
    )
    for row in cur.fetchall():
        outstanding = abs(int(row["balance"])) if int(row["balance"]) < 0 else 0
        cc_name = row["name"].lower()
        installment_remaining = installment_remaining_by_cc.get(cc_name, 0)
        one_time_due = max(0, outstanding - installment_remaining)
        if one_time_due <= 0:
            continue
        auto_total += one_time_due
        cc_total += one_time_due
        cc_lines.append(f"• *{row['name']}* — {_fmt_idr(one_time_due)}\n  _Tagihan bulan depan_")

    return {
        "total": auto_total,
        "recurring_total": recurring_total,
        "cc_total": cc_total,
        "recurring_lines": recurring_lines,
        "cc_lines": cc_lines,
    }


@with_user
async def allocation(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await _show_allocation(update, user_id)
        return

    action = context.args[0].lower()

    if action == "set" and len(context.args) >= 3 and context.args[1].lower() == "income":
        try:
            amount = _parse_amount(context.args[2])
        except Exception:
            await update.message.reply_text("❌ Jumlah income tidak valid.")
            return

        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO allocation_settings (user_id, income_amount, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (user_id)
                DO UPDATE SET income_amount=EXCLUDED.income_amount, updated_at=now()
                """,
                (user_id, amount),
            )

        await update.message.reply_text(
            f"✅ Fallback income allocation diset: {_fmt_idr(amount)}\n"
            "Kalau ada transaksi `/gaji` di cycle berjalan, allocation akan pakai nominal gaji otomatis."
        )
        return

    if action == "add":
        await _add_allocation(update, context, user_id)
        return

    if action == "del":
        await _delete_allocation(update, context, user_id)
        return

    if action == "syncbudget":
        await _sync_all_budgets(update, user_id)
        return

    await update.message.reply_text(_usage(), parse_mode="Markdown")


async def _show_allocation(update: Update, user_id: int):
    with db_cursor(commit=False) as cur:
        pay_day = get_pay_day(user_id)
        start, end, days_total, days_remaining, days_elapsed = get_budget_period(pay_day)

        cur.execute(
            "SELECT income_amount FROM allocation_settings WHERE user_id=%s",
            (user_id,),
        )
        settings = cur.fetchone()
        manual_income = int(settings["income_amount"]) if settings else 0
        cycle_income = _get_cycle_income(cur, user_id, start, end)
        income = cycle_income["amount"] if cycle_income["amount"] > 0 else manual_income
        if cycle_income["amount"] > 0:
            income_source = f"otomatis dari {cycle_income['count']} transaksi /gaji"
            if cycle_income["includes_early"]:
                income_source += " (termasuk gaji maju sebelum payday)"
        elif manual_income > 0:
            income_source = "fallback manual dari /allocation set income"
        else:
            income_source = "belum ada /gaji di cycle ini"

        cur.execute(
            """
            SELECT id, name, amount, item_type, category, wallet, day_of_month, is_active
            FROM allocation_items
            WHERE user_id=%s AND is_active=TRUE
            ORDER BY
                CASE item_type
                    WHEN 'investment' THEN 1
                    WHEN 'saving' THEN 2
                    WHEN 'bill' THEN 3
                    WHEN 'subscription' THEN 4
                    WHEN 'budget' THEN 5
                    ELSE 6
                END,
                amount DESC,
                name
            """,
            (user_id,),
        )
        rows = cur.fetchall()

        cur.execute(
            """
            SELECT COALESCE(category, 'lainnya') AS category,
                   SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND created_at::date >= %s
              AND created_at::date <= %s
            GROUP BY category
            """,
            (user_id, start, end),
        )
        actuals = {r["category"]: int(r["total"] or 0) for r in cur.fetchall()}

        allocation_names = {str(r["name"]).lower() for r in rows}
        auto_allocation = _get_auto_allocation(cur, user_id, allocation_names)

    manual_total = sum(int(r["amount"]) for r in rows)
    total = manual_total + auto_allocation["total"]
    remaining = income - total

    msg = "📌 *ALLOCATION PLAN*\n\n"
    msg += f"💰 Income : *{_fmt_idr(income)}*\n"
    msg += f"📦 Alokasi: *{_fmt_idr(total)}* ({_fmt_pct_plain(total, income)})\n"
    msg += f"🧾 Sisa   : *{_fmt_idr(remaining)}*\n"
    msg += f"📅 Periode: {start.day} {start.strftime('%b')} – {end.day} {end.strftime('%b')}\n"
    msg += f"_Income {income_source}_\n"
    if income > 0:
        pct = total / income * 100
        msg += f"{_progress_bar(pct)}\n\n"
    else:
        msg += "\n"

    if not rows and auto_allocation["total"] == 0:
        msg += _usage()
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    current_type = None
    type_totals = {}
    for row in rows:
        type_totals[row["item_type"]] = type_totals.get(row["item_type"], 0) + int(row["amount"])

    for row in rows:
        item_type = row["item_type"]
        if item_type != current_type:
            current_type = item_type
            msg += f"{TYPE_EMOJI[item_type]} *{TYPE_LABELS[item_type].upper()}* · {_fmt_idr(type_totals[item_type])}\n"

        amount = int(row["amount"])
        suffix = []
        if row.get("category") and row["category"] != row["name"]:
            suffix.append(row["category"])
        if row.get("wallet"):
            suffix.append(row["wallet"])
        if row.get("day_of_month"):
            suffix.append(f"tgl {row['day_of_month']}")

        msg += f"• *{row['name']}* — {_fmt_idr(amount)}"
        if suffix:
            msg += f"\n  _{' · '.join(suffix)}_"
        msg += "\n"

        if item_type == "budget":
            category = row.get("category") or row["name"]
            spent = actuals.get(category, 0)
            pct = spent / amount * 100 if amount > 0 else 0
            left = max(0, amount - spent)
            msg += f"  Terpakai {spent:,} ({pct:.0f}%) · sisa {left:,}\n"

    if auto_allocation["cc_lines"] or auto_allocation["recurring_lines"]:
        msg += f"\n🤖 *AUTO ALLOCATION* · {_fmt_idr(auto_allocation['total'])}\n"
        if auto_allocation["cc_lines"]:
            msg += f"💳 *Bayar CC* · {_fmt_idr(auto_allocation['cc_total'])}\n"
            msg += "\n".join(auto_allocation["cc_lines"]) + "\n"
        if auto_allocation["recurring_lines"]:
            msg += f"🔁 *Bill/Subscription* · {_fmt_idr(auto_allocation['recurring_total'])}\n"
            msg += "\n".join(auto_allocation["recurring_lines"]) + "\n"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def _add_allocation(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 4:
        await update.message.reply_text(_usage(), parse_mode="Markdown")
        return

    name = context.args[1].lower()
    try:
        amount = _parse_amount(context.args[2])
    except Exception:
        await update.message.reply_text("❌ Jumlah alokasi tidak valid.")
        return

    item_type = context.args[3].lower()
    if item_type not in VALID_TYPES:
        await update.message.reply_text(
            "❌ Type tidak valid. Pilihan: `budget`, `bill`, `subscription`, `investment`, `saving`, `other`",
            parse_mode="Markdown",
        )
        return

    category = context.args[4].lower() if len(context.args) > 4 else name
    wallet = context.args[5].lower() if len(context.args) > 5 else None
    day = _parse_day(context.args[6]) if len(context.args) > 6 else None

    item = {
        "name": name,
        "amount": amount,
        "item_type": item_type,
        "category": category,
        "wallet": wallet,
        "day_of_month": day,
    }

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO allocation_items
            (user_id, name, amount, item_type, category, wallet, day_of_month, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (user_id, name)
            DO UPDATE SET
                amount=EXCLUDED.amount,
                item_type=EXCLUDED.item_type,
                category=EXCLUDED.category,
                wallet=EXCLUDED.wallet,
                day_of_month=EXCLUDED.day_of_month,
                is_active=TRUE,
                updated_at=now()
            """,
            (user_id, name, amount, item_type, category, wallet, day),
        )

        if item_type == "budget":
            _sync_budget(cur, user_id, category, amount)
        if item_type in {"bill", "subscription"} and wallet and day:
            _sync_recurring(cur, user_id, item)

    msg = (
        f"✅ Allocation `{name}` disimpan.\n\n"
        f"{TYPE_EMOJI[item_type]} {TYPE_LABELS[item_type]}: {_fmt_idr(amount)}\n"
    )
    if item_type == "budget":
        msg += f"🎯 Budget `{category}` ikut diupdate.\n"
    if item_type in {"bill", "subscription"} and wallet and day:
        msg += f"🔁 Recurring `{name}` ikut diset tiap tanggal {day} dari `{wallet}`.\n"
    await update.message.reply_text(msg, parse_mode="Markdown")


async def _delete_allocation(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 2:
        await update.message.reply_text("❌ Format: `/allocation del <nama>`", parse_mode="Markdown")
        return

    name = " ".join(context.args[1:]).lower()
    with db_cursor() as cur:
        cur.execute(
            "SELECT item_type, category FROM allocation_items WHERE user_id=%s AND name=%s",
            (user_id, name),
        )
        row = cur.fetchone()
        if not row:
            await update.message.reply_text(f"❌ Allocation `{name}` tidak ditemukan.", parse_mode="Markdown")
            return

        cur.execute("DELETE FROM allocation_items WHERE user_id=%s AND name=%s", (user_id, name))
        if row["item_type"] == "budget":
            _delete_synced_budget(cur, user_id, row["category"] or name)

    await update.message.reply_text(f"✅ Allocation `{name}` dihapus.", parse_mode="Markdown")


async def _sync_all_budgets(update: Update, user_id: int):
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT name, amount, category
            FROM allocation_items
            WHERE user_id=%s AND is_active=TRUE AND item_type='budget'
            """,
            (user_id,),
        )
        rows = cur.fetchall()
        for row in rows:
            _sync_budget(cur, user_id, row["category"] or row["name"], row["amount"])

    await update.message.reply_text(f"✅ {len(rows)} budget dari allocation sudah disinkronkan.")
