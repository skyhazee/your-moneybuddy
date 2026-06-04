-- Auto-assign location for SELL transactions that have NULL location
-- It assigns the location where the user has the most balance for that symbol.

UPDATE investment_transactions t1
SET location = (
    SELECT t2.location 
    FROM investment_transactions t2 
    WHERE t2.user_id = t1.user_id 
      AND t2.symbol = t1.symbol 
      AND t2.asset_class = 'CRYPTO' 
      AND t2.location IS NOT NULL
    GROUP BY t2.location
    ORDER BY SUM(CASE WHEN t2.side='BUY' THEN t2.quantity ELSE -t2.quantity END) DESC
    LIMIT 1
)
WHERE t1.asset_class = 'CRYPTO' 
  AND t1.side = 'SELL' 
  AND t1.location IS NULL;
