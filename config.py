import os
from dotenv import load_dotenv

load_dotenv()

# ================= ASOSIY SOZLAMALAR =================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "@K1LLER011")
DB_FILE = os.getenv("DB_FILE", "servers_db.json")

# ================= GEMINI AI =================
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

# ================= MAJBURIY OBUNA =================
REQUIRED_CHANNEL = os.getenv("REQUIRED_CHANNEL", "@CoreBaseKit")
FORCE_SUB_FOR_NON_GEM = True

# ================= SERVER STATUS & LIMITLAR =================
MC_STATUS_API = "https://api.mcsrvstat.us/2/{ip}"
STATUS_CACHE_SECONDS = 60
ONLINE_USER_WINDOW_SECONDS = 300

FREE_SERVER_LIMIT = 1
COIN_PREMIUM_LIMIT = 3
GEM_PREMIUM_LIMIT = 5
ENFORCE_LIMIT_ON_APPROVE = True

# ================= VALIDATSIYA =================
IP_REQUIRE_LETTERS_AFTER_DOT = True
PING_REGEX = r"^\d{1,4}(-\d{1,4})?\s*ms$"

# ================= MUDDATLAR & BLOKLAR =================
CLEANUP_INTERVAL_SECONDS = 2 * 86400        # 2 kunda auto-cleanup
REPORT_EXPIRE_SECONDS = 2 * 86400           # Report 2 kunda eskiradi
COMMENT_REPORT_MUTE_THRESHOLD = 5           # 5+ reportda auto-mute

SERVER_MUTE_DURATION_SECONDS = 86400        # 24 soat
SERVER_MUTE_LABEL = "24 soat"

BLOCK_DURATION_SECONDS = 3 * 86400          # Umumiy ariza bloki (3 kun)
BLOCK_DURATION_LABEL = "3 kun"

REPORT_BLOCK_DURATION_SECONDS = 86400       # Bot report bloki (1 kun)
REPORT_BLOCK_DURATION_LABEL = "1 kun"

PREMIUM_DURATION_SECONDS = 31 * 86400       # 31 kunlik premium

# ================= TO'LOV & PREMIUM =================
COIN_PREMIUM_PRICE = "15 000 so'm"
GEM_PREMIUM_PRICE = "30 000 so'm"

PAYMENT_CARD = os.getenv("PAYMENT_CARD", "8600 0000 0000 0000")
PAYMENT_CLICK_LINK = os.getenv("PAYMENT_CLICK_LINK", "https://click.uz")
PAYMENT_PAYME_LINK = os.getenv("PAYMENT_PAYME_LINK", "https://payme.uz")

PREMIUM_INFO_TEXT = (
    "<b>💎 Premium tariflar (31 kunlik, akkauntga):</b>\n"
    f"• 🪙 <b>Coin Premium</b> — {COIN_PREMIUM_PRICE}: "
    f"baza {COIN_PREMIUM_LIMIT} ta server slot + badge bonus + qo'shimcha <b>+250 Gold</b>\n"
    f"• 💠 <b>Gem Premium</b> — {GEM_PREMIUM_PRICE}: "
    f"baza {GEM_PREMIUM_LIMIT} ta server slot + badge bonus + majburiy kanal yo'q + qo'shimcha <b>+600 Gold</b>"
)

# ================= BADGE & KUNLIK STREAK + GOLD =================
# (streak_kun, label, bonus_slot) — bot.py bilan 100% mos
BADGES = [
    (80, "👑 Legend", 4),
    (50, "💠 Diamond", 3),
    (30, "🔥 Active", 2),
    (15, "🌱 Starter", 1),
    (0, "🆕 Newbie", 0),
]

# Har bir badge uchun kunlik bonus orqali beriladigan Gold miqdori
BADGE_DAILY_GOLD = {
    "🆕 Newbie": 10,
    "🌱 Starter": 20,
    "🔥 Active": 35,
    "💠 Diamond": 55,
    "👑 Legend": 80,
}

# ================= GOLD REAKSIYA EMOJILARI =================
# Eski bot.py bilan moslik uchun ro'yxat + yangi narxlar lug'ati
REACTION_EMOJIS = ["🔥", "⚡", "👑"]

# Turli emojilar va ularning Gold narxlari (0 = bepul, >0 = pullik Gold emoji)
REACTION_EMOJI_PRICES = {
    "🔥": 0,     # Bepul (yoki xohlasang 5 qilishing mumkin)
    "⚡": 10,    # 10 Gold
    "👑": 25,    # 25 Gold
    "💎": 50,    # 50 Gold
    "🚀": 75,    # 75 Gold
    "🌟": 100,   # 100 Gold
}

# ================= GOLD SOTIB OLISH & PREMIUM BONUS =================
# Premium olganda bir martalik bonus Gold
PREMIUM_GOLD_BONUS = {
    "coin": 250,
    "gem": 600,
}

# Gold paketlari (100 gold qanchadir so'm)
GOLD_PACKAGES = [
    {"id": "g100", "amount": 100, "price": "5 000 so'm", "label": "🪙 100 Gold — 5 000 so'm"},
    {"id": "g300", "amount": 300, "price": "12 000 so'm", "label": "🪙 300 Gold — 12 000 so'm"},
    {"id": "g600", "amount": 600, "price": "20 000 so'm", "label": "🪙 600 Gold — 20 000 so'm"},
    {"id": "g1200", "amount": 1200, "price": "35 000 so'm", "label": "🪙 1200 Gold — 35 000 so'm"},
]

# Top Gold ro'yxatida nechta user ko'rinsin
TOP_GOLD_LIMIT = 15

