import json
import os
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user

BACKUP_DIR = "backups"


@with_user
async def backup(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    os.makedirs(BACKUP_DIR, exist_ok=True)

    user = update.effective_user

    with db_cursor(commit=False) as cur:
        # cash flows
        cur.execute(
            "SELECT * FROM cash_flows WHERE user_id=%s ORDER BY created_at",
            (user_id,)
        )
        cash_flows = cur.fetchall()

        # investments
        cur.execute(
            "SELECT * FROM investment_transactions WHERE user_id=%s ORDER BY created_at",
            (user_id,)
        )
        investments = cur.fetchall()

        # wallets
        cur.execute(
            "SELECT * FROM wallets WHERE user_id=%s ORDER BY name",
            (user_id,)
        )
        wallets = cur.fetchall()

        # custom categories
        cur.execute(
            "SELECT * FROM user_categories WHERE user_id=%s ORDER BY name",
            (user_id,)
        )
        categories = cur.fetchall()

        # budgets
        cur.execute(
            "SELECT * FROM budgets WHERE user_id=%s",
            (user_id,)
        )
        budgets = cur.fetchall()

        # goals
        cur.execute(
            "SELECT * FROM goals WHERE user_id=%s",
            (user_id,)
        )
        goals = cur.fetchall()

        # recurring
        cur.execute(
            "SELECT * FROM recurring_transactions WHERE user_id=%s",
            (user_id,)
        )
        recurring = cur.fetchall()

        cur.execute(
            "SELECT * FROM cc_installments WHERE user_id=%s ORDER BY started_at, id",
            (user_id,),
        )
        cc_installments = cur.fetchall()

        # user settings
        cur.execute(
            "SELECT * FROM user_settings WHERE user_id=%s",
            (user_id,)
        )
        settings = cur.fetchall()

        cur.execute(
            "SELECT * FROM exchange_accounts WHERE user_id=%s ORDER BY label",
            (user_id,)
        )
        exchanges = cur.fetchall()

        cur.execute(
            "SELECT * FROM exchange_balances WHERE user_id=%s ORDER BY exchange_label, asset",
            (user_id,)
        )
        exchange_balances = cur.fetchall()

        cur.execute(
            "SELECT * FROM allocation_settings WHERE user_id=%s",
            (user_id,),
        )
        allocation_settings = cur.fetchall()

        cur.execute(
            "SELECT * FROM allocation_items WHERE user_id=%s ORDER BY item_type, name",
            (user_id,),
        )
        allocation_items = cur.fetchall()

        cur.execute(
            "SELECT * FROM networth_snapshots WHERE user_id=%s ORDER BY snapshot_date",
            (user_id,),
        )
        networth_snapshots = cur.fetchall()

    backup_data = {
        "meta": {
            "version": "3",
            "telegram_id": user.id,
            "username": user.username,
            "created_at": datetime.utcnow().isoformat()
        },
        "cash_flows": cash_flows,
        "investment_transactions": investments,
        "wallets": wallets,
        "user_categories": categories,
        "budgets": budgets,
        "goals": goals,
        "recurring_transactions": recurring,
        "cc_installments": cc_installments,
        "user_settings": settings,
        "exchange_accounts": exchanges,
        "exchange_balances": exchange_balances,
        "allocation_settings": allocation_settings,
        "allocation_items": allocation_items,
        "networth_snapshots": networth_snapshots,
    }

    filename = f"backup_{user.id}_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
    filepath = os.path.join(BACKUP_DIR, filename)

    # convert Decimal -> str
    def serializer(obj):
        return str(obj)

    with open(filepath, "w") as f:
        json.dump(backup_data, f, default=serializer, indent=2)

    with open(filepath, "rb") as f:
        await update.message.reply_document(
            document=f,
            filename=filename,
            caption="📦 *Backup v3 berhasil dibuat*\nSimpan file ini dengan aman.",
            parse_mode="Markdown"
        )
