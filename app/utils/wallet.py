from app.db.connection import db_cursor


DEFAULT_WALLETS = [
    ("sinarmas", "Sinarmas", "🏦", True, "IDR", "bank"),
    ("cash", "Cash", "💵", False, "IDR", "cash"),
]

SUPPORTED_WALLET_CURRENCIES = {"IDR", "USD"}


def create_default_wallets(user_id: int):
    """Auto-create default wallets for a new user."""
    with db_cursor() as cur:
        for name, display, emoji, is_default, currency, wallet_type in DEFAULT_WALLETS:
            cur.execute(
                """
                INSERT INTO wallets (user_id, name, display_name, emoji, is_default, currency, wallet_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, name) DO NOTHING
                """,
                (user_id, name, display, emoji, is_default, currency, wallet_type)
            )


def get_user_wallets(user_id: int) -> list[dict]:
    """Get all wallets for a user."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT name, display_name, emoji, is_default,
                   COALESCE(currency, 'IDR') AS currency,
                   COALESCE(wallet_type, 'cash') AS wallet_type
            FROM wallets
            WHERE user_id = %s
            ORDER BY is_default DESC, name
            """,
            (user_id,)
        )
        return cur.fetchall()


def resolve_wallet(user_id: int, name: str) -> dict | None:
    """Find a wallet by name (case-insensitive). Also checks credit cards."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT name, display_name, emoji, is_default,
                   COALESCE(currency, 'IDR') AS currency,
                   COALESCE(wallet_type, 'cash') AS wallet_type
            FROM wallets
            WHERE user_id = %s AND LOWER(name) = LOWER(%s)
            """,
            (user_id, name)
        )
        row = cur.fetchone()
        if row:
            return row

        # Fallback: check credit cards
        cur.execute(
            """
            SELECT name, display_name, emoji, credit_limit
            FROM credit_cards
            WHERE user_id = %s AND LOWER(name) = LOWER(%s)
            """,
            (user_id, name)
        )
        cc = cur.fetchone()
        if cc:
            return {**cc, "is_credit": True, "is_default": False, "currency": "IDR", "wallet_type": "credit"}
        return None


def get_default_wallet(user_id: int) -> dict | None:
    """Get the default wallet (for /gaji)."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT name, display_name, emoji,
                   COALESCE(currency, 'IDR') AS currency,
                   COALESCE(wallet_type, 'cash') AS wallet_type
            FROM wallets
            WHERE user_id = %s AND is_default = TRUE
            LIMIT 1
            """,
            (user_id,)
        )
        return cur.fetchone()


def add_wallet(
    user_id: int,
    name: str,
    display_name: str = None,
    emoji: str = "💳",
    currency: str = "IDR",
    wallet_type: str = "cash",
) -> bool:
    """Add a new wallet. Returns False if already exists."""
    if not display_name:
        display_name = name.upper() if len(name) <= 4 else name.capitalize()
    currency = currency.upper()
    if currency not in SUPPORTED_WALLET_CURRENCIES:
        currency = "IDR"
    try:
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO wallets (user_id, name, display_name, emoji, currency, wallet_type)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (user_id, name.lower(), display_name, emoji, currency, wallet_type)
            )
        return True
    except Exception:
        return False


def delete_wallet(user_id: int, name: str) -> str:
    """
    Delete a wallet. Returns:
    - "ok" if deleted
    - "not_found" if wallet doesn't exist
    - "has_balance" if wallet still has balance
    - "is_default" if trying to delete default wallet
    """
    with db_cursor() as cur:
        # check exists
        cur.execute(
            "SELECT is_default FROM wallets WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
        wallet = cur.fetchone()
        if not wallet:
            return "not_found"

        if wallet["is_default"]:
            return "is_default"

        # check balance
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
            "DELETE FROM wallets WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
    return "ok"


def set_default_wallet(user_id: int, name: str) -> bool:
    """Set a wallet as default. Returns False if not found."""
    with db_cursor() as cur:
        cur.execute(
            "SELECT id FROM wallets WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
        if not cur.fetchone():
            return False

        # unset all defaults
        cur.execute(
            "UPDATE wallets SET is_default=FALSE WHERE user_id=%s",
            (user_id,)
        )
        # set new default
        cur.execute(
            "UPDATE wallets SET is_default=TRUE WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
            (user_id, name)
        )
    return True


def get_wallet_emoji(name: str, wallets: list[dict] = None) -> str:
    """Get emoji for a wallet name. Fallback to 💳."""
    if wallets:
        for w in wallets:
            if w["name"].lower() == name.lower():
                return w["emoji"]
    return "💳"
