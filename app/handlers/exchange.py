import logging
from decimal import Decimal

from telegram import Update
from telegram.ext import ContextTypes

from app.services.price_service import get_usd_idr
from app.utils.decorators import with_user
from app.utils.exchange import (
    SUPPORTED_SYNC_PROVIDERS,
    add_exchange,
    clear_exchange_api,
    delete_exchange,
    get_exchange_balances,
    get_user_exchanges,
    is_displayable_balance,
    set_exchange_api,
    sync_all_configured_exchanges,
    sync_exchange_account,
    sync_user_configured_exchanges,
)

logger = logging.getLogger(__name__)


def _fmt_usd(value: Decimal | None) -> str:
    if value is None:
        return "-"
    return f"${value:,.2f}"


def _fmt_qty(value: Decimal) -> str:
    if value == value.to_integral():
        return f"{int(value):,}"
    return f"{value.normalize():f}".rstrip("0").rstrip(".")


def _parse_exchange_api_args(args: list[str], user_id: int):
    exchanges = get_user_exchanges(user_id)
    lowered = [arg.lower() for arg in args]

    best = None
    for ex in exchanges:
        label_parts = ex["label"].lower().split()
        if lowered[:len(label_parts)] == label_parts:
            if best is None or len(label_parts) > best[0]:
                best = (len(label_parts), ex)

    if not best:
        return None, None, None, None

    label_len, exchange_row = best
    tail = args[label_len:]
    if len(tail) < 2:
        return exchange_row["label"], None, None, None

    api_key = tail[0]
    api_secret = tail[1]
    passphrase = tail[2] if len(tail) > 2 else None
    return exchange_row["label"], api_key, api_secret, passphrase


async def _build_exchange_balance_message(user_id: int, label: str | None = None) -> str:
    balances = get_exchange_balances(user_id, label)
    usd_idr = await get_usd_idr()

    if not balances:
        return (
            "📭 Belum ada snapshot balance.\n\n"
            "Jalankan sync dulu:\n"
            "`/syncexchange <label>` atau `/syncexchange all`"
        )

    grouped = {}
    hidden_count = 0
    for row in balances:
        if not is_displayable_balance(row):
            hidden_count += 1
            continue
        grouped.setdefault(row["exchange_label"], []).append(row)

    if not grouped:
        return (
            "📭 Snapshot balance ada, tapi semua asset bernilai di bawah $1.\n\n"
            "Total dust disembunyikan dari tampilan."
        )

    total_usd = Decimal("0")
    total_cost = Decimal("0")
    total_pnl = Decimal("0")

    msg = "🏦 *EXCHANGE BALANCE & PnL*\n\n"

    for exchange_label, rows in grouped.items():
        msg += f"*{exchange_label}*\n"
        for row in rows:
            asset = row["asset"].upper()
            qty = Decimal(row["quantity"])
            usd_value = Decimal(row["usd_value"]) if row["usd_value"] is not None else None
            avg_buy = Decimal(row["avg_buy_usd"]) if row.get("avg_buy_usd") is not None else None
            cost = Decimal(row["cost_usd"]) if row.get("cost_usd") is not None else None

            pnl_text = "PnL: -"
            if usd_value is not None:
                total_usd += usd_value
                if cost is None and avg_buy is not None:
                    cost = qty * avg_buy
                if cost is not None:
                    pnl = usd_value - cost
                    pnl_pct = (pnl / cost * 100) if cost > 0 else Decimal("0")
                    total_cost += cost
                    total_pnl += pnl
                    sign = "🟢" if pnl >= 0 else "🔴"
                    pnl_text = f"{sign} PnL: {_fmt_usd(pnl)} ({pnl_pct:+.1f}%)"

            avg_text = _fmt_usd(avg_buy) if avg_buy is not None else "-"
            msg += (
                f"• {asset}: {_fmt_qty(qty)}\n"
                f"  Value: {_fmt_usd(usd_value)} | Avg: {avg_text}\n"
                f"  {pnl_text}\n"
            )
        msg += "\n"

    total_idr = total_usd * usd_idr
    msg += "━━━━━━━━━━━━━━\n"
    msg += f"Total Value: {_fmt_usd(total_usd)} / {total_idr:,.0f} IDR\n"
    if total_cost > 0:
        total_pct = total_pnl / total_cost * 100
        msg += f"Total PnL: {_fmt_usd(total_pnl)} ({total_pct:+.1f}%)\n"
    if hidden_count:
        msg += f"Hidden dust: {hidden_count} asset < $1\n"
    msg += f"Kurs USD/IDR: {usd_idr:,.0f}"
    return msg


