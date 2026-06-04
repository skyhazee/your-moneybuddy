import io
import csv
import os
from datetime import datetime

from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user
from app.utils.credit_card import get_user_credit_cards
from app.utils.time import format_wib

EXPORT_DIR = "exports"
os.makedirs(EXPORT_DIR, exist_ok=True)


def parse_month(arg: str):
    """Expect format YYYY-MM"""
    try:
        year, month = map(int, arg.split("-"))
        start = datetime(year, month, 1)
        if month == 12:
            end = datetime(year + 1, 1, 1)
        else:
            end = datetime(year, month + 1, 1)
        return start, end
    except Exception:
        return None, None


def _investment_name(row):
    note = row.get("note")
    if note and note.startswith("bibit:"):
        return note[6:]
    return row.get("symbol") or row.get("asset_class") or "-"


def _investment_amount(row):
    return row["quantity"] * row["price"]


def _cash_tag(row):
    method = row.get("method")
    if method == "bill":
        return "Bill"
    if method == "subscription":
        return "Subscription"
    if method == "recurring":
        return "Recurring"
    return ""


@with_user
async def export(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /export              — CSV bulan ini
    /export YYYY-MM      — CSV bulan tertentu
    /export pdf          — PDF bulan ini
    /export pdf YYYY-MM  — PDF bulan tertentu
    """
    user = update.effective_user

    # Parse args
    is_pdf = False
    month_arg = None

    args = list(context.args) if context.args else []

    if args and args[0].lower() == "pdf":
        is_pdf = True
        args = args[1:]

    # default: bulan ini
    now = datetime.utcnow()
    start = datetime(now.year, now.month, 1)
    end = datetime(now.year + (now.month // 12), ((now.month % 12) + 1), 1)
    label = start.strftime("%B %Y")

    if args:
        s, e = parse_month(args[0])
        if not s:
            await update.message.reply_text(
                "❌ Format salah\nGunakan:\n`/export 2025-12`\n`/export pdf 2025-12`",
                parse_mode="Markdown"
            )
            return
        start, end = s, e
        label = start.strftime("%B %Y")

    # Get CC wallet names to separate from regular wallets
    cc_names = {cc["name"].lower() for cc in get_user_credit_cards(user_id)}

    with db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT
                id, flow_type, amount_idr, wallet, category,
                method, description, created_at,
                original_currency, original_amount
            FROM cash_flows
            WHERE user_id=%s AND created_at >= %s AND created_at < %s
            ORDER BY created_at
            """,
            (user_id, start, end)
        )
        rows = cur.fetchall()

        cur.execute(
            """
            SELECT id, asset_class, symbol, side, quantity, price, currency,
                   note, location, created_at
            FROM investment_transactions
            WHERE user_id=%s AND created_at >= %s AND created_at < %s
            ORDER BY created_at
            """,
            (user_id, start, end),
        )
        investment_rows = cur.fetchall()

        # Saldo awal (semua transaksi sebelum periode ini) — wallet only, exclude CC
        cur.execute(
            """
            SELECT COALESCE(SUM(
                CASE
                    WHEN flow_type='INCOME' THEN amount_idr
                    WHEN flow_type='EXPENSE' THEN -amount_idr
                END
            ),0) AS saldo_awal
            FROM cash_flows
            WHERE user_id=%s AND created_at < %s
            """,
            (user_id, start)
        )
        saldo_awal_all = cur.fetchone()["saldo_awal"]

        # CC saldo sebelum periode
        if cc_names:
            placeholders = ",".join(["%s"] * len(cc_names))
            cur.execute(
                f"""
                SELECT COALESCE(SUM(
                    CASE
                        WHEN flow_type='INCOME' THEN amount_idr
                        WHEN flow_type='EXPENSE' THEN -amount_idr
                    END
                ),0) AS cc_saldo
                FROM cash_flows
                WHERE user_id=%s AND created_at < %s
                  AND LOWER(wallet) IN ({placeholders})
                """,
                (user_id, start, *cc_names)
            )
            cc_saldo_awal = cur.fetchone()["cc_saldo"]
        else:
            cc_saldo_awal = 0

    saldo_awal = saldo_awal_all - cc_saldo_awal  # wallet-only

    if not rows and not investment_rows:
        await update.message.reply_text(f"📭 Tidak ada transaksi di {label}.")
        return

    display_rows = rows

    if is_pdf:
        await _send_pdf(update, display_rows, investment_rows, label, user, saldo_awal, cc_names)
    else:
        await _send_csv(update, display_rows, investment_rows, label, user, start)


