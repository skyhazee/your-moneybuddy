-- ================================
-- Budget: monthly → persistent (yearly)
-- Migrate existing per-month budgets to month=NULL
-- ================================

-- Step 1: Migrate latest monthly budget per user+category to persistent
INSERT INTO budgets (user_id, category, amount, month)
SELECT DISTINCT ON (user_id, category) user_id, category, amount, NULL
FROM budgets
WHERE month IS NOT NULL
ORDER BY user_id, category, month DESC
ON CONFLICT (user_id, category, month) DO UPDATE SET amount = EXCLUDED.amount;

-- Step 2: Remove old monthly entries
DELETE FROM budgets WHERE month IS NOT NULL;
