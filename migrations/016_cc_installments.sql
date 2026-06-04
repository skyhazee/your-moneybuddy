-- ================================
-- MoneyBuddy: credit card installment plans
-- ================================

CREATE TABLE IF NOT EXISTS cc_installments (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    cc_name VARCHAR(50) NOT NULL,
    cash_flow_id BIGINT REFERENCES cash_flows(id) ON DELETE SET NULL,
    description TEXT NOT NULL,
    category VARCHAR(50) DEFAULT 'cicilan',
    total_amount BIGINT NOT NULL CHECK (total_amount > 0),
    tenor_months INTEGER NOT NULL CHECK (tenor_months > 0),
    remaining_months INTEGER NOT NULL CHECK (remaining_months >= 0),
    monthly_amount BIGINT NOT NULL CHECK (monthly_amount > 0),
    amount_paid BIGINT NOT NULL DEFAULT 0 CHECK (amount_paid >= 0),
    is_active BOOLEAN DEFAULT TRUE,
    started_at DATE DEFAULT CURRENT_DATE,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_cc_installments_user_cc
    ON cc_installments(user_id, (LOWER(cc_name)), is_active);
