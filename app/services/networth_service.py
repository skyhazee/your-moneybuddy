import logging
from datetime import datetime
from decimal import Decimal

from app.db.connection import db_cursor
from app.services.bibit_service import find_bibit_product
from app.services.price_service import get_price, get_usd_idr
from app.utils.credit_card import get_cc_balance, get_user_credit_cards
from app.utils.exchange import is_displayable_balance
from app.utils.wallet import get_user_wallets

logger = logging.getLogger(__name__)


def _decimal(value) -> Decimal:
    return Decimal(str(value or 0))


def _today_wib():
    import pytz

    return datetime.now(pytz.timezone("Asia/Jakarta")).date()


async def calculate_networth(user_id: int) -> dict:
    usd_idr = await get_usd_idr()
    wallet_list = get_user_wallets(user_id)

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT LOWER(wallet) AS wallet,
                   COALESCE(SUM(
                       CASE
                           WHEN flow_type='INCOME' THEN amount_idr
                           WHEN flow_type='EXPENSE' THEN -amount_idr
                       END
                   ), 0) AS saldo
            FROM cash_flows
            WHERE user_id=%s
            GROUP BY LOWER(wallet)
            """,
            (user_id,),
        )
        wallet_balances = {r["wallet"]: _decimal(r["saldo"]) for r in cur.fetchall()}

        cur.execute(
            """
            SELECT asset_class, symbol, MAX(note) AS note, location,
                   SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END) AS qty,
                   SUM(CASE WHEN side='BUY'
                            THEN quantity * price
                            ELSE -quantity * price
                       END) AS cost
            FROM investment_transactions
            WHERE user_id=%s AND asset_class IN ('OBLIGASI', 'PASAR_UANG', 'SAHAM')
            GROUP BY asset_class, symbol, location
            HAVING SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END) > 0
            """,
            (user_id,),
        )
        fund_rows = cur.fetchall()

        cur.execute(
            """
            SELECT symbol, MAX(note) AS note, MAX(location) AS location,
                   SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END) AS qty
            FROM investment_transactions
            WHERE user_id=%s AND asset_class='CRYPTO'
            GROUP BY symbol
            HAVING SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END) > 0
            """,
            (user_id,),
        )
        crypto_rows = cur.fetchall()

        cur.execute(
            """
            SELECT exchange_label, provider, asset, quantity, usd_value
            FROM exchange_balances
            WHERE user_id=%s
            """,
            (user_id,),
        )
        exchange_rows = cur.fetchall()

    wallet_total = Decimal("0")
    for wallet in wallet_list:
        wallet_total += wallet_balances.get(wallet["name"], Decimal("0"))

    liabilities_total = Decimal("0")
    for cc in get_user_credit_cards(user_id):
        balance = Decimal(get_cc_balance(user_id, cc["name"]))
        if balance < 0:
            liabilities_total += abs(balance)

    synced_exchange_labels = {
        row["exchange_label"].strip().lower()
        for row in exchange_rows
        if row.get("exchange_label")
    }

    obligasi_total = Decimal("0")
    pasar_uang_total = Decimal("0")
    saham_total = Decimal("0")
    for row in fund_rows:
        asset_class = row["asset_class"]
        qty = _decimal(row["qty"])
        value = _decimal(row["cost"])

        note = row.get("note")
        if note and note.startswith("bibit:"):
            product = await find_bibit_product(note[6:])
            if product and product.get("nav"):
                value = qty * Decimal(str(product["nav"]))

        if asset_class == "OBLIGASI":
            obligasi_total += value
        elif asset_class == "PASAR_UANG":
            pasar_uang_total += value
        elif asset_class == "SAHAM":
            saham_total += value

    crypto_total = Decimal("0")
    for row in crypto_rows:
        location = row.get("location")
        if location and location.strip().lower() in synced_exchange_labels:
            continue

        note = row.get("note")
        cg_id = note[3:] if note and note.startswith("cg:") else None
        try:
            price_usd, _source = await get_price(row["symbol"], cg_id)
        except Exception as exc:
            logger.warning("Failed to price %s for net worth: %s", row["symbol"], exc)
            price_usd = None

        if price_usd is not None:
            crypto_total += _decimal(row["qty"]) * Decimal(str(price_usd)) * usd_idr

    exchange_total = Decimal("0")
    hidden_exchange_count = 0
    for row in exchange_rows:
        usd_value = _decimal(row["usd_value"])
        exchange_total += usd_value * usd_idr
        if not is_displayable_balance(row):
            hidden_exchange_count += 1

    assets_total = wallet_total + obligasi_total + pasar_uang_total + saham_total + crypto_total + exchange_total
    net_worth = assets_total - liabilities_total

    return {
        "snapshot_date": _today_wib(),
        "usd_idr": usd_idr,
        "wallet_total": wallet_total,
        "obligasi_total": obligasi_total,
        "pasar_uang_total": pasar_uang_total,
        "saham_total": saham_total,
        "crypto_total": crypto_total,
        "exchange_total": exchange_total,
        "assets_total": assets_total,
        "liabilities_total": liabilities_total,
        "net_worth": net_worth,
        "hidden_exchange_count": hidden_exchange_count,
    }


def save_networth_snapshot(user_id: int, data: dict):
    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO networth_snapshots
            (user_id, snapshot_date, assets_total, liabilities_total, net_worth,
             wallet_total, obligasi_total, pasar_uang_total, saham_total, crypto_total, exchange_total,
             updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (user_id, snapshot_date)
            DO UPDATE SET
                assets_total=EXCLUDED.assets_total,
                liabilities_total=EXCLUDED.liabilities_total,
                net_worth=EXCLUDED.net_worth,
                wallet_total=EXCLUDED.wallet_total,
                obligasi_total=EXCLUDED.obligasi_total,
                pasar_uang_total=EXCLUDED.pasar_uang_total,
                saham_total=EXCLUDED.saham_total,
                crypto_total=EXCLUDED.crypto_total,
                exchange_total=EXCLUDED.exchange_total,
                updated_at=now()
            """,
            (
                user_id,
                data["snapshot_date"],
                data["assets_total"],
                data["liabilities_total"],
                data["net_worth"],
                data["wallet_total"],
                data["obligasi_total"],
                data["pasar_uang_total"],
                data["saham_total"],
                data["crypto_total"],
                data["exchange_total"],
            ),
        )
