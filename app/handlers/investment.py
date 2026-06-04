from telegram import Update
from telegram.ext import ContextTypes
from decimal import Decimal

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.services.price_service import STABLECOINS
from app.services.bibit_service import find_bibit_product, search_bibit_products


def _fmt_decimal(value: Decimal) -> str:
    if value == value.to_integral():
        return f"{int(value):,}"
    return f"{value.normalize():f}".rstrip("0").rstrip(".")


def _parse_idr_amount(raw: str) -> Decimal:
    value = raw.replace("_", "").replace(",", ".").lower()
    multiplier = Decimal("1")
    if value.endswith("jt"):
        value = value[:-2]
        multiplier = Decimal("1000000")
    elif value.endswith("juta"):
        value = value[:-4]
        multiplier = Decimal("1000000")
    elif value.endswith("rb"):
        value = value[:-2]
        multiplier = Decimal("1000")
    elif value.endswith("k"):
        value = value[:-1]
        multiplier = Decimal("1000")
    return Decimal(value) * multiplier


def _parse_fund_args(args: list[str]):
    if len(args) < 3:
        return None

    side = args[0].upper()
    if side not in ("BUY", "SELL"):
        return None

    try:
        amount = _parse_idr_amount(args[1])
    except Exception:
        return None

    tokens = args[2:]
    location = None
    if tokens and tokens[-1].lower() in {"bibit", "bareksa", "ajaib"}:
        location = tokens.pop()

    nav = None
    if tokens:
        try:
            nav = Decimal(tokens[-1].replace("_", "").replace(",", "."))
            tokens = tokens[:-1]
        except Exception:
            pass

    product_name = " ".join(tokens).strip()
    if not product_name:
        return None

    return side, amount, product_name, nav, location or "Bibit"


# =========================
# CRYPTO
# =========================
@with_user
async def crypto(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /crypto
    /crypto buy 820.2 USDC
    /crypto buy 1 SOL 218
    /crypto buy 4000 MON 0.025 cg:mon-protocol
    /crypto sell 1 SOL 220
    """

    # =========================
    # LIST HOLDINGS
    # =========================
    if not context.args:
        with db_cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT
                  symbol,
                  location,
                  SUM(
                    CASE WHEN side='BUY' THEN quantity ELSE -quantity END
                  ) AS qty
                FROM investment_transactions
                WHERE user_id=%s AND asset_class='CRYPTO'
                GROUP BY symbol, location
                HAVING SUM(
                  CASE WHEN side='BUY' THEN quantity ELSE -quantity END
                ) > 0
                """,
                (user_id,)
            )
            rows = cur.fetchall()

        if not rows:
            await update.message.reply_text("🪙 Belum ada crypto")
            return

        msg = "🪙 CRYPTO HOLDINGS\n\n"
        for r in rows:
            loc = f" ({r['location']})" if r['location'] else ""
            msg += f"• {r['symbol']}{loc} : {r['qty']}\n"

        await update.message.reply_text(msg)
        return

    # =========================
    # BUY / SELL
    # =========================
    if len(context.args) < 3:
        await update.message.reply_text(
            "❌ Format:\n"
            "/crypto buy 1 SOL 218\n"
            "/crypto buy 820.2 USDC OKX\n"
            "/crypto buy 595 JUP 0.2 Wallet Sol\n"
            "/crypto buy 4000 MON 0.025 cg:mon-protocol"
        )
        return

    side = context.args[0].upper()
    if side not in ("BUY", "SELL"):
        await update.message.reply_text("❌ BUY atau SELL")
        return

    try:
        qty = Decimal(context.args[1])
        symbol = context.args[2].upper()
    except Exception:
        await update.message.reply_text("❌ Quantity / symbol tidak valid")
        return

    price = Decimal("0")
    note = None
    location = None

    # Parse remaining args: [price] [location...] [cg:xxx]
    remaining = list(context.args[3:])

    # extract cg:id if last arg starts with "cg:"
    if remaining and remaining[-1].startswith("cg:"):
        note = remaining.pop()

    # try to parse price from first remaining arg
    if remaining:
        try:
            price = Decimal(remaining[0])
            remaining = remaining[1:]
        except Exception:
            pass  # not a price, treat as location

    # everything left is location
    if remaining:
        location = " ".join(remaining)

    # Auto-set price=1 for stablecoins if no explicit price given
    if price == 0 and symbol in STABLECOINS:
        price = Decimal("1")

    # Auto-detect location for SELL if not provided
    if side == "SELL" and not location:
        with db_cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT location
                FROM investment_transactions
                WHERE user_id=%s AND asset_class='CRYPTO' AND symbol=%s AND location IS NOT NULL
                GROUP BY location
                ORDER BY SUM(CASE WHEN side='BUY' THEN quantity ELSE -quantity END) DESC
                LIMIT 1
                """,
                (user_id, symbol)
            )
            row = cur.fetchone()
            if row and row["location"]:
                location = row["location"]

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO investment_transactions
            (user_id, asset_class, symbol, side, quantity, price, currency, note, location)
            VALUES (%s,'CRYPTO',%s,%s,%s,%s,'USD',%s,%s)
            """,
            (user_id, symbol, side, qty, price, note, location)
        )

    msg = f"🪙 Crypto {side}\n\n{qty} {symbol}"
    if price > 0:
        msg += f" @ {price} USD"
    else:
        msg += " (airdrop)"

    if location:
        msg += f"\n📍 {location}"

    if note:
        msg += "\n(cg)"

    await update.message.reply_text(msg)


