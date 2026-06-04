import os
import logging

from dotenv import load_dotenv
from telegram import BotCommand
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)

from app.db.connection import get_connection, close_pool


BOT_COMMANDS = [
    BotCommand("start", "Mulai MoneyBuddy"),
    BotCommand("command", "Daftar semua command"),
    BotCommand("gaji", "Catat gaji"),
    BotCommand("pemasukan", "Catat pemasukan lain"),
    BotCommand("beli", "Catat pengeluaran"),
    BotCommand("saldo", "Cek saldo dompet"),
    BotCommand("transfer", "Transfer antar dompet"),
    BotCommand("wallets", "List dompet"),
    BotCommand("adjust", "Penyesuaian saldo aktual"),
    BotCommand("addwallet", "Tambah dompet"),
    BotCommand("delwallet", "Hapus dompet"),
    BotCommand("defaultwallet", "Set default wallet"),
    BotCommand("kategori", "List kategori"),
    BotCommand("addkategori", "Tambah kategori"),
    BotCommand("delkategori", "Hapus kategori"),
    BotCommand("crypto", "Crypto holdings / buy / sell"),
    BotCommand("exchange", "List exchange/lokasi"),
    BotCommand("addexchange", "Tambah exchange/lokasi"),
    BotCommand("delexchange", "Hapus exchange/lokasi"),
    BotCommand("setexchangeapi", "Set API read-only exchange"),
    BotCommand("clearexchangeapi", "Hapus API exchange"),
    BotCommand("syncexchange", "Sync balance exchange"),
    BotCommand("exchangebal", "Balance & PnL exchange"),
    BotCommand("reksadana", "Reksadana Bibit buy / sell / search"),
    BotCommand("obligasi", "Obligasi buy / sell"),
    BotCommand("pasaruang", "Pasar uang buy / sell"),
    BotCommand("porto", "Portofolio lengkap"),
    BotCommand("pnl", "Profit & Loss crypto"),
    BotCommand("stat", "Statistik keuangan"),
    BotCommand("chart", "Chart visual (pie/bar)"),
    BotCommand("rekap", "Rekap bulanan"),
    BotCommand("allocation", "Rencana alokasi gaji"),
    BotCommand("alokasi", "Rencana alokasi gaji"),
    BotCommand("smartbudget", "Analisis budget pintar"),
    BotCommand("networth", "Snapshot & histori net worth"),
    BotCommand("budget", "Budget (sekali set, berlaku terus)"),
    BotCommand("goal", "Financial goals"),
    BotCommand("recurring", "Transaksi berulang"),
    BotCommand("cari", "Cari transaksi"),
    BotCommand("filter", "Filter by kategori"),
    BotCommand("last", "Transaksi terakhir"),
    BotCommand("edit", "Edit transaksi"),
    BotCommand("adjustinv", "Sesuaikan NAB/unit investasi"),
    BotCommand("hapus", "Hapus transaksi"),
    BotCommand("undo", "Undo terakhir"),
    BotCommand("export", "Export CSV / PDF"),
    BotCommand("backup", "Download backup JSON"),
    BotCommand("restore", "Restore dari backup"),
    BotCommand("reminder", "Reminder harian"),
    BotCommand("payday", "Set tanggal gajian"),
    BotCommand("cc", "Credit cards"),
    BotCommand("cicilancc", "Catat cicilan credit card"),
    BotCommand("addcc", "Tambah credit card"),
    BotCommand("delcc", "Hapus credit card"),
    BotCommand("limitcc", "Set limit CC"),
    BotCommand("bayarcc", "Bayar tagihan CC"),
    BotCommand("mode", "Conversation / command mode"),
    BotCommand("reset", "Hapus semua data"),
]
from app.utils.logger import setup_logging

# ===== CASHFLOW =====
from app.handlers.cash import gaji, beli, pemasukan

# ===== INVESTASI =====
from app.handlers.investment import crypto, obligasi, pasaruang, reksadana
from app.handlers.exchange import (
    addexchange,
    clearexchangeapi,
    delexchange,
    exchange,
    exchangebal,
    setexchangeapi,
    sync_exchange_job,
    syncexchange,
)

