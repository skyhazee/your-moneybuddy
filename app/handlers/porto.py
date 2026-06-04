from telegram import Update
from telegram.ext import ContextTypes
from decimal import Decimal
from datetime import datetime
import pytz

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.exchange import is_displayable_balance, sync_user_configured_exchanges
from app.utils.wallet import get_user_wallets
from app.utils.credit_card import get_user_credit_cards, get_cc_balance
from app.services.bibit_service import find_bibit_product
from app.services.price_service import (
    get_price,
    get_usd_idr,
    format_qty,
    SOURCE_EMOJI,
)
from app.services.networth_service import save_networth_snapshot


def _fmt_signed_usd(value: Decimal) -> str:
    if value < 0:
        return f"-${abs(value):,.2f}"
    return f"${value:,.2f}"


def _fmt_idr(value: Decimal) -> str:
    if value < 0:
        return f"-{abs(value):,.0f} IDR"
    return f"{value:,.0f} IDR"


def _fmt_pct(value: Decimal) -> str:
    return f"{value:+.1f}%"


def _fmt_alloc(value: Decimal, total: Decimal) -> str:
    if total <= 0:
        return "0.0%"
    return f"{(value / total * 100):.1f}%"


def _fmt_money_pct(value: Decimal, total: Decimal) -> str:
    return f"{_fmt_idr(value)} ({_fmt_alloc(value, total)})"


def _fmt_compact_qty(value: Decimal, max_decimals: int = 6) -> str:
    if value == value.to_integral():
        return f"{int(value):,}"
    quant = Decimal(1).scaleb(-max_decimals)
    value = value.quantize(quant).normalize()
    return f"{value:f}".rstrip("0").rstrip(".")


def _short_name(name: str, max_len: int = 34) -> str:
    if len(name) <= max_len:
        return name
    return name[:max_len - 1].rstrip() + "…"


