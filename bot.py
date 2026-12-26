import asyncio
import json
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

from config import (
    ACCESSORIES,
    ACCESSORY_SEARCH_MODES,
    AD_OFFERS,
    ADMIN_ID,
    ADMIN_USERNAME,
    BADGE_DAILY_GOLD,
    BADGES,
    BLOCK_DURATION_LABEL,
    BLOCK_DURATION_SECONDS,
    BOT_TOKEN,
    CLEANUP_INTERVAL_SECONDS,
    COIN_PREMIUM_LIMIT,
    COIN_PREMIUM_PRICE,
    COMMENT_REPORT_MUTE_THRESHOLD,
    DB_FILE,
    EDITABLE_FIELDS,
    ENFORCE_LIMIT_ON_APPROVE,
    FORCE_SUB_FOR_NON_GEM,
    FREE_SERVER_LIMIT,
    GEM_PREMIUM_LIMIT,
    GEM_PREMIUM_PRICE,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GENRE_LABELS,
    GENRES,
    GOLD_PACKAGES,
    IP_REQUIRE_LETTERS_AFTER_DOT,
    MC_STATUS_API,
    ONLINE_USER_WINDOW_SECONDS,
    PAYMENT_CARD,
    PAYMENT_CLICK_LINK,
    PAYMENT_PAYME_LINK,
    PING_REGEX,
    PREMIUM_DURATION_SECONDS,
    PREMIUM_GOLD_BONUS,
    PREMIUM_INFO_TEXT,
    REACTION_EMOJI_PRICES,
    REACTION_EMOJIS,
    REPORT_BLOCK_DURATION_LABEL,
    REPORT_BLOCK_DURATION_SECONDS,
    REPORT_EXPIRE_SECONDS,
    REQUIRED_CHANNEL,
    SERVER_MUTE_DURATION_SECONDS,
    SERVER_MUTE_LABEL,
    STATUS_CACHE_SECONDS,
    TOP_GOLD_LIMIT,
)

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN topilmadi! .env faylni tekshiring.")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

BACK_BTN = "⬅️ Ortga"
SKIP_BTN = "⏭ Skip"

AD_DOMAINS_PATTERN = re.compile(
    r"(https?://|t\.me/|telegram\.me/|instagram\.com|instagr\.am|"
    r"youtube\.com|youtu\.be|tiktok\.com|facebook\.com|fb\.watch|discord\.gg|discord\.com)",
    re.IGNORECASE,
)
PING_PATTERN = re.compile(PING_REGEX, re.IGNORECASE)

_STATUS_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def get_reaction_catalog() -> Dict[str, int]:
    catalog: Dict[str, int] = {}
    for e in REACTION_EMOJIS:
        catalog[e] = int(REACTION_EMOJI_PRICES.get(e, 0))
    for e, price in REACTION_EMOJI_PRICES.items():
        catalog[e] = int(price)
    return catalog


# ---------------- STORAGE (JSON + AUTO-REPAIR) ----------------


def default_db() -> Dict[str, Any]:
    return {
        "servers": [],
        "pending": {},
        "users": {},
        "blocked_users": {},
        "report_blocked_users": {},
        "receipt_blocked_users": {},
        "bot_reports": {},
        "premium_orders": {},
        "gold_orders": {},
        "last_cleanup": int(time.time()),
    }


def load_db() -> Dict[str, Any]:
    base = default_db()
    if not os.path.exists(DB_FILE):
        save_db(base)
        return base
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            raw = f.read().strip()
        if not raw:
            save_db(base)
            return base
        data = json.loads(raw)
        if not isinstance(data, dict):
            save_db(base)
            return base
    except Exception:
        save_db(base)
        return base

    for k, v in base.items():
        data.setdefault(k, v)

    if isinstance(data.get("blocked_users"), list):
        data["blocked_users"] = {
            str(uid): {"username": str(uid), "until": 0}
            for uid in data["blocked_users"]
        }
    if not isinstance(data.get("blocked_users"), dict):
        data["blocked_users"] = {}

    if not isinstance(data.get("report_blocked_users"), dict):
        data["report_blocked_users"] = {}

    if isinstance(data.get("receipt_blocked_users"), list):
        data["receipt_blocked_users"] = {str(uid): {"ts": int(time.time())} for uid in data["receipt_blocked_users"]}
    if not isinstance(data.get("receipt_blocked_users"), dict):
        data["receipt_blocked_users"] = {}

    for dict_key in ("users", "pending", "bot_reports", "premium_orders", "gold_orders"):
        if not isinstance(data.get(dict_key), dict):
            data[dict_key] = {}
    if not isinstance(data.get("servers"), list):
        data["servers"] = []

    return data


def save_db(data: Dict[str, Any]) -> None:
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def user_label(u: Any) -> str:
    if getattr(u, "username", None):
        return f"@{u.username}"
    return getattr(u, "full_name", None) or str(getattr(u, "id", ""))


def get_user_record(db: Dict[str, Any], user_id: int, username: str = "", full_name: str = "") -> Dict[str, Any]:
    key = str(user_id)
    uname = f"@{username}" if username else (full_name or key)
    rec = db["users"].setdefault(
        key,
        {
            "username": uname,
            "name": full_name,
            "streak": 0,
            "last_bonus": 0,
            "gold": 0,
            "accessories": {},       # {acc_id: {"purchased_at": int, "expires_at": int (0=doimiy)}}
            "ad_cooldowns": {},      # {ad_id: last_ts}
            "premium_tier": None,
            "premium_until": 0,
            "last_seen": int(time.time()),
        },
    )
    if username:
        rec["username"] = f"@{username}"
    elif full_name:
        rec["name"] = full_name
    rec["last_seen"] = int(time.time())
    rec.setdefault("streak", 0)
    rec.setdefault("last_bonus", 0)
    rec.setdefault("gold", 0)
    if not isinstance(rec.get("accessories"), dict):
        rec["accessories"] = {}
    if not isinstance(rec.get("ad_cooldowns"), dict):
        rec["ad_cooldowns"] = {}
    rec.setdefault("premium_tier", None)
    rec.setdefault("premium_until", 0)
    return rec


