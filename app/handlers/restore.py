import json
import os
from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user

RESTORE_TMP_DIR = "restore_tmp"
os.makedirs(RESTORE_TMP_DIR, exist_ok=True)


def get_tmp_path(telegram_id: int) -> str:
    return os.path.join(RESTORE_TMP_DIR, f"{telegram_id}.json")


@with_user
async def restore(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    user = update.effective_user
    tmp_file = get_tmp_path(user.id)

    # STEP 1 — minta upload file
    if not context.args:
        await update.message.reply_text(
            "♻️ *RESTORE DATA*\n\n"
            "Silakan upload file backup (.json).\n\n"
            "Setelah file diupload, ketik:\n"
            "`/restore confirm`\n\n"
            "⚠️ Restore akan *menghapus data saat ini*.",
            parse_mode="Markdown"
        )
        return

    # STEP 2 — confirm restore
    if context.args[0].lower() != "confirm":
        await update.message.reply_text(
            "❌ Perintah tidak dikenali.\n"
            "Gunakan `/restore confirm`",
            parse_mode="Markdown"
        )
        return

    if not os.path.exists(tmp_file):
        await update.message.reply_text(
            "❌ File backup belum diupload.",
            parse_mode="Markdown"
        )
        return

    # LOAD FILE
    with open(tmp_file, "r") as f:
        data = json.load(f)

    with db_cursor() as cur:
        # HAPUS DATA LAMA
        cur.execute("DELETE FROM cash_flows WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM investment_transactions WHERE user_id=%s", (user_id,))
        # Clean v3 tables (if they exist in backup or not)
        cur.execute("DELETE FROM budgets WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM goals WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM cc_installments WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM recurring_transactions WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM exchange_accounts WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM exchange_balances WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM allocation_items WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM allocation_settings WHERE user_id=%s", (user_id,))
        cur.execute("DELETE FROM networth_snapshots WHERE user_id=%s", (user_id,))

        # RESTORE CASH FLOW (backward compatible with v2)
        for row in data.get("cash_flows", []):
            cur.execute(
                """
                INSERT INTO cash_flows
                (user_id, flow_type, amount_idr, category, method, description, wallet,
                 original_currency, original_amount, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    user_id,
                    row["flow_type"],
                    row["amount_idr"],
                    row["category"],
                    row["method"],
                    row["description"],
                    row.get("wallet", "sinarmas"),
                    row.get("original_currency"),
                    row.get("original_amount"),
                    row["created_at"],
                )
            )

        # RESTORE INVESTMENT (backward compatible)
        for row in data.get("investment_transactions", []):
            cur.execute(
                """
                INSERT INTO investment_transactions
                (user_id, asset_class, symbol, side, quantity, price, currency, note, location, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    user_id,
                    row["asset_class"],
                    row.get("symbol"),
                    row["side"],
                    row["quantity"],
                    row["price"],
                    row["currency"],
                    row.get("note"),
                    row.get("location"),
                    row["created_at"],
                )
            )

        # RESTORE v3 TABLES (only if present in backup)
        for row in data.get("budgets", []):
            cur.execute(
                """
                INSERT INTO budgets
                (user_id, category, amount, month)
                VALUES (%s,%s,%s,%s)
                """,
                (user_id, row.get("category"), row["amount"], row.get("month"))
            )

        for row in data.get("goals", []):
            cur.execute(
                """
                INSERT INTO goals
                (user_id, name, target_amount, current_amount, created_at)
                VALUES (%s,%s,%s,%s,%s)
                """,
                (user_id, row["name"], row["target_amount"],
                 row.get("current_amount", 0), row.get("created_at"))
            )

        for row in data.get("recurring_transactions", []):
            cur.execute(
                """
                INSERT INTO recurring_transactions
                (user_id, flow_type, amount_idr, category, description, wallet,
                 day_of_month, recurring_type, is_active)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (user_id, row["flow_type"], row["amount_idr"],
                 row.get("category"), row.get("description"),
                 row.get("wallet"), row.get("day_of_month", 1),
                 row.get("recurring_type", "recurring"),
                 row.get("is_active", True))
            )

        for row in data.get("cc_installments", []):
            cur.execute(
                """
                INSERT INTO cc_installments
                (user_id, cc_name, cash_flow_id, description, category, total_amount,
                 tenor_months, remaining_months, monthly_amount, amount_paid, is_active, started_at,
                 created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    user_id,
                    row["cc_name"],
                    None,
                    row["description"],
                    row.get("category", "cicilan"),
                    row["total_amount"],
                    row["tenor_months"],
                    row.get("remaining_months", row["tenor_months"]),
                    row["monthly_amount"],
                    row.get("amount_paid", 0),
                    row.get("is_active", True),
                    row.get("started_at"),
                    row.get("created_at"),
                    row.get("updated_at"),
                )
            )

        # RESTORE WALLETS (only if present)
        if data.get("wallets"):
            cur.execute("DELETE FROM wallets WHERE user_id=%s", (user_id,))
            for row in data["wallets"]:
                cur.execute(
                    """
                    INSERT INTO wallets
                    (user_id, name, display_name, emoji, is_default, currency, wallet_type)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, name) DO NOTHING
                    """,
                    (user_id, row["name"], row["display_name"],
                     row.get("emoji", "💳"), row.get("is_default", False),
                     row.get("currency", "IDR"), row.get("wallet_type", "cash"))
                )

        # RESTORE CUSTOM CATEGORIES (only if present)
        if data.get("user_categories"):
            cur.execute("DELETE FROM user_categories WHERE user_id=%s", (user_id,))
            for row in data["user_categories"]:
                cur.execute(
                    """
                    INSERT INTO user_categories
                    (user_id, name, cat_type)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (user_id, name) DO NOTHING
                    """,
                    (user_id, row["name"], row.get("cat_type", "expense"))
                )

        for row in data.get("exchange_accounts", []):
            cur.execute(
                """
                INSERT INTO exchange_accounts
                (user_id, provider, label, is_active, api_key, api_secret, passphrase,
                 last_synced_at, sync_error, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, label) DO NOTHING
                """,
                (user_id, row["provider"], row["label"],
                 row.get("is_active", True), row.get("api_key"), row.get("api_secret"),
                 row.get("passphrase"), row.get("last_synced_at"), row.get("sync_error"),
                 row.get("created_at"))
            )

        for row in data.get("exchange_balances", []):
            cur.execute(
                """
                INSERT INTO exchange_balances
                (user_id, exchange_label, provider, asset, quantity, usd_value,
                 avg_buy_usd, cost_usd, fetched_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, exchange_label, asset) DO NOTHING
                """,
                (user_id, row["exchange_label"], row["provider"], row["asset"],
                 row["quantity"], row.get("usd_value"), row.get("avg_buy_usd"),
                 row.get("cost_usd"), row.get("fetched_at"))
            )

        for row in data.get("allocation_settings", []):
            cur.execute(
                """
                INSERT INTO allocation_settings
                (user_id, income_amount, created_at, updated_at)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE
                SET income_amount=EXCLUDED.income_amount,
                    updated_at=EXCLUDED.updated_at
                """,
                (user_id, row.get("income_amount", 0),
                 row.get("created_at"), row.get("updated_at"))
            )

        for row in data.get("allocation_items", []):
            cur.execute(
                """
                INSERT INTO allocation_items
                (user_id, name, amount, item_type, category, wallet, day_of_month,
                 is_active, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, name) DO NOTHING
                """,
                (user_id, row["name"], row["amount"], row["item_type"],
                 row.get("category"), row.get("wallet"), row.get("day_of_month"),
                 row.get("is_active", True), row.get("created_at"), row.get("updated_at"))
            )

        for row in data.get("networth_snapshots", []):
            cur.execute(
                """
                INSERT INTO networth_snapshots
                (user_id, snapshot_date, assets_total, liabilities_total, net_worth,
                 wallet_total, obligasi_total, pasar_uang_total, saham_total, crypto_total, exchange_total,
                 created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, snapshot_date) DO UPDATE
                SET assets_total=EXCLUDED.assets_total,
                    liabilities_total=EXCLUDED.liabilities_total,
                    net_worth=EXCLUDED.net_worth,
                    wallet_total=EXCLUDED.wallet_total,
                    obligasi_total=EXCLUDED.obligasi_total,
                    pasar_uang_total=EXCLUDED.pasar_uang_total,
                    saham_total=EXCLUDED.saham_total,
                    crypto_total=EXCLUDED.crypto_total,
                    exchange_total=EXCLUDED.exchange_total,
                    updated_at=EXCLUDED.updated_at
                """,
                (
                    user_id,
                    row["snapshot_date"],
                    row.get("assets_total", 0),
                    row.get("liabilities_total", 0),
                    row.get("net_worth", 0),
                    row.get("wallet_total", 0),
                    row.get("obligasi_total", 0),
                    row.get("pasar_uang_total", 0),
                    row.get("saham_total", 0),
                    row.get("crypto_total", 0),
                    row.get("exchange_total", 0),
                    row.get("created_at"),
                    row.get("updated_at"),
                )
            )

    os.remove(tmp_file)

    await update.message.reply_text(
        "✅ *RESTORE BERHASIL*\n\n"
        "Semua data telah dipulihkan dengan aman.",
        parse_mode="Markdown"
    )


async def handle_backup_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.document:
        return

    doc = update.message.document
    if not doc.file_name.endswith(".json"):
        await update.message.reply_text("❌ File harus berformat .json")
        return

    user = update.effective_user
    tmp_file = get_tmp_path(user.id)

    file = await doc.get_file()
    await file.download_to_drive(tmp_file)

    await update.message.reply_text(
        "📂 File backup diterima.\n"
        "Ketik `/restore confirm` untuk melanjutkan.",
        parse_mode="Markdown"
    )
