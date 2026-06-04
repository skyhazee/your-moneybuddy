-- ================================
-- MoneyBuddy — Credit Card System
-- ================================

CREATE TABLE IF NOT EXISTS credit_cards (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(50) NOT NULL,
    display_name VARCHAR(50) NOT NULL,
    emoji VARCHAR(10) DEFAULT '💳',
    credit_limit BIGINT DEFAULT 0,  -- 0 = no limit set
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);
