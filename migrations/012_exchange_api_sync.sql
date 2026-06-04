-- ================================
-- MoneyBuddy: Exchange read-only API sync
-- ================================

ALTER TABLE exchange_accounts
    ADD COLUMN IF NOT EXISTS api_key TEXT,
    ADD COLUMN IF NOT EXISTS api_secret TEXT,
    ADD COLUMN IF NOT EXISTS passphrase TEXT,
    ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS sync_error TEXT;

CREATE TABLE IF NOT EXISTS exchange_balances (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    exchange_label VARCHAR(80) NOT NULL,
    provider VARCHAR(50) NOT NULL,
    asset VARCHAR(30) NOT NULL,
    quantity NUMERIC(36,18) NOT NULL,
    usd_value NUMERIC(36,8),
    fetched_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, exchange_label, asset)
);

