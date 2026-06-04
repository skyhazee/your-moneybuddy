import base64
import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlencode

import httpx

from app.db.connection import db_cursor
from app.services.price_service import STABLECOINS, get_price

logger = logging.getLogger(__name__)

KNOWN_EXCHANGES = {
    "binance": "Binance",
    "okx": "OKX",
    "mexc": "MEXC",
    "bybit": "Bybit",
    "coinbase": "Coinbase",
    "indodax": "Indodax",
    "tokocrypto": "Tokocrypto",
    "phantom": "Phantom",
    "wallet": "Wallet",
}

SUPPORTED_SYNC_PROVIDERS = {"binance", "okx"}
TIMEOUT = httpx.Timeout(10.0)
QUOTE_ASSETS = ("USDT", "USDC", "FDUSD", "BUSD")
MIN_DISPLAY_USD = Decimal("1")


def normalize_provider(provider: str) -> str:
    return provider.strip().lower()


def default_exchange_label(provider: str) -> str:
    normalized = normalize_provider(provider)
    return KNOWN_EXCHANGES.get(normalized, provider.strip().title())


def get_user_exchanges(user_id: int, configured_only: bool = False) -> list[dict]:
    where = "WHERE user_id=%s"
    if configured_only:
        where += " AND api_key IS NOT NULL AND api_secret IS NOT NULL"

    with db_cursor(commit=False) as cur:
        cur.execute(
            f"""
            SELECT provider, label, is_active, created_at,
                   api_key IS NOT NULL AS has_api_key,
                   passphrase IS NOT NULL AS has_passphrase,
                   last_synced_at,
                   sync_error
            FROM exchange_accounts
            {where}
            ORDER BY is_active DESC, label
            """,
            (user_id,),
        )
        return cur.fetchall()


def get_exchange_by_label(user_id: int, label: str) -> dict | None:
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT *
            FROM exchange_accounts
            WHERE user_id=%s AND LOWER(label)=LOWER(%s)
            """,
            (user_id, label),
        )
        return cur.fetchone()


def add_exchange(user_id: int, provider: str, label: str | None = None) -> bool:
    provider_name = normalize_provider(provider)
    display_label = label.strip() if label else default_exchange_label(provider_name)

    try:
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO exchange_accounts (user_id, provider, label)
                VALUES (%s, %s, %s)
                """,
                (user_id, provider_name, display_label),
            )
        return True
    except Exception:
        return False


def delete_exchange(user_id: int, label: str) -> bool:
    with db_cursor() as cur:
        cur.execute(
            "DELETE FROM exchange_accounts WHERE user_id=%s AND LOWER(label)=LOWER(%s)",
            (user_id, label),
        )
        return cur.rowcount > 0