def get_active_accessories(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    now = int(time.time())
    acc_map = rec.get("accessories") or {}
    acc_by_id = {a["id"]: a for a in ACCESSORIES}
    active: List[Dict[str, Any]] = []
    expired_keys = []
    for aid, info in acc_map.items():
        if aid not in acc_by_id:
            continue
        exp = int((info or {}).get("expires_at", 0) or 0)
        if exp > 0 and now >= exp:
            expired_keys.append(aid)
            continue
        item = dict(acc_by_id[aid])
        item["expires_at"] = exp
        active.append(item)
    for k in expired_keys:
        acc_map.pop(k, None)
    return active


def has_accessory_history(rec: Dict[str, Any], acc_id: str) -> bool:
    return acc_id in (rec.get("accessories") or {})


def get_streak_cooldown_seconds(rec: Dict[str, Any]) -> int:
    base = 86400
    reduction = 0
    for acc in get_active_accessories(rec):
        if acc.get("effect_type") == "streak_cooldown_reduce":
            reduction += int(acc.get("effect_value", 0))
    return max(3600, base - reduction)


def get_daily_gold_accessory_bonus(rec: Dict[str, Any]) -> int:
    bonus = 0
    for acc in get_active_accessories(rec):
        if acc.get("effect_type") == "daily_gold_bonus":
            bonus += int(acc.get("effect_value", 0))
    return bonus


def get_emoji_discount_percent(rec: Dict[str, Any]) -> int:
    disc = 0
    for acc in get_active_accessories(rec):
        if acc.get("effect_type") == "gold_reaction_discount":
            disc = max(disc, int(acc.get("effect_value", 0)))
    return min(80, max(0, disc))


def get_user_profile_tag(rec: Dict[str, Any]) -> str:
    tags = [str(acc.get("effect_value", "")) for acc in get_active_accessories(rec) if acc.get("effect_type") == "profile_tag"]
    return " ".join(t for t in tags if t)


def calc_emoji_price(base_price: int, rec: Dict[str, Any]) -> int:
    if base_price <= 0:
        return 0
    disc = get_emoji_discount_percent(rec)
    return max(1, (base_price * (100 - disc)) // 100)


def get_active_user_premium(db: Dict[str, Any], user_id: int) -> Optional[str]:
    rec = db.get("users", {}).get(str(user_id))
    if not rec:
        return None
    tier = rec.get("premium_tier")
    until = int(rec.get("premium_until", 0) or 0)
    if not tier or until <= int(time.time()):
        rec["premium_tier"] = None
        rec["premium_until"] = 0
        return None
    return tier


def clear_user_premium(db: Dict[str, Any], user_id: int) -> None:
    rec = db.get("users", {}).get(str(user_id))
    if rec:
        rec["premium_tier"] = None
        rec["premium_until"] = 0


def register_user(message: Message) -> None:
    u = message.from_user
    if not u:
        return
    db = load_db()
    get_user_record(db, u.id, u.username or "", u.full_name or "")
    save_db(db)


def count_online_users(db: Dict[str, Any]) -> int:
    now = int(time.time())
    return sum(
        1 for u in db.get("users", {}).values()
        if now - int(u.get("last_seen", 0)) <= ONLINE_USER_WINDOW_SECONDS
    )


def get_badge_and_bonus(streak: int) -> Tuple[str, int]:
    for threshold, label, bonus_slots in BADGES:
        if streak >= threshold:
            return label, bonus_slots
    return "🆕 Newbie", 0


def get_user_server_limit(db: Dict[str, Any], user_id: int) -> int:
    tier = get_active_user_premium(db, user_id)
    rec = db["users"].get(str(user_id), {})
    streak = int(rec.get("streak", 0))
    _, badge_bonus = get_badge_and_bonus(streak)
    if tier == "gem":
        base_limit = GEM_PREMIUM_LIMIT
    elif tier == "coin":
        base_limit = COIN_PREMIUM_LIMIT
    else:
        base_limit = FREE_SERVER_LIMIT
    return base_limit + badge_bonus


def count_user_servers(db: Dict[str, Any], user_id: int) -> int:
    return sum(1 for s in db["servers"] if s.get("owner_id") == user_id) + sum(
        1 for p in db["pending"].values() if p.get("owner_id") == user_id
    )


def limit_exceeded_text(db: Dict[str, Any], user_id: int) -> str:
    used_approved = sum(1 for s in db["servers"] if s.get("owner_id") == user_id)
    used_pending = sum(1 for p in db["pending"].values() if p.get("owner_id") == user_id)
    used_total = used_approved + used_pending
    limit = get_user_server_limit(db, user_id)
    rec = db.get("users", {}).get(str(user_id), {})
    badge, bonus = get_badge_and_bonus(int(rec.get("streak", 0)))
    tier = get_active_user_premium(db, user_id) or "Yo'q"
    return (
        f"🚫 <b>Server limiti to'lgan!</b>\n"
        f"Sizda: <b>{used_approved}</b> ta tasdiqlangan"
        + (f" + <b>{used_pending}</b> ta kutilayotgan ariza" if used_pending else "")
        + f" (jami <b>{used_total}/{limit}</b>).\n"
        f"Badge: <b>{badge}</b> (+{bonus} slot) | Premium: <b>{tier}</b>\n\n"
        f"Limitni oshirish uchun <b>🎁 Kunlik bonus</b> orqali streak oling "
        f"yoki <b>💎 Premium olish</b> bo'limidan tarif oling."
    )


def is_admin(user_id: int) -> bool:
    return user_id == ADMIN_ID


def can_manage_server(srv: Dict[str, Any], user_id: int) -> bool:
    return is_admin(user_id) or srv.get("owner_id") == user_id


def is_blocked(user_id: int) -> bool:
    db = load_db()
    blocked = db.get("blocked_users", {})
    key = str(user_id)
    info = blocked.get(key)
    if not info or not isinstance(info, dict):
        return False
    until = int(info.get("until", 0) or 0)
    if until > 0 and int(time.time()) >= until:
        blocked.pop(key, None)
        save_db(db)
        return False
    return True


def is_report_blocked(user_id: int) -> Tuple[bool, int]:
    db = load_db()
    rep_blocked = db.get("report_blocked_users", {})
    key = str(user_id)
    info = rep_blocked.get(key)
    if not info or not isinstance(info, dict):
        return False, 0
    until = int(info.get("until", 0) or 0)
    now = int(time.time())
    if until > 0 and now >= until:
        rep_blocked.pop(key, None)
        save_db(db)
        return False, 0
    return True, max(1, (until - now) // 3600)


def is_receipt_blocked(user_id: int) -> bool:
    return str(user_id) in load_db()["receipt_blocked_users"]


async def check_force_sub(user_id: int, db: Dict[str, Any]) -> bool:
    if is_admin(user_id) or not REQUIRED_CHANNEL or not FORCE_SUB_FOR_NON_GEM:
        return True
    if get_active_user_premium(db, user_id) == "gem":
        return True
    ch = REQUIRED_CHANNEL if REQUIRED_CHANNEL.startswith("@") else f"@{REQUIRED_CHANNEL}"
    try:
        member = await bot.get_chat_member(ch, user_id)
        return member.status in {"member", "administrator", "creator"}
    except Exception:
        return True


# ---------------- VALIDATORS ----------------

def is_valid_ip(ip: str) -> bool:
    s = ip.strip()
    if " " in s or len(s) < 5 or "." not in s:
        return False
    if IP_REQUIRE_LETTERS_AFTER_DOT:
        after_dot = s.rsplit(".", 1)[-1]
        if not re.search(r"[A-Za-z]", after_dot):
            return False
    dots = s.count(".")
    if dots < 1 or dots > 3:
        return False
    return bool(re.search(r"[A-Za-z]", s)) and bool(re.fullmatch(r"[A-Za-z0-9._:-]+", s))


def is_valid_version(ver: str) -> bool:
    s = ver.strip()
    if s.count(".") < 1:
        return False
    tokens = sum(1 for ch in s if ch.isdigit() or ch in {"x", "X"})
    return tokens >= 3 and bool(re.fullmatch(r"[0-9xX.+,\- ]+", s))


def is_valid_ping_uz(ping_val: str) -> bool:
    return bool(PING_PATTERN.match(ping_val.strip()))


def is_valid_tg_link(text: str) -> bool:
    s = text.strip()
    if " " in s or len(s) < 4:
        return False
    low = s.lower()
    return low.startswith(("https://t.me/", "http://t.me/", "t.me/", "@"))


def is_valid_url(text: str) -> bool:
    s = text.strip()
    if " " in s or len(s) < 4:
        return False
    low = s.lower()
    return low.startswith(("https://", "http://", "t.me/", "@"))


def is_valid_description(desc: str) -> bool:
    s = desc.strip()
    return len(s) >= 20 and not bool(AD_DOMAINS_PATTERN.search(s))


# ---------------- SERVER MUTE & CLEANUP ----------------

def sync_server_mute_state(srv: Dict[str, Any]) -> bool:
    now = int(time.time())
    until = int(srv.get("mute_until", 0) or 0)
    if srv.get("comments_muted") and until > 0 and now >= until:
        srv["comments_muted"] = False
        srv["mute_until"] = 0
        srv["mute_reason"] = ""
        srv["muted_users"] = []
        for c in srv.get("comments", []):
            c["reports"] = []
        return False
    return bool(srv.get("comments_muted"))


def apply_server_auto_mute(srv: Dict[str, Any], offender_id: Optional[int], reason: str) -> str:
    srv["mute_until"] = int(time.time()) + SERVER_MUTE_DURATION_SECONDS
    srv["comments_muted"] = True
    srv["mute_reason"] = f"5+ report sababli {SERVER_MUTE_LABEL}: {reason}"
    if offender_id is not None:
        muted_list = srv.setdefault("muted_users", [])
        if offender_id not in muted_list:
            muted_list.append(offender_id)
    return SERVER_MUTE_LABEL


def prune_expired_reports(srv: Dict[str, Any]) -> int:
    sync_server_mute_state(srv)
    now = int(time.time())
    total = 0
    for c in srv.get("comments", []):
        fresh = [r for r in c.get("reports", []) if now - int(r.get("ts", now)) < REPORT_EXPIRE_SECONDS]
        c["reports"] = fresh
        total += len(fresh)
    return total


def perform_cleanup(db: Dict[str, Any]) -> Tuple[int, int]:
    removed_comments = 0
    removed_reports = 0
    for srv in db["servers"]:
        c_list = srv.get("comments", [])
        removed_comments += len(c_list)
        for c in c_list:
            removed_reports += len(c.get("reports", []))
        srv["comments"] = []
        srv["comments_muted"] = False
        srv["mute_until"] = 0
        srv["mute_reason"] = ""
        srv["muted_users"] = []

    old_reps = db.get("bot_reports", {})
    kept_reps = {k: v for k, v in old_reps.items() if v.get("status") == "open"}
    removed_reports += len(old_reps) - len(kept_reps)
    db["bot_reports"] = kept_reps
    db["receipt_blocked_users"] = {}
    db["last_cleanup"] = int(time.time())
    return removed_comments, removed_reports


def get_field_current_value(srv: Dict[str, Any], field: str) -> str:
    if field == "genres":
        return ", ".join(srv.get("genres", [])) or "yo'q"
    if field == "banner_file_id":
        return "Rasm biriktirilgan" if srv.get("banner_file_id") else "Rasm yo'q"
    if field.startswith("prem_"):
        mapping = {"prem_tg_bot": "tg_bot", "prem_insta": "instagram", "prem_website": "website", "prem_youtube": "youtube"}
        pl = srv.get("premium_links") or {}
        return pl.get(mapping[field]) or "yo'q"
    val = srv.get(field)
    return str(val) if val not in (None, "") else "yo'q"


def set_field_value(srv: Dict[str, Any], message: Message, field: str) -> bool:
    if field == "banner_file_id":
        if message.photo:
            srv["banner_file_id"] = message.photo[-1].file_id
            return True
        if (message.text or "").strip().lower() in {"skip", SKIP_BTN.lower()}:
            srv["banner_file_id"] = None
            return True
        return False
    txt = (message.text or "").strip()
    if field == "genres":
        raw = [x.strip().lower() for x in txt.split(",") if x.strip()]
        srv["genres"] = [x for x in raw if x in GENRES] or ["other"]
        return True
    if field == "ip":
        if not is_valid_ip(txt):
            return False
        srv["ip"] = txt
        return True
    if field == "version":
        if not is_valid_version(txt):
            return False
        srv["version"] = txt
        return True
    if field == "ping_uz":
        if not is_valid_ping_uz(txt):
            return False
        srv["ping_uz"] = txt
        return True
    if field == "declared_status":
        if txt not in {"Online", "Offline"}:
            return False
        srv["declared_status"] = txt
        return True
    if field == "platform":
        if txt not in {"Java", "Bedrock", "Java+Bedrock"}:
            return False
        srv["platform"] = txt
        return True
    if field == "server_type":
        if txt not in {"Modli", "Pluginli", "Oddiy Survival"}:
            return False
        srv["server_type"] = txt
        return True
    if field in {"datapack", "cracked", "anti_afk"}:
        if txt not in {"Ha", "Yo'q"}:
            return False
        srv[field] = txt
        return True
    if field.startswith("prem_"):
        mapping = {"prem_tg_bot": "tg_bot", "prem_insta": "instagram", "prem_website": "website", "prem_youtube": "youtube"}
        pl = srv.setdefault("premium_links", {})
        pl[mapping[field]] = None if txt.lower() in {"skip", SKIP_BTN.lower()} else txt
        return True
    nullable = {"mods_info", "bot_link", "socials", "afk_bot_name", "rules"}
    srv[field] = None if (field in nullable and txt.lower() in {"skip", SKIP_BTN.lower()}) else txt
    return True


def ordered_servers(servers: List[Dict[str, Any]], db: Dict[str, Any]) -> List[Dict[str, Any]]:
    def sort_key(s: Dict[str, Any]):
        tier = get_active_user_premium(db, s.get("owner_id", 0))
        tier_rank = 0 if tier == "gem" else (1 if tier == "coin" else 2)
        return (tier_rank, not s.get("is_recommended"), -len(s.get("likes", [])))
    return sorted(servers, key=sort_key)


def server_rank(servers: List[Dict[str, Any]], server_id: str) -> Tuple[int, int]:
    top = sorted(servers, key=lambda s: len(s.get("likes", [])), reverse=True)
    for idx, s in enumerate(top, start=1):
        if s["id"] == server_id:
            return idx, len(top)
    return 0, len(top)


def user_gold_rank(db: Dict[str, Any], user_id: int) -> Tuple[int, int, int]:
    entries = []
    for uid_str, rec in db.get("users", {}).items():
        try:
            uid = int(uid_str)
        except ValueError:
            continue
        entries.append((uid, int(rec.get("gold", 0))))
    entries.sort(key=lambda x: x[1], reverse=True)
    total = len(entries)
    for idx, (uid, gold) in enumerate(entries, start=1):
        if uid == user_id:
            return idx, total, gold
    return total + 1 if total else 1, total, 0


# ---------------- MC LIVE STATUS & GEMINI AI ----------------

async def fetch_mc_status(ip: str, force: bool = False) -> Dict[str, Any]:
    key = ip.strip().lower()
    now = time.time()
    if not force and key in _STATUS_CACHE:
        ts, cached = _STATUS_CACHE[key]
        if now - ts < STATUS_CACHE_SECONDS:
            return cached

    url = MC_STATUS_API.format(ip=ip.strip())
    timeout = aiohttp.ClientTimeout(total=3)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    res = {"online": False, "players": None, "max_players": None}
                else:
                    data = await resp.json()
                    online = bool(data.get("online"))
                    p = data.get("players") or {}
                    res = {
                        "online": online,
                        "players": p.get("online") if online else None,
                        "max_players": p.get("max") if online else None,
                    }
    except Exception:
        res = {"online": False, "players": None, "max_players": None}

    _STATUS_CACHE[key] = (now, res)
    return res


async def build_server_button_label(srv: Dict[str, Any], db: Dict[str, Any], prefix: str = "", check_live: bool = True) -> str:
    tier = get_active_user_premium(db, srv.get("owner_id", 0))
    prem_icon = "💠" if tier == "gem" else ("🪙" if tier == "coin" else "")
    rec_icon = "🛡" if srv.get("is_recommended") else ""
    if check_live:
        st = await fetch_mc_status(srv["ip"])
        status_icon = "🟢" if st["online"] else "🔴"
    else:
        status_icon = "🟢" if srv.get("declared_status") == "Online" else "🔴"

    mid = "".join(x for x in [rec_icon, prem_icon] if x)
    left = f"{prefix} " if prefix else ""
    name_big = srv["name"].upper()
    if mid:
        return f"{left}{status_icon}  ┃  {mid}  ┃  {name_big}"
    return f"{left}{status_icon}  ┃  {name_big}"


BOT_FACTS_FOR_AI = (
    "SEN GEMINI AI YORDAMCHISAN. Umumiy savollarga ham, quyidagi bot funksiyalariga ham aniq javob ber:\n"
    "1. Gold: turli emoji reaksiyalar (narxlari har xil), kunlik badge bonusi, Premium bonusi, Gold paketlar sotib olish, Reklamalar ko'rish.\n"
    "2. Top Gold: foydalanuvchilar Gold reytingi va server fikrlarida egasining Top Gold o'rni.\n"
    "3. Aksessuarlar: Tarix (qayta sotib olishni bloklaydi), Aksessuarlar do'koni, Qidiruv (Yangi, Eng ko'p sotib olingan). Mute vaqtini kamaytiruvchi aksessuar yo'q."
)


async def ask_ai(prompt: str) -> str:
    if not GEMINI_API_KEY:
        return f"AI kalit (.env dagi GEMINI_API_KEY) ulanmagan.\n\n{BOT_FACTS_FOR_AI}"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    payload = {"contents": [{"parts": [{"text": f"{BOT_FACTS_FOR_AI}\n\nSavol: {prompt}"}]}]}
    timeout = aiohttp.ClientTimeout(total=15)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload) as resp:
                if resp.status != 200:
                    return f"AI vaqtincha javob bera olmadi (kod: {resp.status})."
                data = await resp.json()
                candidates = data.get("candidates") or []
                parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
                return (parts[0].get("text") if parts else None) or "Javob topilmadi."
    except Exception:
        return "AI bilan ulanishda xatolik."


# ---------------- STATES ----------------

class SubmitForm(StatesGroup):
    name = State(); version = State(); platform = State(); cracked = State()
    ip = State(); ping_uz = State(); status = State(); datapack = State()
    bot_link = State(); socials = State(); description = State(); banner = State()
    server_type = State(); mods_info = State(); genres = State()
    anti_afk = State(); afk_bot_name = State(); rules = State()
    prem_tg_bot = State(); prem_insta = State(); prem_website = State(); prem_youtube = State()

class EditServerForm(StatesGroup):
    field = State(); value = State()

class CommentForm(StatesGroup):
    text = State()

class CommentReportForm(StatesGroup):
    reason = State()

class BotReportForm(StatesGroup):
    reason = State()

class AIForm(StatesGroup):
    question = State()

class DeleteServerForm(StatesGroup):
    pick = State()

class SearchTextForm(StatesGroup):
    query = State()

class PremiumBuyForm(StatesGroup):
    proof_photo = State()

class GoldBuyForm(StatesGroup):
    proof_photo = State()

class NavForm(StatesGroup):
    server_list_pick = State(); my_servers_pick = State(); top_pick = State()
    search_genre_pick = State(); edit_field_pick = State()
    admin_blocked_pick = State(); unmute_user_pick = State(); unreport_pick = State()
    admin_rev_prem_pick = State()
    admin_grant_prem_user = State(); admin_grant_prem_tier = State()
    gold_shop_pick = State(); ads_pick = State()
    acc_menu_pick = State(); acc_search_mode = State(); acc_buy_pick = State()


# ---------------- KEYBOARDS ----------------

def main_menu(user_id: int) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text="📋 Serverlar ro'yxati"), KeyboardButton(text="🏆 Serverlar TOP")],
        [KeyboardButton(text="🆕 Mening serverlarim"), KeyboardButton(text="🔍 Qidiruv")],
        [KeyboardButton(text="🪙 Gold do'koni"), KeyboardButton(text="🏆 Top Gold")],
        [KeyboardButton(text="📺 Reklamalar"), KeyboardButton(text="🛍 Aksessuarlar")],
        [KeyboardButton(text="➕ Ariza topshirish"), KeyboardButton(text="💎 Premium olish")],
        [KeyboardButton(text="🎁 Kunlik bonus"), KeyboardButton(text="❓ Yordam / Help")],
        [KeyboardButton(text="🗑 Serverni o'chirish"), KeyboardButton(text="🤖 AI Yordamchi")],
        [KeyboardButton(text="🚩 Bot haqida report"), KeyboardButton(text="📞 Admin")],
    ]
    if is_admin(user_id):
        rows.append([KeyboardButton(text="👑 Admin panel")])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

