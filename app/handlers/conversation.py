import re
import logging

import os
import json
import httpx
from telegram import Update
from telegram.ext import ContextTypes

from app.db.connection import db_cursor
from app.db.users import get_or_create_user
from app.utils.wallet import resolve_wallet, get_user_wallets
from app.utils.category import detect_category, get_all_categories
from app.utils.budget_utils import get_budget_notification
from app.handlers.reminder import get_user_settings
from app.services.price_service import get_usd_idr

logger = logging.getLogger(__name__)

# Pattern: "beli nasi padang 20rb cash"
# Pattern: "beli kopi 15000 bca"
# Pattern: "income freelance 500000 sinarmas"
AMOUNT_PATTERNS = [
    (r"(\d+)rb", lambda m: int(m.group(1)) * 1000),
    (r"(\d+)jt", lambda m: int(m.group(1)) * 1000000),
    (r"(\d+)k", lambda m: int(m.group(1)) * 1000),
    (r"(\d+)", lambda m: int(m.group(1))),
]


def parse_natural_input(text: str, user_id: int) -> dict | None:
    """
    Parse natural language input into transaction data.

    Returns dict with: flow_type, amount, description, wallet_name, category
    Or None if cannot be parsed.
    """
    text = text.strip().lower()

    # Detect flow type
    flow_type = None
    if text.startswith(("beli ", "bayar ", "byr ")):
        flow_type = "EXPENSE"
        text = re.sub(r"^(beli|bayar|byr)\s+", "", text)
    elif text.startswith(("income ", "pemasukan ", "terima ", "dapat ")):
        flow_type = "INCOME"
        text = re.sub(r"^(income|pemasukan|terima|dapat)\s+", "", text)
    else:
        # Default to expense
        flow_type = "EXPENSE"

    # Extract amount
    amount = None
    amount_text = None
    for pattern, converter in AMOUNT_PATTERNS:
        match = re.search(pattern, text)
        if match:
            amount = converter(match)
            amount_text = match.group(0)
            break

    if amount is None or amount <= 0:
        return None

    # Remove amount from text
    remaining = text.replace(amount_text, "").strip()
    words = remaining.split()

    if not words:
        return None

    # Find wallet (scan from right)
    wallet_name = None
    wallet_idx = None
    for i in range(len(words) - 1, -1, -1):
        w = resolve_wallet(user_id, words[i])
        if w:
            wallet_name = words[i]
            wallet_idx = i
            break

    if wallet_name is None:
        return None

    # Description = words before wallet, excluding amount
    desc_words = words[:wallet_idx] if wallet_idx else words[:-1]
    description = " ".join(desc_words) if desc_words else wallet_name

    # Category
    is_income = flow_type == "INCOME"
    category = detect_category(description, is_income=is_income, user_id=user_id)

    return {
        "flow_type": flow_type,
        "amount": amount,
        "description": description,
        "wallet_name": wallet_name,
        "category": category,
    }


async def parse_with_ai(text: str, user_id: int) -> dict | None:
    """Parse input using Sumopod / OpenAI compatible API."""
    api_key = os.getenv("AI_API_KEY")
    base_url = os.getenv("AI_API_BASE_URL", "https://ai.sumopod.com/v1")
    model = os.getenv("AI_MODEL", "qwen/qwen3-30b-a3b-instruct-2507")

    if not api_key:
        return None

    wallets = [w["name"] for w in get_user_wallets(user_id)]
    categories = get_all_categories(user_id)
    expense_cats = categories.get("expense", [])
    income_cats = categories.get("income", [])

    prompt = f"""
Tugasmu adalah mengekstrak teks transaksi keuangan pengguna menjadi format JSON yang valid.
- flow_type: 'EXPENSE' atau 'INCOME'. Jika tidak jelas, anggap 'EXPENSE'.
- amount: angka bulat positif (hilangkan Rp, titik, koma). K, rb = 1000, jt = 1000000.
- description: deskripsi singkat transaksi.
- wallet_name: nama dompet yang digunakan.
- category: kategori transaksi.

Konteks Pengguna:
- Daftar Dompet: {wallets}
- Kategori Pemasukan: {income_cats}
- Kategori Pengeluaran: {expense_cats}

PENTING:
- JIKA nama dompet tidak disebutkan secara eksplisit, pilih dompet pertama dari daftar dompet pengguna: "{wallets[0] if wallets else 'cash'}".
- HANYA output JSON, tanpa teks lain, tanpa markdown (```json).

Teks transaksi: "{text}"
"""

    fallback_models = [
        "qwen/qwen3-30b-a3b-instruct-2507",
        "openai/gpt-oss-20b",
        "nvidia/nemotron-3-nano-30b",
        "zai/glm-4.7-fp8"
    ]
    
    models_to_try = fallback_models
    if os.getenv("AI_MODEL") and os.getenv("AI_MODEL") not in fallback_models:
        models_to_try = [os.getenv("AI_MODEL")] + fallback_models

    for m in models_to_try:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json"
                    },
                    json={
                        "model": m,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.0
                    }
                )
                response.raise_for_status()
                data = response.json()
                
                content = data["choices"][0]["message"]["content"].strip()
            
            # Clean markdown if model outputs it
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]
                
            parsed = json.loads(content.strip())
            
            # Validation
            if "flow_type" not in parsed or "amount" not in parsed or "wallet_name" not in parsed:
                return None
            
            # Additional safety: verify wallet
            if not resolve_wallet(user_id, parsed["wallet_name"]):
                return None
                
                return {
                    "flow_type": parsed["flow_type"].upper(),
                    "amount": int(parsed["amount"]),
                    "description": str(parsed.get("description", "")),
                    "wallet_name": str(parsed["wallet_name"]),
                    "category": str(parsed.get("category", "lainnya")),
                }
                
        except httpx.HTTPStatusError as e:
            logger.warning(f"AI model {m} failed with status {e.response.status_code}: {e.response.text}")
            continue
        except Exception as e:
            logger.warning(f"AI model {m} error: {e}")
            continue

    return None


