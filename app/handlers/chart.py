import io
import os
import logging
from datetime import datetime

import matplotlib
matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt

from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user

logger = logging.getLogger(__name__)

# Style config
COLORS = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4", "#FFEAA7",
    "#DDA0DD", "#98D8C8", "#F7DC6F", "#BB8FCE", "#85C1E9",
    "#F0B27A", "#82E0AA", "#F1948A", "#AED6F1", "#D7BDE2",
    "#A3E4D7", "#FAD7A0", "#A9DFBF", "#F5B7B1", "#D5F5E3",
]


@with_user
async def chart(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /chart         — pie chart bulan ini
    /chart bar     — bar chart trend harian
    /chart YYYY-MM — pie chart bulan tertentu
    """
    chart_type = "pie"
    month_filter = None

    if context.args:
        arg = context.args[0].lower()
        if arg in ("bar", "pie"):
            chart_type = arg
            if len(context.args) > 1:
                month_filter = context.args[1]
        else:
            month_filter = arg

    # Build date filter
    if month_filter:
        date_filter = "to_char(created_at,'YYYY-MM')=%s"
        params_extra = (month_filter,)
        label = month_filter
    else:
        date_filter = "date_trunc('month', created_at)=date_trunc('month', CURRENT_DATE)"
        params_extra = ()
        label = datetime.now().strftime("%B %Y")

    if chart_type == "pie":
        await _send_pie_chart(update, user_id, date_filter, params_extra, label)
    else:
        await _send_bar_chart(update, user_id, date_filter, params_extra, label)


def _format_idr_short(val):
    """Format IDR value to short readable form: 4.0M, 550K, etc."""
    if val >= 1_000_000:
        return f"{val/1_000_000:.1f}M"
    elif val >= 1_000:
        return f"{val/1_000:.0f}K"
    else:
        return f"{val:,.0f}"


async def _send_pie_chart(update, user_id, date_filter, params_extra, label):
    with db_cursor(commit=False) as cur:
        cur.execute(
            f"""
            SELECT category, SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND {date_filter}
            GROUP BY category
            ORDER BY total DESC
            """,
            (user_id, *params_extra)
        )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text(f"📭 Tidak ada pengeluaran di {label}")
        return

    categories = [r["category"].capitalize() for r in rows]
    values = [float(r["total"]) for r in rows]
    total = sum(values)

    # Create pie chart with side legend (no in-pie labels to avoid overlap)
    fig, ax = plt.subplots(figsize=(10, 7), facecolor="#1a1a2e")
    ax.set_facecolor("#1a1a2e")

    wedges, _ = ax.pie(
        values,
        labels=None,
        colors=COLORS[:len(categories)],
        startangle=90,
        wedgeprops={"edgecolor": "#1a1a2e", "linewidth": 1.5},
    )

    # Build legend labels with percentage and amount
    legend_labels = []
    for cat, val in zip(categories, values):
        pct = val / total * 100
        legend_labels.append(f"{cat}  —  {pct:.1f}% ({_format_idr_short(val)})")

    legend = ax.legend(
        wedges, legend_labels,
        loc="center left",
        bbox_to_anchor=(1.05, 0.5),
        fontsize=9,
        frameon=True,
        facecolor="#2a2a4e",
        edgecolor="#4a4a6e",
        labelcolor="white",
        title="Kategori",
        title_fontproperties={"weight": "bold", "size": 10},
    )
    legend.get_title().set_color("white")

    ax.set_title(
        f"📊 Pengeluaran {label}\nTotal: {total:,.0f} IDR",
        color="white",
        fontsize=14,
        fontweight="bold",
        pad=20
    )

    # Send as photo
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="#1a1a2e")
    buf.seek(0)
    plt.close(fig)

    await update.message.reply_photo(
        photo=buf,
        caption=f"📊 Pie Chart — {label}"
    )


async def _send_bar_chart(update, user_id, date_filter, params_extra, label):
    with db_cursor(commit=False) as cur:
        cur.execute(
            f"""
            SELECT
                to_char(created_at,'MM-DD') AS trx_date,
                SUM(amount_idr) AS total
            FROM cash_flows
            WHERE user_id=%s
              AND flow_type='EXPENSE'
              AND COALESCE(category, '') NOT IN ('transfer', 'cc-payment')
              AND {date_filter}
            GROUP BY trx_date
            ORDER BY trx_date
            """,
            (user_id, *params_extra)
        )
        rows = cur.fetchall()

    if not rows:
        await update.message.reply_text(f"📭 Tidak ada pengeluaran di {label}")
        return

    dates = [r["trx_date"] for r in rows]
    values = [float(r["total"]) for r in rows]
    total = sum(values)
    avg = total / len(values)

    # Create bar chart
    fig, ax = plt.subplots(figsize=(12, 6), facecolor="#1a1a2e")
    ax.set_facecolor("#1a1a2e")

    bars = ax.bar(dates, values, color="#4ECDC4", edgecolor="#2a2a4e", linewidth=0.5,
                  width=0.6, zorder=3)

    # Highlight highest bar
    max_val = max(values)
    for bar, val in zip(bars, values):
        if val == max_val:
            bar.set_color("#FF6B6B")

    # Add value labels on top of bars
    for bar, val in zip(bars, values):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + max_val * 0.02,
            _format_idr_short(val),
            ha="center", va="bottom",
            color="white", fontsize=7.5, fontweight="bold",
        )

    # Average line
    ax.axhline(y=avg, color="#FFEAA7", linestyle="--", alpha=0.7,
               label=f"Avg: {_format_idr_short(avg)}", zorder=4)

    # Human-readable Y-axis (no scientific notation)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(
        lambda x, _: _format_idr_short(x)
    ))

    # Subtle grid
    ax.grid(axis="y", color="#3a3a5e", linestyle="--", alpha=0.3, zorder=0)
    ax.set_axisbelow(True)

    ax.set_xlabel("Tanggal", color="white", fontsize=10)
    ax.set_ylabel("IDR", color="white", fontsize=10)
    ax.set_title(
        f"📈 Trend Harian — {label}\nTotal: {total:,.0f} IDR",
        color="white",
        fontsize=14,
        fontweight="bold",
    )

    # Give headroom for value labels
    ax.set_ylim(0, max_val * 1.18)

    ax.tick_params(colors="white", labelsize=8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#4a4a6e")
    ax.spines["bottom"].set_color("#4a4a6e")
    ax.legend(facecolor="#2a2a4e", edgecolor="white", labelcolor="white", fontsize=9)

    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="#1a1a2e")
    buf.seek(0)
    plt.close(fig)

    await update.message.reply_photo(
        photo=buf,
        caption=f"📈 Bar Chart — {label}"
    )