def back_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def skip_back_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=SKIP_BTN), KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def yes_no_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Ha"), KeyboardButton(text="Yo'q")], [KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def status_choice_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Online"), KeyboardButton(text="Offline")], [KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def platform_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Java"), KeyboardButton(text="Bedrock")], [KeyboardButton(text="Java+Bedrock"), KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def server_type_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="Modli"), KeyboardButton(text="Pluginli")], [KeyboardButton(text="Oddiy Survival"), KeyboardButton(text=BACK_BTN)]], resize_keyboard=True)

def server_card_kb(srv: Dict[str, Any], user_id: int) -> ReplyKeyboardMarkup:
    reactions = srv.get("reactions", {})
    catalog = get_reaction_catalog()
    emo_buttons = [
        KeyboardButton(text=f"{e} {len(reactions.get(e, []))}")
        for e in catalog.keys()
    ]
    emo_rows = [emo_buttons[i:i + 3] for i in range(0, len(emo_buttons), 3)]
    rows = [
        [KeyboardButton(text="❤️ Like"), KeyboardButton(text="💬 Fikr qoldirish")],
        *emo_rows,
        [KeyboardButton(text="📜 Qoida/Fikr"), KeyboardButton(text="📊 Status")],
    ]
    if can_manage_server(srv, user_id):
        rows.append([KeyboardButton(text="⚙️ Server sozlamalari"), KeyboardButton(text="✏️ Tahrirlash")])
    if is_admin(user_id):
        rows.append([KeyboardButton(text="🛡 Tavsiya almashtirish")])
    rows.append([KeyboardButton(text=BACK_BTN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

def server_settings_kb(srv: Dict[str, Any], user_id: int) -> ReplyKeyboardMarkup:
    mute_lbl = "🔊 Fikrni YOQISH" if srv.get("comments_muted") else "🔇 Fikrni O'CHIRISH"
    rows = [
        [KeyboardButton(text="📊 Status"), KeyboardButton(text="🪙 Emoji logi")],
        [KeyboardButton(text=mute_lbl), KeyboardButton(text="🔓 Mute userni ochish")],
        [KeyboardButton(text="♻️ Reportni olib tashlash"), KeyboardButton(text="🧹 Fikrni tozalash (restart)")],
    ]
    if is_admin(user_id):
        rows.append([KeyboardButton(text="🛡 Tavsiya almashtirish")])
    rows.append([KeyboardButton(text=BACK_BTN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

def edit_fields_kb(srv: Dict[str, Any]) -> ReplyKeyboardMarkup:
    rows: List[List[KeyboardButton]] = []
    cur_row: List[KeyboardButton] = []
    for field, label in EDITABLE_FIELDS.items():
        cur = get_field_current_value(srv, field)
        short = cur if len(cur) <= 14 else cur[:12] + "…"
        cur_row.append(KeyboardButton(text=f"{label}: {short}"))
        if len(cur_row) == 2:
            rows.append(cur_row); cur_row = []
    if cur_row:
        rows.append(cur_row)
    rows.append([KeyboardButton(text=BACK_BTN)])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)

def search_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🌐 IP / Nomi / Versiya"), KeyboardButton(text="🛡 Tavsiya etilgan")],
            [KeyboardButton(text="🟢 Online serverlar"), KeyboardButton(text="🔴 Offline serverlar")],
            [KeyboardButton(text="❤️ Top Like"), KeyboardButton(text="🏷 Janr bo'yicha")],
            [KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )

def genre_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🌲 Oddiy Survival"), KeyboardButton(text="🏡 SMP"), KeyboardButton(text="⚔️ Anarchy")],
            [KeyboardButton(text="📦 BoxPvP"), KeyboardButton(text="☁️ SkyPvP"), KeyboardButton(text="🛏 BedWars")],
            [KeyboardButton(text="🏝 SkyBlock"), KeyboardButton(text="❤️ Lifesteal"), KeyboardButton(text="🛡 RPG")],
            [KeyboardButton(text="⚙️ Modli"), KeyboardButton(text="🎯 Battle Royale"), KeyboardButton(text="🎪 Events")],
            [KeyboardButton(text="🤺 Duels"), KeyboardButton(text="🎮 Mini-Game"), KeyboardButton(text="🗡 KitPvP")],
            [KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )

def admin_panel_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💎 Premiumni yoqish"), KeyboardButton(text="❌ Premiumni o'chirish")],
            [KeyboardButton(text="🚫 Bloklangan userlar"), KeyboardButton(text="🔓 Hammasini unmute")],
            [KeyboardButton(text="🧹 Restart / Tozalash")],
            [KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )

def admin_pending_kb(req_id: str, owner_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"approve:{req_id}"), InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{req_id}")],
        [InlineKeyboardButton(text="🚫 Bloklash", callback_data=f"block:{owner_id}:{req_id}")],
    ])

def bot_report_kb(report_id: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Hal qilaman", callback_data=f"resolve_rep:{report_id}"), InlineKeyboardButton(text="🙈 E'tiborsiz qoldirildi", callback_data=f"ignore_rep:{report_id}")],
        [InlineKeyboardButton(text="🚫 Bloklash", callback_data=f"block_rep:{user_id}:{report_id}")],
    ])

def premium_order_kb(order_id: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"prem_ok:{order_id}"), InlineKeyboardButton(text="❌ Rad etish", callback_data=f"prem_no:{order_id}")],
        [InlineKeyboardButton(text="🚫 Bloklash", callback_data=f"prem_blk:{user_id}:{order_id}")],
    ])

def gold_order_kb(order_id: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"gold_ok:{order_id}"), InlineKeyboardButton(text="❌ Rad etish", callback_data=f"gold_no:{order_id}")],
    ])

def owner_comment_kb(server_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Serverga o'tish", callback_data=f"open_srv:{server_id}")],
    ])


@dp.message(F.text == BACK_BTN)
async def global_back(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Asosiy menyu:", reply_markup=main_menu(message.from_user.id))


# ---------------- FORMATTERS ----------------

def reactions_summary_text(srv: Dict[str, Any]) -> str:
    rx = srv.get("reactions", {})
    catalog = get_reaction_catalog()
    parts = [f"{e} {len(rx.get(e, []))}" for e in catalog.keys() if len(rx.get(e, [])) > 0]
    if not parts:
        prices_txt = ", ".join(f"{e}={p}G" for e, p in catalog.items())
        return f"Hali yo'q (narxlar: {prices_txt})"
    return " | ".join(parts)


def format_reaction_actor_log(srv: Dict[str, Any], db: Dict[str, Any]) -> str:
    actors = srv.get("reaction_actors") or {}
    if not actors:
        return "Hali hech kim emoji bosmagan."
    lines = []
    for e, uid_list in actors.items():
        if not uid_list:
            continue
        names = []
        for uid in uid_list:
            rec = db.get("users", {}).get(str(uid), {})
            names.append(rec.get("username") or str(uid))
        lines.append(f"• {e} ({len(uid_list)}): " + ", ".join(names))
    return "\n".join(lines) if lines else "Hali hech kim emoji bosmagan."


async def format_server_card(srv: Dict[str, Any], db: Dict[str, Any], include_status: bool = True) -> str:
    sync_server_mute_state(srv)
    all_servers = db["servers"]
    rank, total = server_rank(all_servers, srv["id"])
    owner_id = srv.get("owner_id", 0)
    owner_tier = get_active_user_premium(db, owner_id)
    gold_rank, gold_total, owner_gold = user_gold_rank(db, owner_id)

    status_line = ""
    if include_status:
        st = await fetch_mc_status(srv["ip"])
        if st["online"]:
            cur_p = st["players"] if st["players"] is not None else 0
            max_p = st["max_players"] if st["max_players"] is not None else "?"
            status_line = f"<b>Status:</b> 🟢 ONLINE — 👥 {cur_p}/{max_p} ta o'yinchi"
        else:
            status_line = f"<b>Status:</b> 🔴 OFFLINE — {srv.get('declared_status', 'Offline')}"

    rec_icon = "🛡" if srv.get("is_recommended") else "➖"
    prem_icon = "💠" if owner_tier == "gem" else ("🪙" if owner_tier == "coin" else "")
    genres_txt = ", ".join(GENRE_LABELS.get(g, g) for g in srv.get("genres", [])) or "Ko'rsatilmagan"

    lines = [
        f"<b>Nomi:</b> {prem_icon} <b>{srv['name']}</b>".strip(),
        f"{rec_icon} 🏆 {rank}/{total}  |  🪙 Top Gold: <b>#{gold_rank}/{gold_total}</b> ({owner_gold} Gold)",
    ]
    if status_line:
        lines.append(status_line)
    if srv.get("comments_muted"):
        left_h = max(1, (int(srv.get("mute_until", 0)) - int(time.time())) // 3600)
        lines.append(f"🔇 Fikrlar mute — {left_h} soat")

    lines += [
        f"<b>IP:</b> <code>{srv['ip']}</code>",
        f"<b>Versiya:</b> {srv['version']}",
        f"<b>Ping UZ:</b> {srv.get('ping_uz') or 'Ko‘rsatilmagan'}",
        f"<b>Datapack:</b> {srv.get('datapack') or 'Yo‘q'}",
        f"<b>Platforma:</b> {srv['platform']} | <b>Cracked:</b> {srv['cracked']}",
        f"<b>Turi:</b> {srv.get('server_type', 'Pluginli')} | <b>Janr:</b> {genres_txt}",
        f"<b>Anti-AFK:</b> {srv['anti_afk']}" + (f" | Bot: <code>{srv['afk_bot_name']}</code>" if srv.get("afk_bot_name") else ""),
        "",
        f"<b>Tavsif:</b>\n{srv['description']}",
    ]
    if srv.get("mods_info"):
        lines.append(f"\n<b>Modlar:</b> {srv['mods_info']}")

    if owner_tier:
        pl = srv.get("premium_links") or {}
        p_lines = [f"• {k}: {v}" for k, v in [
            ("Server boti", srv.get("bot_link")),
            ("TG Bot", pl.get("tg_bot")),
            ("Instagram", pl.get("instagram")),
            ("Website", pl.get("website")),
            ("YouTube", pl.get("youtube")),
        ] if v]
        if p_lines:
            lines.append("\n<b>Havolalar:</b>\n" + "\n".join(p_lines))

    if srv.get("socials"):
        lines.append(f"\n<b>Rasmiy TG kanal:</b> {srv['socials']}")

    lines.append(f"\n❤️ {len(srv.get('likes', []))}  |  💬 {len(srv.get('comments', []))}")
    lines.append(f"<b>Emojilar:</b> {reactions_summary_text(srv)}")
    return "\n".join(lines)


async def send_server_card(message: Message, state: FSMContext, srv: Dict[str, Any], db: Dict[str, Any], include_status: bool = True) -> None:
    await state.update_data(active_server_id=srv["id"])
    caption = await format_server_card(srv, db, include_status=include_status)
    kb = server_card_kb(srv, message.from_user.id)
    if srv.get("banner_file_id"):
        await message.answer_photo(srv["banner_file_id"], caption=caption, parse_mode="HTML", reply_markup=kb)
    else:
        await message.answer(caption, parse_mode="HTML", reply_markup=kb, disable_web_page_preview=True)


@dp.callback_query(F.data.startswith("open_srv:"))
async def open_srv_callback(callback: CallbackQuery, state: FSMContext) -> None:
    sid = callback.data.split(":", 1)[1]
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == sid), None)
    if not srv:
        await callback.answer("Server topilmadi.", show_alert=True)
        return
    await send_server_card(callback.message, state, srv, db, include_status=True)
    await callback.answer()


# ---------------- START, HELP, BONUS, TOP GOLD, ADS, ACCESSORIES ----------------

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    if is_blocked(message.from_user.id):
        await message.answer(f"Siz {BLOCK_DURATION_LABEL}ga bloklangansiz.")
        return
    db = load_db()
    if not await check_force_sub(message.from_user.id, db):
        await message.answer(f"Avval kanalga obuna bo'ling: {REQUIRED_CHANNEL}\n(Gem Premium egalariga shart emas)")
        return
    await message.answer("<b>MC Serverlar Katalogi</b>ga xush kelibsiz!", parse_mode="HTML", reply_markup=main_menu(message.from_user.id))


@dp.message(F.text == "❓ Yordam / Help")
async def help_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    prices_txt = ", ".join(f"{e} ({p} Gold)" for e, p in get_reaction_catalog().items())
    txt = (
        "<b>❓ YO'RIQNOMA</b>\n\n"
        f"{PREMIUM_INFO_TEXT}\n\n"
        f"<b>Emoji narxlari:</b> {prices_txt}\n\n"
        "<b>Badge slotlari (qo'shilmaydi):</b>\n"
        "• 🆕 Newbie 0 kun — +0\n• 🌱 Starter 15 kun — +1\n• 🔥 Active 30 kun — +2\n• 💠 Diamond 50 kun — +3\n• 👑 Legend 80 kun — +4\n\n"
        f"• Admin: {ADMIN_USERNAME}"
    )
    await message.answer(txt, parse_mode="HTML", reply_markup=main_menu(message.from_user.id))


