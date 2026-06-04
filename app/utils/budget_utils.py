"""
Budget utility functions for pay-cycle-aware budget tracking.
"""
from datetime import datetime, date
from dateutil.relativedelta import relativedelta

from app.db.connection import db_cursor


def get_budget_period(pay_day: int, now: datetime = None):
    """
    Calculate budget period based on pay day.

    Returns (start_date, end_date, days_total, days_remaining, days_elapsed)

    Example: pay_day=26, now=Feb 28
      → period: Feb 26 – Mar 25 (28 days total, 25 remaining)
    """
    if now is None:
        now = datetime.now()

    today = now.date() if isinstance(now, datetime) else now

    if today.day >= pay_day:
        # We're in the current cycle: pay_day this month → pay_day-1 next month
        start = date(today.year, today.month, pay_day)
        end_dt = start + relativedelta(months=1) - relativedelta(days=1)
    else:
        # We're before pay_day: pay_day last month → pay_day-1 this month
        start_dt = date(today.year, today.month, 1) - relativedelta(months=1)
        start = date(start_dt.year, start_dt.month, pay_day)
        end_dt = date(today.year, today.month, pay_day) - relativedelta(days=1)

    end = end_dt

    days_total = (end - start).days + 1
    days_elapsed = (today - start).days  # 0-based (day 0 = pay day itself)
    days_remaining = days_total - days_elapsed

    return start, end, days_total, days_remaining, days_elapsed


def get_pay_day(user_id: int) -> int:
    """Get user's pay day setting (default 1)."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT pay_day FROM user_settings WHERE user_id=%s",
            (user_id,)
        )
        row = cur.fetchone()
        if row and row["pay_day"]:
            return row["pay_day"]
    return 1


def get_budget_notification(user_id: int, category: str) -> str | None:
    """
    Generate budget notification string for a category after expense.
    Returns None if no budget exists for this category.
    """
    if not category or category == 'transfer':
        return None

    pay_day = get_pay_day(user_id)
    now = datetime.now()
    start, end, days_total, days_remaining, days_elapsed = get_budget_period(pay_day, now)

    with db_cursor(commit=False) as cur:
        # Check if category has a budget
        cur.execute(
            """
            SELECT amount FROM budgets
            WHERE user_id=%s AND category=%s AND month IS NULL
            """,
            (user_id, category)
        )
        row = cur.fetchone()
        if not row:
            return None

        budget_amt = row["amount"]

        # Get total spent in this category during current pay period
        cur.execute(
            """
            SELECT COALESCE(SUM(amount_idr), 0) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND category=%s
              AND created_at::date >= %s
              AND created_at::date <= %s
            """,
            (user_id, category, start, end)
        )
        total_spent = cur.fetchone()["total"]

        # Get today's spending in this category
        cur.execute(
            """
            SELECT COALESCE(SUM(amount_idr), 0) AS today_total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND category=%s
              AND created_at::date = CURRENT_DATE
            """,
            (user_id, category)
        )
        today_spent = cur.fetchone()["today_total"]

    remaining_budget = max(0, budget_amt - total_spent)
    daily_allowance = budget_amt // days_total if days_total > 0 else 0
    new_daily = remaining_budget // days_remaining if days_remaining > 0 else 0

    # Today's progress
    today_pct = (today_spent / daily_allowance * 100) if daily_allowance > 0 else 0
    bar = _progress_bar(today_pct)

    status = "🟢" if today_pct < 80 else "🟡" if today_pct < 100 else "🔴"

    label = category.capitalize()

    msg = (
        f"\n{status} *Budget {label} Hari Ini*\n"
        f"{bar} {today_spent:,} / {daily_allowance:,} IDR ({today_pct:.0f}%)\n"
        f"Sisa periode: {remaining_budget:,} ({days_remaining} hari)\n"
        f"Harian baru: {new_daily:,}/hari"
    )

    return msg


def _progress_bar(pct: float, length: int = 10) -> str:
    """Generate a text progress bar."""
    filled = min(int(pct / 100 * length), length)
    empty = length - filled
    return "█" * filled + "░" * empty