# =========================
# PORTFOLIO
# =========================
@with_user
async def porto(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    try:
        await sync_user_configured_exchanges(user_id)
    except Exception:
        pass

    usd_idr = await get_usd_idr()

    wallet_list = get_user_wallets(user_id)

    with db_cursor(commit=False) as cur:
        # =========================
        # WALLET BALANCES (dynamic)
        # =========================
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
            (user_id,)
        )
        wallet_balances = {r["wallet"]: Decimal(r["saldo"] or 0) for r in cur.fetchall()}

        wallet_total = Decimal("0")
        wallet_lines = []
        for w in wallet_list:
            bal = wallet_balances.get(w["name"], Decimal("0"))
            wallet_total += bal
            wallet_lines.append(f"{w['emoji']} {w['display_name']} : {bal:,.0f} IDR")

        # =========================
        # CREDIT CARDS (liabilities)
        # =========================
        cc_list = get_user_credit_cards(user_id)
        cc_total = Decimal("0")
        cc_lines = []
        for cc in cc_list:
            bal = Decimal(get_cc_balance(user_id, cc["name"]))
            outstanding = abs(bal) if bal < 0 else Decimal("0")
            cc_total += outstanding
            status = "🔴" if outstanding > 0 else "🟢"
            line = f"{status} {cc['emoji']} {cc['display_name']} : -{outstanding:,.0f} IDR"
            if cc["credit_limit"] and cc["credit_limit"] > 0:
                pct = (outstanding / cc["credit_limit"]) * 100
                line += f" ({pct:.0f}%)"
            cc_lines.append(line)

        # =========================
        # REKSADANA / FIXED INCOME
        # =========================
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

        # =========================
        # CRYPTO
        # =========================
        cur.execute(
            """
            SELECT
              symbol,
              MAX(note) AS note,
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
        crypto_rows = cur.fetchall()

        # =========================
        # EXCHANGE SNAPSHOTS
        # =========================
        cur.execute(
            """
            SELECT exchange_label, provider, asset, quantity, usd_value,
                   avg_buy_usd, cost_usd, fetched_at
            FROM exchange_balances
            WHERE user_id=%s
            ORDER BY exchange_label, usd_value DESC NULLS LAST, asset
            """,
            (user_id,),
        )
        exchange_rows = cur.fetchall()

    synced_exchange_labels = {
        row["exchange_label"].strip().lower()
        for row in exchange_rows
        if row.get("exchange_label")
    }

    obligasi = Decimal("0")
    pasar_uang = Decimal("0")
    saham = Decimal("0")
    fund_lines = []
    for row in fund_rows:
        asset_class = row["asset_class"]
        note = row["note"]
        qty = Decimal(row["qty"])
        cost = Decimal(row["cost"] or 0)
        value = cost
        product_name = row["symbol"] or asset_class
        price_text = ""

        if note and note.startswith("bibit:"):
            product_name = note[6:]
            product = await find_bibit_product(product_name)
            if product and product.get("nav"):
                value = qty * Decimal(product["nav"])
                price_text = f"NAB {Decimal(product['nav']):,.4f}"
                if product.get("nav_date"):
                    price_text += f" · {product['nav_date']}"

        if asset_class == "OBLIGASI":
            obligasi += value
        elif asset_class == "PASAR_UANG":
            pasar_uang += value
        elif asset_class == "SAHAM":
            saham += value

        cost_pct = ((value - cost) / cost * 100) if cost > 0 else Decimal("0")
        pnl = value - cost
        location = f" · {row['location']}" if row.get("location") else ""
        type_label = asset_class.replace("_", " ").title()
        fund_lines.append(
            f"• *{_short_name(product_name)}*\n"
            f"  {_fmt_idr(value)} · {type_label}{location}\n"
            f"  Unit {_fmt_compact_qty(qty)}"
            f"{f' · {price_text}' if price_text else ''}\n"
            f"  Modal {_fmt_idr(cost)} · PnL {_fmt_idr(pnl)} ({_fmt_pct(cost_pct)})"
        )

    crypto_total = Decimal("0")
    crypto_lines = []

    for row in crypto_rows:
        symbol = row["symbol"]
        note = row["note"]
        location = row["location"]
        qty = Decimal(row["qty"])
        if location and location.strip().lower() in synced_exchange_labels:
            continue

        # extract cg_id from note if present
        cg_id = note[3:] if note and note.startswith("cg:") else None
        price_usd, source = await get_price(symbol, cg_id)

        src_emoji = SOURCE_EMOJI.get(source, "")

        if price_usd is not None:
            value = qty * Decimal(str(price_usd)) * usd_idr
            crypto_total += value
            price_txt = f"${price_usd:.4f}"
            value_txt = f"{value:,.0f} IDR"
        else:
            price_txt = "no price"
            value_txt = ""

        # build label with optional location
        label = symbol
        if location:
            label += f" · {location}"

        crypto_lines.append(
            f"• *{label}*\n"
            f"  {value_txt or 'no value'} · Qty {_fmt_compact_qty(qty)}\n"
            f"  Price {price_txt} {src_emoji}".rstrip()
        )

    exchange_total_usd = Decimal("0")
    exchange_lines = []
    hidden_exchange_count = 0
    for row in exchange_rows:
        asset = row["asset"].upper()
        qty = Decimal(row["quantity"])
        usd_value = Decimal(row["usd_value"]) if row["usd_value"] is not None else None
        avg_buy = Decimal(row["avg_buy_usd"]) if row.get("avg_buy_usd") is not None else None
        cost = Decimal(row["cost_usd"]) if row.get("cost_usd") is not None else None

        if usd_value is not None:
            exchange_total_usd += usd_value
            value_idr = usd_value * usd_idr
            value_txt = _fmt_idr(value_idr)
        else:
            value_txt = "no value"

        if not is_displayable_balance(row):
            hidden_exchange_count += 1
            continue

        pnl_txt = None
        if usd_value is not None:
            if cost is None and avg_buy is not None:
                cost = qty * avg_buy
            if cost is not None:
                pnl = usd_value - cost
                pnl_pct = (pnl / cost * 100) if cost > 0 else Decimal("0")
                pnl_txt = f"PnL {_fmt_signed_usd(pnl)} ({_fmt_pct(pnl_pct)})"

        avg_txt = f" · Avg ${avg_buy:,.4f}" if avg_buy is not None else ""
        pnl_line = f"\n  {pnl_txt}" if pnl_txt else ""
        exchange_lines.append(
            f"• *{asset}* · {row['exchange_label']}\n"
            f"  {value_txt} · Qty {_fmt_compact_qty(qty)}\n"
            f"  {avg_txt.lstrip(' ·') if avg_txt else 'Avg -'}"
            f"{pnl_line}"
        )

    exchange_total = exchange_total_usd * usd_idr
    assets_total = wallet_total + obligasi + pasar_uang + saham + crypto_total + exchange_total
    net_worth = assets_total - cc_total
    save_networth_snapshot(
        user_id,
        {
            "snapshot_date": datetime.now(pytz.timezone("Asia/Jakarta")).date(),
            "assets_total": assets_total,
            "liabilities_total": cc_total,
            "net_worth": net_worth,
            "wallet_total": wallet_total,
            "obligasi_total": obligasi,
            "pasar_uang_total": pasar_uang,
            "saham_total": saham,
            "crypto_total": crypto_total,
            "exchange_total": exchange_total,
        },
    )

    # =========================
    # OUTPUT
    # =========================
    msg = "📊 *PORTOFOLIO*\n\n"
    msg += "🔢 *NET WORTH*\n"
    msg += f"📈 Aset       : *{_fmt_idr(assets_total)}*\n"
    if cc_total > 0:
        msg += f"💳 Utang CC   : *{_fmt_idr(-cc_total)}*\n"
    msg += f"💰 Total bersih: *{_fmt_idr(net_worth)}*\n"
    msg += f"ℹ️ Kurs USD/IDR: {usd_idr:,.0f}\n\n"

    msg += "💼 *DOMPET*\n"
    msg += "\n".join(wallet_lines) + "\n\n"

    if cc_lines:
        msg += "💳 *CREDIT CARD*\n"
        msg += "\n".join(cc_lines) + "\n\n"

    msg += (
        "📌 *RINGKASAN ASET*\n"
        f"💼 Dompet     : {_fmt_money_pct(wallet_total, assets_total)}\n"
        f"💧 Pasar Uang : {_fmt_money_pct(pasar_uang, assets_total)}\n"
        f"🏦 Obligasi   : {_fmt_money_pct(obligasi, assets_total)}\n"
        f"📈 Saham      : {_fmt_money_pct(saham, assets_total)}\n"
        f"🏦 Exchange   : {_fmt_money_pct(exchange_total, assets_total)}\n"
        f"🪙 Crypto     : {_fmt_money_pct(crypto_total, assets_total)}\n\n"
    )

    if crypto_lines:
        msg += "🪙 *CRYPTO MANUAL*\n"
        msg += "\n".join(crypto_lines) + "\n\n"

    if fund_lines:
        msg += "🌱 *REKSADANA*\n"
        msg += "\n".join(fund_lines) + "\n\n"

    if exchange_lines:
        msg += "🏦 *EXCHANGE*\n"
        msg += "\n".join(exchange_lines) + "\n\n"

    if hidden_exchange_count:
        msg += f"_Dust exchange disembunyikan: {hidden_exchange_count} asset < $1_\n\n"

    msg += "━━━━━━━━━━━━━━\n"
    msg += f"🔢 *TOTAL NET WORTH: {_fmt_idr(net_worth)}*"

    await update.message.reply_text(msg, parse_mode="Markdown")
