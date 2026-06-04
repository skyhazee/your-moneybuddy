from app.db.connection import db_cursor


EXPENSE_CATEGORIES = [
    "makan", "jajan", "transport", "tagihan",
    "hiburan", "belanja", "langganan",
    "kesehatan", "lainnya", "sedekah",
    "pendidikan", "rokok", "parkir", "pulsa",
    "cicilan", "tabungan", "olahraga",
    "skincare", "sosial",
]

INCOME_CATEGORIES = [
    "gaji", "freelance", "bonus",
    "investasi", "hadiah", "lainnya",
]

KEYWORDS = {
    # makanan & minuman
    "jajan": [
        "kopi", "boba", "snack", "roti", "kue", "dessert", "cafe",
        "starbucks", "chatime", "mixue", "janji jiwa", "fore",
        "es teh", "teh", "jus", "milkshake", "donat", "martabak",
        "cireng", "gorengan", "kentang", "coklat", "permen",
        "eskrim", "ice cream", "gelato", "croissant", "waffle",
    ],
    "makan": [
        "nasi", "ayam", "padang", "warteg", "makan", "sate",
        "bakso", "mie", "soto", "rawon", "pecel", "gudeg",
        "rendang", "nasi goreng", "nasgor", "lalapan", "seafood",
        "pizza", "burger", "mcd", "kfc", "geprek", "richeese",
        "hokben", "yoshinoya", "ramen", "sushi", "dim sum",
        "lunch", "dinner", "breakfast", "sarapan", "makan siang",
        "makan malam", "catering", "bekal",
    ],
    # transport
    "transport": [
        "bensin", "grab", "gojek", "ojol", "parkir", "tol",
        "bbm", "pertamax", "pertalite", "solar", "bus", "kereta",
        "krl", "mrt", "lrt", "transjakarta", "tj", "angkot",
        "taxi", "maxim", "uber", "indriver", "bandara",
        "pesawat", "tiket", "e-toll", "etoll",
    ],
    # langganan
    "langganan": [
        "spotify", "netflix", "youtube", "disney", "hbo",
        "prime video", "apple music", "canva", "figma",
        "chatgpt", "github", "icloud", "google one",
        "viu", "vidio", "wetv",
    ],
    # tagihan
    "tagihan": [
        "listrik", "wifi", "air", "pln", "pdam", "internet",
        "indihome", "biznet", "firstmedia", "telkom",
        "gas", "pgn", "pajak", "bpjs", "asuransi",
        "sewa", "kos", "kontrakan", "apartment",
    ],
    # belanja
    "belanja": [
        "baju", "celana", "sepatu", "tas", "jam", "aksesoris",
        "tokopedia", "shopee", "lazada", "blibli", "tiktok shop",
        "fashion", "elektronik", "gadget", "hp", "laptop",
        "monitor", "keyboard", "mouse", "headset", "earphone",
    ],
    # hiburan
    "hiburan": [
        "bioskop", "nonton", "game", "steam", "playstation",
        "nintendo", "xbox", "konser", "tiket", "karaoke",
        "wisata", "liburan", "hotel", "airbnb", "villa",
        "renang", "bowling", "billiard", "arcade",
    ],
    # kesehatan
    "kesehatan": [
        "obat", "apotek", "dokter", "rs", "rumah sakit",
        "klinik", "lab", "vitamin", "supplement", "check up",
        "vaksin", "gigi", "mata", "fisioterapi",
    ],
    # sedekah & sosial
    "sedekah": [
        "sedekah", "infaq", "zakat", "donasi", "amal",
        "masjid", "yatim", "panti", "sumbangan",
    ],
    # pendidikan
    "pendidikan": [
        "buku", "kursus", "udemy", "course", "sekolah",
        "kuliah", "les", "training", "sertifikasi", "seminar",
        "workshop",
    ],
    # rokok
    "rokok": [
        "rokok", "vape", "liquid", "pod", "marlboro",
        "sampoerna", "gudang garam", "djarum", "surya",
    ],
    # parkir
    "parkir": [
        "parkir", "parking",
    ],
    # pulsa & internet
    "pulsa": [
        "pulsa", "kuota", "paket data", "telkomsel",
        "indosat", "xl", "tri", "smartfren", "by.u",
    ],
    # cicilan
    "cicilan": [
        "cicilan", "kredit", "paylater", "shopee paylater",
        "akulaku", "kredivo", "kpr", "dp",
    ],
    # skincare & grooming
    "skincare": [
        "skincare", "sunscreen", "moisturizer", "serum",
        "facial wash", "toner", "masker", "parfum",
        "barber", "salon", "potong rambut", "cukur",
    ],
    # olahraga
    "olahraga": [
        "gym", "fitness", "badminton", "futsal", "basket",
        "lari", "sepeda", "berenang", "yoga",
    ],
    # sosial
    "sosial": [
        "kado", "hadiah", "traktir", "arisan", "patungan",
        "kondangan", "nikahan", "ultah", "birthday",
    ],
}


def get_custom_categories(user_id: int) -> list[str]:
    """Get user's custom categories from DB."""
    with db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT name FROM user_categories WHERE user_id=%s ORDER BY name",
            (user_id,)
        )
        return [r["name"] for r in cur.fetchall()]


def detect_category(description: str, is_income=False, user_id: int = None):
    """Auto-detect category from description using keywords."""
    desc = description.lower()

    # check custom categories FIRST (user-defined take priority)
    if user_id:
        customs = get_custom_categories(user_id)
        for cat in customs:
            if cat.lower() in desc:
                return cat

    for cat, words in KEYWORDS.items():
        for w in words:
            if w in desc:
                return cat

    return "lainnya"


def get_all_categories(user_id: int = None) -> dict:
    """Get all categories: default + custom."""
    result = {
        "expense": list(EXPENSE_CATEGORIES),
        "income": list(INCOME_CATEGORIES),
    }

    if user_id:
        with db_cursor(commit=False) as cur:
            cur.execute(
                "SELECT name, cat_type FROM user_categories WHERE user_id=%s ORDER BY name",
                (user_id,)
            )
            for r in cur.fetchall():
                if r["cat_type"] == "income":
                    result["income"].append(r["name"])
                else:
                    result["expense"].append(r["name"])

    return result
