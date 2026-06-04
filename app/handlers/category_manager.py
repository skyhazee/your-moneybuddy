from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.category import get_all_categories, EXPENSE_CATEGORIES


@with_user
async def kategori(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    cats = get_all_categories(user_id)

    msg = "📂 KATEGORI PENGELUARAN\n\n"
    msg += "Default:\n"
    for c in EXPENSE_CATEGORIES:
        msg += f"• {c}\n"

    # custom
    custom_expense = [c for c in cats["expense"] if c not in EXPENSE_CATEGORIES]
    if custom_expense:
        msg += "\nCustom:\n"
        for c in custom_expense:
            msg += f"• {c} ✨\n"

    msg += "\n📂 KATEGORI PEMASUKAN\n\n"
    for c in cats["income"]:
        msg += f"• {c}\n"

    await update.message.reply_text(msg)


@with_user
async def addkategori(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/addkategori <nama>` [income]\n\n"
            "Contoh:\n"
            "`/addkategori laundry`\n"
            "`/addkategori side_hustle income`",
            parse_mode="Markdown"
        )
        return

    name = context.args[0].lower()
    cat_type = "income" if len(context.args) > 1 and context.args[1].lower() == "income" else "expense"

    with db_cursor() as cur:
        try:
            cur.execute(
                """
                INSERT INTO user_categories (user_id, name, cat_type)
                VALUES (%s, %s, %s)
                """,
                (user_id, name, cat_type)
            )
        except Exception:
            await update.message.reply_text(
                f"❌ Kategori `{name}` sudah ada.",
                parse_mode="Markdown"
            )
            return

    await update.message.reply_text(
        f"✅ Kategori `{name}` ({cat_type}) berhasil ditambahkan!",
        parse_mode="Markdown"
    )


@with_user
async def delkategori(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/delkategori <nama>`\n\n"
            "Contoh: `/delkategori laundry`",
            parse_mode="Markdown"
        )
        return

    name = context.args[0].lower()

    with db_cursor() as cur:
        cur.execute(
            "DELETE FROM user_categories WHERE user_id=%s AND name=%s",
            (user_id, name)
        )
        if cur.rowcount == 0:
            await update.message.reply_text(
                f"❌ Kategori `{name}` tidak ditemukan.",
                parse_mode="Markdown"
            )
            return

    await update.message.reply_text(
        f"✅ Kategori `{name}` berhasil dihapus.",
        parse_mode="Markdown"
    )
