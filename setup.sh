#!/bin/bash
# ============================================
# MoneyBuddy v3 — Fresh VPS Install Script
# ============================================
# Jalankan: bash setup.sh
# ============================================

set -e

# Read DB password from .env if exists
if [ -f .env ]; then
    DB_PASS=$(grep DB_PASSWORD .env | cut -d'=' -f2)
else
    DB_PASS="changeme123"
    echo "⚠️  File .env tidak ditemukan. Menggunakan password default."
    echo "   Buat file .env dan jalankan ulang setup.sh"
fi

echo "📦 [1/7] Installing PostgreSQL..."
apt update -y
apt install -y postgresql postgresql-client python3 python3-venv python3-pip

echo "🔧 [2/7] Starting PostgreSQL..."
systemctl start postgresql
systemctl enable postgresql

echo "🗄️ [3/7] Creating database & user..."
sudo -u postgres psql -c "CREATE USER moneybuddy WITH PASSWORD '${DB_PASS}';" 2>/dev/null || echo "  ℹ️ User sudah ada"
sudo -u postgres psql -c "CREATE DATABASE moneybuddy OWNER moneybuddy;" 2>/dev/null || echo "  ℹ️ Database sudah ada"

echo "🧹 [4/7] Dropping old tables (fresh install only)..."
sudo -u postgres psql -d moneybuddy -c "DROP TABLE IF EXISTS cc_installments, networth_snapshots, allocation_items, allocation_settings, exchange_balances, exchange_accounts, credit_cards, user_settings, recurring_transactions, goals, budgets, user_categories, wallets, investment_transactions, cash_flows, users CASCADE;" 2>/dev/null || true

echo "📋 [5/7] Running migrations..."
sudo -u postgres psql -d moneybuddy < migrations/001_init.sql
sudo -u postgres psql -d moneybuddy < migrations/002_wallets.sql
sudo -u postgres psql -d moneybuddy < migrations/003_custom_categories.sql
sudo -u postgres psql -d moneybuddy < migrations/004_allow_zero_price.sql
sudo -u postgres psql -d moneybuddy < migrations/005_crypto_location.sql
sudo -u postgres psql -d moneybuddy < migrations/006_v3_upgrade.sql
sudo -u postgres psql -d moneybuddy < migrations/007_budget_yearly.sql
sudo -u postgres psql -d moneybuddy < migrations/008_payday.sql
sudo -u postgres psql -d moneybuddy < migrations/009_credit_cards.sql
sudo -u postgres psql -d moneybuddy < migrations/010_wallet_currency.sql
sudo -u postgres psql -d moneybuddy < migrations/011_exchange_accounts.sql
sudo -u postgres psql -d moneybuddy < migrations/012_exchange_api_sync.sql
sudo -u postgres psql -d moneybuddy < migrations/013_exchange_avg_buy.sql
sudo -u postgres psql -d moneybuddy < migrations/014_allocation_plan.sql
sudo -u postgres psql -d moneybuddy < migrations/015_smart_budget_networth.sql
sudo -u postgres psql -d moneybuddy < migrations/016_cc_installments.sql

echo "🔑 [6/7] Setting permissions..."
sudo -u postgres psql -d moneybuddy -c "GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO moneybuddy;"
sudo -u postgres psql -d moneybuddy -c "GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO moneybuddy;"
sudo -u postgres psql -d moneybuddy -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO moneybuddy;"
sudo -u postgres psql -d moneybuddy -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO moneybuddy;"

echo "🐍 [7/7] Installing Python dependencies..."
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo ""
echo "✅ Setup complete! (MoneyBuddy v3)"
echo ""
echo "Jalankan bot: .venv/bin/python -m app.main"
