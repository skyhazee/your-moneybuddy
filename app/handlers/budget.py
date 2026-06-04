from telegram import Update
from telegram.ext import ContextTypes
from datetime import datetime

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.budget_utils import get_budget_period, get_pay_day, _progress_bar


@with_user
async def budget(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /budget              — lihat budget vs actual (pay-cycle aware)
    /budget set 3000000  — set total budget (persistent)
    /budget set makan 500000  — per-category budget
    /budget del          — hapus total budget
    /budget del makan    — hapus category budget
    """
    now = datetime.now()
    pay_day = get_pay_day(user_id)
    start, end, days_total, days_remaining, days_elapsed = get_budget_period(pay_day, now)

    if not context.args:
        # Show budget overview
        with db_cursor(commit=False) as cur:
            # Get persistent budgets (month IS NULL)
            cur.execute(
                """
                SELECT category, amount FROM budgets
                WHERE user_id=%s AND month IS NULL
                ORDER BY category NULLS FIRST
                """,
                (user_id,)
            )
            budgets = cur.fetchall()

            if not budgets:
                await update.message.reply_text(
                    "📋 Belum ada budget.\n\n"
                    "Set budget (berlaku terus sampai diedit):\n"
                    "`/budget set 3000000`\n"
                    "`/budget set makan 500000`",
                    parse_mode="Markdown"
                )
                return

            # Get actual spending in current pay period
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
                (user_id, start, end)
            )
            actuals = {r["category"]: r["total"] for r in cur.fetchall()}
            total_actual = sum(actuals.values())

        # Header with pay cycle period
        msg = (
            f"🎯 *BUDGET — {start.day} {start.strftime('%b')} – {end.day} {end.strftime('%b %Y')}*\n"
            f"📅 Hari ke-{days_elapsed + 1} dari {days_total} | Sisa {days_remaining} hari\n\n"
        )

        for b in budgets:
            cat = b["category"]
            budget_amt = b["amount"]

            if cat is None:
                actual = total_actual
                label = "TOTAL"
            else:
                actual = actuals.get(cat, 0)
                label = cat.capitalize()

            remaining = max(0, budget_amt - actual)
            pct = (actual / budget_amt * 100) if budget_amt > 0 else 0
            bar = _progress_bar(pct)
            daily = remaining // days_remaining if days_remaining > 0 else 0

            status = "🟢" if pct < 80 else "🟡" if pct < 100 else "🔴"

            msg += (
                f"{status} *{label}*\n"
                f"{bar} {pct:.0f}%\n"
                f"Terpakai: {actual:,} / {budget_amt:,} IDR\n"
                f"Sisa: {remaining:,} IDR\n"
                f"📅 Harian: {daily:,}/hari\n\n"
            )

        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    action = context.args[0].lower()

    # DELETE
    if action == "del":
        category = context.args[1].lower() if len(context.args) > 1 else None

        with db_cursor() as cur:
            if category:
                cur.execute(
                    "DELETE FROM budgets WHERE user_id=%s AND category=%s AND month IS NULL",
                    (user_id, category)
                )
            else:
                cur.execute(
                    "DELETE FROM budgets WHERE user_id=%s AND category IS NULL AND month IS NULL",
                    (user_id,)
                )

        label = category or "total"
        await update.message.reply_text(f"✅ Budget `{label}` dihapus.", parse_mode="Markdown")
        return

    # SET
    if action == "set":
        if len(context.args) == 2:
            # /budget set 3000000 (total)
            try:
                amount = int(context.args[1])
            except ValueError:
                await update.message.reply_text("❌ Jumlah tidak valid.")
                return
            category = None
        elif len(context.args) >= 3:
            # /budget set makan 500000
            category = context.args[1].lower()
            try:
                amount = int(context.args[2])
            except ValueError:
                await update.message.reply_text("❌ Jumlah tidak valid.")
                return
        else:
            await update.message.reply_text(
                "❌ Format:\n"
                "`/budget set 3000000`\n"
                "`/budget set makan 500000`",
                parse_mode="Markdown"
            )
            return

        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO budgets (user_id, category, amount, month)
                VALUES (%s, %s, %s, NULL)
                ON CONFLICT (user_id, category, month)
                DO UPDATE SET amount = EXCLUDED.amount
                """,
                (user_id, category, amount)
            )

        label = category or "TOTAL"
        daily = amount // days_total if days_total > 0 else 0
        await update.message.reply_text(
            f"✅ Budget `{label}` = {amount:,} IDR\n"
            f"📅 Harian: {daily:,}/hari ({days_total} hari)\n"
            f"_Berlaku terus sampai diedit/dihapus_",
            parse_mode="Markdown"
        )
        return

    await update.message.reply_text(
        "❌ Format:\n"
        "`/budget` — lihat\n"
        "`/budget set 3000000` — set total\n"
        "`/budget set makan 500000` — per-kategori\n"
        "`/budget del` — hapus",
        parse_mode="Markdown"
    )
