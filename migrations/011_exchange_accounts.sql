-- ================================
-- MoneyBuddy: Exchange account metadata
-- ================================

CREATE TABLE IF NOT EXISTS exchange_accounts (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    provider VARCHAR(50) NOT NULL,
    label VARCHAR(80) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, label)
);

