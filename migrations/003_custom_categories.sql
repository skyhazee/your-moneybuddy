-- ================================
-- MoneyBuddy v2: Custom Categories
-- ================================

CREATE TABLE IF NOT EXISTS user_categories (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    name VARCHAR(50) NOT NULL,
    cat_type VARCHAR(10) DEFAULT 'expense'
        CHECK (cat_type IN ('expense', 'income')),
    created_at TIMESTAMP DEFAULT now(),
    UNIQUE(user_id, name)
);