async def _send_csv(update, rows, investment_rows, label, user, start):
    """Send transactions as CSV."""
    filename = f"moneybuddy_{user.id}_{start.strftime('%Y_%m')}.csv"
    filepath = os.path.join(EXPORT_DIR, filename)

    with open(filepath, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "ID", "Source", "Tanggal", "Tipe", "Jumlah", "Currency", "Dompet/Lokasi",
            "Kategori/Asset", "Metode/Side", "Keterangan", "Quantity", "Price",
            "Original Amount"
        ])

        for r in rows:
            writer.writerow([
                f"C{r['id']}",
                "CASH",
                format_wib(r["created_at"]),
                r["flow_type"],
                r["amount_idr"],
                "IDR",
                r["wallet"],
                r["category"],
                r["method"],
                r["description"],
                "",
                "",
                r.get("original_amount", ""),
            ])

        for r in investment_rows:
            writer.writerow([
                f"I{r['id']}",
                "INVEST",
                format_wib(r["created_at"]),
                r["asset_class"],
                _investment_amount(r),
                r["currency"],
                r.get("location") or "",
                r.get("symbol") or "",
                r["side"],
                _investment_name(r),
                r["quantity"],
                r["price"],
                "",
            ])

    with open(filepath, "rb") as f:
        await update.message.reply_document(
            document=f,
            filename=filename,
            caption=f"📤 *Export CSV {label} berhasil*",
            parse_mode="Markdown"
        )


