-- ================================
-- MoneyBuddy: Wallet currency metadata
-- ================================

ALTER TABLE wallets
    ADD COLUMN IF NOT EXISTS currency VARCHAR(10) DEFAULT 'IDR' NOT NULL,
    ADD COLUMN IF NOT EXISTS wallet_type VARCHAR(20) DEFAULT 'cash' NOT NULL;

UPDATE wallets
SET currency = 'IDR'
WHERE currency IS NULL;

UPDATE wallets
SET wallet_type = 'cash'
WHERE wallet_type IS NULL;

