-- ================================
-- Add location column for crypto holdings
-- ================================

ALTER TABLE investment_transactions
  ADD COLUMN IF NOT EXISTS location VARCHAR(50);
