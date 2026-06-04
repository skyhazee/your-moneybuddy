-- ================================
-- MoneyBuddy v2 — Complete Schema
-- ================================

-- USERS
CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT UNIQUE NOT NULL,
    username TEXT,
    chat_id BIGINT,
    created_at TIMESTAMP DEFAULT now()
);

-- CASH FLOWS
CREATE TABLE IF NOT EXISTS cash_flows (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,

    flow_type VARCHAR(20) NOT NULL
        CHECK (flow_type IN ('INCOME', 'EXPENSE')),

    amount_idr BIGINT NOT NULL CHECK (amount_idr > 0),

    category VARCHAR(50),
    method VARCHAR(20),
    description TEXT,
    wallet VARCHAR(50),

    created_at TIMESTAMP DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cash_flows_user_date
    ON cash_flows(user_id, created_at);

-- INVESTMENT TRANSACTIONS
CREATE TABLE IF NOT EXISTS investment_transactions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,

    asset_class VARCHAR(20) NOT NULL
        CHECK (asset_class IN ('SAHAM', 'CRYPTO', 'OBLIGASI', 'PASAR_UANG')),

    symbol VARCHAR(20),
    side VARCHAR(10) NOT NULL
        CHECK (side IN ('BUY', 'SELL')),

    quantity NUMERIC(20,8) NOT NULL CHECK (quantity > 0),
    price NUMERIC(20,8) NOT NULL CHECK (price > 0),
    currency VARCHAR(10) NOT NULL CHECK (currency IN ('IDR', 'USD')),

    note TEXT,
    created_at TIMESTAMP DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_investment_user_asset
    ON investment_transactions(user_id, asset_class);

CREATE INDEX IF NOT EXISTS idx_investment_user_symbol
    ON investment_transactions(user_id, symbol);

-- WALLETS
CREATE TABLE IF NOT EXISTS wallets (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(50) NOT NULL,
    display_name VARCHAR(50) NOT NULL,
    emoji VARCHAR(10) DEFAULT '💳',
    is_default BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);

-- CUSTOM CATEGORIES
CREATE TABLE IF NOT EXISTS user_categories (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(50) NOT NULL,
    cat_type VARCHAR(10) DEFAULT 'expense'
        CHECK (cat_type IN ('expense', 'income')),
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);
