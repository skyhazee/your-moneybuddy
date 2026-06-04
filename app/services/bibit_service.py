import json
import logging
import time
from decimal import Decimal

import httpx

logger = logging.getLogger(__name__)

BIBIT_API_URL = "https://api.bibit.id/products/list"
TIMEOUT = httpx.Timeout(10.0)
CACHE_TTL = 900

FUND_TYPES = {
    "equity": 1,
    "balanced": 0,
    "fixed_income": 2,
    "money_market": 3,
}

ASSET_CLASS_BY_ROBO = {
    "moneymarket": "PASAR_UANG",
    "fixedincome": "OBLIGASI",
    "equity": "SAHAM",
}

ASSET_CLASS_BY_TYPE = {
    "pasar uang": "PASAR_UANG",
    "obligasi": "OBLIGASI",
    "saham": "SAHAM",
}

_product_cache: dict[str, tuple[float, list[dict]]] = {}


def _decrypt_bibit_payload(payload: str) -> list[dict]:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad

    iv = bytes.fromhex(payload[:32])
    encrypted = bytes.fromhex(payload[32:-32])
    secret = payload[-32:].encode()
    cipher = AES.new(secret, AES.MODE_CBC, iv)
    decrypted = unpad(cipher.decrypt(encrypted), AES.block_size)
    return json.loads(decrypted.decode())


def _normalize_product(raw: dict) -> dict:
    nav = raw.get("nav") or {}
    robocategory = (raw.get("robocategory") or "").lower()
    type_name = raw.get("type") or ""
    asset_class = ASSET_CLASS_BY_ROBO.get(robocategory) or ASSET_CLASS_BY_TYPE.get(type_name.lower())
    return {
        "id": raw.get("id"),
        "symbol": raw.get("symbol") or f"RD{raw.get('id')}",
        "name": raw.get("name"),
        "type": type_name,
        "robocategory": robocategory,
        "asset_class": asset_class,
        "nav": Decimal(str(nav.get("value"))) if nav.get("value") is not None else None,
        "nav_date": nav.get("date"),
    }


async def search_bibit_products(query: str, limit: int = 5) -> list[dict]:
    cache_key = f"{query.strip().lower()}:{limit}"
    cached = _product_cache.get(cache_key)
    if cached and time.time() - cached[0] < CACHE_TTL:
        return cached[1]

    params = {
        "name": query,
        "page": 1,
        "limit": limit,
        "sort": "asc",
        "sort_by": 7,
    }
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "identity",
        "Origin": "https://bibit.id",
        "Pragma": "no-cache",
        "User-Agent": "Mozilla/5.0",
    }

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        response = await client.get(BIBIT_API_URL, params=params, headers=headers)
        response.raise_for_status()
        data = response.json()

    products = [_normalize_product(item) for item in _decrypt_bibit_payload(data["data"])]
    _product_cache[cache_key] = (time.time(), products)
    return products


async def find_bibit_product(query: str) -> dict | None:
    products = await search_bibit_products(query, limit=5)
    if not products:
        return None

    normalized_query = query.strip().lower()
    for product in products:
        if product["name"] and product["name"].strip().lower() == normalized_query:
            return product
    return products[0]