async def handle_conversation_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """
    Try to parse natural language input.
    Returns True if handled, False if should pass through.
    """
    if not update.message or not update.message.text:
        return False

    text = update.message.text.strip()

    # Skip if it looks like a command
    if text.startswith("/"):
        return False

    user_id = get_or_create_user(
        update.effective_user.id,
        update.effective_user.username
    )

    # Check if conversation mode is enabled
    settings = get_user_settings(user_id)
    if not settings.get("conversation_mode", False):
        return False

    # Try AI first, fallback to regex
    parsed = await parse_with_ai(text, user_id)
    if not parsed:
        parsed = parse_natural_input(text, user_id)
        
    if not parsed:
        return False

    # Insert the transaction
    wallet = resolve_wallet(user_id, parsed["wallet_name"])
    if not wallet:
        return False

    amount = parsed["amount"]
    original_currency = None
    original_amount = None
    wallet_currency = wallet.get("currency", "IDR").upper()

    if wallet_currency == "USD":
        original_currency = "USD"
        original_amount = amount
        usd_idr = await get_usd_idr()
        amount = int(amount * float(usd_idr))
    elif wallet_currency != "IDR":
        return False

    with db_cursor() as cur:
        cur.execute(
            """
            INSERT INTO cash_flows
            (user_id, flow_type, amount_idr, category, method, description, wallet,
             original_currency, original_amount)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (user_id, parsed["flow_type"], amount,
             parsed["category"], wallet["name"],
             parsed["description"], wallet["name"],
             original_currency, original_amount)
        )

    emoji = "💸" if parsed["flow_type"] == "EXPENSE" else "💰"

    original_line = ""
    if original_currency:
        original_line = f"Original : {original_amount:g} {original_currency}\n"

    msg = (
        f"{emoji} *Tercatat via conversation mode!*\n\n"
        f"Jumlah   : {amount:,} IDR\n"
        f"{original_line}"
        f"Dompet   : {wallet['emoji']} {wallet['display_name']} ({wallet_currency})\n"
        f"Kategori : {parsed['category']}\n"
        f"Desc     : {parsed['description']}"
    )

    # Budget notification for expenses
    if parsed["flow_type"] == "EXPENSE":
        budget_notif = get_budget_notification(user_id, parsed["category"])
        if budget_notif:
            msg += f"\n{budget_notif}"

    await update.message.reply_text(msg, parse_mode="Markdown")

    logger.info("Conversation mode: %s", text)
    return True


async def mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    /mode              — check current mode
    /mode conversation — enable conversation mode
    /mode command      — disable conversation mode (default)
    """
    user_id = get_or_create_user(
        update.effective_user.id,
        update.effective_user.username
    )

    settings = get_user_settings(user_id)

    if not context.args:
        current = "🗣️ Conversation" if settings.get("conversation_mode") else "⌨️ Command"
        await update.message.reply_text(
            f"📝 *Mode Saat Ini: {current}*\n\n"
            "`/mode conversation` — ketik natural\n"
            "`/mode command` — pakai command biasa\n\n"
            "Contoh conversation mode:\n"
            "_beli nasi padang 20rb cash_\n"
            "_bayar spotify 50000 bca_",
            parse_mode="Markdown"
        )
        return

    new_mode = context.args[0].lower()

    if new_mode in ("conversation", "conv", "chat"):
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_settings (user_id, conversation_mode)
                VALUES (%s, TRUE)
                ON CONFLICT (user_id)
                DO UPDATE SET conversation_mode = TRUE
                """,
                (user_id,)
            )
        await update.message.reply_text(
            "🗣️ *Conversation mode aktif!*\n\n"
            "Sekarang kamu bisa ketik:\n"
            "_beli nasi padang 20rb cash_\n"
            "_bayar grab 15000 bca_",
            parse_mode="Markdown"
        )
    elif new_mode in ("command", "cmd"):
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_settings (user_id, conversation_mode)
                VALUES (%s, FALSE)
                ON CONFLICT (user_id)
                DO UPDATE SET conversation_mode = FALSE
                """,
                (user_id,)
            )
        await update.message.reply_text("⌨️ *Command mode aktif!*", parse_mode="Markdown")
    else:
        await update.message.reply_text(
            "❌ Pilihan: `conversation` atau `command`",
            parse_mode="Markdown"
        )
