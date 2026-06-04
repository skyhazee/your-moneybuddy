from telegram import Update
from telegram.ext import ContextTypes


async def command_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = (
        "📖 *DAFTAR COMMAND MONEYBUDDY v3*\n\n"

        "💰 *CASHFLOW*\n"
        "/gaji <jumlah> [wallet]\n"
        "  Catat gaji (default: Sinarmas)\n\n"

        "/pemasukan <jumlah> <keterangan> <wallet> [kategori]\n"
        "  `/pemasukan 500000 freelance sinarmas`\n"
        "  `/pemasukan 100 freelance redotpay USD`\n\n"

        "/beli <jumlah> <deskripsi> <wallet> [kategori]\n"
        "  `/beli 20000 nasi padang cash makan`\n"
        "  Multi-currency: `/beli 10 coffee cash USD`\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "💼 *DOMPET*\n"
        "/saldo — Cek saldo semua dompet\n"
        "/transfer <dari> <ke> <jumlah>\n"
        "/adjust <wallet> <jumlah> — Sesuaikan saldo aktual\n"
        "/wallets — List dompet\n"
        "/addwallet <nama> [currency] [emoji] — Tambah\n"
        "  `/addwallet redotpay usd`\n"
        "/delwallet <nama> — Hapus\n"
        "/defaultwallet <nama> — Set default\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "📂 *KATEGORI*\n"
        "/kategori — List semua\n"
        "/addkategori <nama> [income] — Tambah\n"
        "/delkategori <nama> — Hapus\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "🪙 *INVESTASI*\n"
        "/crypto — List holdings\n"
        "/crypto buy <qty> <symbol> [harga] [lokasi] [cg:id]\n"
        "/crypto sell <qty> <symbol> <harga>\n"
        "/reksadana search <nama produk>\n"
        "/reksadana buy <nominal> <nama produk> [nab] [lokasi]\n"
        "/exchange — List exchange/lokasi\n"
        "/addexchange <provider> [label] — Tambah exchange\n"
        "  `/addexchange okx`\n"
        "  `/addexchange binance Binance Spot`\n"
        "/delexchange <label> — Hapus exchange\n"
        "/setexchangeapi <label> <apikey> <secret> [passphrase]\n"
        "/clearexchangeapi <label>\n"
        "/syncexchange <label|all> — Sync balance\n"
        "/exchangebal [label] — Balance + avg buy + PnL\n"
        "/obligasi buy/sell <nominal>\n"
        "/pasaruang buy/sell <nominal>\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "📈 *ANALYTICS*\n"
        "/stat — Bulan ini\n"
        "/stat <YYYY-MM> — Bulan tertentu\n"
        "/stat year — Setahun\n"
        "/chart — Pie chart kategori\n"
        "/chart bar — Bar chart harian\n"
        "/chart <YYYY-MM> — Bulan tertentu\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "🎯 *BUDGET & GOALS*\n"
        "/allocation — Lihat allocation plan (income otomatis dari /gaji)\n"
        "/allocation set income <jumlah> — fallback kalau belum ada /gaji\n"
        "/allocation add <nama> <jumlah> <type> [kategori] [wallet] [tgl]\n"
        "/allocation del <nama>\n"
        "/smartbudget — Analisis budget pintar\n"
        "/budget — Lihat budget vs pengeluaran\n"
        "/budget set <jumlah> — Set total (persistent)\n"
        "/budget set <kategori> <jumlah>\n"
        "/budget del [kategori] — Hapus\n"
        "/payday <tanggal> — Set tgl gajian (1-28)\n"
        "/goal — Lihat goals\n"
        "/goal set <nama> <target>\n"
        "/goal add <nama> <jumlah>\n"
        "/goal del <nama>\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "🔄 *RECURRING*\n"
        "/recurring — List semua\n"
        "/recurring add <jml> <desc> [wallet] [kat] [tgl] [bill|subscription]\n"
        "/recurring type <id> <recurring|bill|subscription>\n"
        "/recurring del <id>\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "🔍 *SEARCH & FILTER*\n"
        "/cari <keyword> [YYYY-MM]\n"
        "/filter <kategori> [wallet]\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "🧾 *TRANSAKSI*\n"
        "/last [jumlah] — Terakhir\n"
        "/edit <id> <field> <value> — Edit\n"
        "  Fields: amount, category, wallet, desc\n"
        "/hapus C<id> atau I<id> — Hapus cash/investasi\n"
        "/undo — Undo terakhir\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "📊 *LAINNYA*\n"
        "/porto — Portofolio\n"
        "/networth — Snapshot net worth\n"
        "/networth history — Histori net worth\n"
        "/rekap — Rekap bulanan\n"
        "/pnl — PnL Crypto\n"
        "/backup — Download backup JSON\n"
        "/restore — Upload + restore\n"
        "/export [YYYY-MM] — Export CSV\n"
        "/export pdf [YYYY-MM] — Export PDF\n"
        "/reminder on/off/<HH:MM>\n"
        "/mode conversation/command\n"
        "/reset — Hapus semua data\n\n"

        "━━━━━━━━━━━━━━\n\n"

        "💳 *CREDIT CARD*\n"
        "/cc — List semua CC + tagihan\n"
        "/cc <nama> — Detail tagihan CC\n"
        "/cicilancc <cc> <jumlah> <tenor> <desc> — Catat cicilan\n"
        "/addcc <nama> [emoji] — Tambah CC\n"
        "/delcc <nama> — Hapus CC\n"
        "/limitcc <nama> <jumlah> — Set limit\n"
        "/bayarcc <cc> <wallet> [jumlah] — Bayar CC"
    )

    await update.message.reply_text(msg, parse_mode="Markdown")
