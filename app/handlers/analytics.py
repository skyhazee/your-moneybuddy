from telegram import Update
from telegram.ext import ContextTypes
from app.db.connection import db_cursor
from app.utils.decorators import with_user
from datetime import datetime


@with_user
async def stat(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    # =========================
    # FILTER WAKTU
    # =========================
    if not context.args:
        label = datetime.now().strftime("%B %Y")
        date_filter = "date_trunc('month', created_at)=date_trunc('month', CURRENT_DATE)"
        extra_params = ()
    else:
        arg = context.args[0]
        if arg == "year":
            label = datetime.now().strftime("%Y")
            date_filter = "date_trunc('year', created_at)=date_trunc('year', CURRENT_DATE)"
            extra_params = ()
        else:
            label = arg
            date_filter = "to_char(created_at,'YYYY-MM')=%s"
            extra_params = (label,)

    with db_cursor(commit=False) as cur:
        # =========================
        # TOTAL IN / OUT (exclude transfer)
        # =========================
        cur.execute(
            f"""
            SELECT flow_type, SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s AND {date_filter}
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
            GROUP BY flow_type
            """,
            (user_id, *extra_params)
        )

        totals = {r["flow_type"]: r["total"] for r in cur.fetchall()}
        income = totals.get("INCOME", 0)
        expense = totals.get("EXPENSE", 0)
        balance = income - expense

        # =========================
        # PER CATEGORY (exclude transfer)
        # =========================
        cur.execute(
            f"""
            SELECT category, SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND {date_filter}
            GROUP BY category
            ORDER BY total DESC
            """,
            (user_id, *extra_params)
        )
        categories = cur.fetchall()

        # =========================
        # TOP 5 EXPENSE (exclude transfer)
        # =========================
        cur.execute(
            f"""
            SELECT amount_idr, description, category
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND {date_filter}
            ORDER BY amount_idr DESC
            LIMIT 5
            """,
            (user_id, *extra_params)
        )
        top = cur.fetchall()

        # =========================
        # DAILY TREND (exclude transfer)
        # =========================
        cur.execute(
            f"""
            SELECT
                to_char(created_at,'YYYY-MM-DD') AS trx_date,
                SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND {date_filter}
            GROUP BY trx_date
            ORDER BY trx_date
            """,
            (user_id, *extra_params)
        )
        trend = cur.fetchall()

    # =========================
    # OUTPUT
    # =========================
    msg = (
        f"📊 *ANALYTICS — {label}*\n\n"
        f"⬆️ Pemasukan  : {income:,} IDR\n"
        f"⬇️ Pengeluaran: {expense:,} IDR\n"
        f"💰 Sisa       : {balance:,} IDR\n\n"
    )

    if categories:
        msg += "📂 *Pengeluaran per Kategori*\n"
        for c in categories:
            cat = c["category"].capitalize()
            msg += f"• {cat} : {c['total']:,} IDR\n"
        msg += "\n"

    if top:
        msg += "🚨 *Top 5 Pengeluaran Terbesar*\n"
        for t in top:
            cat = t["category"].capitalize()
            msg += (
                f"• {t['amount_idr']:,} IDR — "
                f"{t['description']} ({cat})\n"
            )
        msg += "\n"

    if trend:
        msg += "📈 *Trend Pengeluaran Harian*\n"
        for d in trend:
            msg += f"• {d['trx_date']} : {d['total']:,} IDR\n"

    await update.message.reply_text(msg, parse_mode="Markdown")
