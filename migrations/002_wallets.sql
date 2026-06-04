-- ================================
-- MoneyBuddy v2: Multi-Wallet System
-- ================================

-- Wallet table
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

-- Create default wallets for existing users
INSERT INTO wallets (user_id, name, display_name, emoji, is_default)
SELECT id, 'sinarmas', 'Sinarmas', '🏦', TRUE FROM users
ON CONFLICT (user_id, name) DO NOTHING;

INSERT INTO wallets (user_id, name, display_name, emoji, is_default)
SELECT id, 'cash', 'Cash', '💵', FALSE FROM users
ON CONFLICT (user_id, name) DO NOTHING;

-- Normalize existing cash_flows wallet values to lowercase
UPDATE cash_flows SET wallet = LOWER(wallet) WHERE wallet IS NOT NULL;

-- Map old "bank" wallet to "sinarmas" for consistency
UPDATE cash_flows SET wallet = 'sinarmas' WHERE wallet = 'bank';
UPDATE cash_flows SET method = 'sinarmas' WHERE method = 'bank';
