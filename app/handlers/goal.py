from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.utils.decorators import with_user


@with_user
async def goal(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id: int):
    """
    /goal                    — list all goals
    /goal set <name> <target> — create goal
    /goal add <name> <amount> — add savings
    /goal del <name>         — delete goal
    """
    if not context.args:
        # Show all goals
        with db_cursor(commit=False) as cur:
            cur.execute(
                "SELECT name, target_amount, current_amount FROM goals WHERE user_id=%s ORDER BY name",
                (user_id,)
            )
            rows = cur.fetchall()

        if not rows:
            await update.message.reply_text(
                "🎯 Belum ada financial goal.\n\n"
                "Buat goal:\n"
                "`/goal set HP Baru 5000000`",
                parse_mode="Markdown"
            )
            return

        msg = "🎯 *FINANCIAL GOALS*\n\n"
        for r in rows:
            target = r["target_amount"]
            current = r["current_amount"]
            pct = (current / target * 100) if target > 0 else 0
            bar = _progress_bar(pct)
            status = "✅" if pct >= 100 else "🎯"

            msg += (
                f"{status} *{r['name']}*\n"
                f"{bar} {pct:.0f}%\n"
                f"💰 {current:,} / {target:,} IDR\n"
                f"Kurang: {max(0, target - current):,} IDR\n\n"
            )

        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    action = context.args[0].lower()

    if action == "set":
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Format: `/goal set <nama> <target>`\n\n"
                "Contoh: `/goal set HP Baru 5000000`",
                parse_mode="Markdown"
            )
            return

        # Name can be multiple words, amount is last arg
        try:
            target = int(context.args[-1])
            name = " ".join(context.args[1:-1])
        except ValueError:
            await update.message.reply_text("❌ Target harus angka.")
            return

        if not name:
            await update.message.reply_text("❌ Nama goal tidak boleh kosong.")
            return

        try:
            with db_cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO goals (user_id, name, target_amount)
                    VALUES (%s, %s, %s)
                    """,
                    (user_id, name, target)
                )
        except Exception:
            await update.message.reply_text(
                f"❌ Goal `{name}` sudah ada.",
                parse_mode="Markdown"
            )
            return

        await update.message.reply_text(
            f"✅ Goal `{name}` dibuat!\n"
            f"🎯 Target: {target:,} IDR",
            parse_mode="Markdown"
        )
        return

    if action == "add":
        if len(context.args) < 3:
            await update.message.reply_text(
                "❌ Format: `/goal add <nama> <jumlah>`\n\n"
                "Contoh: `/goal add HP Baru 500000`",
                parse_mode="Markdown"
            )
            return

        try:
            amount = int(context.args[-1])
            name = " ".join(context.args[1:-1])
        except ValueError:
            await update.message.reply_text("❌ Jumlah harus angka.")
            return

        with db_cursor() as cur:
            cur.execute(
                """
                UPDATE goals SET current_amount = current_amount + %s
                WHERE user_id=%s AND LOWER(name)=LOWER(%s)
                RETURNING target_amount, current_amount
                """,
                (amount, user_id, name)
            )
            result = cur.fetchone()

        if not result:
            await update.message.reply_text(f"❌ Goal `{name}` tidak ditemukan.", parse_mode="Markdown")
            return

        target = result["target_amount"]
        current = result["current_amount"]
        pct = (current / target * 100) if target > 0 else 0
        bar = _progress_bar(pct)

        msg = f"✅ +{amount:,} IDR ke `{name}`\n\n{bar} {pct:.0f}%\n💰 {current:,} / {target:,} IDR"

        if pct >= 100:
            msg += "\n\n🎉 *GOAL TERCAPAI!*"

        await update.message.reply_text(msg, parse_mode="Markdown")
        return

    if action == "del":
        if len(context.args) < 2:
            await update.message.reply_text(
                "❌ Format: `/goal del <nama>`\n\n"
                "Contoh: `/goal del HP Baru`",
                parse_mode="Markdown"
            )
            return

        name = " ".join(context.args[1:])

        with db_cursor() as cur:
            cur.execute(
                "DELETE FROM goals WHERE user_id=%s AND LOWER(name)=LOWER(%s)",
                (user_id, name)
            )
            if cur.rowcount == 0:
                await update.message.reply_text(f"❌ Goal `{name}` tidak ditemukan.", parse_mode="Markdown")
                return

        await update.message.reply_text(f"✅ Goal `{name}` dihapus.", parse_mode="Markdown")
        return

    await update.message.reply_text(
        "❌ Format:\n"
        "`/goal` — lihat semua\n"
        "`/goal set <nama> <target>` — buat\n"
        "`/goal add <nama> <jumlah>` — tambah\n"
        "`/goal del <nama>` — hapus",
        parse_mode="Markdown"
    )


def _progress_bar(pct: float, length: int = 10) -> str:
    filled = min(int(pct / 100 * length), length)
    empty = length - filled
    return "█" * filled + "░" * empty