@dp.message(F.text == "🎁 Kunlik bonus")
async def daily_bonus(message: Message, state: FSMContext) -> None:
    await state.clear()
    if is_blocked(message.from_user.id):
        await message.answer(f"Siz {BLOCK_DURATION_LABEL}ga bloklangansiz.", reply_markup=main_menu(message.from_user.id))
        return
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    now = int(time.time())
    last = int(rec.get("last_bonus", 0))
    cooldown = get_streak_cooldown_seconds(rec)
    streak_cur = int(rec.get("streak", 0))
    badge_now, _ = get_badge_and_bonus(streak_cur)

    if now - last >= cooldown:
        rec["streak"] = streak_cur + 1 if (last > 0 and now - last <= cooldown * 2) else 1
        rec["last_bonus"] = now
        streak = int(rec["streak"])
        badge, bonus = get_badge_and_bonus(streak)
        base_gold = int(BADGE_DAILY_GOLD.get(badge, 10))
        acc_gold = get_daily_gold_accessory_bonus(rec)
        total_gold = base_gold + acc_gold
        rec["gold"] = int(rec.get("gold", 0)) + total_gold
        save_db(db)
        msg_top = f"🎉 Kunlik bonus olindi! <b>+{total_gold} Gold</b> (badge: {base_gold}, aksessuar: +{acc_gold})\n"
    else:
        rem = cooldown - (now - last)
        left_h = rem // 3600
        left_m = (rem % 3600) // 60
        msg_top = f"⏳ Keyingi bonus: <b>{left_h}s {left_m}m</b> (kutish: {cooldown // 3600}s)\n"
        streak = streak_cur
        badge, bonus = badge_now, get_badge_and_bonus(streak)[1]

    badge_lines = []
    for req_days, b_label, b_bonus in sorted(BADGES, key=lambda x: x[0]):
        need = max(0, req_days - streak)
        g_amt = BADGE_DAILY_GOLD.get(b_label, 10)
        status = "faol" if need == 0 else f"+{need} streak"
        badge_lines.append(f"• {b_label} +{b_bonus} slot | {g_amt} Gold/kun — {status}")

    await message.answer(
        f"{msg_top}🔥 Streak: <b>{streak} kun</b> | 🏅 <b>{badge}</b> +{bonus} slot | 🪙 Balans: <b>{rec.get('gold', 0)} Gold</b>\n\n"
        "<b>Badge'lar:</b>\n" + "\n".join(badge_lines),
        parse_mode="HTML",
        reply_markup=main_menu(message.from_user.id),
    )


@dp.message(F.text == "🏆 Top Gold")
async def top_gold_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    rows = []
    for uid_str, rec in db.get("users", {}).items():
        rows.append((int(rec.get("gold", 0)), rec.get("username") or uid_str, int(rec.get("streak", 0)), uid_str))
    rows.sort(key=lambda x: x[0], reverse=True)
    top = rows[:TOP_GOLD_LIMIT]
    my_rank, total_u, my_gold = user_gold_rank(db, message.from_user.id)

    lines = [f"🏆 <b>TOP GOLD</b> (Siz: <b>#{my_rank}/{total_u}</b> — <b>{my_gold} Gold</b>)\n"]
    for i, (gold, uname, streak, _) in enumerate(top, start=1):
        medal = "🥇" if i == 1 else ("🥈" if i == 2 else ("🥉" if i == 3 else f"{i}."))
        lines.append(f"{medal} <b>{uname}</b> — 🪙 <b>{gold} Gold</b> (🔥 {streak}k)")
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=main_menu(message.from_user.id))


# ---------------- REKLAMALAR (MONETIZATSIYA) ----------------

@dp.message(F.text == "📺 Reklamalar")
async def ads_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    cds = rec.get("ad_cooldowns") or {}
    now = int(time.time())

    active_ads = [a for a in AD_OFFERS if a.get("is_active", True)]
    if not active_ads:
        await message.answer("Hozircha faol reklamalar yo'q.", reply_markup=main_menu(message.from_user.id))
        return

    lines = [f"📺 <b>Reklamalar markazi</b> (Balans: <b>{rec.get('gold', 0)} Gold</b>)\n"]
    ad_map: Dict[str, str] = {}
    kb_rows: List[List[KeyboardButton]] = []
    for a in active_ads:
        last_ts = int(cds.get(a["id"], 0) or 0)
        cd = int(a.get("cooldown_sec", 3600))
        left = max(0, cd - (now - last_ts))
        if left == 0:
            status = "✅ Tayyor"
            btn_txt = f"▶️ {a['title']} (+{a['reward']} Gold)"
            ad_map[btn_txt] = a["id"]
            kb_rows.append([KeyboardButton(text=btn_txt)])
        else:
            status = f"⏳ {left // 60}m"
        lines.append(f"• <b>{a['title']}</b> — <b>+{a['reward']} Gold</b> | {status}\n  🔗 {a['url']}")

    kb_rows.append([KeyboardButton(text=BACK_BTN)])
    await state.update_data(ad_map=ad_map)
    await state.set_state(NavForm.ads_pick)
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=kb_rows, resize_keyboard=True), disable_web_page_preview=True)


@dp.message(NavForm.ads_pick)
async def ads_claim(message: Message, state: FSMContext) -> None:
    ad_id = (await state.get_data()).get("ad_map", {}).get(message.text.strip())
    if not ad_id:
        await message.answer("Tugmani bosing yoki ⬅️ Ortga.")
        return
    offer = next((a for a in AD_OFFERS if a["id"] == ad_id), None)
    if not offer:
        return
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    cds = rec.setdefault("ad_cooldowns", {})
    now = int(time.time())
    cd = int(offer.get("cooldown_sec", 3600))
    last_ts = int(cds.get(ad_id, 0) or 0)
    if now - last_ts < cd:
        left_m = max(1, (cd - (now - last_ts)) // 60)
        await message.answer(f"⏳ Bu reklama yana <b>{left_m} daqiqa</b>dan keyin ochiladi.", parse_mode="HTML")
        return
    cds[ad_id] = now
    reward = int(offer.get("reward", 10))
    rec["gold"] = int(rec.get("gold", 0)) + reward
    save_db(db)
    await state.clear()
    await message.answer(
        f"✅ <b>{offer['title']}</b> uchun <b>+{reward} Gold</b> berildi!\n"
        f"🔗 Havola: {offer['url']}\n"
        f"🪙 Balans: <b>{rec['gold']} Gold</b>",
        parse_mode="HTML",
        reply_markup=main_menu(message.from_user.id),
        disable_web_page_preview=True,
    )


# ---------------- GOLD DO'KONI (SOTIB OLISH) ----------------

@dp.message(F.text == "🪙 Gold do'koni")
async def gold_shop_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    pkg_map = {p["label"]: p["id"] for p in GOLD_PACKAGES}
    rows = [[KeyboardButton(text=lbl)] for lbl in pkg_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(gold_pkg_map=pkg_map)
    await state.set_state(NavForm.gold_shop_pick)
    await message.answer(
        f"🪙 <b>Gold do'koni</b> — Balansingiz: <b>{rec.get('gold', 0)} Gold</b>\n"
        "Paketni tanlang (to'lov cheki orqali):",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True),
    )


@dp.message(NavForm.gold_shop_pick)
async def gold_shop_select(message: Message, state: FSMContext) -> None:
    if is_receipt_blocked(message.from_user.id):
        await message.answer("Chek yuborish vaqtincha bloklangan.")
        return
    pkg_id = (await state.get_data()).get("gold_pkg_map", {}).get(message.text.strip())
    pkg = next((p for p in GOLD_PACKAGES if p["id"] == pkg_id), None)
    if not pkg:
        await message.answer("Paket tugmasini bosing yoki ⬅️ Ortga.")
        return
    await state.update_data(gold_pkg=pkg)
    await state.set_state(GoldBuyForm.proof_photo)
    await message.answer(
        f"💳 <b>{pkg['label']}</b>\n"
        f"Karta: <code>{PAYMENT_CARD}</code>\n"
        f"Click: {PAYMENT_CLICK_LINK}\n"
        f"Payme: {PAYMENT_PAYME_LINK}\n\n"
        f"To'lov cheki rasmini yuboring:",
        parse_mode="HTML",
        reply_markup=back_kb(),
    )


@dp.message(GoldBuyForm.proof_photo)
async def gold_proof(message: Message, state: FSMContext) -> None:
    if not message.photo:
        await message.answer("Rasm yuboring yoki ⬅️ Ortga bosing.", reply_markup=back_kb())
        return
    pkg = (await state.get_data()).get("gold_pkg")
    await state.clear()
    if not pkg:
        await message.answer("Paket topilmadi.", reply_markup=main_menu(message.from_user.id))
        return
    oid = str(uuid.uuid4())[:8]
    uname = user_label(message.from_user)
    db = load_db()
    db["gold_orders"][oid] = {
        "id": oid,
        "user_id": message.from_user.id,
        "username": uname,
        "amount": int(pkg["amount"]),
        "price": pkg["price"],
        "status": "pending",
    }
    save_db(db)
    if ADMIN_ID:
        cap = (
            f"🪙 <b>Yangi Gold Chek #{oid}</b>\n"
            f"Akkaunt: <b>{uname}</b>\n"
            f"Miqdor: <b>+{pkg['amount']} Gold</b>\n"
            f"Narx: <b>{pkg['price']}</b>"
        )
        try:
            await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=cap, parse_mode="HTML", reply_markup=gold_order_kb(oid, message.from_user.id))
        except Exception:
            pass
    await message.answer("Gold cheki yuborildi ✅", reply_markup=main_menu(message.from_user.id))


@dp.callback_query(F.data.startswith("gold_ok:"))
async def gold_ok(c: CallbackQuery) -> None:
    if not is_admin(c.from_user.id):
        return
    oid = c.data.split(":", 1)[1]
    db = load_db()
    order = db["gold_orders"].get(oid)
    if not order or order.get("status") != "pending":
        await c.answer("Buyurtma topilmadi.", show_alert=True)
        return
    amt = int(order.get("amount", 0))
    rec = get_user_record(db, order["user_id"], "", "")
    rec["gold"] = int(rec.get("gold", 0)) + amt
    order["status"] = "approved"
    save_db(db)
    try:
        await bot.send_message(order["user_id"], f"✅ +{amt} Gold balansingizga qo'shildi!")
    except Exception:
        pass
    await c.answer("Tasdiqlandi!", show_alert=True)


@dp.callback_query(F.data.startswith("gold_no:"))
async def gold_no(c: CallbackQuery) -> None:
    if not is_admin(c.from_user.id):
        return
    oid = c.data.split(":", 1)[1]
    db = load_db()
    order = db["gold_orders"].get(oid)
    if not order:
        return
    order["status"] = "rejected"
    save_db(db)
    try:
        await bot.send_message(order["user_id"], f"❌ Gold cheki rad etildi. Admin: {ADMIN_USERNAME}")
    except Exception:
        pass
    await c.answer("Rad etildi.", show_alert=True)


# ---------------- AKSESSUARLAR (TARIX + DO'KON + QIDIRUV) ----------------

@dp.message(F.text == "🛍 Aksessuarlar")
async def accessories_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📜 Tarix"), KeyboardButton(text="🛒 Aksessuarlar")],
            [KeyboardButton(text="🔎 Qidiruv"), KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )
    await state.set_state(NavForm.acc_menu_pick)
    await message.answer(
        f"🛍 <b>Aksessuarlar bo'limi</b> (Balans: <b>{rec.get('gold', 0)} Gold</b>)\n"
        "Kerakli bo'limni tanlang:",
        parse_mode="HTML",
        reply_markup=kb,
    )


@dp.message(NavForm.acc_menu_pick, F.text == "📜 Tarix")
async def accessories_history(message: Message, state: FSMContext) -> None:
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    acc_map = rec.get("accessories") or {}
    acc_by_id = {a["id"]: a for a in ACCESSORIES}
    if not acc_map:
        await message.answer("📜 Tarix bo'sh — hali aksessuar sotib olmagansiz.")
        return
    lines = ["📜 <b>Sotib olingan aksessuarlar tarixi</b> (qayta sotib olish bloklangan):\n"]
    for aid, info in acc_map.items():
        meta = acc_by_id.get(aid)
        name = meta["name"] if meta else aid
        exp = int((info or {}).get("expires_at", 0) or 0)
        exp_txt = "doimiy" if exp == 0 else ("faol" if exp > int(time.time()) else "muddati tugagan")
        lines.append(f"• <b>{name}</b> — {exp_txt}")
    await message.answer("\n".join(lines), parse_mode="HTML")


async def show_accessories_list(message: Message, state: FSMContext, title: str, items: List[Dict[str, Any]]) -> None:
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    lines = [f"🛍 <b>{title}</b> (Balans: <b>{rec.get('gold', 0)} Gold</b>)\n"]
    buy_map: Dict[str, str] = {}
    rows: List[List[KeyboardButton]] = []
    for a in items:
        owned = has_accessory_history(rec, a["id"])
        tag = " ✅ (Tarixda bor)" if owned else (" 🆕" if a.get("is_new") else "")
        lines.append(f"• <b>{a['name']}</b>{tag} — <b>{a['price']} Gold</b>\n  {a['description']}")
        if not owned:
            btn = f"🪙 Ol: {a['name']} ({a['price']}G)"
            buy_map[btn] = a["id"]
            rows.append([KeyboardButton(text=btn)])
    rows.append([KeyboardButton(text=BACK_BTN)])
    await state.update_data(acc_buy_map=buy_map)
    await state.set_state(NavForm.acc_buy_pick)
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(NavForm.acc_menu_pick, F.text == "🛒 Aksessuarlar")
async def accessories_all(message: Message, state: FSMContext) -> None:
    await show_accessories_list(message, state, "Barcha aksessuarlar", ACCESSORIES)