def set_exchange_api(
    user_id: int,
    label: str,
    api_key: str,
    api_secret: str,
    passphrase: str | None = None,
) -> bool:
    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE exchange_accounts
            SET api_key=%s, api_secret=%s, passphrase=%s, sync_error=NULL
            WHERE user_id=%s AND LOWER(label)=LOWER(%s)
            """,
            (api_key, api_secret, passphrase, user_id, label),
        )
        return cur.rowcount > 0


def clear_exchange_api(user_id: int, label: str) -> bool:
    with db_cursor() as cur:
        cur.execute(
            """
            UPDATE exchange_accounts
            SET api_key=NULL, api_secret=NULL, passphrase=NULL, sync_error=NULL
            WHERE user_id=%s AND LOWER(label)=LOWER(%s)
            """,
            (user_id, label),
        )
        return cur.rowcount > 0


def get_exchange_balances(user_id: int, label: str | None = None) -> list[dict]:
    with db_cursor(commit=False) as cur:
        if label:
            cur.execute(
                """
                SELECT *
                FROM exchange_balances
                WHERE user_id=%s AND LOWER(exchange_label)=LOWER(%s)
                ORDER BY usd_value DESC NULLS LAST, asset
                """,
                (user_id, label),
            )
        else:
            cur.execute(
                """
                SELECT *
                FROM exchange_balances
                WHERE user_id=%s
                ORDER BY exchange_label, usd_value DESC NULLS LAST, asset
                """,
                (user_id,),
            )
        return cur.fetchall()


async def _asset_usd_value(asset: str, quantity: Decimal) -> Decimal | None:
    asset = asset.upper()
    if quantity == 0:
        return Decimal("0")
    if asset in STABLECOINS or asset in {"USD", "USDT"}:
        return quantity
    price, _ = await get_price(asset)
    if price is None:
        return None
    return quantity * Decimal(str(price))


def is_displayable_balance(row: dict, minimum_usd: Decimal = MIN_DISPLAY_USD) -> bool:
    value = row.get("usd_value")
    if value is None:
        return True
    return Decimal(value) >= minimum_usd


def _merge_balance(balances: list[dict], asset: str, quantity: Decimal, usd_value: Decimal | None):
    if quantity <= 0:
        return

    asset = asset.upper()
    for bal in balances:
        if bal["asset"].upper() != asset:
            continue
        bal["quantity"] = Decimal(bal["quantity"]) + quantity
        if bal["usd_value"] is None:
            bal["usd_value"] = usd_value
        elif usd_value is not None:
            bal["usd_value"] = Decimal(bal["usd_value"]) + usd_value
        return

    balances.append({"asset": asset, "quantity": quantity, "usd_value": usd_value})


def _decimal_from_item(item: dict, fields: tuple[str, ...]) -> Decimal:
    for field in fields:
        raw = item.get(field)
        if raw not in (None, ""):
            return Decimal(str(raw))
    return Decimal("0")


async def _fetch_binance_balances(account: dict) -> list[dict]:
    async def signed_get(client: httpx.AsyncClient, path: str, params: dict):
        query = urlencode(params)
        signature = hmac.new(
            account["api_secret"].encode(),
            query.encode(),
            hashlib.sha256,
        ).hexdigest()
        headers = {"X-MBX-APIKEY": account["api_key"]}
        url = f"https://api.binance.com{path}?{query}&signature={signature}"
        return await client.get(url, headers=headers)

    timestamp = int(time.time() * 1000)

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        r = await signed_get(
            client,
            "/api/v3/account",
            {"timestamp": timestamp, "recvWindow": 5000},
        )
        r.raise_for_status()
        data = r.json()

        balances = []
        for item in data.get("balances", []):
            free = Decimal(item.get("free", "0"))
            locked = Decimal(item.get("locked", "0"))
            qty = free + locked
            if qty <= 0:
                continue
            asset = item["asset"].upper()
            usd_value = await _asset_usd_value(asset, qty)
            balances.append({"asset": asset, "quantity": qty, "usd_value": usd_value})

        await _enrich_binance_avg_buy(account, client, balances)
        return balances


def _moving_average_cost(trades: list[dict]) -> dict:
    qty = Decimal("0")
    cost = Decimal("0")

    for trade in sorted(trades, key=lambda t: t["ts"]):
        trade_qty = Decimal(str(trade["qty"]))
        trade_cost = Decimal(str(trade["cost"]))

        if trade["side"] == "BUY":
            qty += trade_qty
            cost += trade_cost
            continue

        if qty <= 0:
            continue

        avg = cost / qty if qty > 0 else Decimal("0")
        reduce_qty = min(trade_qty, qty)
        cost -= avg * reduce_qty
        qty -= reduce_qty

        if qty <= 0:
            qty = Decimal("0")
            cost = Decimal("0")

    avg_buy = cost / qty if qty > 0 and cost > 0 else None
    return {"qty": qty, "cost": cost if cost > 0 else None, "avg_buy": avg_buy}


async def _enrich_binance_avg_buy(account: dict, client: httpx.AsyncClient, balances: list[dict]):
    async def signed_get(path: str, params: dict):
        query = urlencode(params)
        signature = hmac.new(
            account["api_secret"].encode(),
            query.encode(),
            hashlib.sha256,
        ).hexdigest()
        headers = {"X-MBX-APIKEY": account["api_key"]}
        url = f"https://api.binance.com{path}?{query}&signature={signature}"
        return await client.get(url, headers=headers)

    for bal in balances:
        asset = bal["asset"].upper()
        qty = Decimal(bal["quantity"])
        if asset in STABLECOINS or asset in {"USD"}:
            bal["avg_buy_usd"] = Decimal("1")
            bal["cost_usd"] = qty
            continue

        all_trades = []
        for quote in QUOTE_ASSETS:
            symbol = f"{asset}{quote}"
            params = {
                "symbol": symbol,
                "timestamp": int(time.time() * 1000),
                "recvWindow": 5000,
                "limit": 1000,
            }
            try:
                r = await signed_get("/api/v3/myTrades", params)
                if r.status_code in (400, 404):
                    continue
                r.raise_for_status()
            except Exception:
                continue

            for item in r.json():
                trade_qty = Decimal(item["qty"])
                quote_qty = Decimal(item.get("quoteQty") or (trade_qty * Decimal(item["price"])))
                all_trades.append(
                    {
                        "ts": int(item["time"]),
                        "side": "BUY" if item.get("isBuyer") else "SELL",
                        "qty": trade_qty,
                        "cost": quote_qty,
                    }
                )

        basis = _moving_average_cost(all_trades)
        bal["avg_buy_usd"] = basis["avg_buy"]
        bal["cost_usd"] = qty * basis["avg_buy"] if basis["avg_buy"] else None


def _okx_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _okx_sign(secret: str, timestamp: str, method: str, request_path: str, body: str = "") -> str:
    payload = f"{timestamp}{method.upper()}{request_path}{body}"
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


async def _okx_signed_get(account: dict, client: httpx.AsyncClient, request_path: str):
    timestamp = _okx_timestamp()
    headers = {
        "OK-ACCESS-KEY": account["api_key"],
        "OK-ACCESS-SIGN": _okx_sign(account["api_secret"], timestamp, "GET", request_path),
        "OK-ACCESS-TIMESTAMP": timestamp,
        "OK-ACCESS-PASSPHRASE": account["passphrase"],
        "Content-Type": "application/json",
    }
    r = await client.get(f"https://www.okx.com{request_path}", headers=headers)
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "0":
        raise ValueError(data.get("msg") or f"OKX error code {data.get('code')}")
    return data


async def _append_okx_trading_balances(account: dict, client: httpx.AsyncClient, balances: list[dict]):
    data = await _okx_signed_get(account, client, "/api/v5/account/balance")
    for account_data in data.get("data", []):
        for item in account_data.get("details", []):
            qty = _decimal_from_item(item, ("eq", "cashBal"))
            asset = item.get("ccy", "").upper()
            if not asset or qty <= 0:
                continue
            usd_raw = item.get("eqUsd")
            usd_value = Decimal(usd_raw) if usd_raw not in (None, "") else await _asset_usd_value(asset, qty)
            _merge_balance(balances, asset, qty, usd_value)


async def _append_okx_funding_balances(account: dict, client: httpx.AsyncClient, balances: list[dict]):
    try:
        data = await _okx_signed_get(account, client, "/api/v5/asset/balances")
    except Exception as exc:
        logger.info("OKX funding balance unavailable: %s", exc)
        return

    for item in data.get("data", []):
        asset = item.get("ccy", "").upper()
        qty = _decimal_from_item(item, ("bal",))
        if qty <= 0:
            qty = _decimal_from_item(item, ("availBal",)) + _decimal_from_item(item, ("frozenBal",))
        if not asset or qty <= 0:
            continue
        usd_value = await _asset_usd_value(asset, qty)
        _merge_balance(balances, asset, qty, usd_value)


async def _append_okx_savings_balances(account: dict, client: httpx.AsyncClient, balances: list[dict]):
    try:
        data = await _okx_signed_get(account, client, "/api/v5/finance/savings/balance")
    except Exception as exc:
        logger.info("OKX savings balance unavailable: %s", exc)
        return

    for item in data.get("data", []):
        asset = item.get("ccy", "").upper()
        qty = _decimal_from_item(item, ("amt", "bal", "eq", "totalAmt"))
        if not asset or qty <= 0:
            continue
        usd_value = await _asset_usd_value(asset, qty)
        _merge_balance(balances, asset, qty, usd_value)


async def _fetch_okx_balances(account: dict) -> list[dict]:
    if not account.get("passphrase"):
        raise ValueError("OKX membutuhkan passphrase.")

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        balances = []
        await _append_okx_trading_balances(account, client, balances)
        await _append_okx_funding_balances(account, client, balances)
        await _append_okx_savings_balances(account, client, balances)
        await _enrich_okx_avg_buy(account, client, balances)
        return balances


async def _enrich_okx_avg_buy(account: dict, client: httpx.AsyncClient, balances: list[dict]):
    by_asset = {bal["asset"].upper(): bal for bal in balances}

    for bal in balances:
        asset = bal["asset"].upper()
        qty = Decimal(bal["quantity"])
        if asset in STABLECOINS or asset in {"USD"}:
            bal["avg_buy_usd"] = Decimal("1")
            bal["cost_usd"] = qty

    try:
        data = await _okx_signed_get(
            account,
            client,
            "/api/v5/trade/fills-history?instType=SPOT&limit=100",
        )
    except Exception as exc:
        logger.warning("OKX fills history unavailable for avg buy: %s", exc)
        return

    trades_by_asset = {}
    for item in data.get("data", []):
        inst_id = item.get("instId", "")
        parts = inst_id.split("-")
        if len(parts) < 2:
            continue
        base, quote = parts[0].upper(), parts[1].upper()
        if base not in by_asset or quote not in QUOTE_ASSETS:
            continue

        qty = Decimal(item.get("fillSz") or "0")
        px = Decimal(item.get("fillPx") or "0")
        if qty <= 0 or px <= 0:
            continue

        fee = abs(Decimal(item.get("fillFee") or item.get("fee") or "0"))
        fee_ccy = (item.get("fillFeeCcy") or item.get("feeCcy") or "").upper()
        raw_qty = qty
        if item.get("side", "").upper() == "BUY":
            if fee_ccy == quote:
                cost = qty * px + fee
            elif fee_ccy == base:
                qty = max(Decimal("0"), qty - fee)
                cost = raw_qty * px
            else:
                cost = qty * px
        else:
            cost = qty * px

        trades_by_asset.setdefault(base, []).append(
            {
                "ts": int(item.get("ts") or 0),
                "side": item.get("side", "").upper(),
                "qty": qty,
                "cost": cost,
            }
        )

    for asset, trades in trades_by_asset.items():
        basis = _moving_average_cost(trades)
        avg_buy = basis["avg_buy"]
        by_asset[asset]["avg_buy_usd"] = avg_buy
        by_asset[asset]["cost_usd"] = Decimal(by_asset[asset]["quantity"]) * avg_buy if avg_buy else None


async def fetch_exchange_balances(account: dict) -> list[dict]:
    provider = normalize_provider(account["provider"])
    if provider == "binance":
        return await _fetch_binance_balances(account)
    if provider == "okx":
        return await _fetch_okx_balances(account)
    raise ValueError(f"Sync provider {provider} belum didukung.")


def save_exchange_balances(user_id: int, account: dict, balances: list[dict], error: str | None = None):
    with db_cursor() as cur:
        if error:
            cur.execute(
                """
                UPDATE exchange_accounts
                SET sync_error=%s
                WHERE user_id=%s AND label=%s
                """,
                (error[:500], user_id, account["label"]),
            )
            return

        cur.execute(
            """
            DELETE FROM exchange_balances
            WHERE user_id=%s AND exchange_label=%s
            """,
            (user_id, account["label"]),
        )

        for bal in balances:
            cur.execute(
                """
                INSERT INTO exchange_balances
                (user_id, exchange_label, provider, asset, quantity, usd_value,
                 avg_buy_usd, cost_usd, fetched_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (user_id, exchange_label, asset)
                DO UPDATE SET
                    provider=EXCLUDED.provider,
                    quantity=EXCLUDED.quantity,
                    usd_value=EXCLUDED.usd_value,
                    avg_buy_usd=EXCLUDED.avg_buy_usd,
                    cost_usd=EXCLUDED.cost_usd,
                    fetched_at=EXCLUDED.fetched_at
                """,
                (
                    user_id,
                    account["label"],
                    account["provider"],
                    bal["asset"],
                    bal["quantity"],
                    bal["usd_value"],
                    bal.get("avg_buy_usd"),
                    bal.get("cost_usd"),
                ),
            )

        cur.execute(
            """
            UPDATE exchange_accounts
            SET last_synced_at=now(), sync_error=NULL
            WHERE user_id=%s AND label=%s
            """,
            (user_id, account["label"]),
        )


async def sync_exchange_account(user_id: int, label: str) -> tuple[int, str | None]:
    account = get_exchange_by_label(user_id, label)
    if not account:
        return 0, "Exchange tidak ditemukan."
    if not account.get("api_key") or not account.get("api_secret"):
        return 0, "API key belum diset."

    try:
        balances = await fetch_exchange_balances(account)
        save_exchange_balances(user_id, account, balances)
        return len(balances), None
    except Exception as exc:
        logger.warning("Failed to sync exchange %s: %s", label, exc)
        save_exchange_balances(user_id, account, [], str(exc))
        return 0, str(exc)


async def sync_all_configured_exchanges() -> list[tuple[int, str, int, str | None]]:
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT *
            FROM exchange_accounts
            WHERE is_active=TRUE
              AND api_key IS NOT NULL
              AND api_secret IS NOT NULL
            ORDER BY user_id, label
            """
        )
        accounts = cur.fetchall()

    results = []
    for account in accounts:
        count, error = await sync_exchange_account(account["user_id"], account["label"])
        results.append((account["user_id"], account["label"], count, error))
    return results


async def sync_user_configured_exchanges(user_id: int) -> list[tuple[int, str, int, str | None]]:
    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT *
            FROM exchange_accounts
            WHERE user_id=%s
              AND is_active=TRUE
              AND api_key IS NOT NULL
              AND api_secret IS NOT NULL
            ORDER BY label
            """,
            (user_id,),
        )
        accounts = cur.fetchall()

    results = []
    for account in accounts:
        count, error = await sync_exchange_account(user_id, account["label"])
        results.append((user_id, account["label"], count, error))
    return results
