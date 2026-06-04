from telegram import Update
from telegram.ext import ContextTypes
from datetime import datetime

from app.db.connection import db_cursor
from app.utils.decorators import with_user


@with_user
async def rekap(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    now = datetime.now()
    start = datetime(now.year, now.month, 1)

    with db_cursor(commit=False) as cur:
        # saldo awal
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN flow_type='INCOME' THEN amount_idr
                    WHEN flow_type='EXPENSE' THEN -amount_idr
                END
            ),0) AS saldo_awal
            FROM cash_flows
            WHERE user_id=%s AND created_at < %s
            """,
            (user_id, start)
        )
        saldo_awal = cur.fetchone()["saldo_awal"]

        # bulan ini (exclude inter-wallet transfers)
        cur.execute(
            """
            SELECT flow_type, SUM(amount_idr) total
            FROM cash_flows
            WHERE user_id=%s AND created_at >= %s
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
            GROUP BY flow_type
            """,
            (user_id, start)
        )

        income = expense = 0
        for row in cur.fetchall():
            if row["flow_type"] == "INCOME":
                income = row["total"]
            else:
                expense = row["total"]

    saldo_akhir = saldo_awal + income - expense

    await update.message.reply_text(
        f"📆 Rekap {now.strftime('%B %Y')}\n\n"
        f"Saldo awal: {saldo_awal:,} IDR\n\n"
        f"⬆️ Pemasukan: {income:,} IDR\n"
        f"⬇️ Pengeluaran: {expense:,} IDR\n\n"
        f"💰 Saldo akhir: {saldo_akhir:,} IDR"
    )