async def _send_pdf(update, rows, investment_rows, label, user, saldo_awal=0, cc_names=None):
    """Send transactions as premium PDF bank statement report."""
    from fpdf import FPDF

    if cc_names is None:
        cc_names = set()

    def _is_cc(wallet_name):
        return (wallet_name or "").strip().lower() in cc_names

    # ── Colors ──
    NAVY = (15, 40, 80)
    DARK_NAVY = (10, 25, 55)
    ACCENT = (52, 152, 219)       # bright blue
    GREEN = (39, 174, 96)
    RED = (231, 76, 60)
    GOLD = (243, 156, 18)
    ORANGE = (230, 126, 34)
    TEXT_DARK = (44, 62, 80)
    TEXT_MED = (100, 110, 120)
    TEXT_LIGHT = (150, 160, 170)
    WHITE = (255, 255, 255)
    BG_LIGHT = (248, 250, 253)
    BG_ROW_ALT = (241, 245, 249)
    BG_HIGHLIGHT = (232, 240, 254)
    BORDER_SOFT = (220, 225, 230)

    # Separate wallet rows from CC rows
    wallet_rows = [r for r in rows if not _is_cc(r.get("wallet"))]
    cc_rows = [r for r in rows if _is_cc(r.get("wallet"))]

    # Calculate totals for WALLET only (exclude inter-wallet transfers)
    income = sum(r["amount_idr"] for r in wallet_rows if r["flow_type"] == "INCOME" and r.get("category") not in ("transfer", "cc-payment"))
    expense = sum(r["amount_idr"] for r in wallet_rows if r["flow_type"] == "EXPENSE" and r.get("category") not in ("transfer", "cc-payment"))
    initial_deposits = sum(r["amount_idr"] for r in wallet_rows if r["flow_type"] == "INCOME" and r.get("category") == "saldo-awal")
    saldo_akhir = saldo_awal + income - expense

    # CC totals
    cc_expense = sum(r["amount_idr"] for r in cc_rows if r["flow_type"] == "EXPENSE" and r.get("category") not in ("transfer", "cc-payment"))
    cc_payment = sum(r["amount_idr"] for r in cc_rows if r["flow_type"] == "INCOME" and r.get("category") == "cc-payment")

    # Category breakdown (all expenses including CC)
    cat_totals = {}
    fixed_totals = {"bill": 0, "subscription": 0, "recurring": 0}
    for r in rows:
        if r["flow_type"] == "EXPENSE" and r.get("category") not in ("transfer", "cc-payment"):
            cat_totals[r["category"]] = cat_totals.get(r["category"], 0) + r["amount_idr"]
            if r.get("method") in fixed_totals:
                fixed_totals[r["method"]] += r["amount_idr"]

    # Wallet breakdown (regular wallets only)
    wallet_income = {}
    wallet_expense = {}
    for r in wallet_rows:
        w = r["wallet"] or "unknown"
        if r["flow_type"] == "INCOME":
            wallet_income[w] = wallet_income.get(w, 0) + r["amount_idr"]
        elif r["flow_type"] == "EXPENSE":
            wallet_expense[w] = wallet_expense.get(w, 0) + r["amount_idr"]

    # CC breakdown
    cc_income_map = {}
    cc_expense_map = {}
    for r in cc_rows:
        w = r["wallet"] or "unknown"
        if r["flow_type"] == "EXPENSE":
            cc_expense_map[w] = cc_expense_map.get(w, 0) + r["amount_idr"]
        elif r["flow_type"] == "INCOME":
            cc_income_map[w] = cc_income_map.get(w, 0) + r["amount_idr"]

    # Create PDF (Landscape)
    pdf = FPDF(orientation="L")
    pdf.set_auto_page_break(auto=False)
    page_w = 297
    margin = 10
    usable_w = page_w - 2 * margin
    pdf.add_page()

    # ════════════════════════════════════════
    # PAGE 1: HEADER + SUMMARY + CATEGORIES
    # ════════════════════════════════════════

    # ── Top decorative band ──
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, page_w, 38, style="F")

    # Accent stripe
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 38, page_w, 2, style="F")

    # Title on band
    pdf.set_xy(margin, 8)
    pdf.set_font("Helvetica", "B", 24)
    pdf.set_text_color(*WHITE)
    pdf.cell(usable_w, 10, "MONEYBUDDY", align="L")

    pdf.set_xy(margin, 20)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_text_color(180, 200, 220)
    pdf.cell(usable_w, 8, f"Laporan Keuangan  |  {label}  |  {user.first_name or ''}", align="L")

    # Right side: generation date
    pdf.set_xy(margin, 20)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(140, 160, 180)
    pdf.cell(usable_w, 8, datetime.now().strftime("%d %b %Y, %H:%M WIB"), align="R")

    pdf.set_y(46)

    # ── 5 Summary Cards (2 rows) ──
    total_all_expense = expense + cc_expense
    saving = income - total_all_expense
    saving_rate = (saving / income * 100) if income > 0 else 0

    card_w = (usable_w - 20) / 5
    card_h = 32
    card_y = pdf.get_y()

    cards = [
        ("SALDO SEBELUMNYA", f"Rp {saldo_awal:,}", "Saldo dompet sebelum bulan ini", ACCENT),
        ("PEMASUKAN", f"Rp {income:,}", "Total uang masuk ke dompet", GREEN),
        ("BELANJA DOMPET", f"Rp {expense:,}", "Pengeluaran dari dompet", RED),
        ("BELANJA CC", f"Rp {cc_expense:,}", "Pengeluaran via credit card", ORANGE),
        ("SALDO AKHIR DOMPET", f"Rp {saldo_akhir:,}", "Saldo dompet akhir periode", GREEN if saldo_akhir >= 0 else RED),
    ]

    for i, (title, value, subtitle, accent_color) in enumerate(cards):
        x = margin + i * (card_w + 5)

        pdf.set_fill_color(*BG_LIGHT)
        pdf.set_draw_color(*BORDER_SOFT)
        pdf.rect(x, card_y, card_w, card_h, style="FD")

        pdf.set_fill_color(*accent_color)
        pdf.rect(x, card_y, card_w, 2.5, style="F")

        pdf.set_xy(x + 3, card_y + 5)
        pdf.set_font("Helvetica", "B", 6.5)
        pdf.set_text_color(*TEXT_MED)
        pdf.cell(card_w - 6, 4, title)

        pdf.set_xy(x + 3, card_y + 12)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*accent_color)
        pdf.cell(card_w - 6, 8, value)

        pdf.set_xy(x + 3, card_y + 22)
        pdf.set_font("Helvetica", "", 5.5)
        pdf.set_text_color(*TEXT_LIGHT)
        pdf.cell(card_w - 6, 4, subtitle)

    pdf.set_y(card_y + card_h + 4)

    # ── Kesehatan Keuangan (mini summary line) ──
    pdf.set_fill_color(*BG_HIGHLIGHT)
    pdf.set_draw_color(*BORDER_SOFT)
    pdf.rect(margin, pdf.get_y(), usable_w, 10, style="FD")
    pdf.set_xy(margin + 4, pdf.get_y() + 2)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*NAVY)

    health_parts = []
    health_parts.append(f"Total Pengeluaran: Rp {total_all_expense:,}")
    health_parts.append(f"Saving: Rp {saving:,}")
    sr_color = GREEN if saving_rate >= 20 else (GOLD if saving_rate >= 0 else RED)
    health_parts.append(f"Saving Rate: {saving_rate:.1f}%")
    if expense > 0:
        avg_daily = total_all_expense / 30
        health_parts.append(f"Rata-rata/hari: Rp {avg_daily:,.0f}")
    pdf.cell(usable_w - 8, 6, "    |    ".join(health_parts))

    pdf.set_y(pdf.get_y() + 14)

    # ── Category Breakdown (horizontal bar chart style) ──
    if cat_totals:
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*NAVY)
        pdf.set_x(margin)
        pdf.cell(usable_w, 8, "PENGELUARAN PER KATEGORI", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        # Divider line
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.5)
        pdf.line(margin, pdf.get_y(), margin + 60, pdf.get_y())
        pdf.ln(3)

        sorted_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
        total_expense = sum(cat_totals.values())
        max_bar_w = 100  # max bar width in mm

        # Category colors
        cat_colors = [
            (231, 76, 60), (52, 152, 219), (46, 204, 113), (155, 89, 182),
            (241, 196, 15), (230, 126, 34), (26, 188, 156), (52, 73, 94),
            (192, 57, 43), (41, 128, 185), (39, 174, 96), (142, 68, 173),
        ]

        for idx, (cat, total) in enumerate(sorted_cats[:10]):
            pct = total / total_expense * 100 if total_expense > 0 else 0
            bar_w = (total / total_expense * max_bar_w) if total_expense > 0 else 0
            c = cat_colors[idx % len(cat_colors)]

            y = pdf.get_y()

            # Category name
            pdf.set_xy(margin, y)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(*TEXT_DARK)
            pdf.cell(40, 6, (cat or "-").capitalize())

            # Bar
            bar_x = margin + 42
            pdf.set_fill_color(*c)
            if bar_w > 0:
                pdf.rect(bar_x, y + 1, max(bar_w, 2), 4, style="F")

            # Amount + pct
            pdf.set_xy(bar_x + max_bar_w + 3, y)
            pdf.set_font("Helvetica", "", 7.5)
            pdf.set_text_color(*TEXT_MED)
            pdf.cell(50, 6, f"{total:,} IDR ({pct:.1f}%)")

            pdf.set_y(y + 8)

        pdf.ln(3)

    # ── Bill / Subscription / Recurring Table ──
    fixed_total = sum(fixed_totals.values())
    if fixed_total:
        if pdf.get_y() + 30 > 195:
            pdf.add_page()
            pdf.set_fill_color(*NAVY)
            pdf.rect(0, 0, page_w, 14, style="F")
            pdf.set_fill_color(*ACCENT)
            pdf.rect(0, 14, page_w, 1, style="F")
            pdf.set_xy(margin, 3)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(*WHITE)
            pdf.cell(usable_w, 8, f"LAPORAN KEUANGAN  -  {label} (lanjutan)")
            pdf.set_y(19)

        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*NAVY)
        pdf.set_x(margin)
        pdf.cell(usable_w, 8, "BILL / SUBSCRIPTION / RECURRING", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.5)
        pdf.line(margin, pdf.get_y(), margin + 60, pdf.get_y())
        pdf.ln(3)

        for label_name, total in (
            ("Bill", fixed_totals["bill"]),
            ("Subscription", fixed_totals["subscription"]),
            ("Recurring lain", fixed_totals["recurring"]),
        ):
            if not total:
                continue
            pct = total / fixed_total * 100 if fixed_total else 0
            pdf.set_x(margin)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(*TEXT_DARK)
            pdf.cell(50, 6, label_name)
            pdf.set_text_color(*TEXT_MED)
            pdf.cell(55, 6, f"{total:,} IDR ({pct:.1f}%)", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # ── Helper: draw a wallet/CC summary table ──
    wt_cols = [55, 60, 60, 60]  # Name, Kredit, Debit, Nett

    def _draw_wt_header(title_label):
        pdf.set_fill_color(*NAVY)
        pdf.set_text_color(*WHITE)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_x(margin)
        pdf.cell(wt_cols[0], 7, f"  {title_label}", border=0, fill=True)
        pdf.cell(wt_cols[1], 7, "Kredit (Masuk)", border=0, fill=True, align="R")
        pdf.cell(wt_cols[2], 7, "Debit (Keluar)", border=0, fill=True, align="R")
        pdf.cell(wt_cols[3], 7, "Nett       ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    def _draw_wt_rows(wallets_list, income_map, expense_map, header_label):
        for wi, w in enumerate(wallets_list):
            if pdf.get_y() > 190:
                pdf.add_page()
                pdf.set_fill_color(*NAVY)
                pdf.rect(0, 0, page_w, 14, style="F")
                pdf.set_fill_color(*ACCENT)
                pdf.rect(0, 14, page_w, 1, style="F")
                pdf.set_xy(margin, 3)
                pdf.set_font("Helvetica", "B", 10)
                pdf.set_text_color(*WHITE)
                pdf.cell(usable_w, 8, f"LAPORAN KEUANGAN  -  {label} (lanjutan)")
                pdf.set_y(19)
                _draw_wt_header(header_label)

            w_in = income_map.get(w, 0)
            w_out = expense_map.get(w, 0)
            w_nett = w_in - w_out

            if wi % 2 == 0:
                pdf.set_fill_color(*BG_ROW_ALT)
            else:
                pdf.set_fill_color(*WHITE)

            pdf.set_x(margin)
            pdf.set_font("Helvetica", "", 8)
            pdf.set_text_color(*TEXT_DARK)
            pdf.cell(wt_cols[0], 6, f"  {w.upper() if len(w) <= 4 else w.capitalize()}", border=0, fill=True)

            pdf.set_text_color(*GREEN)
            pdf.cell(wt_cols[1], 6, f"{w_in:,}", border=0, fill=True, align="R")

            pdf.set_text_color(*RED)
            pdf.cell(wt_cols[2], 6, f"{w_out:,}", border=0, fill=True, align="R")

            color = GREEN if w_nett >= 0 else RED
            pdf.set_text_color(*color)
            pdf.set_font("Helvetica", "B", 8)
            pdf.cell(wt_cols[3], 6, f"{w_nett:,}       ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    # ── Ringkasan Per Dompet (regular wallets only) ──
    all_wallets = sorted(set(list(wallet_income.keys()) + list(wallet_expense.keys())))
    if all_wallets:
        wallet_table_min = 40
        if pdf.get_y() + wallet_table_min > 195:
            pdf.add_page()
            pdf.set_fill_color(*NAVY)
            pdf.rect(0, 0, page_w, 14, style="F")
            pdf.set_fill_color(*ACCENT)
            pdf.rect(0, 14, page_w, 1, style="F")
            pdf.set_xy(margin, 3)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(*WHITE)
            pdf.cell(usable_w, 8, f"LAPORAN KEUANGAN  -  {label} (lanjutan)")
            pdf.set_y(19)

        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*NAVY)
        pdf.set_x(margin)
        pdf.cell(usable_w, 8, "RINGKASAN PER DOMPET", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.5)
        pdf.line(margin, pdf.get_y(), margin + 60, pdf.get_y())
        pdf.ln(3)

        _draw_wt_header("Dompet")
        _draw_wt_rows(all_wallets, wallet_income, wallet_expense, "Dompet")

        # Total row
        tot_in = sum(wallet_income.values())
        tot_out = sum(wallet_expense.values())
        tot_nett = tot_in - tot_out
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.3)
        pdf.line(margin, pdf.get_y(), margin + sum(wt_cols), pdf.get_y())
        pdf.set_fill_color(*BG_HIGHLIGHT)
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*NAVY)
        pdf.cell(wt_cols[0], 7, "  TOTAL", border=0, fill=True)
        pdf.set_text_color(*GREEN)
        pdf.cell(wt_cols[1], 7, f"{tot_in:,}", border=0, fill=True, align="R")
        pdf.set_text_color(*RED)
        pdf.cell(wt_cols[2], 7, f"{tot_out:,}", border=0, fill=True, align="R")
        pdf.set_text_color(*GREEN if tot_nett >= 0 else RED)
        pdf.cell(wt_cols[3], 7, f"{tot_nett:,}       ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    # ── Ringkasan Credit Card ──
    all_cc = sorted(set(list(cc_income_map.keys()) + list(cc_expense_map.keys())))
    if all_cc:
        if pdf.get_y() + 40 > 195:
            pdf.add_page()
            pdf.set_fill_color(*NAVY)
            pdf.rect(0, 0, page_w, 14, style="F")
            pdf.set_fill_color(*ACCENT)
            pdf.rect(0, 14, page_w, 1, style="F")
            pdf.set_xy(margin, 3)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(*WHITE)
            pdf.cell(usable_w, 8, f"LAPORAN KEUANGAN  -  {label} (lanjutan)")
            pdf.set_y(19)

        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*ORANGE)
        pdf.set_x(margin)
        pdf.cell(usable_w, 8, "CREDIT CARD", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        pdf.set_draw_color(*ORANGE)
        pdf.set_line_width(0.5)
        pdf.line(margin, pdf.get_y(), margin + 60, pdf.get_y())
        pdf.ln(3)

        _draw_wt_header("Credit Card")
        _draw_wt_rows(all_cc, cc_income_map, cc_expense_map, "Credit Card")

        # CC Total row
        cc_tot_in = sum(cc_income_map.values())
        cc_tot_out = sum(cc_expense_map.values())
        cc_tot_nett = cc_tot_in - cc_tot_out
        pdf.set_draw_color(*ORANGE)
        pdf.set_line_width(0.3)
        pdf.line(margin, pdf.get_y(), margin + sum(wt_cols), pdf.get_y())
        pdf.set_fill_color(*BG_HIGHLIGHT)
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*NAVY)
        pdf.cell(wt_cols[0], 7, "  TOTAL CC", border=0, fill=True)
        pdf.set_text_color(*GREEN)
        pdf.cell(wt_cols[1], 7, f"{cc_tot_in:,}", border=0, fill=True, align="R")
        pdf.set_text_color(*RED)
        pdf.cell(wt_cols[2], 7, f"{cc_tot_out:,}", border=0, fill=True, align="R")
        pdf.set_text_color(*GREEN if cc_tot_nett >= 0 else RED)
        pdf.cell(wt_cols[3], 7, f"{cc_tot_nett:,}       ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    # ════════════════════════════════════════
    # PAGE 2+: BANK STATEMENT TABLE
    # ════════════════════════════════════════
    pdf.add_page()

    # Mini header on statement pages
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, page_w, 18, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 18, page_w, 1.5, style="F")

    pdf.set_xy(margin, 4)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*WHITE)
    pdf.cell(usable_w / 2, 10, "MUTASI REKENING")

    pdf.set_xy(margin, 4)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(180, 200, 220)
    pdf.cell(usable_w, 10, label, align="R")

    pdf.set_y(24)

    # Info line
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(*TEXT_MED)
    pdf.set_x(margin)
    total_records = len(rows) + len(investment_rows)
    wallet_count = len(wallet_rows)
    cc_count = len(cc_rows)
    info = (
        f"Total {total_records} transaksi  |  Dompet: {wallet_count}  |  CC: {cc_count}  |  Investasi: {len(investment_rows)}"
        f"  |  Saldo Awal: Rp {saldo_awal:,}  |  Saldo Akhir: Rp {saldo_akhir:,}"
    )
    pdf.cell(usable_w, 5, info, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Column widths
    col_w = [25, 25, 75, 38, 38, 35, 41]
    total_tw = sum(col_w)

    def _draw_statement_header():
        pdf.set_fill_color(*NAVY)
        pdf.set_text_color(*WHITE)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_draw_color(*NAVY)
        headers = ["Tanggal", "Wallet", "Keterangan", "Debit (Keluar)", "Kredit (Masuk)", "Kategori", "Saldo"]
        pdf.set_x(margin)
        for i, h in enumerate(headers):
            align = "R" if i in (3, 4, 6) else "L"
            last = i == len(headers) - 1
            pdf.cell(
                col_w[i], 7, f"  {h}" if align == "L" else f"{h}  ",
                border=0, fill=True, align=align,
                new_x="LMARGIN" if last else "RIGHT",
                new_y="NEXT" if last else "TOP"
            )
        # Bottom border on header
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.4)
        pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    _draw_statement_header()

    # Opening balance row
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*NAVY)
    pdf.set_fill_color(*BG_HIGHLIGHT)
    pdf.set_x(margin)
    pdf.cell(col_w[0], 7, "", border=0, fill=True)
    pdf.cell(col_w[1], 7, "", border=0, fill=True)
    pdf.cell(col_w[2], 7, "  SALDO SEBELUM PERIODE", border=0, fill=True)
    pdf.cell(col_w[3], 7, "", border=0, fill=True)
    pdf.cell(col_w[4], 7, "", border=0, fill=True)
    pdf.cell(col_w[5], 7, "", border=0, fill=True)
    pdf.cell(col_w[6], 7, f"{saldo_awal:,}  ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    # Thin separator
    pdf.set_draw_color(*BORDER_SOFT)
    pdf.set_line_width(0.15)
    pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    # Transaction rows with running balance
    running = saldo_awal
    row_h = 6

    for idx, r in enumerate(rows):
        # Page break check
        if pdf.get_y() > 183:
            # Footer on current page
            _draw_page_footer(pdf, margin, total_tw)
            pdf.add_page()
            # Mini header
            pdf.set_fill_color(*NAVY)
            pdf.rect(0, 0, page_w, 14, style="F")
            pdf.set_fill_color(*ACCENT)
            pdf.rect(0, 14, page_w, 1, style="F")
            pdf.set_xy(margin, 3)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(*WHITE)
            pdf.cell(usable_w, 8, f"MUTASI REKENING  -  {label} (lanjutan)")
            pdf.set_y(19)
            _draw_statement_header()

        # Alternating row background
        if idx % 2 == 0:
            pdf.set_fill_color(*WHITE)
        else:
            pdf.set_fill_color(*BG_ROW_ALT)

        # Determine debit/credit
        debit = ""
        credit = ""
        if r["flow_type"] == "EXPENSE":
            debit = f"{r['amount_idr']:,}"
            running -= r["amount_idr"]
        else:
            credit = f"{r['amount_idr']:,}"
            running += r["amount_idr"]

        date_str = format_wib(r["created_at"])[:11]
        tag = _cash_tag(r)
        desc = f"C{r['id']} " + (f"[{tag}] " if tag else "") + (r["description"] or "-")
        desc = desc[:38]
        wallet_display = (r["wallet"] or "-")
        wallet_display = wallet_display.upper() if len(wallet_display) <= 4 else wallet_display.capitalize()
        cat_display = (r["category"] or "-").capitalize()
        if tag:
            cat_display = f"{tag}/{cat_display}"
        cat_display = cat_display[:18]

        # Draw row
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*TEXT_DARK)
        pdf.cell(col_w[0], row_h, f"  {date_str}", border=0, fill=True)

        pdf.set_font("Helvetica", "B", 6.5)
        if _is_cc(r.get("wallet")):
            pdf.set_text_color(*ORANGE)
            pdf.cell(col_w[1], row_h, f"  {wallet_display} (CC)", border=0, fill=True)
        else:
            pdf.set_text_color(*ACCENT)
            pdf.cell(col_w[1], row_h, f"  {wallet_display}", border=0, fill=True)

        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*TEXT_DARK)
        pdf.cell(col_w[2], row_h, f"  {desc}", border=0, fill=True)

        # Debit in red
        if debit:
            pdf.set_text_color(*RED)
            pdf.set_font("Helvetica", "B", 7)
        else:
            pdf.set_text_color(*TEXT_LIGHT)
            pdf.set_font("Helvetica", "", 7)
        pdf.cell(col_w[3], row_h, (debit or "-") + "  ", border=0, fill=True, align="R")

        # Credit in green
        if credit:
            pdf.set_text_color(*GREEN)
            pdf.set_font("Helvetica", "B", 7)
        else:
            pdf.set_text_color(*TEXT_LIGHT)
            pdf.set_font("Helvetica", "", 7)
        pdf.cell(col_w[4], row_h, (credit or "-") + "  ", border=0, fill=True, align="R")

        # Category
        pdf.set_font("Helvetica", "", 6.5)
        pdf.set_text_color(*TEXT_MED)
        pdf.cell(col_w[5], row_h, f"  {cat_display}", border=0, fill=True)

        # Running balance
        if running >= 0:
            pdf.set_text_color(*NAVY)
        else:
            pdf.set_text_color(*RED)
        pdf.set_font("Helvetica", "B", 7)
        pdf.cell(col_w[6], row_h, f"{running:,}  ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

        # Subtle row separator
        pdf.set_draw_color(*BORDER_SOFT)
        pdf.set_line_width(0.1)
        pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    # ── Closing balance row ──
    pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.4)
    pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_fill_color(*BG_HIGHLIGHT)
    pdf.set_text_color(*NAVY)
    pdf.set_x(margin)
    pdf.cell(col_w[0], 8, "", border=0, fill=True)
    pdf.cell(col_w[1], 8, "", border=0, fill=True)
    pdf.cell(col_w[2], 8, "  SALDO AKHIR", border=0, fill=True)

    pdf.set_text_color(*RED)
    pdf.cell(col_w[3], 8, f"{expense:,}  ", border=0, fill=True, align="R")
    pdf.set_text_color(*GREEN)
    pdf.cell(col_w[4], 8, f"{income:,}  ", border=0, fill=True, align="R")
    pdf.cell(col_w[5], 8, "", border=0, fill=True)

    color = GREEN if saldo_akhir >= 0 else RED
    pdf.set_text_color(*color)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(col_w[6], 8, f"{saldo_akhir:,}  ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

    # Bottom border
    pdf.set_draw_color(*NAVY)
    pdf.set_line_width(0.5)
    pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    # ── Footer ──
    _draw_page_footer(pdf, margin, total_tw)

    if investment_rows:
        _draw_investment_page(
            pdf,
            investment_rows,
            label,
            margin,
            usable_w,
            page_w,
            NAVY,
            ACCENT,
            WHITE,
            BG_ROW_ALT,
            TEXT_DARK,
            TEXT_MED,
            RED,
            GREEN,
            BORDER_SOFT,
        )

    # Output
    pdf_bytes = pdf.output()
    buf = io.BytesIO(pdf_bytes)

    filename = f"moneybuddy_{user.id}_{label.replace(' ', '_')}.pdf"

    await update.message.reply_document(
        document=buf,
        filename=filename,
        caption=f"📄 *Export PDF {label} berhasil*",
        parse_mode="Markdown"
    )


def _draw_page_footer(pdf, margin, total_tw):
    """Draw a decorative footer at the bottom of the page."""
    footer_y = 195
    pdf.set_draw_color(220, 225, 230)
    pdf.set_line_width(0.3)
    pdf.line(margin, footer_y, margin + total_tw, footer_y)

    pdf.set_xy(margin, footer_y + 2)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(150, 160, 170)
    pdf.cell(total_tw / 2, 4, f"   MoneyBuddy v3 - Generated {datetime.now().strftime('%d %b %Y, %H:%M')}")
    pdf.cell(total_tw / 2, 4, "Dokumen ini dibuat secara otomatis   ", align="R")


def _draw_investment_page(
    pdf,
    rows,
    label,
    margin,
    usable_w,
    page_w,
    NAVY,
    ACCENT,
    WHITE,
    BG_ROW_ALT,
    TEXT_DARK,
    TEXT_MED,
    RED,
    GREEN,
    BORDER_SOFT,
):
    pdf.add_page()
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, page_w, 18, style="F")
    pdf.set_fill_color(*ACCENT)
    pdf.rect(0, 18, page_w, 1.5, style="F")

    pdf.set_xy(margin, 4)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(*WHITE)
    pdf.cell(usable_w / 2, 10, "TRANSAKSI INVESTASI")

    pdf.set_xy(margin, 4)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(180, 200, 220)
    pdf.cell(usable_w, 10, label, align="R")
    pdf.set_y(24)

    col_w = [18, 25, 38, 64, 22, 30, 30, 50]
    headers = ["ID", "Tanggal", "Class", "Produk", "Side", "Unit", "Harga", "Nominal/Lokasi"]
    total_tw = sum(col_w)

    def _header():
        pdf.set_fill_color(*NAVY)
        pdf.set_text_color(*WHITE)
        pdf.set_font("Helvetica", "B", 7.5)
        pdf.set_x(margin)
        for i, h in enumerate(headers):
            align = "R" if i in (5, 6, 7) else "L"
            last = i == len(headers) - 1
            pdf.cell(
                col_w[i],
                7,
                f"  {h}" if align == "L" else f"{h}  ",
                border=0,
                fill=True,
                align=align,
                new_x="LMARGIN" if last else "RIGHT",
                new_y="NEXT" if last else "TOP",
            )
        pdf.set_draw_color(*ACCENT)
        pdf.set_line_width(0.4)
        pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    _header()

    totals = {}
    row_h = 6
    for idx, r in enumerate(rows):
        if pdf.get_y() > 183:
            _draw_page_footer(pdf, margin, total_tw)
            pdf.add_page()
            pdf.set_fill_color(*NAVY)
            pdf.rect(0, 0, page_w, 14, style="F")
            pdf.set_fill_color(*ACCENT)
            pdf.rect(0, 14, page_w, 1, style="F")
            pdf.set_xy(margin, 3)
            pdf.set_font("Helvetica", "B", 10)
            pdf.set_text_color(*WHITE)
            pdf.cell(usable_w, 8, f"TRANSAKSI INVESTASI - {label} (lanjutan)")
            pdf.set_y(19)
            _header()

        amount = _investment_amount(r)
        sign = 1 if r["side"] == "BUY" else -1
        totals[r["asset_class"]] = totals.get(r["asset_class"], 0) + sign * amount

        pdf.set_fill_color(*WHITE if idx % 2 == 0 else BG_ROW_ALT)
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*TEXT_DARK)
        pdf.cell(col_w[0], row_h, f"  I{r['id']}", border=0, fill=True)
        pdf.cell(col_w[1], row_h, f"  {format_wib(r['created_at'])[:11]}", border=0, fill=True)
        pdf.cell(col_w[2], row_h, f"  {r['asset_class'].replace('_', ' ').title()[:18]}", border=0, fill=True)
        pdf.cell(col_w[3], row_h, f"  {_investment_name(r)[:35]}", border=0, fill=True)

        pdf.set_text_color(*GREEN if r["side"] == "BUY" else RED)
        pdf.set_font("Helvetica", "B", 7)
        pdf.cell(col_w[4], row_h, f"  {r['side']}", border=0, fill=True)

        pdf.set_text_color(*TEXT_DARK)
        pdf.set_font("Helvetica", "", 7)
        pdf.cell(col_w[5], row_h, f"{r['quantity']:,.4f}  ", border=0, fill=True, align="R")
        pdf.cell(col_w[6], row_h, f"{r['price']:,.4f}  ", border=0, fill=True, align="R")

        amount_label = f"{amount:,.0f} {r['currency']}"
        if r.get("location"):
            amount_label += f" / {r['location'][:10]}"
        pdf.set_text_color(*TEXT_MED)
        pdf.cell(col_w[7], row_h, f"{amount_label}  ", border=0, fill=True, align="R", new_x="LMARGIN", new_y="NEXT")

        pdf.set_draw_color(*BORDER_SOFT)
        pdf.set_line_width(0.1)
        pdf.line(margin, pdf.get_y(), margin + total_tw, pdf.get_y())

    pdf.ln(5)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*NAVY)
    pdf.set_x(margin)
    pdf.cell(total_tw, 6, "Ringkasan Investasi", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 8)
    for asset_class, total in sorted(totals.items()):
        pdf.set_x(margin)
        pdf.set_text_color(*TEXT_DARK)
        pdf.cell(55, 6, asset_class.replace("_", " ").title())
        pdf.set_text_color(*GREEN if total >= 0 else RED)
        pdf.cell(55, 6, f"{total:,.0f} IDR", align="R", new_x="LMARGIN", new_y="NEXT")

    _draw_page_footer(pdf, margin, total_tw)