# ================= REKLAMALAR (MONETIZATSIYA) =================
# User ko'rishi mumkin bo'lgan reklamalar / homiy vazifalar
# cooldown_sec — qayta ko'rish oralig'i (soniya)
AD_OFFERS = [
    {
        "id": "ad_1",
        "title": "📢 Homiy kanal #1",
        "reward": 15,
        "url": "https://t.me/your_sponsor_1",
        "cooldown_sec": 3600,       # 1 soatda 1 marta
        "is_active": True,
    },
    {
        "id": "ad_2",
        "title": "🎬 Qisqa video reklama",
        "reward": 25,
        "url": "https://example.com/ad-watch",
        "cooldown_sec": 7200,       # 2 soatda 1 marta
        "is_active": True,
    },
    {
        "id": "ad_3",
        "title": "🤝 Hamkor botni ochish",
        "reward": 30,
        "url": "https://t.me/your_partner_bot",
        "cooldown_sec": 86400,      # 1 kunda 1 marta
        "is_active": True,
    },
]

# ================= AKSESSUARLAR DO'KONI =================
# Mute vaqtini kamaytiruvchi aksessuarlar YO'Q (qoidabuzarlikni oldini olish uchun).
# Faqat foydali va botga zarar bermaydigan aksessuarlar.
# effect_type:
#   "streak_cooldown_reduce" -> kunlik bonus kutish vaqtini kamaytiradi (sekund)
#   "daily_gold_bonus"       -> kunlik bonusga qo'shimcha Gold beradi
#   "profile_tag"            -> fikrlarda / kartada chiroyli belgi
#   "gold_reaction_discount" -> Gold emoji yuborishda chegirma (%)
ACCESSORIES = [
    {
        "id": "streak_clock_3h",
        "name": "⏳ Streak Tezlatgich (-3 soat)",
        "price": 150,
        "description": "Kunlik bonus kutish vaqtini 24 soatdan 21 soatga tushiradi.",
        "effect_type": "streak_cooldown_reduce",
        "effect_value": 3 * 3600,
        "duration_days": 30,        # 0 = doimiy, >0 = muddatli
        "is_new": True,
        "purchases": 0,
    },
    {
        "id": "streak_clock_6h",
        "name": "⌛️ Turbo Streak (-6 soat)",
        "price": 320,
        "description": "Kunlik bonus kutish vaqtini 24 soatdan 18 soatga tushiradi.",
        "effect_type": "streak_cooldown_reduce",
        "effect_value": 6 * 3600,
        "duration_days": 30,
        "is_new": True,
        "purchases": 0,
    },
    {
        "id": "gold_magnet_5",
        "name": "🧲 Gold Magnet (+5 Gold/kun)",
        "price": 200,
        "description": "Har kunlik bonus olganda qo'shimcha +5 Gold beradi.",
        "effect_type": "daily_gold_bonus",
        "effect_value": 5,
        "duration_days": 0,         # Doimiy
        "is_new": False,
        "purchases": 0,
    },
    {
        "id": "emoji_discount_20",
        "name": "🎟 Emoji Chegirma (-20%)",
        "price": 280,
        "description": "Gold emoji reaksiyalarini 20% arzonroq yuborasiz.",
        "effect_type": "gold_reaction_discount",
        "effect_value": 20,         # foiz
        "duration_days": 30,
        "is_new": True,
        "purchases": 0,
    },
    {
        "id": "vip_frame",
        "name": "✨ VIP Fikr Ramkasi",
        "price": 400,
        "description": "Serverlarga fikr qoldirganda yonida ✨ belgisi chiqadi.",
        "effect_type": "profile_tag",
        "effect_value": "✨",
        "duration_days": 0,
        "is_new": False,
        "purchases": 0,
    },
]

# Qidiruv filtrlari (Aksessuarlar bo'limi uchun)
ACCESSORY_SEARCH_MODES = {
    "new": "🆕 Yangi (New)",
    "popular": "🔥 Eng ko'p sotib olingan",
}

# ================= JANRLAR =================
GENRES = [
    "survival", "smp", "anarchy", "boxpvp", "skypvp", "bedwars",
    "skyblock", "lifesteal", "rpg", "modded", "battle_royale",
    "events", "duels", "minigame", "kitpvp", "other",
]

GENRE_LABELS = {
    "survival": "🌲 Oddiy Survival",
    "smp": "🏡 SMP",
    "anarchy": "⚔️ Anarchy",
    "boxpvp": "📦 BoxPvP",
    "skypvp": "☁️ SkyPvP",
    "bedwars": "🛏 BedWars",
    "skyblock": "🏝 SkyBlock",
    "lifesteal": "❤️ Lifesteal",
    "rpg": "🛡 RPG",
    "modded": "⚙️ Modli",
    "battle_royale": "🎯 Battle Royale",
    "events": "🎪 Events",
    "duels": "🤺 Duels",
    "minigame": "🎮 Mini-Game",
    "kitpvp": "🗡 KitPvP",
    "other": "🔹 Boshqa",
}

# ================= TAHRIRLANADIGAN MAYDONLAR =================
EDITABLE_FIELDS = {
    "name": "Nomi",
    "version": "Versiya",
    "platform": "Platforma",
    "cracked": "Cracked",
    "ip": "IP",
    "ping_uz": "Ping UZ",
    "declared_status": "Status",
    "datapack": "Datapack",
    "bot_link": "Bot havola",
    "socials": "TG kanal",
    "description": "Tavsif",
    "banner_file_id": "Banner",
    "server_type": "Server turi",
    "mods_info": "Modlar",
    "genres": "Janrlar",
    "anti_afk": "Anti-AFK",
    "afk_bot_name": "AFK bot",
    "rules": "Qoidalar",
    "prem_tg_bot": "Prem TG Bot",
    "prem_insta": "Prem Instagram",
    "prem_website": "Prem Website",
    "prem_youtube": "Prem YouTube",
}