@with_user
async def exchange(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    rows = get_user_exchanges(user_id)

    if not rows:
        await update.message.reply_text(
            "🏦 Belum ada exchange.\n\n"
            "Tambah:\n"
            "`/addexchange okx`\n"
            "`/addexchange binance Binance Spot`\n"
            "`/addexchange phantom Phantom Wallet`",
            parse_mode="Markdown",
        )
        return

    msg = "🏦 *EXCHANGE / LOKASI INVESTASI*\n\n"
    for r in rows:
        status = "✅" if r["is_active"] else "⏸"
        api = "🔐 API set" if r["has_api_key"] else "manual"
        synced = r["last_synced_at"].strftime("%d %b %H:%M") if r["last_synced_at"] else "belum sync"
        err = f"\n   ⚠️ {r['sync_error'][:80]}" if r.get("sync_error") else ""
        msg += (
            f"{status} *{r['label']}*\n"
            f"   Provider: `{r['provider']}` | {api}\n"
            f"   Last sync: {synced}{err}\n\n"
        )

    msg += (
        "Tambah API read-only:\n"
        "`/setexchangeapi <label> <api_key> <secret> [passphrase]`\n\n"
        "Sync:\n"
        "`/syncexchange all`\n"
        "`/exchangebal`"
    )
    await update.message.reply_text(msg, parse_mode="Markdown")


@with_user
async def addexchange(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/addexchange <provider> [label]`\n\n"
            "Contoh:\n"
            "`/addexchange okx`\n"
            "`/addexchange binance Binance Spot`\n"
            "`/addexchange phantom Phantom Wallet`",
            parse_mode="Markdown",
        )
        return

    provider = context.args[0]
    label = " ".join(context.args[1:]) if len(context.args) > 1 else None

    success = add_exchange(user_id, provider, label)
    if success:
        display = label or provider.upper()
        await update.message.reply_text(
            f"✅ Exchange `{display}` berhasil ditambahkan.\n\n"
            f"Sync API otomatis baru support: {', '.join(sorted(SUPPORTED_SYNC_PROVIDERS))}.\n"
            "Gunakan API key read-only tanpa trade/withdraw.",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            "❌ Exchange dengan label itu sudah ada.",
            parse_mode="Markdown",
        )


@with_user
async def delexchange(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/delexchange <label>`\n\n"
            "Contoh:\n"
            "`/delexchange OKX`\n"
            "`/delexchange Binance Spot`",
            parse_mode="Markdown",
        )
        return

    label = " ".join(context.args)
    success = delete_exchange(user_id, label)
    if success:
        await update.message.reply_text(
            f"✅ Exchange `{label}` berhasil dihapus.",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            f"❌ Exchange `{label}` tidak ditemukan.",
            parse_mode="Markdown",
        )


@with_user
async def setexchangeapi(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) < 3:
        await update.message.reply_text(
            "❌ Format: `/setexchangeapi <label> <api_key> <secret> [passphrase]`\n\n"
            "Contoh Binance:\n"
            "`/setexchangeapi Binance Spot APIKEY SECRET`\n\n"
            "Contoh OKX:\n"
            "`/setexchangeapi OKX APIKEY SECRET PASSPHRASE`\n\n"
            "Pastikan key read-only, tanpa trade dan tanpa withdraw.",
            parse_mode="Markdown",
        )
        return

    label, api_key, api_secret, passphrase = _parse_exchange_api_args(context.args, user_id)
    if not label or not api_key or not api_secret:
        await update.message.reply_text(
            "❌ Label exchange tidak ditemukan atau argumen kurang.\n\n"
            "Cek label: /exchange\n"
            "Format: `/setexchangeapi <label> <api_key> <secret> [passphrase]`",
            parse_mode="Markdown",
        )
        return

    success = set_exchange_api(user_id, label, api_key, api_secret, passphrase)
    if success:
        try:
            await update.message.delete()
        except Exception:
            pass
        await update.message.reply_text(
            f"✅ API key untuk `{label}` tersimpan.\n\n"
            "Jalankan sync:\n"
            f"`/syncexchange {label}`",
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            f"❌ Exchange `{label}` tidak ditemukan. Tambahkan dulu dengan /addexchange.",
            parse_mode="Markdown",
        )


@with_user
async def clearexchangeapi(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format: `/clearexchangeapi <label>`",
            parse_mode="Markdown",
        )
        return

    label = " ".join(context.args)
    success = clear_exchange_api(user_id, label)
    if success:
        await update.message.reply_text(f"✅ API key `{label}` dihapus.", parse_mode="Markdown")
    else:
        await update.message.reply_text(f"❌ Exchange `{label}` tidak ditemukan.", parse_mode="Markdown")


@with_user
async def syncexchange(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if not context.args:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/syncexchange <label>`\n"
            "`/syncexchange all`",
            parse_mode="Markdown",
        )
        return

    label = " ".join(context.args)
    if label.lower() == "all":
        results = await sync_user_configured_exchanges(user_id)
        if not results:
            await update.message.reply_text("📭 Belum ada exchange dengan API key.")
            return

        msg = "🔄 *SYNC EXCHANGE*\n\n"
        for _, exchange_label, count, error in results:
            if error:
                msg += f"❌ {exchange_label}: {error[:120]}\n"
            else:
                msg += f"✅ {exchange_label}: {count} asset\n"
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    count, error = await sync_exchange_account(user_id, label)
    if error:
        await update.message.reply_text(f"❌ Sync `{label}` gagal:\n{error}", parse_mode="Markdown")
        return

    await update.message.reply_text(
        f"✅ Sync `{label}` berhasil: {count} asset.",
        parse_mode="Markdown",
    )


@with_user
async def exchangebal(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    label = " ".join(context.args) if context.args else None
    msg = await _build_exchange_balance_message(user_id, label)
    await update.message.reply_text(msg, parse_mode="Markdown")


async def sync_exchange_job(context):
    """Background sync for all configured read-only exchange accounts."""
    results = await sync_all_configured_exchanges()
    for user_id, label, count, error in results:
        if error:
            continue
        # Keep logs light; no Telegram spam.
        logger.info("Synced exchange %s for user %s: %s assets", label, user_id, count)
