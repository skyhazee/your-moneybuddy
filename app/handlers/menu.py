from telegram import KeyboardButton, ReplyKeyboardMarkup, Update
from telegram.ext import ContextTypes

from app.handlers.analytics import stat
from app.handlers.allocation import allocation
from app.handlers.backup import backup
from app.handlers.budget import budget
from app.handlers.cash import beli, gaji, pemasukan
from app.handlers.category_manager import addkategori, delkategori, kategori
from app.handlers.cc import addcc, bayarcc, cc, cicilancc, delcc, limitcc
from app.handlers.chart import chart
from app.handlers.command import command_list
from app.handlers.conversation import handle_conversation_mode, mode
from app.handlers.export import export
from app.handlers.exchange import (
    addexchange,
    clearexchangeapi,
    delexchange,
    exchange,
    exchangebal,
    setexchangeapi,
    syncexchange,
)
from app.handlers.goal import goal
from app.handlers.investment import crypto, obligasi, pasaruang, reksadana
from app.handlers.networth import networth
from app.handlers.pnl import pnl
from app.handlers.porto import porto
from app.handlers.recurring import recurring
from app.handlers.rekap import rekap
from app.handlers.reminder import payday, reminder
from app.handlers.reset import reset
from app.handlers.saldo import saldo
from app.handlers.search import cari, filter_tx
from app.handlers.smart_budget import smartbudget
from app.handlers.transaction import edit, hapus, last, adjustinv
from app.handlers.transfer import transfer
from app.handlers.undo import undo
from app.handlers.wallet_manager import addwallet, defaultwallet, delwallet, wallets
from app.handlers.adjust import adjust


def _keyboard(rows: list[list[str]], placeholder: str = "Pilih menu...") -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [[KeyboardButton(label) for label in row] for row in rows],
        resize_keyboard=True,
        input_field_placeholder=placeholder,
    )


MAIN_KEYBOARD = _keyboard(
    [
        ["💰 Cashflow", "💼 Dompet", "💳 Credit Card"],
        ["📊 Laporan", "🎯 Budget", "🪙 Investasi"],
        ["🧾 Transaksi", "⚙️ Tools", "📖 Bantuan"],
    ],
    "Pilih menu utama atau ketik transaksi...",
)

FLOW_CANCEL_KEYBOARD = _keyboard(
    [
        ["❌ Batal", "⬅️ Menu Utama"],
    ],
    "Ketik input atau batalkan...",
)


