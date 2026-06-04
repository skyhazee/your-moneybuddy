-- ================================
-- MoneyBuddy v3 Upgrade Migration
-- Safe to run on existing v2.1 database
-- ================================

-- BUDGETS (monthly budget targets)
CREATE TABLE IF NOT EXISTS budgets (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    category VARCHAR(50),           -- NULL = total budget, non-null = per-category
    amount BIGINT NOT NULL CHECK (amount > 0),
    month VARCHAR(7),               -- 'YYYY-MM' or NULL for recurring default
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, category, month)
);

-- FINANCIAL GOALS
CREATE TABLE IF NOT EXISTS goals (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL,
    target_amount BIGINT NOT NULL CHECK (target_amount > 0),
    current_amount BIGINT DEFAULT 0,
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);

-- RECURRING TRANSACTIONS
CREATE TABLE IF NOT EXISTS recurring_transactions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    flow_type VARCHAR(20) NOT NULL CHECK (flow_type IN ('INCOME', 'EXPENSE')),
    amount_idr BIGINT NOT NULL CHECK (amount_idr > 0),
    category VARCHAR(50),
    description TEXT,
    wallet VARCHAR(50),
    day_of_month INTEGER DEFAULT 1 CHECK (day_of_month BETWEEN 1 AND 28),
    is_active BOOLEAN DEFAULT TRUE,
    last_executed DATE,
    created_at TIMESTAMP DEFAULT now()
);

-- USER SETTINGS
CREATE TABLE IF NOT EXISTS user_settings (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE UNIQUE,
    reminder_enabled BOOLEAN DEFAULT FALSE,
    reminder_time VARCHAR(5) DEFAULT '21:00',  -- HH:MM format
    conversation_mode BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT now()
);

-- ADD MULTI-CURRENCY COLUMNS TO CASH_FLOWS (safe: nullable)
ALTER TABLE cash_flows ADD COLUMN IF NOT EXISTS original_currency VARCHAR(10);
ALTER TABLE cash_flows ADD COLUMN IF NOT EXISTS original_amount NUMERIC(20,8);