@dp.message(NavForm.acc_menu_pick, F.text == "🔎 Qidiruv")
async def accessories_search_menu(message: Message, state: FSMContext) -> None:
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ACCESSORY_SEARCH_MODES.get("new", "🆕 Yangi (New)"))],
            [KeyboardButton(text=ACCESSORY_SEARCH_MODES.get("popular", "🔥 Eng ko'p sotib olingan"))],
            [KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )
    await state.set_state(NavForm.acc_search_mode)
    await message.answer("Qidiruv turini tanlang:", reply_markup=kb)


@dp.message(NavForm.acc_search_mode)
async def accessories_search_run(message: Message, state: FSMContext) -> None:
    txt = message.text.strip()
    if txt == ACCESSORY_SEARCH_MODES.get("new", "🆕 Yangi (New)"):
        items = [a for a in ACCESSORIES if a.get("is_new")]
        await show_accessories_list(message, state, "Yangi aksessuarlar", items)
    elif txt == ACCESSORY_SEARCH_MODES.get("popular", "🔥 Eng ko'p sotib olingan"):
        items = sorted(ACCESSORIES, key=lambda a: int(a.get("purchases", 0)), reverse=True)
        await show_accessories_list(message, state, "Eng ko'p sotib olingan aksessuarlar", items)
    else:
        await message.answer("Qidiruv tugmasini bosing yoki ⬅️ Ortga.")


@dp.message(NavForm.acc_buy_pick)
async def accessories_buy(message: Message, state: FSMContext) -> None:
    acc_id = (await state.get_data()).get("acc_buy_map", {}).get(message.text.strip())
    if not acc_id:
        await message.answer("Aksessuar tugmasini bosing yoki ⬅️ Ortga.")
        return
    meta = next((a for a in ACCESSORIES if a["id"] == acc_id), None)
    if not meta:
        return
    db = load_db()
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    if has_accessory_history(rec, acc_id):
        await message.answer("⚠️ Bu aksessuar tarixingizda bor — qayta sotib olib bo'lmaydi.")
        return
    price = int(meta["price"])
    if int(rec.get("gold", 0)) < price:
        await message.answer(f"❌ Gold yetarli emas! Kerak: <b>{price} Gold</b>, sizda: <b>{rec.get('gold', 0)} Gold</b>.", parse_mode="HTML")
        return
    rec["gold"] = int(rec.get("gold", 0)) - price
    days = int(meta.get("duration_days", 0) or 0)
    exp = (int(time.time()) + days * 86400) if days > 0 else 0
    rec.setdefault("accessories", {})[acc_id] = {"purchased_at": int(time.time()), "expires_at": exp}
    meta["purchases"] = int(meta.get("purchases", 0)) + 1
    save_db(db)
    await state.clear()
    await message.answer(
        f"✅ <b>{meta['name']}</b> sotib olindi! Balans: <b>{rec['gold']} Gold</b>",
        parse_mode="HTML",
        reply_markup=main_menu(message.from_user.id),
    )


# ---------------- MY SERVERS, LIST, TOP ----------------

@dp.message(F.text == "🆕 Mening serverlarim")
async def my_servers_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    uid = message.from_user.id
    db = load_db()
    mine = sorted([s for s in db["servers"] if s.get("owner_id") == uid], key=lambda s: server_rank(db["servers"], s["id"])[0] or 999999)
    limit = get_user_server_limit(db, uid)
    used = count_user_servers(db, uid)
    if not mine:
        await message.answer(f"🆕 <b>Mening serverlarim</b> {used}/{limit}\nServer yo'q.", parse_mode="HTML", reply_markup=main_menu(uid))
        return
    labels = await asyncio.gather(*(build_server_button_label(s, db, prefix=f"🏆 {server_rank(db['servers'], s['id'])[0]}/{len(db['servers'])}") for s in mine))
    lines = [f"🆕 <b>Mening serverlarim</b> {used}/{limit}\n"]
    label_map: Dict[str, str] = {}
    for s, lbl in zip(mine, labels):
        lines.append(f"• {lbl} — ❤️ {len(s.get('likes', []))}")
        label_map[lbl] = s["id"]
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(my_map=label_map)
    await state.set_state(NavForm.my_servers_pick)
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(NavForm.my_servers_pick)
async def pick_my_server(message: Message, state: FSMContext) -> None:
    sid = (await state.get_data()).get("my_map", {}).get(message.text.strip())
    if not sid:
        await message.answer("Tugmani bosing yoki ⬅️ Ortga.")
        return
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == sid), None)
    await state.clear()
    if srv:
        await send_server_card(message, state, srv, db, include_status=True)


@dp.message(F.text == "📋 Serverlar ro'yxati")
async def servers_list_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    servers = db["servers"]
    if not servers:
        await message.answer("Serverlar yo'q.", reply_markup=main_menu(message.from_user.id))
        return
    ordered = ordered_servers(servers, db)[:30]
    labels = await asyncio.gather(*(build_server_button_label(s, db) for s in ordered))
    label_map = {lbl: s["id"] for lbl, s in zip(labels, ordered)}
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(pick_map=label_map)
    await state.set_state(NavForm.server_list_pick)
    await message.answer(f"📋 <b>Serverlar ro'yxati</b> — {len(servers)} ta", parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(F.text == "🏆 Serverlar TOP")
async def servers_top_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    register_user(message)
    db = load_db()
    servers = db["servers"]
    if not servers:
        await message.answer("Serverlar yo'q.", reply_markup=main_menu(message.from_user.id))
        return
    top = sorted(servers, key=lambda s: len(s.get("likes", [])), reverse=True)[:15]
    medals = ["🥇" if i == 1 else ("🥈" if i == 2 else ("🥉" if i == 3 else f"{i}.")) for i in range(1, len(top) + 1)]
    labels = await asyncio.gather(*(build_server_button_label(s, db, prefix=m) for s, m in zip(top, medals)))
    lines = [f"🏆 <b>SERVERLAR TOP</b> — {len(servers)} ta\n"]
    label_map: Dict[str, str] = {}
    for s, lbl in zip(top, labels):
        lines.append(f"{lbl} — ❤️ {len(s.get('likes', []))} | v{s['version']}")
        label_map[lbl] = s["id"]
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(pick_map=label_map)
    await state.set_state(NavForm.top_pick)
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(NavForm.server_list_pick)
@dp.message(NavForm.top_pick)
async def pick_server_from_map(message: Message, state: FSMContext) -> None:
    sid = (await state.get_data()).get("pick_map", {}).get(message.text.strip())
    if not sid:
        await message.answer("Tugmani bosing yoki ⬅️ Ortga.")
        return
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == sid), None)
    await state.clear()
    if srv:
        await send_server_card(message, state, srv, db, include_status=True)


# ---------------- CARD ACTIONS (LIKE, GOLD EMOJI REACTIONS, COMMENTS) ----------------

async def get_active_server(message: Message, state: FSMContext) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    sid = (await state.get_data()).get("active_server_id")
    db = load_db()
    if sid:
        srv = next((s for s in db["servers"] if s["id"] == sid), None)
        if srv:
            if sync_server_mute_state(srv):
                save_db(db)
            return db, srv
    return db, None


