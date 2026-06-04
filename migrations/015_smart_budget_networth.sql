-- ================================
-- MoneyBuddy: smart budget, bills/subscriptions, net worth history
-- ================================

ALTER TABLE recurring_transactions
ADD COLUMN IF NOT EXISTS recurring_type VARCHAR(20) NOT NULL DEFAULT 'recurring';

ALTER TABLE recurring_transactions
DROP CONSTRAINT IF EXISTS recurring_transactions_recurring_type_check;

ALTER TABLE recurring_transactions
ADD CONSTRAINT recurring_transactions_recurring_type_check
CHECK (recurring_type IN ('recurring', 'bill', 'subscription'));

UPDATE recurring_transactions
SET recurring_type = CASE
    WHEN LOWER(COALESCE(category, '')) IN ('tagihan', 'bill', 'bills') THEN 'bill'
    WHEN LOWER(COALESCE(category, '')) IN ('langganan', 'subscription', 'subs') THEN 'subscription'
    ELSE recurring_type
END;

CREATE TABLE IF NOT EXISTS networth_snapshots (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    snapshot_date DATE NOT NULL,
    assets_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    liabilities_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    net_worth NUMERIC(20,2) NOT NULL DEFAULT 0,
    wallet_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    obligasi_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    pasar_uang_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    crypto_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    exchange_total NUMERIC(20,2) NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, snapshot_date)
);

CREATE INDEX IF NOT EXISTS idx_networth_snapshots_user_date
    ON networth_snapshots(user_id, snapshot_date DESC);
