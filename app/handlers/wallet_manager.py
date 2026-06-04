from telegram import Update
from telegram.ext import ContextTypes

from app.utils.decorators import with_user
from app.utils.wallet import (
    SUPPORTED_WALLET_CURRENCIES,
    add_wallet,
    delete_wallet,
    get_user_wallets,
    set_default_wallet,
)


@with_user
async def wallets(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    wallet_list = get_user_wallets(user_id)

    if not wallet_list:
        await update.message.reply_text("📭 Belum ada dompet.")
        return

    msg = "💼 *DOMPET KAMU*\n\n"
    for w in wallet_list:
        default_tag = " ⭐ (default)" if w["is_default"] else ""
        msg += f"{w['emoji']} {w['display_name']} ({w['currency']}){default_tag}\n"

    await update.message.reply_text(msg, parse_mode="Markdown")


@with_user
async def addwallet(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/addwallet <nama> [currency] [emoji]`\n\n"
            "Contoh:\n"
            "`/addwallet bca`\n"
            "`/addwallet redotpay usd`\n"
            "`/addwallet redotpay usd 💳`",
            parse_mode="Markdown",
        )
        return

    name = context.args[0].lower()
    currency = "IDR"
    emoji = "💳"

    if len(context.args) > 1:
        second = context.args[1].upper()
        if second in SUPPORTED_WALLET_CURRENCIES:
            currency = second
            if len(context.args) > 2:
                emoji = context.args[2]
        else:
            emoji = context.args[1]

    success = add_wallet(user_id, name, emoji=emoji, currency=currency)

    if success:
        await update.message.reply_text(
            f"✅ Dompet `{name}` berhasil ditambahkan!\n"
            f"Currency: *{currency}*",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            f"❌ Dompet `{name}` sudah ada.",
            parse_mode="Markdown",
        )


@with_user
async def delwallet(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/delwallet <nama>`\n\n"
            "Contoh: `/delwallet neobank`",
            parse_mode="Markdown",
        )
        return

    name = context.args[0].lower()
    result = delete_wallet(user_id, name)

    messages = {
        "ok": f"✅ Dompet `{name}` berhasil dihapus.",
        "not_found": f"❌ Dompet `{name}` tidak ditemukan.",
        "is_default": f"❌ Tidak bisa hapus dompet default.\nGanti default dulu: `/defaultwallet <nama_lain>`",
        "has_balance": f"❌ Dompet `{name}` masih ada saldo.\nKosongkan dulu via /transfer.",
    }

    await update.message.reply_text(
        messages.get(result, "❌ Error."),
        parse_mode="Markdown",
    )


@with_user
async def defaultwallet(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/defaultwallet <nama>`\n\n"
            "Contoh: `/defaultwallet bca`",
            parse_mode="Markdown",
        )
        return

    name = context.args[0].lower()
    success = set_default_wallet(user_id, name)

    if success:
        await update.message.reply_text(
            f"⭐ Default wallet: `{name}`",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            f"❌ Dompet `{name}` tidak ditemukan.",
            parse_mode="Markdown",
        )
