"""
Multi-exchange crypto price service with fallback chain and caching.

Fallback Order:
1. Binance API (public)
2. OKX API (public)
3. MEXC API (public)
4. CoinGecko API (public)

Features:
- Automatic fallback if any source fails
- In-memory cache with configurable TTL
- USDT/IDR rate from multiple sources
- Fully async using httpx
"""

import os
import logging
from decimal import Decimal
from time import time

import httpx

logger = logging.getLogger(__name__)

# =========================
# CONFIG
# =========================
STABLECOINS = {"USDT", "USDC", "BUSD", "DAI", "TUSD", "FDUSD"}
CACHE_TTL = 300  # 5 minutes
EXCHANGE_RATE_API_KEY = os.getenv("EXCHANGE_RATE_API_KEY")

_price_cache = {}  # {symbol: {"price": float, "source": str, "ts": float}}
_usd_idr_cache = {"rate": None, "ts": 0}

TIMEOUT = httpx.Timeout(5.0)


# =========================
# EXCHANGE PRICE FETCHERS (ASYNC)
# =========================
async def _fetch_binance(client: httpx.AsyncClient, symbol: str) -> float | None:
    try:
        r = await client.get(
            "https://api.binance.com/api/v3/ticker/price",
            params={"symbol": f"{symbol}USDT"},
        )
        if r.status_code == 200:
            return float(r.json()["price"])
    except Exception:
        pass
    return None


async def _fetch_okx(client: httpx.AsyncClient, symbol: str) -> float | None:
    try:
        r = await client.get(
            "https://www.okx.com/api/v5/market/ticker",
            params={"instId": f"{symbol}-USDT"},
        )
        if r.status_code == 200:
            data = r.json()
            if data.get("data"):
                return float(data["data"][0]["last"])
    except Exception:
        pass
    return None


async def _fetch_mexc(client: httpx.AsyncClient, symbol: str) -> float | None:
    try:
        r = await client.get(
            "https://api.mexc.com/api/v3/ticker/price",
            params={"symbol": f"{symbol}USDT"},
        )
        if r.status_code == 200:
            return float(r.json()["price"])
    except Exception:
        pass
    return None


async def _fetch_coingecko_by_symbol(client: httpx.AsyncClient, symbol: str) -> float | None:
    """Try CoinGecko using symbol search (best effort)."""
    symbol_map = {
        "BTC": "bitcoin",
        "ETH": "ethereum",
        "BNB": "binancecoin",
        "SOL": "solana",
        "ADA": "cardano",
        "XRP": "ripple",
        "DOT": "polkadot",
        "DOGE": "dogecoin",
        "AVAX": "avalanche-2",
        "MATIC": "matic-network",
        "POL": "matic-network",
        "LINK": "chainlink",
        "UNI": "uniswap",
        "ATOM": "cosmos",
        "FTM": "fantom",
        "NEAR": "near",
        "APT": "aptos",
        "SUI": "sui",
        "ARB": "arbitrum",
        "OP": "optimism",
        "SEI": "sei-network",
        "TIA": "celestia",
        "INJ": "injective-protocol",
        "PEPE": "pepe",
        "WIF": "dogwifcoin",
        "BONK": "bonk",
        "SHIB": "shiba-inu",
        "FIL": "filecoin",
        "RENDER": "render-token",
        "STX": "blockstack",
        "IMX": "immutable-x",
        "MANTA": "manta-network",
        "JUP": "jupiter-exchange-solana",
    }
    cg_id = symbol_map.get(symbol.upper())
    if not cg_id:
        return None
    return await _fetch_coingecko_by_id(client, cg_id)


async def _fetch_coingecko_by_id(client: httpx.AsyncClient, cg_id: str) -> float | None:
    try:
        r = await client.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": cg_id, "vs_currencies": "usd"},
        )
        if r.status_code == 200:
            data = r.json()
            if cg_id in data:
                return float(data[cg_id]["usd"])
    except Exception:
        pass
    return None


# =========================
# MAIN PRICE FUNCTION
# =========================
SOURCES = [
    ("binance", _fetch_binance),
    ("okx", _fetch_okx),
    ("mexc", _fetch_mexc),
    ("coingecko", _fetch_coingecko_by_symbol),
]

SOURCE_EMOJI = {
    "binance": "🟢",
    "okx": "🟠",
    "mexc": "🔵",
    "coingecko": "🟣",
    "cache": "💾",
    "cg_manual": "🟣",
    "stable": "💲",
}


async def get_price(symbol: str, cg_id: str | None = None) -> tuple[float | None, str]:
    """
    Get crypto price in USD with fallback chain (async).

    Args:
        symbol: Ticker symbol (e.g. "BTC", "ETH")
        cg_id: Optional CoinGecko ID override (from note field "cg:xxx")

    Returns:
        (price_usd, source_name) or (None, "")
    """
    symbol = symbol.upper()

    # stablecoins
    if symbol in STABLECOINS:
        return 1.0, "stable"

    # check cache
    cached = _price_cache.get(symbol)
    if cached and time() - cached["ts"] < CACHE_TTL:
        return cached["price"], "cache"

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        # if explicit CoinGecko ID provided
        if cg_id:
            price = await _fetch_coingecko_by_id(client, cg_id)
            if price is not None:
                _price_cache[symbol] = {"price": price, "source": "cg_manual", "ts": time()}
                return price, "cg_manual"

        # try fallback chain
        for source_name, fetcher in SOURCES:
            price = await fetcher(client, symbol)
            if price is not None:
                _price_cache[symbol] = {"price": price, "source": source_name, "ts": time()}
                return price, source_name

    return None, ""


# =========================
# USD/IDR RATE
# =========================
async def get_usd_idr() -> Decimal:
    """Get USD/IDR rate with caching (30 min) — async."""
    now = time()

    if _usd_idr_cache["rate"] and now - _usd_idr_cache["ts"] < 1800:
        return _usd_idr_cache["rate"]

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        # Primary: ExchangeRate-API (accurate fiat rate) when configured.
        if EXCHANGE_RATE_API_KEY:
            try:
                r = await client.get(
                    f"https://v6.exchangerate-api.com/v6/{EXCHANGE_RATE_API_KEY}/latest/USD"
                )
                data = r.json()
                if data.get("result") == "success":
                    rate = Decimal(str(data["conversion_rates"]["IDR"]))
                    _usd_idr_cache["rate"] = rate
                    _usd_idr_cache["ts"] = now
                    return rate
            except Exception:
                pass

        # Fallback: Binance USDT/IDRT (low liquidity, less accurate)
        try:
            r = await client.get(
                "https://api.binance.com/api/v3/ticker/price",
                params={"symbol": "USDTIDRT"},
            )
            if r.status_code == 200:
                rate = Decimal(r.json()["price"])
                _usd_idr_cache["rate"] = rate
                _usd_idr_cache["ts"] = now
                return rate
        except Exception:
            pass

    return _usd_idr_cache["rate"] or Decimal("16800")


# =========================
# FORMAT HELPERS
# =========================
def format_qty(qty: Decimal) -> str:
    if qty == qty.to_integral():
        return f"{int(qty):,}"
    return f"{qty.normalize():f}".rstrip("0").rstrip(".")