@with_user
async def reksadana(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /reksadana search <nama produk>
    /reksadana buy <nominal_idr> <nama produk> [nab] [lokasi]
    /reksadana sell <nominal_idr> <nama produk> [nab] [lokasi]
    """
    if not context.args:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/reksadana search <nama produk>`\n"
            "`/reksadana buy <nominal_idr> <nama produk> [nab] [lokasi]`\n\n"
            "Contoh:\n"
            "`/reksadana search Sucorinvest Money Market Fund`\n"
            "`/reksadana buy 1000000 Sucorinvest Money Market Fund Bibit`\n"
            "`/reksadana buy 1000000 Sucorinvest Money Market Fund 1961.31 Bibit`",
            parse_mode="Markdown",
        )
        return

    action = context.args[0].lower()
    if action == "search":
        query = " ".join(context.args[1:]).strip()
        if not query:
            await update.message.reply_text("❌ Ketik nama produk yang mau dicari.")
            return

        products = await search_bibit_products(query, limit=5)
        if not products:
            await update.message.reply_text("📭 Produk tidak ditemukan di Bibit.")
            return

        msg = "🔎 *HASIL BIBIT*\n\n"
        for p in products:
            nav = f"{p['nav']:,.4f}" if p["nav"] is not None else "-"
            msg += (
                f"• *{p['name']}*\n"
                f"  Tipe: {p['type']} | Class: `{p['asset_class'] or '-'}`\n"
                f"  NAB: {nav} IDR"
            )
            if p.get("nav_date"):
                msg += f" ({p['nav_date']})"
            msg += "\n\n"
        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    parsed = _parse_fund_args(context.args)
    if not parsed:
        await update.message.reply_text(
            "❌ Format:\n"
            "`/reksadana buy <nominal_idr> <nama produk> [nab] [lokasi]`\n"
            "`/reksadana sell <nominal_idr> <nama produk> [nab] [lokasi]`",
            parse_mode="Markdown",
        )
        return

    side, amount, product_name, nav_override, location = parsed
    product = await find_bibit_product(product_name)
    if not product:
        await update.message.reply_text("📭 Produk tidak ditemukan di Bibit.")
        return
    if product["asset_class"] not in {"PASAR_UANG", "OBLIGASI", "SAHAM"}:
        await update.message.reply_text(
            f"❌ Tipe produk `{product['type']}` belum didukung.",
            parse_mode="Markdown",
        )
        return

    nav = nav_override or product["nav"]
    if not nav or nav <= 0:
        await update.message.reply_text("❌ NAB produk tidak tersedia. Isi manual di akhir command.")
        return

    units = amount / nav
    note = f"bibit:{product['name']}"

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO investment_transactions
            (user_id, asset_class, symbol, side, quantity, price, currency, note, location)
            VALUES (%s, %s, %s, %s, %s, %s, 'IDR', %s, %s)
            """,
            (
                user_id,
                product["asset_class"],
                product["symbol"],
                side,
                units,
                nav,
                note,
                location,
            ),
        )

    await update.message.reply_text(
        f"✅ Reksadana {side}\n\n"
        f"{product['name']}\n"
        f"Tipe: {product['type']}\n"
        f"Nominal: {amount:,.0f} IDR\n"
        f"Unit: {_fmt_decimal(units)}\n"
        f"NAB: {nav:,.4f} IDR\n"
        f"📍 {location}"
    )


# =========================
# OBLIGASI
# =========================
@with_user
async def obligasi(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) != 2:
        await update.message.reply_text(
            "❌ Format: `/obligasi buy/sell <nominal>`\n\n"
            "Contoh:\n"
            "`/obligasi buy 1000000`\n"
            "`/obligasi sell 500000`",
            parse_mode="Markdown"
        )
        return

    side = context.args[0].upper()
    if side not in ("BUY", "SELL"):
        await update.message.reply_text("❌ BUY atau SELL")
        return

    try:
        amount = Decimal(context.args[1])
    except Exception:
        await update.message.reply_text("❌ Nominal tidak valid")
        return

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO investment_transactions
            (user_id, asset_class, side, quantity, price, currency)
            VALUES (%s,'OBLIGASI',%s,1,%s,'IDR')
            """,
            (user_id, side, amount)
        )

    await update.message.reply_text(
        f"🏦 Obligasi {side}\n\n{amount:,.0f} IDR"
    )


# =========================
# PASAR UANG
# =========================
@with_user
async def pasaruang(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    if len(context.args) != 2:
        await update.message.reply_text(
            "❌ Format: `/pasaruang buy/sell <nominal>`\n\n"
            "Contoh:\n"
            "`/pasaruang buy 1000000`\n"
            "`/pasaruang sell 500000`",
            parse_mode="Markdown"
        )
        return

    side = context.args[0].upper()
    if side not in ("BUY", "SELL"):
        await update.message.reply_text("❌ BUY atau SELL")
        return

    try:
        amount = Decimal(context.args[1])
    except Exception:
        await update.message.reply_text("❌ Nominal tidak valid")
        return

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO investment_transactions
            (user_id, asset_class, side, quantity, price, currency)
            VALUES (%s,'PASAR_UANG',%s,1,%s,'IDR')
            """,
            (user_id, side, amount)
        )

    await update.message.reply_text(
        f"💧 Pasar Uang {side}\n\n{amount:,.0f} IDR"
    )