MENU_PAGES = {
    "💰 Cashflow": {
        "title": "💰 *CASHFLOW*",
        "body": (
            "Pilih aksi di bawah.\n\n"
            "Untuk *Saldo Awal*, isi jumlah awal dompet kamu. Bot akan mencatatnya sebagai pemasukan awal."
        ),
        "keyboard": _keyboard(
            [
                ["💸 Catat Beli", "💵 Catat Pemasukan"],
                ["🏦 Gaji", "📌 Saldo Awal"],
                ["💼 Lihat Saldo", "🔄 Transfer"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "💼 Dompet": {
        "title": "💼 *DOMPET & KATEGORI*",
        "body": "Kelola dompet, default wallet, dan kategori transaksi.",
        "keyboard": _keyboard(
            [
                ["💼 List Wallet", "➕ Tambah Wallet"],
                ["⭐ Set Default Wallet", "⚖️ Adjust Saldo"],
                ["🗑 Hapus Wallet"],
                ["📂 List Kategori", "➕ Tambah Kategori"],
                ["🗑 Hapus Kategori", "⬅️ Menu Utama"],
            ]
        ),
    },
    "💳 Credit Card": {
        "title": "💳 *CREDIT CARD*",
        "body": (
            "Menu ini untuk lihat hutang/tagihan CC, tambah kartu, set limit, dan bayar tagihan.\n\n"
            "Hutang CC = tombol *Lihat Tagihan CC*."
        ),
        "keyboard": _keyboard(
            [
                ["💳 Lihat Tagihan CC", "🔍 Detail CC"],
                ["➕ Tambah CC", "💳 Set Limit CC"],
                ["🧩 Catat Cicilan CC"],
                ["💵 Bayar CC", "🗑 Hapus CC"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "📊 Laporan": {
        "title": "📊 *LAPORAN*",
        "body": "Lihat saldo, statistik, chart, portofolio, dan export laporan.",
        "keyboard": _keyboard(
            [
                ["📊 Portofolio", "📈 Statistik"],
                ["📈 Net Worth", "🧭 Net Worth History"],
                ["📉 Chart Pie", "📊 Chart Bar"],
                ["🗓 Rekap Bulanan", "💹 PnL Crypto"],
                ["📤 Export CSV", "📄 Export PDF"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "🎯 Budget": {
        "title": "🎯 *BUDGET, GOAL, RECURRING*",
        "body": "Atur budget berjalan, tanggal gajian, target tabungan, dan transaksi otomatis.",
        "keyboard": _keyboard(
            [
                ["🎯 Lihat Budget", "💰 Set Budget Total"],
                ["📂 Set Budget Kategori", "🗑 Hapus Budget"],
                ["📌 Lihat Allocation", "💰 Income Fallback"],
                ["🧠 Smart Budget"],
                ["➕ Tambah Allocation", "🗑 Hapus Allocation"],
                ["📅 Set Payday"],
                ["🏁 Lihat Goals", "➕ Buat Goal"],
                ["💵 Isi Goal", "🗑 Hapus Goal"],
                ["🔁 Lihat Recurring", "➕ Tambah Recurring"],
                ["🧾 Tambah Bill", "🎧 Tambah Subscription"],
                ["🗑 Hapus Recurring", "⬅️ Menu Utama"],
            ]
        ),
    },
    "🪙 Investasi": {
        "title": "🪙 *INVESTASI*",
        "body": "Catat crypto, obligasi, dan pasar uang.",
        "keyboard": _keyboard(
            [
                ["🪙 Crypto Holdings", "➕ Crypto Buy"],
                ["🏦 List Exchange", "➕ Tambah Exchange"],
                ["🔐 Set API Exchange", "🔄 Sync Exchange"],
                ["📊 Balance Exchange", "🧹 Clear API Exchange"],
                ["🗑 Hapus Exchange"],
                ["➖ Crypto Sell", "🌱 Reksadana Bibit"],
                ["⚖️ Adjust Investasi"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "🧾 Transaksi": {
        "title": "🧾 *TRANSAKSI*",
        "body": "Cari, filter, edit, hapus, dan undo transaksi.",
        "keyboard": _keyboard(
            [
                ["🧾 Transaksi Terakhir", "🔍 Cari Transaksi"],
                ["📂 Filter Kategori", "✏️ Edit Transaksi"],
                ["🗑 Hapus Transaksi", "↩️ Undo"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "⚙️ Tools": {
        "title": "⚙️ *TOOLS*",
        "body": "Reminder, mode input natural, backup, restore, dan reset data.",
        "keyboard": _keyboard(
            [
                ["⏰ Reminder", "✅ Reminder On", "❌ Reminder Off"],
                ["🕘 Set Jam Reminder", "🗣 Conversation Mode"],
                ["⌨️ Command Mode", "💾 Backup"],
                ["♻️ Restore", "🧨 Reset Data"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
    "📖 Bantuan": {
        "title": "📖 *BANTUAN*",
        "body": "Pilih topik bantuan atau buka daftar command lengkap.",
        "keyboard": _keyboard(
            [
                ["📖 Semua Command", "💬 Cara Input"],
                ["💳 Bantuan CC", "📌 Bantuan Saldo Awal"],
                ["⬅️ Menu Utama"],
            ]
        ),
    },
}


HELP_TEXTS = {
    "💬 Cara Input": (
        "💬 *CARA INPUT CEPAT*\n\n"
        "Pilih tombol aksi, lalu ketik isinya tanpa slash command.\n\n"
        "Contoh:\n"
        "• Catat Beli: `20000 nasi padang cash makan`\n"
        "• Pemasukan: `500000 freelance bca freelance`\n"
        "• Transfer: `bca cash 50000`\n"
        "• Bayar CC: `bri bca 224000`\n\n"
        "Kalau aktifkan *Conversation Mode*, kamu juga bisa ketik natural seperti:\n"
        "`beli nasi padang 20rb cash`"
    ),
    "💳 Bantuan CC": (
        "💳 *BANTUAN CREDIT CARD*\n\n"
        "• *Lihat Tagihan CC* = cek semua hutang CC.\n"
        "• *Detail CC* = ketik nama CC, contoh `bri`.\n"
        "• *Tambah CC* = contoh `bri` atau `spaylater`.\n"
        "• *Set Limit CC* = contoh `bri 15000000`.\n"
        "• *Bayar CC* = contoh `bri bca` untuk lunas semua, atau `bri bca 224000`.\n\n"
        "Saat catat beli pakai nama CC sebagai wallet, transaksi otomatis masuk hutang CC."
    ),
    "📌 Bantuan Saldo Awal": (
        "📌 *BANTUAN SALDO AWAL*\n\n"
        "Tidak perlu ingat command. Tekan *Saldo Awal*, lalu ketik:\n"
        "`<jumlah> <wallet>`\n\n"
        "Contoh:\n"
        "`1500000 cash`\n"
        "`5000000 bca`\n\n"
        "Bot akan mencatat saldo awal sebagai pemasukan kategori `saldo-awal`."
    ),
}


def _split_args(raw: str) -> list[str]:
    return raw.strip().split()


def _prefix_args(prefix: list[str]):
    return lambda raw: prefix + _split_args(raw)


def _saldo_awal_args(raw: str) -> list[str]:
    args = _split_args(raw)
    if len(args) < 2:
        raise ValueError("Format: `1500000 cash`")
    return [args[0], "saldo", "awal", args[1], "saldo-awal"]


async def _prompt_adjust_inv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    from app.db.connection import db_cursor
    from app.utils.time import format_wib

    user_id = update.effective_user.id
    from app.db.users import get_or_create_user
    user_id = get_or_create_user(user_id, update.effective_user.username)

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT id, asset_class, symbol, note, side, quantity, price, created_at
            FROM investment_transactions
            WHERE user_id=%s AND asset_class IN ('PASAR_UANG', 'OBLIGASI', 'SAHAM')
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (user_id,)
        )
        rows = cur.fetchall()

    base_prompt = (
        "⚖️ *Adjust Investasi*\n\n"
        "Ketik: `<id> <nab_baru> [unit_baru]`\n\n"
        "Jika [unit_baru] dikosongkan, unit otomatis dihitung ulang.\n\n"
        "Contoh:\n"
        "`I12 1250`\n"
        "`I12 1250 800.5`"
    )

    if not rows:
        return base_prompt

    base_prompt += "\n\n📋 *5 Transaksi Reksadana Terakhir:*\n"
    for r in rows:
        sym = r['symbol'] or r['asset_class']
        note = r.get('note') or ""
        if note.startswith("bibit:"):
            sym = note[6:]
        elif note:
            sym = note
            
        base_prompt += f"• *I{r['id']}* : {r['side']} {sym}\n"
        base_prompt += f"  NAB: {r['price']:,.4f} | Unit: {r['quantity']:,.4f}\n"

    return base_prompt


FLOW_ACTIONS = {
    "💸 Catat Beli": {
        "handler": beli,
        "prompt": (
            "💸 *Catat Beli*\n\n"
            "Ketik: `<jumlah> <deskripsi> <wallet> [kategori]`\n\n"
            "Contoh:\n"
            "`20000 nasi padang cash makan`\n"
            "`50000 skincare bca belanja`\n"
            "`10 coffee cash USD`"
        ),
        "args": _split_args,
    },
    "💵 Catat Pemasukan": {
        "handler": pemasukan,
        "prompt": (
            "💵 *Catat Pemasukan*\n\n"
            "Ketik: `<jumlah> <keterangan> <wallet> [kategori]`\n\n"
            "Contoh:\n"
            "`500000 freelance bca freelance`\n"
            "`100 bonus redotpay USD`"
        ),
        "args": _split_args,
    },
    "🏦 Gaji": {
        "handler": gaji,
        "prompt": "🏦 *Catat Gaji*\n\nKetik: `<jumlah> [wallet]`\n\nContoh:\n`5000000 bca`",
        "args": _split_args,
    },
    "📌 Saldo Awal": {
        "handler": pemasukan,
        "prompt": (
            "📌 *Set Saldo Awal*\n\n"
            "Ketik: `<jumlah> <wallet>`\n\n"
            "Contoh:\n"
            "`1500000 cash`\n"
            "`5000000 bca`"
        ),
        "args": _saldo_awal_args,
    },
    "🔄 Transfer": {
        "handler": transfer,
        "prompt": "🔄 *Transfer Dompet*\n\nKetik: `<dari> <ke> <jumlah>`\n\nContoh:\n`bca cash 50000`",
        "args": _split_args,
    },
    "➕ Tambah Wallet": {
        "handler": addwallet,
        "prompt": "➕ *Tambah Wallet*\n\nKetik: `<nama> [currency] [emoji]`\n\nContoh:\n`bca`\n`redotpay usd`\n`neobank idr 🏦`",
        "args": _split_args,
    },
    "⭐ Set Default Wallet": {
        "handler": defaultwallet,
        "prompt": "⭐ *Set Default Wallet*\n\nKetik nama wallet.\n\nContoh:\n`bca`",
        "args": _split_args,
    },
    "🗑 Hapus Wallet": {
        "handler": delwallet,
        "prompt": "🗑 *Hapus Wallet*\n\nKetik nama wallet.\n\nContoh:\n`neobank`",
        "args": _split_args,
    },
    "⚖️ Adjust Saldo": {
        "handler": adjust,
        "prompt": "⚖️ *Adjust Saldo*\n\nKetik: `<wallet> <saldo_aktual>`\n\nContoh:\n`cash 45000`\n`bca 1500000`\n`redotpay 12.5`",
        "args": _split_args,
    },
    "➕ Tambah Kategori": {
        "handler": addkategori,
        "prompt": "➕ *Tambah Kategori*\n\nKetik: `<nama> [income]`\n\nContoh:\n`laundry`\n`side_hustle income`",
        "args": _split_args,
    },
    "🗑 Hapus Kategori": {
        "handler": delkategori,
        "prompt": "🗑 *Hapus Kategori*\n\nKetik nama kategori.\n\nContoh:\n`laundry`",
        "args": _split_args,
    },
    "🔍 Detail CC": {
        "handler": cc,
        "prompt": "🔍 *Detail CC*\n\nKetik nama CC.\n\nContoh:\n`bri`",
        "args": _split_args,
    },
    "➕ Tambah CC": {
        "handler": addcc,
        "prompt": "➕ *Tambah CC*\n\nKetik: `<nama> [emoji]`\n\nContoh:\n`bri`\n`spaylater 🛒`",
        "args": _split_args,
    },
    "💳 Set Limit CC": {
        "handler": limitcc,
        "prompt": "💳 *Set Limit CC*\n\nKetik: `<cc> <jumlah>`\n\nContoh:\n`bri 15000000`",
        "args": _split_args,
    },
    "💵 Bayar CC": {
        "handler": bayarcc,
        "prompt": (
            "💵 *Bayar CC*\n\n"
            "Ketik: `<cc> <wallet> [jumlah]`\n\n"
            "Contoh:\n"
            "`bri bca` untuk lunas semua\n"
            "`bri bca 224000` untuk bayar sebagian"
        ),
        "args": _split_args,
    },
    "🧩 Catat Cicilan CC": {
        "handler": cicilancc,
        "prompt": (
            "🧩 *Catat Cicilan CC*\n\n"
            "Ketik: `<cc> <jumlah> <tenor> <deskripsi>`\n\n"
            "Contoh:\n"
            "`ccbri 1jt 6 laptop`\n"
            "`spaylater 600rb 3 sepatu`"
        ),
        "args": _split_args,
    },
    "🗑 Hapus CC": {
        "handler": delcc,
        "prompt": "🗑 *Hapus CC*\n\nKetik nama CC.\n\nContoh:\n`bri`",
        "args": _split_args,
    },
    "💰 Set Budget Total": {
        "handler": budget,
        "prompt": "💰 *Set Budget Total*\n\nKetik jumlah budget.\n\nContoh:\n`3000000`",
        "args": _prefix_args(["set"]),
    },
    "📂 Set Budget Kategori": {
        "handler": budget,
        "prompt": "📂 *Set Budget Kategori*\n\nKetik: `<kategori> <jumlah>`\n\nContoh:\n`makan 500000`",
        "args": _prefix_args(["set"]),
    },
    "🗑 Hapus Budget": {
        "handler": budget,
        "prompt": (
            "🗑 *Hapus Budget*\n\n"
            "Ketik nama kategori budget yang mau dihapus.\n"
            "Ketik `total` untuk hapus budget total.\n\n"
            "Contoh:\n"
            "`nikah`\n"
            "`total`"
        ),
        "args": lambda text: ["del"] if text.strip().lower() == "total" else ["del", text.strip().lower()],
    },
    "💰 Income Fallback": {
        "handler": allocation,
        "prompt": (
            "💰 *Set Income Fallback*\n\n"
            "Allocation sekarang otomatis ambil income dari transaksi `/gaji` di cycle berjalan.\n"
            "Isi ini hanya sebagai fallback kalau belum ada gaji tercatat.\n\n"
            "Contoh:\n`10000000`"
        ),
        "args": _prefix_args(["set", "income"]),
    },
    "➕ Tambah Allocation": {
        "handler": allocation,
        "prompt": (
            "➕ *Tambah Allocation*\n\n"
            "Ketik: `<nama> <jumlah> <type> [kategori] [wallet] [tanggal]`\n\n"
            "Type: budget, bill, subscription, investment, saving, other\n\n"
            "Contoh:\n"
            "`nikah 4jt investment`\n"
            "`makan 1jt budget makan`\n"
            "`kos 1.1jt bill kos sinarmas 1`\n"
            "`wifi 224k subscription internet bca 1`"
        ),
        "args": _prefix_args(["add"]),
    },
    "🗑 Hapus Allocation": {
        "handler": allocation,
        "prompt": "🗑 *Hapus Allocation*\n\nKetik nama allocation.\n\nContoh:\n`nikah`",
        "args": _prefix_args(["del"]),
    },
    "📅 Set Payday": {
        "handler": payday,
        "prompt": "📅 *Set Tanggal Gajian*\n\nKetik angka 1-28.\n\nContoh:\n`26`",
        "args": _split_args,
    },
    "➕ Buat Goal": {
        "handler": goal,
        "prompt": "➕ *Buat Goal*\n\nKetik: `<nama goal> <target>`\n\nContoh:\n`HP Baru 5000000`",
        "args": _prefix_args(["set"]),
    },
    "💵 Isi Goal": {
        "handler": goal,
        "prompt": "💵 *Isi Goal*\n\nKetik: `<nama goal> <jumlah>`\n\nContoh:\n`HP Baru 500000`",
        "args": _prefix_args(["add"]),
    },
    "🗑 Hapus Goal": {
        "handler": goal,
        "prompt": "🗑 *Hapus Goal*\n\nKetik nama goal.\n\nContoh:\n`HP Baru`",
        "args": _prefix_args(["del"]),
    },
    "➕ Tambah Recurring": {
        "handler": recurring,
        "prompt": (
            "➕ *Tambah Recurring*\n\n"
            "Ketik: `<jumlah> <desc> [wallet] [kategori] [tanggal]`\n\n"
            "Contoh:\n"
            "`10000 spotify 2` pakai default wallet tiap tanggal 2\n"
            "`1500000 kos sinarmas tagihan`\n"
            "`54000 spotify bca langganan 2`\n\n"
            "Catatan: desc sebaiknya satu kata, pakai tanda minus kalau perlu."
        ),
        "args": _prefix_args(["add"]),
    },
    "🧾 Tambah Bill": {
        "handler": recurring,
        "prompt": (
            "🧾 *Tambah Bill*\n\n"
            "Ketik: `<jumlah> <desc> [wallet] [kategori] [tanggal]`\n\n"
            "Contoh:\n"
            "`1.1jt kos sinarmas tagihan 1`\n"
            "`150000 listrik bca tagihan 5`"
        ),
        "args": lambda raw: ["add"] + _split_args(raw) + ["bill"],
    },
    "🎧 Tambah Subscription": {
        "handler": recurring,
        "prompt": (
            "🎧 *Tambah Subscription*\n\n"
            "Ketik: `<jumlah> <desc> [wallet] [kategori] [tanggal]`\n\n"
            "Contoh:\n"
            "`54000 spotify bca langganan 2`\n"
            "`224k wifi bca internet 1`"
        ),
        "args": lambda raw: ["add"] + _split_args(raw) + ["subscription"],
    },
    "🗑 Hapus Recurring": {
        "handler": recurring,
        "prompt": "🗑 *Hapus Recurring*\n\nKetik ID recurring.\n\nContoh:\n`3`",
        "args": _prefix_args(["del"]),
    },
    "➕ Crypto Buy": {
        "handler": crypto,
        "prompt": "➕ *Crypto Buy*\n\nKetik: `buy <qty> <symbol> [harga] [lokasi] [cg:id]`\n\nContoh:\n`buy 1 SOL 218 OKX`",
        "args": _split_args,
    },
    "➕ Tambah Exchange": {
        "handler": addexchange,
        "prompt": "➕ *Tambah Exchange*\n\nKetik: `<provider> [label]`\n\nContoh:\n`okx`\n`binance Binance Spot`\n`phantom Phantom Wallet`",
        "args": _split_args,
    },
    "🔐 Set API Exchange": {
        "handler": setexchangeapi,
        "prompt": "🔐 *Set API Exchange*\n\nKetik: `<label> <api_key> <secret> [passphrase]`\n\nContoh:\n`Binance Spot APIKEY SECRET`\n`OKX APIKEY SECRET PASSPHRASE`\n\nPastikan API key read-only, tanpa trade/withdraw.",
        "args": _split_args,
    },
    "🔄 Sync Exchange": {
        "handler": syncexchange,
        "prompt": "🔄 *Sync Exchange*\n\nKetik label exchange atau `all`.\n\nContoh:\n`OKX`\n`Binance Spot`\n`all`",
        "args": _split_args,
    },
    "🧹 Clear API Exchange": {
        "handler": clearexchangeapi,
        "prompt": "🧹 *Clear API Exchange*\n\nKetik label exchange.\n\nContoh:\n`OKX`",
        "args": _split_args,
    },
    "🗑 Hapus Exchange": {
        "handler": delexchange,
        "prompt": "🗑 *Hapus Exchange*\n\nKetik label exchange.\n\nContoh:\n`OKX`\n`Binance Spot`",
        "args": _split_args,
    },
    "➖ Crypto Sell": {
        "handler": crypto,
        "prompt": "➖ *Crypto Sell*\n\nKetik: `sell <qty> <symbol> <harga>`\n\nContoh:\n`sell 1 SOL 220`",
        "args": _split_args,
    },
    "🏦 Obligasi": {
        "handler": obligasi,
        "prompt": "🏦 *Obligasi*\n\nKetik: `buy <nominal>` atau `sell <nominal>`\n\nContoh:\n`buy 1000000`",
        "args": _split_args,
    },
    "💧 Pasar Uang": {
        "handler": pasaruang,
        "prompt": "💧 *Pasar Uang*\n\nKetik: `buy <nominal>` atau `sell <nominal>`\n\nContoh:\n`buy 1000000`",
        "args": _split_args,
    },
    "🌱 Reksadana Bibit": {
        "handler": reksadana,
        "prompt": "🌱 *Reksadana Bibit*\n\nKetik: `buy <nominal> <nama produk> [nab] [lokasi]`\n\nContoh:\n`buy 1000000 Sucorinvest Money Market Fund Bibit`",
        "args": _split_args,
    },
    "⚖️ Adjust Investasi": {
        "handler": adjustinv,
        "prompt": _prompt_adjust_inv,
        "args": _split_args,
    },
    "🔍 Cari Transaksi": {
        "handler": cari,
        "prompt": "🔍 *Cari Transaksi*\n\nKetik: `<keyword> [YYYY-MM]`\n\nContoh:\n`grab`\n`makan 2026-04`",
        "args": _split_args,
    },
    "📂 Filter Kategori": {
        "handler": filter_tx,
        "prompt": "📂 *Filter Kategori*\n\nKetik: `<kategori> [wallet]`\n\nContoh:\n`makan`\n`transport cash`",
        "args": _split_args,
    },
    "✏️ Edit Transaksi": {
        "handler": edit,
        "prompt": "✏️ *Edit Transaksi*\n\nKetik: `<id> <field> <value>`\n\nField: amount, category, wallet, desc\nContoh:\n`12 amount 25000`",
        "args": _split_args,
    },
    "🗑 Hapus Transaksi": {
        "handler": hapus,
        "prompt": "🗑 *Hapus Transaksi*\n\nKetik ID transaksi.\n\nContoh:\n`12`",
        "args": _split_args,
    },
    "🕘 Set Jam Reminder": {
        "handler": reminder,
        "prompt": "🕘 *Set Jam Reminder*\n\nKetik jam format HH:MM.\n\nContoh:\n`20:30`",
        "args": _split_args,
    },
}

# Keep old reply-keyboard labels usable until every client refreshes via /start.
FLOW_ACTIONS["💸 Beli"] = FLOW_ACTIONS["💸 Catat Beli"]


DIRECT_ACTIONS = {
    # Old keyboard labels kept for compatibility.
    "💰 Saldo": (saldo, []),
    "📊 Porto": (porto, []),
    "📈 Stat": (stat, []),
    "📉 Chart": (chart, []),
    "🧾 Last": (last, []),
    "💼 Wallets": (wallets, []),
    "📂 Kategori": (kategori, []),
    "🎯 Budget": (budget, []),
    "📖 Command": (command_list, []),
    # New direct actions.
    "💼 Lihat Saldo": (saldo, []),
    "💼 List Wallet": (wallets, []),
    "📂 List Kategori": (kategori, []),
    "💳 Lihat Tagihan CC": (cc, []),
    "📊 Portofolio": (porto, []),
    "📈 Net Worth": (networth, []),
    "🧭 Net Worth History": (networth, ["history"]),
    "📈 Statistik": (stat, []),
    "📉 Chart Pie": (chart, []),
    "📊 Chart Bar": (chart, ["bar"]),
    "🗓 Rekap Bulanan": (rekap, []),
    "💹 PnL Crypto": (pnl, []),
    "📤 Export CSV": (export, []),
    "📄 Export PDF": (export, ["pdf"]),
    "🎯 Lihat Budget": (budget, []),
    "📌 Lihat Allocation": (allocation, []),
    "🧠 Smart Budget": (smartbudget, []),
    "🏁 Lihat Goals": (goal, []),
    "🔁 Lihat Recurring": (recurring, []),
    "🪙 Crypto Holdings": (crypto, []),
    "🏦 List Exchange": (exchange, []),
    "📊 Balance Exchange": (exchangebal, []),
    "🧾 Transaksi Terakhir": (last, []),
    "↩️ Undo": (undo, []),
    "⏰ Reminder": (reminder, []),
    "✅ Reminder On": (reminder, ["on"]),
    "❌ Reminder Off": (reminder, ["off"]),
    "🗣 Conversation Mode": (mode, ["conversation"]),
    "⌨️ Command Mode": (mode, ["command"]),
    "💾 Backup": (backup, []),
    "♻️ Restore": (None, []),
    "🧨 Reset Data": (reset, []),
    "📖 Semua Command": (command_list, []),
}


MENU_BUTTONS = set(MENU_PAGES) | set(HELP_TEXTS) | set(FLOW_ACTIONS) | set(DIRECT_ACTIONS) | {
    "⬅️ Menu Utama",
    "❌ Batal",
}


async def _call_handler(update: Update, context: ContextTypes.DEFAULT_TYPE, handler, args: list[str]):
    context.args = args
    await handler(update, context)


async def _show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending_menu_action", None)
    await update.message.reply_text(
        "🏠 *MENU UTAMA*\n\nPilih kategori di bawah.",
        parse_mode="Markdown",
        reply_markup=MAIN_KEYBOARD,
    )


async def _handle_pending_flow(update: Update, context: ContextTypes.DEFAULT_TYPE, text: str) -> bool:
    action_label = context.user_data.get("pending_menu_action")
    if not action_label:
        return False

    if text in MENU_BUTTONS:
        context.user_data.pop("pending_menu_action", None)
        return False

    flow = FLOW_ACTIONS[action_label]
    try:
        args = flow["args"](text)
    except ValueError as exc:
        await update.message.reply_text(
            f"❌ {exc}\n\nTekan *❌ Batal* untuk membatalkan.",
            parse_mode="Markdown",
            reply_markup=FLOW_CANCEL_KEYBOARD,
        )
        return True

    context.user_data.pop("pending_menu_action", None)
    await _call_handler(update, context, flow["handler"], args)
    return True


async def handle_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle text messages from Reply Keyboard buttons + guided input + conversation mode."""
    text = update.message.text.strip() if update.message and update.message.text else ""
    if not text:
        return

    if text in ("⬅️ Menu Utama", "❌ Batal"):
        await _show_main_menu(update, context)
        return

    if await _handle_pending_flow(update, context, text):
        return

    page = MENU_PAGES.get(text)
    if page:
        context.user_data.pop("pending_menu_action", None)
        await update.message.reply_text(
            f"{page['title']}\n\n{page['body']}",
            parse_mode="Markdown",
            reply_markup=page["keyboard"],
        )
        return

    flow = FLOW_ACTIONS.get(text)
    if flow:
        context.user_data["pending_menu_action"] = text
        prompt = flow["prompt"]
        if callable(prompt):
            import inspect
            if inspect.iscoroutinefunction(prompt):
                prompt_text = await prompt(update, context)
            else:
                prompt_text = prompt(update, context)
        else:
            prompt_text = prompt
            
        await update.message.reply_text(
            f"{prompt_text}\n\nTekan *❌ Batal* untuk membatalkan.",
            parse_mode="Markdown",
            reply_markup=FLOW_CANCEL_KEYBOARD,
        )
        return

    direct = DIRECT_ACTIONS.get(text)
    if direct:
        handler, args = direct
        if text == "♻️ Restore":
            await update.message.reply_text(
                "♻️ *Restore Data*\n\nUpload file backup `.json`, lalu tekan/ketik:\n"
                "`/restore confirm`\n\n"
                "⚠️ Restore akan menghapus data saat ini.",
                parse_mode="Markdown",
            )
            return
        await _call_handler(update, context, handler, args)
        return

    help_text = HELP_TEXTS.get(text)
    if help_text:
        await update.message.reply_text(help_text, parse_mode="Markdown")
        return

    handled = await handle_conversation_mode(update, context)
    if handled:
        return

    await update.message.reply_text(
        "Aku belum paham input itu.\n\n"
        "Pilih menu di keyboard, atau tekan *📖 Bantuan* untuk contoh input.",
        parse_mode="Markdown",
        reply_markup=MAIN_KEYBOARD,
    )