# ===== SUMMARY =====
from app.handlers.pnl import pnl
from app.handlers.rekap import rekap
from app.handlers.porto import porto
from app.handlers.saldo import saldo
from app.handlers.analytics import stat
from app.handlers.allocation import allocation
from app.handlers.networth import networth, snapshot_networth_job
from app.handlers.smart_budget import smartbudget

# ===== UTILITIES =====
from app.handlers.export import export
from app.handlers.undo import undo
from app.handlers.reset import reset, handle_reset_callback
from app.handlers.command import command_list
from app.handlers.transaction import last, hapus, edit, handle_delete_callback, adjustinv
from app.handlers.transfer import transfer
from app.handlers.start import start
from app.handlers.backup import backup
from app.handlers.restore import restore, handle_backup_file

# ===== WALLET MANAGEMENT =====
from app.handlers.wallet_manager import addwallet, wallets, delwallet, defaultwallet
from app.handlers.adjust import adjust

# ===== CATEGORY MANAGEMENT =====
from app.handlers.category_manager import addkategori, kategori, delkategori

# ===== MENU KEYBOARD =====
from app.handlers.menu import handle_menu

# ===== NEW v3 FEATURES =====
from app.handlers.budget import budget
from app.handlers.search import cari, filter_tx
from app.handlers.goal import goal
from app.handlers.recurring import recurring, process_recurring_transactions, check_recurring_daily
from app.handlers.reminder import reminder, send_reminders, payday
from app.handlers.chart import chart
from app.handlers.conversation import mode

# ===== CREDIT CARD =====
from app.handlers.cc import cc, cicilancc, addcc, delcc, limitcc, bayarcc

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")

logger = logging.getLogger(__name__)


async def error_handler(update, context):
    """Global error handler — user always gets feedback."""
    logger.error("Exception: %s", context.error, exc_info=context.error)

    if update and update.effective_message:
        try:
            await update.effective_message.reply_text(
                "⚠️ Terjadi kesalahan. Coba lagi nanti.\n\n"
                f"Error: `{str(context.error)[:100]}`",
                parse_mode="Markdown"
            )
        except Exception:
            pass


async def post_init(application):
    """Register bot commands with Telegram on startup."""
    await application.bot.set_my_commands(BOT_COMMANDS)
    logger.info("Bot commands registered with Telegram")


