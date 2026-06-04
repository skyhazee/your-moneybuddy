from datetime import datetime

from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.budget_utils import get_budget_period, get_pay_day, _progress_bar
from app.utils.decorators import with_user


def _fmt_idr(value) -> str:
    return f"{int(value or 0):,} IDR"


def _status(pct: float, projected_pct: float) -> tuple[str, str]:
    if pct >= 100:
        return "🔴", "sudah lewat budget"
    if projected_pct >= 110:
        return "🔴", "berisiko lewat budget"
    if projected_pct >= 90:
        return "🟡", "mepet, tahan spending"
    return "🟢", "aman"


@with_user
async def smartbudget(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    now = datetime.now()
    pay_day = get_pay_day(user_id)
    start, end, days_total, days_remaining, days_elapsed = get_budget_period(pay_day, now)
    days_used = max(1, days_elapsed + 1)

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT category, amount
            FROM budgets
            WHERE user_id=%s AND month IS NULL
            ORDER BY category NULLS FIRST
            """,
            (user_id,),
        )
        budgets = cur.fetchall()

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
        total_actual = sum(actuals.values())

        cur.execute(
            """
            SELECT description, amount_idr, category, wallet, day_of_month, recurring_type
            FROM recurring_transactions
            WHERE user_id=%s AND is_active=TRUE
            ORDER BY day_of_month, description
            """,
            (user_id,),
        )
        recurring_rows = cur.fetchall()

    if not budgets:
        await update.message.reply_text(
            "📭 Belum ada budget.\n\nSet dari menu Budget, atau pakai `/budget set makan 1000000`.",
            parse_mode="Markdown",
        )
        return

    msg = (
        f"🧠 *SMART BUDGET — {start.day} {start.strftime('%b')} – {end.day} {end.strftime('%b %Y')}*\n"
        f"📅 Hari ke-{days_used} dari {days_total} | Sisa {days_remaining} hari\n\n"
    )

    alerts = []
    for budget in budgets:
        category = budget["category"]
        amount = int(budget["amount"])
        spent = total_actual if category is None else actuals.get(category, 0)
        pct = spent / amount * 100 if amount else 0
        expected = int(amount * days_used / days_total) if days_total else amount
        projected = int(spent / days_used * days_total) if days_used else spent
        projected_pct = projected / amount * 100 if amount else 0
        remaining = amount - spent
        daily_left = max(0, remaining) // max(1, days_remaining)
        emoji, label = _status(pct, projected_pct)
        name = "TOTAL" if category is None else category.capitalize()

        msg += f"{emoji} *{name}* — {label}\n"
        msg += f"{_progress_bar(pct)} {pct:.0f}% | {_fmt_idr(spent)} / {_fmt_idr(amount)}\n"
        msg += f"Expected hari ini: {_fmt_idr(expected)} | Proyeksi akhir: {_fmt_idr(projected)}\n"
        msg += f"Sisa aman/hari: {_fmt_idr(daily_left)}\n\n"

        if projected > amount:
            alerts.append((name, projected - amount))

    upcoming = []
    today = now.day
    for row in recurring_rows:
        day = int(row["day_of_month"] or 1)
        if day >= today:
            kind = row.get("recurring_type") or "recurring"
            label = "Bill" if kind == "bill" else "Sub" if kind == "subscription" else "Recurring"
            upcoming.append(
                f"• {label}: {row['description']} — {_fmt_idr(row['amount_idr'])} tgl {day}"
            )

    if alerts:
        msg += "⚠️ *Prioritas tahan spending*\n"
        for name, over in alerts[:5]:
            msg += f"• {name}: proyeksi over {_fmt_idr(over)}\n"
        msg += "\n"

    if upcoming:
        msg += "🔁 *Recurring tersisa bulan ini*\n"
        msg += "\n".join(upcoming[:8])
        if len(upcoming) > 8:
            msg += f"\n_+{len(upcoming) - 8} lainnya_"

    await update.message.reply_text(msg.strip(), parse_mode="Markdown")
