from app.db.connection import db_cursor


def get_or_create_user(telegram_id: int, username: str | None):
    with db_cursor() as cur:
        cur.execute(
            "SELECT id FROM users WHERE telegram_id = %s",
            (telegram_id,)
        )
        user = cur.fetchone()

        if user:
            return user["id"]

        cur.execute(
            """
            INSERT INTO users (telegram_id, username)
            VALUES (%s, %s)
            RETURNING id
            """,
            (telegram_id, username)
        )
        user_id = cur.fetchone()["id"]

    # auto-create default wallets for new user
    from app.utils.wallet import create_default_wallets
    create_default_wallets(user_id)

    return user_id