def main():
    setup_logging()

    # Test database connection
    conn = get_connection()
    from app.db.connection import put_connection
    put_connection(conn)

    # Process any pending recurring transactions on startup
    try:
        executed = process_recurring_transactions()
        if executed:
            logger.info("Processed %d recurring transactions", len(executed))
    except Exception as e:
        logger.warning("Failed to process recurring: %s", e)

    app = ApplicationBuilder().token(BOT_TOKEN).post_init(post_init).build()

    # ===== ERROR HANDLER =====
    app.add_error_handler(error_handler)

    # ===== START =====
    app.add_handler(CommandHandler("start", start))

    # ===== CASHFLOW =====
    app.add_handler(CommandHandler("gaji", gaji))
    app.add_handler(CommandHandler("pemasukan", pemasukan))
    app.add_handler(CommandHandler("beli", beli))

    # ===== DOMPET =====
    app.add_handler(CommandHandler("saldo", saldo))
    app.add_handler(CommandHandler("transfer", transfer))
    app.add_handler(CommandHandler("adjust", adjust))
    app.add_handler(CommandHandler("addwallet", addwallet))
    app.add_handler(CommandHandler("wallets", wallets))
    app.add_handler(CommandHandler("delwallet", delwallet))
    app.add_handler(CommandHandler("defaultwallet", defaultwallet))

    # ===== KATEGORI =====
    app.add_handler(CommandHandler("addkategori", addkategori))
    app.add_handler(CommandHandler("kategori", kategori))
    app.add_handler(CommandHandler("delkategori", delkategori))

    # ===== INVESTASI =====
    app.add_handler(CommandHandler("crypto", crypto))
    app.add_handler(CommandHandler("exchange", exchange))
    app.add_handler(CommandHandler("addexchange", addexchange))
    app.add_handler(CommandHandler("delexchange", delexchange))
    app.add_handler(CommandHandler("setexchangeapi", setexchangeapi))
    app.add_handler(CommandHandler("clearexchangeapi", clearexchangeapi))
    app.add_handler(CommandHandler("syncexchange", syncexchange))
    app.add_handler(CommandHandler("exchangebal", exchangebal))
    app.add_handler(CommandHandler("reksadana", reksadana))
    app.add_handler(CommandHandler("obligasi", obligasi))
    app.add_handler(CommandHandler("pasaruang", pasaruang))

    # ===== SUMMARY =====
    app.add_handler(CommandHandler("pnl", pnl))
    app.add_handler(CommandHandler("rekap", rekap))
    app.add_handler(CommandHandler("allocation", allocation))
    app.add_handler(CommandHandler("alloccation", allocation))
    app.add_handler(CommandHandler("alokasi", allocation))
    app.add_handler(CommandHandler("smartbudget", smartbudget))
    app.add_handler(CommandHandler("networth", networth))
    app.add_handler(CommandHandler("porto", porto))
    app.add_handler(CommandHandler("stat", stat))

    # ===== TRANSAKSI =====
    app.add_handler(CommandHandler("last", last))
    app.add_handler(CommandHandler("hapus", hapus))
    app.add_handler(CommandHandler("edit", edit))
    app.add_handler(CommandHandler("adjustinv", adjustinv))
    app.add_handler(CommandHandler("undo", undo))

    # ===== v3 FEATURES =====
    app.add_handler(CommandHandler("budget", budget))
    app.add_handler(CommandHandler("cari", cari))
    app.add_handler(CommandHandler("filter", filter_tx))
    app.add_handler(CommandHandler("goal", goal))
    app.add_handler(CommandHandler("recurring", recurring))
    app.add_handler(CommandHandler("reminder", reminder))
    app.add_handler(CommandHandler("payday", payday))
    app.add_handler(CommandHandler("chart", chart))
    app.add_handler(CommandHandler("mode", mode))

    # ===== CREDIT CARD =====
    app.add_handler(CommandHandler("cc", cc))
    app.add_handler(CommandHandler("cicilancc", cicilancc))
    app.add_handler(CommandHandler("addcc", addcc))
    app.add_handler(CommandHandler("delcc", delcc))
    app.add_handler(CommandHandler("limitcc", limitcc))
    app.add_handler(CommandHandler("bayarcc", bayarcc))

    # ===== UTIL =====
    app.add_handler(CommandHandler("backup", backup))
    app.add_handler(CommandHandler("restore", restore))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CommandHandler("command", command_list))
    app.add_handler(CommandHandler("export", export))

    # ===== INLINE KEYBOARD CALLBACKS =====
    app.add_handler(CallbackQueryHandler(handle_delete_callback, pattern=r"^del_"))
    app.add_handler(CallbackQueryHandler(handle_reset_callback, pattern=r"^reset_"))

    # ===== MENU KEYBOARD + CONVERSATION MODE =====
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND, handle_menu
    ))

    # ===== HANDLE FILE UPLOAD (RESTORE) =====
    app.add_handler(MessageHandler(filters.Document.ALL, handle_backup_file))

    # ===== DAILY JOBS =====
    job_queue = app.job_queue
    if job_queue:
        # Check reminders every minute
        job_queue.run_repeating(send_reminders, interval=60, first=10)
        # Check recurring transactions every minute (executes at 00:01 WIB)
        job_queue.run_repeating(check_recurring_daily, interval=60, first=30)
        # Sync configured read-only exchange balances every 30 minutes
        job_queue.run_repeating(sync_exchange_job, interval=1800, first=120)
        # Refresh one net worth snapshot per user a few times per day.
        job_queue.run_repeating(snapshot_networth_job, interval=21600, first=300)

    logger.info("🤖 MoneyBuddy v3 running...")
    print("🤖 MoneyBuddy v3 running...")
    app.run_polling()


if __name__ == "__main__":
    main()
