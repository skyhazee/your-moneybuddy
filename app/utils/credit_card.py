from app.db.connection import db_cursor


def get_user_credit_cards(user_id: int) -> list[dict]:
    """Get all credit cards for a user."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT name, display_name, emoji, credit_limit
            FROM credit_cards
            WHERE user_id = %s
            ORDER BY name
            """,
            (user_id,)
        )
        return cur.fetchall()


def resolve_credit_card(user_id: int, name: str) -> dict | None:
    """Find a credit card by name (case-insensitive)."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT name, display_name, emoji, credit_limit
            FROM credit_cards
            WHERE user_id = %s AND LOWER(name) = LOWER(%s)
            """,
            (user_id, name)
        )
        row = cur.fetchone()
        if row:
            return {**row, "is_credit": True}
        return None


def add_credit_card(user_id: int, name: str, display_name: str = None, emoji: str = "💳") -> bool:
    """Add a new credit card. Returns False if already exists."""
    if not display_name:
        display_name = name.upper() if len(name) <= 4 else name.capitalize()
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO credit_cards (user_id, name, display_name, emoji)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, name.lower(), display_name, emoji)
            )
        return True
    except Exception:
        return False


def delete_credit_card(user_id: int, name: str) -> str:
    """
    Delete a credit card. Returns:
    - "ok" if deleted
    - "not_found" if CC doesn't exist
    - "has_balance" if CC still has outstanding balance
    """
    with db_cursor() as cur:
        cur.execute(
            "SELECT id FROM credit_cards WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
        if not cur.fetchone():
            return "not_found"

        # check outstanding balance
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN flow_type='INCOME' THEN amount_idr
                    WHEN flow_type='EXPENSE' THEN -amount_idr
                END
            ), 0) AS saldo
            FROM cash_flows
            WHERE user_id=%s AND LOWER(wallet)=LOWER(%s)
            """,
            (user_id, name)
        )
        saldo = cur.fetchone()["saldo"]
        if saldo != 0:
            return "has_balance"

        cur.execute(
            "DELETE FROM credit_cards WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
    return "ok"


def set_credit_limit(user_id: int, name: str, limit_amount: int) -> bool:
    """Set credit limit for a CC. Returns False if not found."""
    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE credit_cards SET credit_limit=%s
            WHERE user_id=%s AND LOWER(name)=LOWER(%s)
            """,
            (limit_amount, user_id, name)
        )
        return cur.rowcount > 0


def get_cc_balance(user_id: int, cc_name: str) -> int:
    """Get outstanding balance for a credit card (negative = utang)."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN flow_type='INCOME' THEN amount_idr
                    WHEN flow_type='EXPENSE' THEN -amount_idr
                END
            ), 0) AS saldo
            FROM cash_flows
            WHERE user_id=%s AND LOWER(wallet)=LOWER(%s)
            """,
            (user_id, cc_name)
        )
        return cur.fetchone()["saldo"]
