-- ================================
-- Add pay_day to user_settings
-- Default 1 (1st of month)
-- ================================

ALTER TABLE user_settings ADD COLUMN IF NOT EXISTS pay_day INTEGER DEFAULT 1 CHECK (pay_day BETWEEN 1 AND 28);
