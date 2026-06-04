# MoneyBuddy v3 💰

Telegram bot untuk pencatatan keuangan pribadi — cashflow, investasi crypto, budgeting, goals, dan laporan visual.

## Fitur

### 💰 Cashflow
- `/gaji` `/pemasukan` `/beli` — catat pemasukan/pengeluaran
- Multi-wallet (Sinarmas, BCA, Cash, Neobank, RedotPay, custom)
- Wallet currency: `/addwallet redotpay usd` membuat transaksi RedotPay otomatis dibaca USD
- Auto-detect kategori dari deskripsi
- **💱 Multi-currency** — `/beli 10 coffee cash USD` / `/pemasukan 100 freelance redotpay USD`

### 🪙 Investasi
- `/crypto buy/sell` — tracking crypto (multi-exchange: Binance → OKX → MEXC → CoinGecko)
- `/obligasi` `/pasaruang` — bond & money market
- `/reksadana search/buy/sell` — tracking produk Bibit dengan NAB otomatis
- `/pnl` — Profit & Loss crypto
- `/porto` — portofolio lengkap
- Tracking lokasi crypto (OKX Earn, Phantom, dll)

### 🎯 Budget & Goals
- `/allocation` / `/alokasi` — rencana pembagian gaji/income, income otomatis dari `/gaji` cycle berjalan
- `/allocation add makan 1000000 budget makan` — allocation yang otomatis sinkron ke budget
- `/smartbudget` — analisis budget pintar, proyeksi akhir, dan sisa aman/hari
- `/budget set 3000000` — set budget (persistent, berlaku terus sampai diedit)
- `/budget` — lihat progress vs pengeluaran (daily tracking)
- `/payday 26` — set tanggal gajian (periode budget otomatis menyesuaikan)
- `/goal set iPhone 16 20000000` — set financial goal
- `/goal add iPhone 16 500000` — tabung ke goal

### 🔄 Recurring
- `/recurring add 1500000 kos sinarmas tagihan 1 bill` — auto-record bulanan sebagai bill
- `/recurring add 54000 spotify bca langganan 2 subscription` — subscription bulanan

### 📈 Net Worth
- `/networth` — simpan snapshot net worth hari ini
- `/networth history` — lihat histori net worth
- Auto-execute saat bot startup

### 💳 Credit Card
- `/addcc bri` `/delcc bri` — kelola credit card
- `/limitcc bri 15000000` — set credit limit
- `/cc` — list CC + tagihan outstanding
- `/cc bri` — detail tagihan per CC
- `/cicilancc ccbri 1000000 6 laptop` — catat cicilan CC
- `/bayarcc bri bca [jumlah]` — bayar CC dari wallet
- `/beli` otomatis skip saldo check untuk CC
- Warning saat mendekati limit

### 📊 Analytics & Visual
- `/stat` `/stat year` — statistik text
- `/chart` — 📊 pie chart pengeluaran per kategori
- `/chart bar` — 📈 bar chart trend harian
- `/export pdf` — 📄 PDF bank statement (saldo awal, debit/kredit, running balance)

### 🔍 Search & Filter
- `/cari grab` — cari transaksi by keyword
- `/cari makan 2025-12` — cari per bulan
- `/filter makan cash` — filter by kategori + wallet

### ✏️ Edit & Manage
- `/edit <id> amount 25000` — edit transaksi
- `/hapus <id>` — hapus dengan inline keyboard confirm
- `/undo` — undo terakhir
- `/last 10` — lihat transaksi terakhir (+ ID untuk edit)

### 🗣️ Conversation Mode
- `/mode conversation` — aktifkan natural language input
- Ketik: `beli nasi padang 20rb cash` / `bayar grab 15000 bca`

### ⏰ Reminder
- `/reminder on` — daily reminder untuk catat pengeluaran
- `/reminder 20:30` — set jam custom

### 📦 Backup & Restore
- `/backup` — download backup JSON (semua data v3)
- `/restore` — upload file JSON + restore (backward compatible v2)
- `/export` — CSV | `/export pdf` — PDF report
- Auto backup via crontab (pg_dump → kirim ke Telegram)

---

## Setup (Fresh VPS)

### 1. Clone & configure
```bash
git clone https://github.com/skyhazee/moneybuddy.git
cd moneybuddy

cp .env.example .env
nano .env  # isi BOT_TOKEN, DB_*, dll
```

### 2. Install
```bash
bash setup.sh
```

### 3. Run
```bash
python -m app.main
```

### Systemd service (opsional)
```bash
cp moneybuddy.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable moneybuddy
systemctl start moneybuddy
```

---

## Upgrade dari v2 ke v3

**Data existing TIDAK terpengaruh.** Cukup:

```bash
git pull
sudo -u postgres psql -d moneybuddy < migrations/006_v3_upgrade.sql
pip install -r requirements.txt
sudo systemctl restart moneybuddy
```

> Jika error "must be owner of table", jalankan dulu:
> ```bash
> sudo -u postgres psql -d moneybuddy -c "ALTER TABLE cash_flows OWNER TO moneybuddy;"
> ```
> Lalu ulangi migration dengan user moneybuddy.

---

## Tech Stack
- Python 3.11+
- python-telegram-bot 22.x (async + JobQueue)
- PostgreSQL + psycopg2 (connection pooling)
- httpx (async HTTP for price fetching)
- matplotlib (charts)
- fpdf2 (PDF export)

## Environment Variables
```
BOT_TOKEN=<telegram bot token>
DB_HOST=localhost
DB_PORT=5432
DB_NAME=moneybuddy
DB_USER=moneybuddy
DB_PASSWORD=<password>
EXCHANGE_RATE_API_KEY=<exchangerate-api.com key>
AI_API_BASE_URL=https://ai.sumopod.com/v1
AI_API_KEY=<sumopod/openai-compatible key>
AI_MODEL=qwen/qwen3-30b-a3b-instruct-2507
```

## Auto Backup (crontab)
```bash
0 2 * * * cd /root/moneybuddy && .venv/bin/python -m app.utils.backup_telegram
```

## Migrations
| File | Deskripsi |
|---|---|
| `001_init.sql` | Users, cash_flows, investment_transactions |
| `002_wallets.sql` | Multi-wallet system |
| `003_custom_categories.sql` | User custom categories |
| `004_allow_zero_price.sql` | Allow zero price (airdrop) |
| `005_crypto_location.sql` | Crypto location tracking |
| `006_v3_upgrade.sql` | Budgets, goals, recurring, settings, multi-currency |
| `007_budget_yearly.sql` | Budget monthly → persistent (sekali set) |
| `008_payday.sql` | Pay day setting untuk budget period |
| `009_credit_cards.sql` | Credit card system |
| `010_wallet_currency.sql` | Wallet currency metadata (IDR/USD) |
| `011_exchange_accounts.sql` | Exchange/lokasi investasi metadata |
| `012_exchange_api_sync.sql` | Exchange read-only API sync + balance snapshots |
| `013_exchange_avg_buy.sql` | Average buy dan cost basis dari exchange fills |
| `014_allocation_plan.sql` | Income allocation plan |
| `015_smart_budget_networth.sql` | Smart budget support, recurring type, net worth history |
| `016_cc_installments.sql` | Credit card installment tracking |