@dp.message(F.text == "❤️ Like")
async def kb_like(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv:
        return
    uid = message.from_user.id
    likes = srv.setdefault("likes", [])
    if uid in likes:
        likes.remove(uid); msg = "Like olib tashlandi."
    else:
        likes.append(uid); msg = "Like qo'shildi ❤️"
    save_db(db)
    await send_server_card(message, state, srv, db, include_status=False)
    await message.answer(msg, reply_markup=server_card_kb(srv, uid))


@dp.message(F.text.regexp(r"^[^\s]+ \d+$"))
async def kb_reaction(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv:
        return
    emo = message.text.split(" ", 1)[0]
    catalog = get_reaction_catalog()
    if emo not in catalog:
        return
    uid = message.from_user.id
    rec = get_user_record(db, uid, message.from_user.username or "", message.from_user.full_name or "")
    reactions = srv.setdefault("reactions", {})
    actors = srv.setdefault("reaction_actors", {})
    lst = reactions.setdefault(emo, [])
    act_lst = actors.setdefault(emo, [])

    if uid in lst:
        lst.remove(uid)
        if uid in act_lst:
            act_lst.remove(uid)
        msg = f"{emo} reaksiya olib tashlandi."
    else:
        price = calc_emoji_price(catalog[emo], rec)
        if price > 0:
            if int(rec.get("gold", 0)) < price:
                await message.answer(f"❌ {emo} bosish uchun <b>{price} Gold</b> kerak! Balans: <b>{rec.get('gold', 0)} Gold</b>.", parse_mode="HTML")
                return
            rec["gold"] = int(rec.get("gold", 0)) - price
        lst.append(uid)
        if uid not in act_lst:
            act_lst.append(uid)
        msg = f"{emo} bosildi!" + (f" (-{price} Gold)" if price > 0 else "")

    save_db(db)
    await send_server_card(message, state, srv, db, include_status=False)
    await message.answer(msg, reply_markup=server_card_kb(srv, uid))


@dp.message(F.text == "📊 Status")
async def kb_status(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if srv:
        await fetch_mc_status(srv["ip"], force=True)
        await send_server_card(message, state, srv, db, include_status=True)


@dp.message(F.text == "💬 Fikr qoldirish")
async def kb_comment(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv:
        return
    uid = message.from_user.id
    if sync_server_mute_state(srv):
        left_h = max(1, (int(srv.get("mute_until", 0)) - int(time.time())) // 3600)
        await message.answer(f"🔇 Fikrlar mute holatida — {left_h} soat qoldi.", reply_markup=server_card_kb(srv, uid))
        return
    if uid in srv.get("muted_users", []):
        await message.answer("Siz bu serverda mute holatidasiz.", reply_markup=server_card_kb(srv, uid))
        return
    await state.set_state(CommentForm.text)
    await message.answer("Fikringizni yozing:", reply_markup=back_kb())


@dp.message(CommentForm.text)
async def save_comment(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv:
        await state.clear()
        return
    comment_text = message.text.strip()
    commenter = user_label(message.from_user)
    rec = get_user_record(db, message.from_user.id, message.from_user.username or "", message.from_user.full_name or "")
    badge, _ = get_badge_and_bonus(int(rec.get("streak", 0)))
    tag = get_user_profile_tag(rec)
    gold_rank, gold_total, gold_bal = user_gold_rank(db, message.from_user.id)
    srv.setdefault("comments", []).append({
        "id": str(uuid.uuid4())[:6],
        "user_id": message.from_user.id,
        "user": commenter,
        "badge": badge,
        "tag": tag,
        "gold_rank": gold_rank,
        "gold_total": gold_total,
        "gold_bal": gold_bal,
        "text": comment_text,
        "reports": [],
    })
    save_db(db)

    owner_id = srv.get("owner_id")
    if owner_id and owner_id != message.from_user.id:
        try:
            await bot.send_message(
                owner_id,
                f"💬 <b>{srv['name']}</b> serveringizga yangi fikr bildirildi!\n"
                f"Foydalanuvchi: <b>{commenter}</b> (🪙 Top Gold #{gold_rank}/{gold_total})\n"
                f"Fikr: {comment_text}",
                parse_mode="HTML",
                reply_markup=owner_comment_kb(srv["id"]),
            )
        except Exception:
            pass

    await state.set_state(None)
    await message.answer("Fikr qo'shildi ✅", reply_markup=server_card_kb(srv, message.from_user.id))


@dp.message(F.text == "📜 Qoida/Fikr")
async def kb_details(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv:
        return
    prune_expired_reports(srv)
    save_db(db)
    rules = srv.get("rules") or "Ko'rsatilmagan."
    comments = srv.get("comments", [])[-8:]
    lines = [f"📜 <b>{srv['name']} — Qoidalar</b>\n{rules}\n\n💬 <b>Fikrlar</b>"]
    rows = []
    for c in comments:
        tag = f"{c['tag']} " if c.get("tag") else ""
        g_rank = c.get("gold_rank")
        g_txt = f" | 🪙 #{g_rank}" if g_rank else ""
        lines.append(f"• {tag}[{c.get('badge', '🆕 Newbie')}{g_txt}] <b>{c['user']}</b>: {c['text']} — 🚩 {len(c.get('reports', []))}")
        rows.append([InlineKeyboardButton(text=f"🚩 Report: {c['user']}", callback_data=f"crep:{srv['id']}:{c['id']}")])
    if not comments:
        lines.append("Hali fikrlar yo'q.")
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@dp.callback_query(F.data.startswith("crep:"))
async def crep_start(callback: CallbackQuery, state: FSMContext) -> None:
    _, sid, cid = callback.data.split(":", 2)
    srv = next((s for s in load_db()["servers"] if s["id"] == sid), None)
    if not srv or not any(x.get("id") == cid for x in srv.get("comments", [])):
        await callback.answer("Fikr topilmadi.", show_alert=True)
        return
    await state.update_data(rep_sid=sid, rep_cid=cid)
    await state.set_state(CommentReportForm.reason)
    await callback.message.answer("Report sababini yozing:", reply_markup=back_kb())
    await callback.answer()


@dp.message(CommentReportForm.reason)
async def crep_finish(message: Message, state: FSMContext) -> None:
    reason = message.text.strip()
    data = await state.get_data()
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == data.get("rep_sid")), None)
    if not srv:
        await state.clear()
        return
    c = next((x for x in srv.get("comments", []) if x.get("id") == data.get("rep_cid")), None)
    if not c:
        await state.clear()
        return

    reporter = user_label(message.from_user)
    rep_id = str(uuid.uuid4())[:6]
    c.setdefault("reports", []).append({"id": rep_id, "by_id": message.from_user.id, "by_user": reporter, "reason": reason, "ts": int(time.time())})
    total = prune_expired_reports(srv)
    mute_notice = ""
    if total >= COMMENT_REPORT_MUTE_THRESHOLD:
        dur_txt = apply_server_auto_mute(srv, c.get("user_id"), reason)
        mute_notice = f"\n🔇 Server fikrlari <b>{dur_txt}</b> mute qilindi."
    save_db(db)

    if ADMIN_ID:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Qabul", callback_data=f"crep_ok:{srv['id']}:{c['id']}:{rep_id}"),
            InlineKeyboardButton(text="❌ Rad etish", callback_data=f"crep_no:{srv['id']}:{c['id']}:{rep_id}"),
        ]])
        try:
            await bot.send_message(
                ADMIN_ID,
                f"🚨 Fikr report: <b>{srv['name']}</b> | Muallif: {c.get('user')} | Kimdan: {reporter} | Sabab: {reason}{mute_notice}",
                parse_mode="HTML",
                reply_markup=kb,
            )
        except Exception:
            pass
    await state.set_state(None)
    await message.answer("Report yuborildi ✅" + mute_notice, parse_mode="HTML", reply_markup=server_card_kb(srv, message.from_user.id))


@dp.callback_query(F.data.startswith("crep_ok:"))
async def crep_ok(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    _, sid, cid, rep_id = callback.data.split(":", 3)
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == sid), None)
    offender_id = None
    reason = "qoidabuzarlik"
    if srv:
        c = next((x for x in srv.get("comments", []) if x.get("id") == cid), None)
        if c:
            offender_id = c.get("user_id")
            rep = next((r for r in c.get("reports", []) if r.get("id") == rep_id), None)
            if rep:
                reason = rep.get("reason", reason)
        apply_server_auto_mute(srv, offender_id, reason)
        save_db(db)
    await callback.answer("Aybdor deb topildi ✅", show_alert=True)


@dp.callback_query(F.data.startswith("crep_no:"))
async def crep_no(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        return
    _, sid, cid, rep_id = callback.data.split(":", 3)
    db = load_db()
    srv = next((s for s in db["servers"] if s["id"] == sid), None)
    if srv:
        c = next((x for x in srv.get("comments", []) if x.get("id") == cid), None)
        if c:
            c["reports"] = [r for r in c.get("reports", []) if r.get("id") != rep_id]
        srv["comments_muted"] = False
        srv["mute_until"] = 0
        srv["mute_reason"] = ""
        srv["muted_users"] = []
        save_db(db)
    await callback.answer("Rad etildi ✅", show_alert=True)


# ---------------- SETTINGS (EMOJI LOGI FAQLAT ADMIN & OWNER UCHUN) ----------------

@dp.message(F.text == "⚙️ Server sozlamalari")
async def kb_settings(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    log_txt = format_reaction_actor_log(srv, db)
    await message.answer(
        f"⚙️ <b>{srv['name']} — Sozlamalar</b>\n\n"
        f"<b>Emoji bosganlar (faqat admin/ega):</b>\n{log_txt}",
        parse_mode="HTML",
        reply_markup=server_settings_kb(srv, message.from_user.id),
    )


@dp.message(F.text == "🪙 Emoji logi")
async def kb_emoji_log(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    await message.answer(
        f"🪙 <b>{srv['name']} — Emoji logi</b>\n\n{format_reaction_actor_log(srv, db)}",
        parse_mode="HTML",
        reply_markup=server_settings_kb(srv, message.from_user.id),
    )


@dp.message(F.text.in_({"🔊 Fikrni YOQISH", "🔇 Fikrni O'CHIRISH"}))
async def kb_toggle_comments(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    srv["comments_muted"] = not bool(srv.get("comments_muted"))
    if not srv["comments_muted"]:
        srv["mute_until"] = 0
        srv["mute_reason"] = ""
        srv["muted_users"] = []
        for c in srv.get("comments", []):
            c["reports"] = []
    save_db(db)
    await message.answer("Holat yangilandi ✅", reply_markup=server_settings_kb(srv, message.from_user.id))


@dp.message(F.text == "🧹 Fikrni tozalash (restart)")
async def kb_owner_restart_comments(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    srv["comments"] = []
    srv["muted_users"] = []
    srv["comments_muted"] = False
    srv["mute_until"] = 0
    srv["mute_reason"] = ""
    save_db(db)
    await message.answer("🧹 Server fikrlari tozalandi!", reply_markup=server_settings_kb(srv, message.from_user.id))


@dp.message(F.text == "🔓 Mute userni ochish")
async def kb_unmute_user_menu(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    muted_ids = srv.get("muted_users", [])
    if not muted_ids:
        await message.answer("Mute user yo'q.", reply_markup=server_settings_kb(srv, message.from_user.id))
        return
    label_map = {db["users"].get(str(uid), {}).get("username", str(uid)): uid for uid in muted_ids}
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(unmute_map=label_map)
    await state.set_state(NavForm.unmute_user_pick)
    await message.answer("Userni tanlang:", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(NavForm.unmute_user_pick)
async def kb_unmute_user_do(message: Message, state: FSMContext) -> None:
    uid = (await state.get_data()).get("unmute_map", {}).get(message.text.strip())
    db, srv = await get_active_server(message, state)
    if srv and can_manage_server(srv, message.from_user.id) and uid is not None:
        srv["muted_users"] = [x for x in srv.get("muted_users", []) if x != uid]
        save_db(db)
    await state.set_state(None)
    if srv:
        await message.answer("Unmute qilindi ✅", reply_markup=server_settings_kb(srv, message.from_user.id))


@dp.message(F.text == "♻️ Reportni olib tashlash")
async def kb_unreport_menu(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    rep_map = {f"🚩 {c['user']} {r.get('by_user', 'user')}": (c["id"], r["id"]) for c in srv.get("comments", []) for r in c.get("reports", [])}
    if not rep_map:
        await message.answer("Report yo'q.", reply_markup=server_settings_kb(srv, message.from_user.id))
        return
    rows = [[KeyboardButton(text=l)] for l in rep_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(unreport_map=rep_map)
    await state.set_state(NavForm.unreport_pick)
    await message.answer("Reportni tanlang:", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(NavForm.unreport_pick)
async def kb_unreport_do(message: Message, state: FSMContext) -> None:
    pair = (await state.get_data()).get("unreport_map", {}).get(message.text.strip())
    db, srv = await get_active_server(message, state)
    if srv and can_manage_server(srv, message.from_user.id) and pair:
        cid, rid = pair
        c = next((x for x in srv.get("comments", []) if x.get("id") == cid), None)
        if c:
            c["reports"] = [r for r in c.get("reports", []) if r.get("id") != rid]
        save_db(db)
    await state.set_state(None)
    if srv:
        await message.answer("Report olib tashlandi ✅", reply_markup=server_settings_kb(srv, message.from_user.id))


@dp.message(F.text == "🛡 Tavsiya almashtirish")
async def kb_toggle_rec(message: Message, state: FSMContext) -> None:
    if not is_admin(message.from_user.id):
        return
    db, srv = await get_active_server(message, state)
    if not srv:
        return
    srv["is_recommended"] = not bool(srv.get("is_recommended"))
    save_db(db)
    await message.answer(f"Tavsiya: <b>{'YOQILDI' if srv['is_recommended'] else 'OCHIRILDI'}</b>", parse_mode="HTML", reply_markup=server_card_kb(srv, message.from_user.id))


@dp.message(F.text == "✏️ Tahrirlash")
async def kb_edit_menu(message: Message, state: FSMContext) -> None:
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        return
    await state.set_state(NavForm.edit_field_pick)
    await message.answer(f"✏️ <b>{srv['name']}</b> — maydonni tanlang:", parse_mode="HTML", reply_markup=edit_fields_kb(srv))


@dp.message(NavForm.edit_field_pick)
async def kb_edit_field_pick(message: Message, state: FSMContext) -> None:
    txt = message.text.strip()
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        await state.clear()
        return
    matched = next((f for f, lbl in EDITABLE_FIELDS.items() if txt.startswith(f"{lbl}:")), None)
    if not matched:
        await message.answer("Maydon tugmasini bosing.", reply_markup=edit_fields_kb(srv))
        return
    await state.update_data(edit_field=matched)
    await state.set_state(EditServerForm.value)
    kb = yes_no_kb() if matched in {"datapack", "cracked", "anti_afk"} else (
        platform_kb() if matched == "platform" else (
            server_type_kb() if matched == "server_type" else (
                status_choice_kb() if matched == "declared_status" else skip_back_kb()
            )
        )
    )
    await message.answer(f"✏️ <b>{EDITABLE_FIELDS[matched]}</b>\nHozirgi: <code>{get_field_current_value(srv, matched)}</code>", parse_mode="HTML", reply_markup=kb)


@dp.message(EditServerForm.value)
async def kb_edit_save(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    db, srv = await get_active_server(message, state)
    if not srv or not can_manage_server(srv, message.from_user.id):
        await state.clear()
        return
    field = data["edit_field"]
    if not set_field_value(srv, message, field):
        await message.answer("Noto'g'ri qiymat.", reply_markup=skip_back_kb())
        return
    save_db(db)
    await state.set_state(None)
    await message.answer("✅ Yangilandi!", reply_markup=server_card_kb(srv, message.from_user.id))


# ---------------- SEARCH ----------------

@dp.message(F.text == "🔍 Qidiruv")
async def search_open(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Kategoriya:", reply_markup=search_kb())


async def show_search_list(message: Message, state: FSMContext, title: str, matches: List[Dict[str, Any]], db: Dict[str, Any]) -> None:
    if not matches:
        await message.answer("Server topilmadi.", reply_markup=search_kb())
        return
    sliced = matches[:20]
    labels = await asyncio.gather(*(build_server_button_label(s, db, prefix=f"{i}.") for i, s in enumerate(sliced, start=1)))
    lines = [f"🔍 <b>{title}</b> — {len(matches)} ta\n"]
    label_map: Dict[str, str] = {}
    for s, lbl in zip(sliced, labels):
        lines.append(f"{lbl} — ❤️ {len(s.get('likes', []))} | v{s['version']}")
        label_map[lbl] = s["id"]
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(pick_map=label_map)
    await state.set_state(NavForm.server_list_pick)
    await message.answer("\n".join(lines), parse_mode="HTML", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))


@dp.message(F.text == "🌐 IP / Nomi / Versiya")
async def search_text_start(message: Message, state: FSMContext):
    await state.set_state(SearchTextForm.query)
    await message.answer("IP, nom yoki versiya:", reply_markup=back_kb())


@dp.message(SearchTextForm.query)
async def search_text_run(message: Message, state: FSMContext):
    q = message.text.strip().lower()
    db = load_db()
    matches = [s for s in db["servers"] if q in s["name"].lower() or q in s["ip"].lower() or q in s["version"].lower()]
    await show_search_list(message, state, f"Qidiruv: {q}", matches, db)


@dp.message(F.text == "🏷 Janr bo'yicha")
async def search_genre_open(message: Message, state: FSMContext):
    await state.set_state(NavForm.search_genre_pick)
    await message.answer("Janr:", reply_markup=genre_kb())


@dp.message(NavForm.search_genre_pick)
async def search_genre_run(message: Message, state: FSMContext):
    mapping = {
        "🌲 Oddiy Survival": "survival", "🏡 SMP": "smp", "⚔️ Anarchy": "anarchy",
        "📦 BoxPvP": "boxpvp", "☁️ SkyPvP": "skypvp", "🛏 BedWars": "bedwars",
        "🏝 SkyBlock": "skyblock", "❤️ Lifesteal": "lifesteal", "🛡 RPG": "rpg",
        "⚙️ Modli": "modded", "🎯 Battle Royale": "battle_royale", "🎪 Events": "events",
        "🤺 Duels": "duels", "🎮 Mini-Game": "minigame", "🗡 KitPvP": "kitpvp",
    }
    g = mapping.get(message.text.strip())
    if not g:
        return
    db = load_db()
    matches = [s for s in db["servers"] if g in s.get("genres", [])]
    await show_search_list(message, state, GENRE_LABELS[g], matches, db)


@dp.message(F.text.in_({"🛡 Tavsiya etilgan", "❤️ Top Like", "🟢 Online serverlar", "🔴 Offline serverlar"}))
async def search_quick(message: Message, state: FSMContext):
    db = load_db()
    servers = db["servers"]
    t = message.text
    if t == "🛡 Tavsiya etilgan":
        matches = [s for s in servers if s.get("is_recommended")]
    elif t == "❤️ Top Like":
        matches = sorted(servers, key=lambda s: len(s.get("likes", [])), reverse=True)
    else:
        want = t.startswith("🟢")
        statuses = await asyncio.gather(*(fetch_mc_status(s["ip"]) for s in servers))
        matches = [s for s, st in zip(servers, statuses) if st["online"] == want]
    await show_search_list(message, state, t, matches, db)


# ---------------- PREMIUM & GOLD BONUS ----------------

@dp.message(F.text == "💎 Premium olish")
async def prem_start(message: Message, state: FSMContext):
    await state.clear()
    kb = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="🪙 Coin Premium"), KeyboardButton(text="💠 Gem Premium")],
            [KeyboardButton(text=BACK_BTN)],
        ],
        resize_keyboard=True,
    )
    await message.answer(f"{PREMIUM_INFO_TEXT}\n\nTarifni tanlang (31 kunlik, akkauntga beriladi):", parse_mode="HTML", reply_markup=kb)


@dp.message(F.text.in_({"🪙 Coin Premium", "💠 Gem Premium"}))
async def prem_show_payment(message: Message, state: FSMContext):
    if is_receipt_blocked(message.from_user.id):
        await message.answer("Chek yuborish vaqtincha bloklangan.")
        return
    tier = "gem" if "Gem" in message.text else "coin"
    narx = GEM_PREMIUM_PRICE if tier == "gem" else COIN_PREMIUM_PRICE
    bonus_g = int(PREMIUM_GOLD_BONUS.get(tier, 0))
    await state.update_data(tier=tier, price=narx)
    await state.set_state(PremiumBuyForm.proof_photo)
    await message.answer(
        f"💳 <b>{message.text}</b> — <b>{narx}</b> (31 kun, +{bonus_g} Gold bonus)\n"
        f"Karta: <code>{PAYMENT_CARD}</code>\n"
        f"Click: {PAYMENT_CLICK_LINK}\n"
        f"Payme: {PAYMENT_PAYME_LINK}\n\n"
        f"To'lov cheki rasmini yuboring:",
        parse_mode="HTML",
        reply_markup=back_kb(),
    )


@dp.message(PremiumBuyForm.proof_photo)
async def prem_proof(message: Message, state: FSMContext):
    if not message.photo:
        await message.answer("Rasm yuboring yoki ⬅️ Ortga bosing.", reply_markup=back_kb())
        return
    data = await state.get_data()
    await state.clear()
    oid = str(uuid.uuid4())[:8]
    tier = data.get("tier", "coin")
    narx = data.get("price") or (GEM_PREMIUM_PRICE if tier == "gem" else COIN_PREMIUM_PRICE)
    uname = user_label(message.from_user)
    db = load_db()
    db["premium_orders"][oid] = {"id": oid, "user_id": message.from_user.id, "username": uname, "tier": tier, "price": narx, "status": "pending"}
    save_db(db)
    if ADMIN_ID:
        cap = (
            f"💎 <b>Yangi Chek #{oid}</b>\n"
            f"Akkaunt: <b>{uname}</b>\n"
            f"Tarif: <b>{'💠 Gem Premium' if tier == 'gem' else '🪙 Coin Premium'}</b>\n"
            f"Narx: <b>{narx}</b> (31 kun)"
        )
        try:
            await bot.send_photo(ADMIN_ID, message.photo[-1].file_id, caption=cap, parse_mode="HTML", reply_markup=premium_order_kb(oid, message.from_user.id))
        except Exception:
            pass
    await message.answer("Chek yuborildi ✅", reply_markup=main_menu(message.from_user.id))


@dp.callback_query(F.data.startswith("prem_ok:"))
async def prem_ok(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    oid = c.data.split(":", 1)[1]
    db = load_db()
    order = db["premium_orders"].get(oid)
    if not order or order.get("status") != "pending":
        return
    tier = order.get("tier", "coin")
    bonus_g = int(PREMIUM_GOLD_BONUS.get(tier, 0))
    rec = get_user_record(db, order["user_id"], "", "")
    rec["premium_tier"] = tier
    rec["premium_until"] = int(time.time()) + PREMIUM_DURATION_SECONDS
    rec["gold"] = int(rec.get("gold", 0)) + bonus_g
    order["status"] = "approved"
    save_db(db)
    try:
        await bot.send_message(order["user_id"], f"✅ {tier.upper()} Premium 31 kunga yoqildi! Bonus: <b>+{bonus_g} Gold</b>", parse_mode="HTML")
    except Exception:
        pass
    await c.answer("Tasdiqlandi!", show_alert=True)


@dp.callback_query(F.data.startswith("prem_no:"))
async def prem_no(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    oid = c.data.split(":", 1)[1]
    db = load_db()
    order = db["premium_orders"].get(oid)
    if not order:
        return
    order["status"] = "rejected"
    save_db(db)
    await c.answer("Rad etildi.", show_alert=True)


@dp.callback_query(F.data.startswith("prem_blk:"))
async def prem_blk(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    _, uid_str, oid = c.data.split(":", 2)
    db = load_db()
    db["receipt_blocked_users"][uid_str] = {"ts": int(time.time())}
    if oid in db["premium_orders"]:
        db["premium_orders"][oid]["status"] = "blocked"
    save_db(db)
    await c.answer("Chek bo'yicha bloklandi 🚫", show_alert=True)


# ---------------- SUBMIT APPLICATION ----------------

@dp.message(F.text == "➕ Ariza topshirish")
async def submit_start(message: Message, state: FSMContext):
    register_user(message)
    if is_blocked(message.from_user.id):
        await message.answer(f"Siz {BLOCK_DURATION_LABEL}ga bloklangansiz.")
        return
    db = load_db()
    uid = message.from_user.id
    if not is_admin(uid) and count_user_servers(db, uid) >= get_user_server_limit(db, uid):
        await message.answer(limit_exceeded_text(db, uid), parse_mode="HTML", reply_markup=main_menu(uid))
        return
    await state.clear()
    await state.set_state(SubmitForm.name)
    await message.answer("1/21. Server nomi:", reply_markup=back_kb())


@dp.message(SubmitForm.name)
async def s_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip()); await state.set_state(SubmitForm.version); await m.answer("2/21. Versiya:", reply_markup=back_kb())

@dp.message(SubmitForm.version)
async def s_ver(m: Message, state: FSMContext):
    v = m.text.strip()
    if not is_valid_version(v):
        await m.answer("Noto'g'ri format.", reply_markup=back_kb()); return
    await state.update_data(version=v); await state.set_state(SubmitForm.platform); await m.answer("3/21. Platforma:", reply_markup=platform_kb())

@dp.message(SubmitForm.platform)
async def s_plat(m: Message, state: FSMContext):
    if m.text.strip() not in {"Java", "Bedrock", "Java+Bedrock"}:
        await m.answer("Tugmani tanlang!", reply_markup=platform_kb()); return
    await state.update_data(platform=m.text.strip()); await state.set_state(SubmitForm.cracked); await m.answer("4/21. Cracked / Tel?", reply_markup=yes_no_kb())

@dp.message(SubmitForm.cracked)
async def s_crk(m: Message, state: FSMContext):
    if m.text.strip() not in {"Ha", "Yo'q"}:
        await m.answer("Ha yoki Yo'q!", reply_markup=yes_no_kb()); return
    await state.update_data(cracked=m.text.strip()); await state.set_state(SubmitForm.ip); await m.answer("5/21. Server IP:", reply_markup=back_kb())

@dp.message(SubmitForm.ip)
async def s_ip(m: Message, state: FSMContext):
    ip = m.text.strip()
    if not is_valid_ip(ip):
        await m.answer("Noto'g'ri IP.", reply_markup=back_kb()); return
    await state.update_data(ip=ip); await state.set_state(SubmitForm.ping_uz); await m.answer("6/21. Ping UZ (masalan: 100-200ms):", reply_markup=back_kb())

@dp.message(SubmitForm.ping_uz)
async def s_ping(m: Message, state: FSMContext):
    p = m.text.strip()
    if not is_valid_ping_uz(p):
        await m.answer("Masalan: 100-200ms yoki 45ms", reply_markup=back_kb()); return
    await state.update_data(ping_uz=p); await state.set_state(SubmitForm.status); await m.answer("7/21. Status:", reply_markup=status_choice_kb())

@dp.message(SubmitForm.status)
async def s_status(m: Message, state: FSMContext):
    if m.text.strip() not in {"Online", "Offline"}:
        await m.answer("Online/Offline!", reply_markup=status_choice_kb()); return
    await state.update_data(declared_status=m.text.strip()); await state.set_state(SubmitForm.datapack); await m.answer("8/21. Datapack?", reply_markup=yes_no_kb())

@dp.message(SubmitForm.datapack)
async def s_datapack(m: Message, state: FSMContext):
    if m.text.strip() not in {"Ha", "Yo'q"}:
        await m.answer("Ha yoki Yo'q!", reply_markup=yes_no_kb()); return
    await state.update_data(datapack=m.text.strip()); await state.set_state(SubmitForm.bot_link); await m.answer("9/21. Telegram bot (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.bot_link)
async def s_bot(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_tg_link(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    await state.update_data(bot_link=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.socials); await m.answer("10/21. Rasmiy TG kanal (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.socials)
async def s_soc(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_tg_link(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    await state.update_data(socials=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.description); await m.answer("11/21. Tavsif:", reply_markup=back_kb())

@dp.message(SubmitForm.description)
async def s_desc(m: Message, state: FSMContext):
    d = m.text.strip()
    if not is_valid_description(d):
        await m.answer("Tavsif mos emas.", reply_markup=back_kb()); return
    await state.update_data(description=d); await state.set_state(SubmitForm.banner); await m.answer("12/21. Banner (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.banner)
async def s_ban(m: Message, state: FSMContext):
    fid = m.photo[-1].file_id if m.photo else (None if (m.text or "").strip().lower() in {"skip", SKIP_BTN.lower()} else "ERR")
    if fid == "ERR":
        await m.answer("Rasm yoki Skip!", reply_markup=skip_back_kb()); return
    await state.update_data(banner_file_id=fid); await state.set_state(SubmitForm.server_type); await m.answer("13/21. Server turi:", reply_markup=server_type_kb())

@dp.message(SubmitForm.server_type)
async def s_type(m: Message, state: FSMContext):
    st = m.text.strip()
    if st not in {"Modli", "Pluginli", "Oddiy Survival"}:
        await m.answer("Tugmani tanlang!", reply_markup=server_type_kb()); return
    await state.update_data(server_type=st)
    if st == "Modli":
        await state.set_state(SubmitForm.mods_info); await m.answer("14/21. Modlar (yoki Skip):", reply_markup=skip_back_kb())
    else:
        await state.update_data(mods_info=None); await state.set_state(SubmitForm.genres); await m.answer("14/21. Janrlar:", reply_markup=back_kb())

@dp.message(SubmitForm.mods_info)
async def s_mods(m: Message, state: FSMContext):
    t = m.text.strip()
    await state.update_data(mods_info=None if t.lower() in {"skip", SKIP_BTN.lower()} else t, genres=["modded"]); await state.set_state(SubmitForm.anti_afk); await m.answer("15/21. Anti-AFK?", reply_markup=yes_no_kb())

@dp.message(SubmitForm.genres)
async def s_gen(m: Message, state: FSMContext):
    raw = [x.strip().lower() for x in m.text.split(",") if x.strip()]
    await state.update_data(genres=[x for x in raw if x in GENRES] or ["other"]); await state.set_state(SubmitForm.anti_afk); await m.answer("15/21. Anti-AFK?", reply_markup=yes_no_kb())

@dp.message(SubmitForm.anti_afk)
async def s_afk(m: Message, state: FSMContext):
    if m.text.strip() not in {"Ha", "Yo'q"}:
        await m.answer("Ha yoki Yo'q!", reply_markup=yes_no_kb()); return
    await state.update_data(anti_afk=m.text.strip()); await state.set_state(SubmitForm.afk_bot_name); await m.answer("16/21. AFK bot (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.afk_bot_name)
async def s_afkb(m: Message, state: FSMContext):
    t = m.text.strip(); await state.update_data(afk_bot_name=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.rules); await m.answer("17/21. Qoidalar (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.rules)
async def s_rul(m: Message, state: FSMContext):
    t = m.text.strip(); await state.update_data(rules=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.prem_tg_bot); await m.answer("18/21. [Premium] TG bot (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.prem_tg_bot)
async def s_ptg(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_url(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    await state.update_data(prem_tg_bot=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.prem_insta); await m.answer("19/21. [Premium] Instagram (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.prem_insta)
async def s_pins(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_url(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    await state.update_data(prem_insta=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.prem_website); await m.answer("20/21. [Premium] Website (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.prem_website)
async def s_pweb(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_url(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    await state.update_data(prem_website=None if t.lower() in {"skip", SKIP_BTN.lower()} else t); await state.set_state(SubmitForm.prem_youtube); await m.answer("21/21. [Premium] YouTube (yoki Skip):", reply_markup=skip_back_kb())

@dp.message(SubmitForm.prem_youtube)
async def s_finish(m: Message, state: FSMContext):
    t = m.text.strip()
    if t.lower() not in {"skip", SKIP_BTN.lower()} and not is_valid_url(t):
        await m.answer("Noto'g'ri havola.", reply_markup=skip_back_kb()); return
    data = await state.get_data()
    await state.clear()
    req_id = str(uuid.uuid4())[:8]
    owner = m.from_user
    payload = {
        "id": req_id, "owner_id": owner.id, "owner_username": user_label(owner),
        "name": data["name"], "version": data["version"], "platform": data["platform"], "cracked": data["cracked"],
        "ip": data["ip"], "ping_uz": data.get("ping_uz"), "declared_status": data.get("declared_status", "Online"),
        "datapack": data.get("datapack", "Yo'q"), "bot_link": data.get("bot_link"), "socials": data.get("socials"),
        "description": data["description"], "banner_file_id": data.get("banner_file_id"),
        "server_type": data.get("server_type", "Pluginli"), "mods_info": data.get("mods_info"),
        "genres": data.get("genres", ["other"]), "anti_afk": data["anti_afk"], "afk_bot_name": data.get("afk_bot_name"),
        "rules": data.get("rules"),
        "premium_links": {
            "tg_bot": data.get("prem_tg_bot"), "instagram": data.get("prem_insta"),
            "website": data.get("prem_website"), "youtube": None if t.lower() in {"skip", SKIP_BTN.lower()} else t,
        },
        "is_recommended": False, "comments_muted": False, "mute_until": 0, "mute_reason": "", "muted_users": [],
        "likes": [], "reactions": {}, "reaction_actors": {}, "comments": [],
    }
    db = load_db()
    if not is_admin(owner.id) and count_user_servers(db, owner.id) >= get_user_server_limit(db, owner.id):
        await m.answer(limit_exceeded_text(db, owner.id), parse_mode="HTML", reply_markup=main_menu(owner.id))
        return
    db["pending"][req_id] = payload
    save_db(db)
    if ADMIN_ID:
        summary = f"📩 <b>Yangi Ariza</b> | {payload['owner_username']}\nNomi: <b>{payload['name']}</b>\nIP: <code>{payload['ip']}</code>"
        try:
            if payload["banner_file_id"]:
                await bot.send_photo(ADMIN_ID, payload["banner_file_id"], caption=summary, parse_mode="HTML", reply_markup=admin_pending_kb(req_id, owner.id))
            else:
                await bot.send_message(ADMIN_ID, summary, parse_mode="HTML", reply_markup=admin_pending_kb(req_id, owner.id))
        except Exception:
            pass
    await m.answer("Ariza yuborildi ✅", reply_markup=main_menu(owner.id))


# ---------------- BOT REPORT, AI, RESTART, ADMIN PANEL, DELETE ----------------

@dp.message(F.text == "🚩 Bot haqida report")
async def bot_rep_start(m: Message, state: FSMContext):
    blocked, left_h = is_report_blocked(m.from_user.id)
    if blocked:
        await m.answer(f"🚫 Siz <b>Bot haqida report</b> yuborishdan bloklangansiz ({left_h} soat qoldi).", parse_mode="HTML", reply_markup=main_menu(m.from_user.id))
        return
    await state.set_state(BotReportForm.reason)
    await m.answer("Kamchilikni yozing:", reply_markup=back_kb())

@dp.message(BotReportForm.reason)
async def bot_rep_send(m: Message, state: FSMContext):
    reason = m.text.strip()
    await state.clear()
    rid = str(uuid.uuid4())[:8]
    uname = user_label(m.from_user)
    db = load_db()
    db["bot_reports"][rid] = {"user_id": m.from_user.id, "username": uname, "reason": reason, "status": "open"}
    save_db(db)
    if ADMIN_ID:
        try:
            await bot.send_message(ADMIN_ID, f"🚩 Bot report | <b>{uname}</b>\nSabab: {reason}", parse_mode="HTML", reply_markup=bot_report_kb(rid, m.from_user.id))
        except Exception:
            pass
    await m.answer("Yuborildi ✅", reply_markup=main_menu(m.from_user.id))

@dp.callback_query(F.data.startswith("resolve_rep:"))
async def resolve_rep(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    rid = c.data.split(":", 1)[1]
    db = load_db()
    if rid in db["bot_reports"]:
        db["bot_reports"][rid]["status"] = "resolved"
        save_db(db)
    await c.answer("Hal qilindi ✅", show_alert=True)

@dp.callback_query(F.data.startswith("ignore_rep:"))
async def ignore_rep(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    rid = c.data.split(":", 1)[1]
    db = load_db()
    if rid in db["bot_reports"]:
        db["bot_reports"][rid]["status"] = "ignored"
        save_db(db)
    await c.answer("E'tiborsiz qoldirildi.", show_alert=True)

@dp.callback_query(F.data.startswith("block_rep:"))
async def block_rep(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    _, uid_str, rid = c.data.split(":", 2)
    db = load_db()
    rep = db["bot_reports"].pop(rid, None)
    uname = (rep or {}).get("username") or uid_str
    db.setdefault("report_blocked_users", {})[uid_str] = {"username": uname, "until": int(time.time()) + REPORT_BLOCK_DURATION_SECONDS}
    save_db(db)
    await c.answer(f"Report blok: {REPORT_BLOCK_DURATION_LABEL} 🚫", show_alert=True)

@dp.message(F.text == "🤖 AI Yordamchi")
async def ai_start(m: Message, state: FSMContext):
    await state.set_state(AIForm.question)
    await m.answer("Savol:", reply_markup=back_kb())

@dp.message(AIForm.question)
async def ai_ans(m: Message, state: FSMContext):
    q = m.text.strip()
    await state.clear()
    await m.answer(await ask_ai(q), parse_mode="HTML", reply_markup=main_menu(m.from_user.id))

@dp.message(Command("restart"))
@dp.message(F.text == "🧹 Restart / Tozalash")
async def cmd_restart(m: Message):
    if not is_admin(m.from_user.id):
        return
    db = load_db()
    rc, rr = perform_cleanup(db)
    save_db(db)
    await m.answer(f"🧹 Tozalandi! Fikr: <b>{rc}</b>, Report: <b>{rr}</b>.", parse_mode="HTML", reply_markup=admin_panel_kb())

@dp.message(F.text == "👑 Admin panel")
async def admin_panel(m: Message, state: FSMContext):
    await state.clear()
    if not is_admin(m.from_user.id):
        return
    db = load_db()
    await m.answer(
        f"👑 <b>Admin panel</b>\n👥 Userlar: <b>{len(db['users'])}</b> | 🟢 Online: <b>{count_online_users(db)}</b> | 🖥 Serverlar: <b>{len(db['servers'])}</b>",
        parse_mode="HTML",
        reply_markup=admin_panel_kb(),
    )

@dp.message(F.text == "💎 Premiumni yoqish")
async def admin_grant_premium_menu(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    db = load_db()
    users = db.get("users", {})
    if not users:
        await message.answer("Foydalanuvchilar topilmadi.", reply_markup=admin_panel_kb())
        return
    u_map = {f"{rec.get('username', uid)} ({uid})": int(uid) for uid, rec in list(users.items())[:25]}
    rows = [[KeyboardButton(text=l)] for l in u_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(grant_u_map=u_map)
    await state.set_state(NavForm.admin_grant_prem_user)
    await message.answer("Foydalanuvchini tanlang:", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))

@dp.message(NavForm.admin_grant_prem_user)
async def admin_grant_premium_pick_user(message: Message, state: FSMContext):
    uid = (await state.get_data()).get("grant_u_map", {}).get(message.text.strip())
    if uid is None:
        return
    await state.update_data(grant_uid=uid)
    await state.set_state(NavForm.admin_grant_prem_tier)
    await message.answer("Tarif:", reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="🪙 Coin Premium"), KeyboardButton(text="💠 Gem Premium")], [KeyboardButton(text=BACK_BTN)]], resize_keyboard=True))

@dp.message(NavForm.admin_grant_prem_tier)
async def admin_grant_premium_finish(message: Message, state: FSMContext):
    txt = message.text.strip()
    if txt not in {"🪙 Coin Premium", "💠 Gem Premium"}:
        return
    tier = "gem" if "Gem" in txt else "coin"
    uid = (await state.get_data()).get("grant_uid")
    await state.clear()
    db = load_db()
    rec = get_user_record(db, uid, "", "")
    rec["premium_tier"] = tier
    rec["premium_until"] = int(time.time()) + PREMIUM_DURATION_SECONDS
    save_db(db)
    await message.answer(f"✅ {txt} yoqildi.", reply_markup=admin_panel_kb())

@dp.message(F.text == "❌ Premiumni o'chirish")
async def admin_remove_premium_menu(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    db = load_db()
    prem_users = [(uid_str, rec) for uid_str, rec in db.get("users", {}).items() if get_active_user_premium(db, int(uid_str))]
    if not prem_users:
        await message.answer("Faol premium yo'q.", reply_markup=admin_panel_kb())
        return
    p_map = {f"{rec.get('username', uid_str)} ({rec.get('premium_tier')})": int(uid_str) for uid_str, rec in prem_users[:25]}
    rows = [[KeyboardButton(text=l)] for l in p_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(p_map=p_map)
    await state.set_state(NavForm.admin_rev_prem_pick)
    await message.answer("Kimdan olamiz?", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))

@dp.message(NavForm.admin_rev_prem_pick)
async def admin_remove_premium_do(message: Message, state: FSMContext):
    uid = (await state.get_data()).get("p_map", {}).get(message.text.strip())
    await state.clear()
    if uid is not None:
        db = load_db()
        clear_user_premium(db, uid)
        save_db(db)
    await message.answer("✅ Premium o'chirildi.", reply_markup=admin_panel_kb())

@dp.message(F.text == "🚫 Bloklangan userlar")
async def admin_blocked(m: Message, state: FSMContext):
    if not is_admin(m.from_user.id):
        return
    db = load_db()
    b_map = {f"[Umumiy] {info.get('username', uid)}": ("blocked_users", uid) for uid, info in db.get("blocked_users", {}).items()}
    b_map.update({f"[Report] {info.get('username', uid)}": ("report_blocked_users", uid) for uid, info in db.get("report_blocked_users", {}).items()})
    if not b_map:
        await m.answer("Yo'q.", reply_markup=admin_panel_kb())
        return
    rows = [[KeyboardButton(text=f"🔓 {l}")] for l in b_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(b_map=b_map)
    await state.set_state(NavForm.admin_blocked_pick)
    await m.answer("Bloklanganlar:", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))

@dp.message(NavForm.admin_blocked_pick)
async def admin_unmute_pick(m: Message, state: FSMContext):
    key = m.text.strip().removeprefix("🔓 ").strip()
    pair = (await state.get_data()).get("b_map", {}).get(key)
    if pair:
        bucket, uid = pair
        db = load_db()
        db.get(bucket, {}).pop(uid, None)
        save_db(db)
        await state.clear()
        await m.answer(f"🔓 {key} ochildi.", reply_markup=admin_panel_kb())

@dp.message(F.text == "🔓 Hammasini unmute")
async def admin_unmute_all(m: Message):
    if not is_admin(m.from_user.id):
        return
    db = load_db()
    db["blocked_users"].clear()
    db["report_blocked_users"].clear()
    save_db(db)
    await m.answer("🔓 Barcha bloklar ochildi.", reply_markup=admin_panel_kb())

@dp.callback_query(F.data.startswith("approve:"))
async def approve_req(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    rid = c.data.split(":", 1)[1]
    db = load_db()
    item = db["pending"].get(rid)
    if not item:
        return
    owner_id = int(item.get("owner_id", 0))
    approved_count = sum(1 for s in db["servers"] if s.get("owner_id") == owner_id)
    limit = get_user_server_limit(db, owner_id)
    if ENFORCE_LIMIT_ON_APPROVE and owner_id != ADMIN_ID and approved_count >= limit:
        await c.answer(f"Limit to'lgan ({approved_count}/{limit})!", show_alert=True)
        return
    db["pending"].pop(rid, None)
    db["servers"].append(item)
    save_db(db)
    await c.answer("Tasdiqlandi!", show_alert=True)

@dp.callback_query(F.data.startswith("reject:"))
async def reject_req(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    rid = c.data.split(":", 1)[1]
    db = load_db()
    db["pending"].pop(rid, None)
    save_db(db)
    await c.answer("Rad etildi.", show_alert=True)

@dp.callback_query(F.data.startswith("block:"))
async def block_pending(c: CallbackQuery):
    if not is_admin(c.from_user.id):
        return
    _, uid_str, rid = c.data.split(":", 2)
    db = load_db()
    item = db["pending"].pop(rid, None)
    uname = (item or {}).get("owner_username") or uid_str
    db["blocked_users"][uid_str] = {"username": uname, "until": int(time.time()) + BLOCK_DURATION_SECONDS}
    save_db(db)
    await c.answer("Bloklandi 🚫", show_alert=True)

@dp.message(F.text == "🗑 Serverni o'chirish")
async def del_start(m: Message, state: FSMContext):
    db = load_db()
    uid = m.from_user.id
    mine = [s for s in db["servers"] if s.get("owner_id") == uid or is_admin(uid)]
    if not mine:
        await m.answer("O'chirish uchun server yo'q.", reply_markup=main_menu(uid))
        return
    labels = await asyncio.gather(*(build_server_button_label(s, db) for s in mine[:25]))
    label_map = {lbl: s["id"] for lbl, s in zip(labels, mine[:25])}
    rows = [[KeyboardButton(text=l)] for l in label_map] + [[KeyboardButton(text=BACK_BTN)]]
    await state.update_data(del_map=label_map)
    await state.set_state(DeleteServerForm.pick)
    await m.answer("Serverni tanlang:", reply_markup=ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True))

@dp.message(DeleteServerForm.pick)
async def del_finish(m: Message, state: FSMContext):
    sid = (await state.get_data()).get("del_map", {}).get(m.text.strip())
    await state.clear()
    db = load_db()
    target = next((s for s in db["servers"] if s["id"] == sid), None)
    if not target or not can_manage_server(target, m.from_user.id):
        return
    db["servers"] = [s for s in db["servers"] if s["id"] != target["id"]]
    save_db(db)
    await m.answer(f"🗑 <b>{target['name']}</b> o'chirildi.", parse_mode="HTML", reply_markup=main_menu(m.from_user.id))

@dp.message(F.text == "📞 Admin")
async def contact_admin(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(f"Admin: {ADMIN_USERNAME}")


async def auto_cleanup_loop() -> None:
    while True:
        await asyncio.sleep(3600)
        db = load_db()
        if int(time.time()) - int(db.get("last_cleanup", 0)) >= CLEANUP_INTERVAL_SECONDS:
            perform_cleanup(db)
            save_db(db)


async def main() -> None:
    asyncio.create_task(auto_cleanup_loop())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())