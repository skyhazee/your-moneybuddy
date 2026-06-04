-- ================================
-- Allow price = 0 for airdrops
-- ================================

ALTER TABLE investment_transactions
  DROP CONSTRAINT investment_transactions_price_check;

ALTER TABLE investment_transactions
  ADD CONSTRAINT investment_transactions_price_check CHECK (price >= 0);
