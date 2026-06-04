-- ================================
-- MoneyBuddy: Exchange average buy from synced fills
-- ================================

ALTER TABLE exchange_balances
    ADD COLUMN IF NOT EXISTS avg_buy_usd NUMERIC(36,8),
    ADD COLUMN IF NOT EXISTS cost_usd NUMERIC(36,8);

