-- ================================
-- MoneyBuddy: income allocation plan
-- ================================

CREATE TABLE IF NOT EXISTS allocation_settings (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    income_amount BIGINT NOT NULL DEFAULT 0 CHECK (income_amount >= 0),
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now()
);

CREATE TABLE IF NOT EXISTS allocation_items (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(80) NOT NULL,
    amount BIGINT NOT NULL CHECK (amount > 0),
    item_type VARCHAR(20) NOT NULL
        CHECK (item_type IN ('budget', 'bill', 'subscription', 'investment', 'saving', 'other')),
    category VARCHAR(50),
    wallet VARCHAR(50),
    day_of_month INTEGER CHECK (day_of_month BETWEEN 1 AND 28),
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT now(),
    updated_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);

CREATE INDEX IF NOT EXISTS idx_allocation_items_user_type
    ON allocation_items(user_id, item_type);
