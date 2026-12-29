# -*- coding: utf-8 -*-
"""
Master Orchestrator — Sliding Window Pool (FINAL)
  * সর্বদা TARGET_POOL_SIZE (100) গেস্ট সচল থাকবে
  * একটা অ্যাকাউন্ট 20 ম্যাচ শেষ করলেই:
      ১) follow পাঠাবে
      ২) সেই অ্যাকাউন্ট users.json থেকে সরিয়ে দেবে (নতুন স্লট খালি হবে)
      ৩) সাথে সাথে নতুন ১টা HASAN BD গেস্ট জেনারেট হবে
  * Cycle-এর জন্য অপেক্ষা নেই — event-driven
"""
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Set

try:
    import requests
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
except ImportError as e:
    print(f"[FATAL] {e}\nRun: pip install requests pycryptodome protobuf aiohttp httpx google-play-scraper")
    sys.exit(1)

try:
    import gen
    import config
    import craftland_tracker as ct
    import auth_layer as al
    import dashboard_server as ds
except ImportError as e:
    print(f"[FATAL] Project module missing: {e}")
    sys.exit(1)

# ── CONFIG ────────────────────────────────────────────────────────────────
TARGET_UID        = getattr(config, "FOLLOW_TARGET_UID", 7733108466)
TARGET_POOL_SIZE  = 100           # সবসময় কতগুলো অ্যাকাউন্ট সচল থাকবে
NAME_PREFIX       = "HASAN"
REGION            = "BD"
GEN_THREADS       = 2             # gen.py-এর থ্রেড সংখ্যা (rate limit এড়াতে 2)
MIN_MATCHES       = getattr(config, "TOTAL_MATCHES", 20)
POLL_INTERVAL     = 10            # কত সেকেন্ড পর পর pool চেক
REMOVE_AFTER_FOLLOW = True        # follow শেষে users.json থেকে সরবে
GEN_REFILL_BATCH  = 1             # প্রতিবার কতটা refill করবে
MAX_GEN_RETRIES   = 5             # একটা refill-এ সর্বোচ্চ কতবার চেষ্টা

DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = int(os.environ.get("PORT", "3334"))

KEY = bytes([52,62,33,63,68,77,70,42,52,85,43,58,84,36,46,52])
IV  = bytes([116,114,117,49,42,101,78,33,116,73,67,46,98,125,106,126])
BD_FOLLOW_URL = "https://clientbp.ppmainecoonghj.com/Follow"

BASE_DIR      = Path(__file__).resolve().parent
DATA_DIR      = BASE_DIR / "data"
USERS_FILE    = DATA_DIR / "users.json"
FOLLOW_LOG    = DATA_DIR / "follow_log.json"

# ── LOGGING ───────────────────────────────────────────────────────────────
def _ts(): return datetime.now().strftime("%H:%M:%S")

def log(msg: str, level: str = "INFO"):
    icons = {"INFO": "•", "OK": "✓", "WARN": "!", "ERR": "✗", "STEP": "»"}
    print(f"[{_ts()}] [{level:<4}] {icons.get(level, '•')} {msg}", flush=True)
    # লগ dashboard_server-এ পাঠাও যাতে index.html-এ live logs দেখা যায়
    try:
        ds.bot_state.log(msg, {"INFO": "info", "OK": "success", "WARN": "warning", "ERR": "error", "STEP": "info"}.get(level, "info"))
    except Exception:
        pass

# ── FS ────────────────────────────────────────────────────────────────────
def ensure_dirs(): DATA_DIR.mkdir(parents=True, exist_ok=True)

def read_users() -> dict:
    if not USERS_FILE.exists(): return {}
    try: return json.loads(USERS_FILE.read_text(encoding="utf-8")) or {}
    except Exception: return {}

def write_users(users: dict):
    ensure_dirs()
    tmp = str(USERS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(USERS_FILE))

def log_follow(uid: str, result: dict):
    ensure_dirs()
    data = []
    if FOLLOW_LOG.exists():
        try: data = json.loads(FOLLOW_LOG.read_text(encoding="utf-8")) or []
        except Exception: data = []
    data.append({
        "timestamp": datetime.now().isoformat(),
        "uid": uid, "target": TARGET_UID, **result,
    })
    tmp = str(FOLLOW_LOG) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(FOLLOW_LOG))

# ── USER BRIDGE ───────────────────────────────────────────────────────────
def bridge_accounts_to_users(accounts: list) -> int:
    users = read_users()
    u = users.setdefault(al.GLOBAL_USER, {
        "slots": al.GLOBAL_SLOTS, "created_at": time.time(),
        "expires_at": al.GLOBAL_EXPIRES, "accounts": [], "_expired_flag": False,
    })
    existing = u.setdefault("accounts", [])
    existing_uids = {str(a.get("uid", "")).strip() for a in existing if isinstance(a, dict) and a.get("type") == "guest"}
    added = 0
    for acc in accounts:
        if not isinstance(acc, dict): continue
        uid = str(acc.get("uid") or "").strip()
        pwd = str(acc.get("password") or "").strip()
        if not uid or not pwd or uid in existing_uids: continue
        existing.append({
            "type": "guest", "uid": uid, "password": pwd,
            "created_at": time.time(),
            "account_id": str(acc.get("account_id") or uid),
            "auth_uid": str(acc.get("account_id") or uid),
        })
        existing_uids.add(uid)
        added += 1
    u["accounts"] = existing
    users[al.GLOBAL_USER] = u
    write_users(users)
    return added

def remove_accounts_from_users(uids: list) -> int:
    if not uids: return 0
    uid_set = {str(x).strip() for x in uids if str(x).strip()}
    users = read_users()
    u = users.get(al.GLOBAL_USER) or {}
    existing = u.get("accounts", [])
    remaining, removed = [], 0
    for a in existing:
        if isinstance(a, dict) and a.get("type") == "guest" and str(a.get("uid", "")).strip() in uid_set:
            removed += 1
            continue
        remaining.append(a)
    u["accounts"] = remaining
    users[al.GLOBAL_USER] = u
    write_users(users)
    return removed

def active_users_count() -> int:
    users = read_users()
    u = users.get(al.GLOBAL_USER) or {}
    return sum(1 for a in u.get("accounts", []) if isinstance(a, dict) and a.get("type") == "guest")

# ── FOLLOW ────────────────────────────────────────────────────────────────
def _encrypt_follow_req(target_id: int) -> bytes:
    import follow_pb2
    req = follow_pb2.CSFollowReq()
    req.target_id = int(target_id)
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(req.SerializeToString(), AES.block_size))

def send_follow_once(jwt_token: str) -> dict:
    import follow_pb2
    from google.protobuf.json_format import MessageToDict
    headers = {
        "User-Agent": "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt_token}", "X-Ga": "v1 1",
        "Releaseversion": "OB56", "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2022.3.47f1",
    }
    try:
        r = requests.post(BD_FOLLOW_URL, headers=headers,
                          data=_encrypt_follow_req(TARGET_UID), timeout=20)
    except Exception as e:
        return {"ok": False, "status": 0, "reason": f"net: {e}"}
    parsed = {}
    try:
        res = follow_pb2.CSFollowRes()
        res.ParseFromString(r.content)
        parsed = MessageToDict(res, preserving_proto_field_name=True)
    except Exception:
        pass
    fail = str(parsed.get("fail_info", "") or "")
    ok = (r.status_code == 200) and not fail
    return {
        "ok": ok, "status": r.status_code, "fail_info": fail,
        "reason": fail or (f"HTTP {r.status_code}" if r.status_code != 200 else ""),
        "remaining_capacity": parsed.get("remaining_follow_capacity"),
    }

def get_jwt_for_uid(uid: str) -> str:
    uid_s = str(uid)
    cred = ds.bot_state.account_credentials.get(uid_s)
    if not cred:
        for k, v in list(ds.bot_state.account_credentials.items()):
            if isinstance(v, dict) and (str(v.get("account_id", "")) == uid_s or str(v.get("auth_uid", "")) == uid_s):
                cred = v; break
    if isinstance(cred, dict):
        tok = str(cred.get("auth_token") or cred.get("token") or "").strip()
        if tok: return tok
    try:
        import main as m
        cached = m.cache_get(uid_s)
        if cached and cached.get("token"):
            return str(cached["token"]).strip()
    except Exception:
        pass
    acc = ds.bot_state.accounts.get(uid_s)
    if isinstance(acc, dict):
        tok = str(acc.get("auth_token") or acc.get("token") or "").strip()
        if tok: return tok
    return ""

async def send_follow_for_uid(uid: str) -> dict:
    jwt = get_jwt_for_uid(uid)
    if not jwt:
        res = {"ok": False, "status": 0, "reason": "no JWT"}
        log_follow(uid, res)
        return res
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, send_follow_once, jwt)
    log_follow(uid, result)
    return result

# ── DASHBOARD ─────────────────────────────────────────────────────────────
async def launch_dashboard():
    try:
        await al.start_web_dashboard(host=DASHBOARD_HOST, port=DASHBOARD_PORT)
        log(f"Dashboard started at http://localhost:{DASHBOARD_PORT}", "OK")
    except Exception as e:
        log(f"dashboard start failed: {type(e).__name__}: {e}", "WARN")

# ── WORKERS ───────────────────────────────────────────────────────────────
async def launch_workers():
    try:
        await al.start_user_workers(al.GLOBAL_USER)
    except Exception as e:
        log(f"start_user_workers error: {e}", "ERR")

# ── GEN ONE NEW ACCOUNT ───────────────────────────────────────────────────
async def gen_one() -> bool:
    """একটা নতুন HASAN BD গেস্ট জেনারেট করে users.json-এ যোগ করে workers চালু করে।"""
    for attempt in range(1, MAX_GEN_RETRIES + 1):
        try:
            accounts = await gen.auto_generate_accounts(
                count=1, region=REGION, name_prefix=NAME_PREFIX, threads=1,
            )
        except Exception as e:
            log(f"gen_one attempt {attempt} failed: {type(e).__name__}: {e}", "WARN")
            await asyncio.sleep(5)
            continue
        if accounts:
            added = bridge_accounts_to_users(accounts)
            uid = accounts[0].get("uid", "?")
            log(f"gen_one OK: uid={uid} name={accounts[0].get('name','?')} bridged={added}", "OK")
            await launch_workers()
            return True
        log(f"gen_one attempt {attempt} returned 0 accounts — retrying", "WARN")
        await asyncio.sleep(3)
    return False

# ── MAIN POOL LOOP ────────────────────────────────────────────────────────
async def pool_loop():
    """
    Sliding window:
      * pool-এ যতক্ষণ account কম থাকবে, ততক্ষণ gen হবে (প্রতি ধাপে ১টা করে)
      * যেই account 20 ম্যাচ শেষ করবে সাথে সাথে follow + remove +新しい gen
    """
    tracker = ct.CraftlandProgressTracker()
    followed_processed: Set[str] = set()   # যেগুলোর follow+poll সম্পন্ন

    while True:
        try:
            # ১) pool আকার মাপো
            current = active_users_count()
            deficit = TARGET_POOL_SIZE - current

            # ২) ২০ ম্যাচ শেষ হওয়া অ্যাকাউন্ট খুঁজে বের করো (যেগুলো এখনো follow হয়নি)
            users = read_users()
            u = users.get(al.GLOBAL_USER) or {}
            guest_uids = [str(a.get("uid", "")).strip() for a in u.get("accounts", [])
                          if isinstance(a, dict) and a.get("type") == "guest"]
            guest_uids = [x for x in guest_uids if x]

            completed_now = []
            for uid in guest_uids:
                if uid in followed_processed:
                    continue
                try:
                    if tracker.is_account_completed(uid, total_required=MIN_MATCHES):
                        completed_now.append(uid)
                except Exception:
                    pass

            # ৩) প্রতিটা completed-এর জন্য: follow → remove → new gen
            for uid in completed_now:
                log(f"★ {uid} completed {MIN_MATCHES}/20 — sending follow...", "OK")
                res = await send_follow_for_uid(uid)
                tag = "OK" if res["ok"] else (res.get("reason") or "FAIL")
                log(f"   follow {uid} -> {tag}", "OK" if res["ok"] else "WARN")
                followed_processed.add(uid)
                if REMOVE_AFTER_FOLLOW:
                    removed = remove_accounts_from_users([uid])
                    log(f"   removed {removed} account from users.json", "INFO")

            # ৪) যত deficit, তত gen (ধীরে ধীরে ১টা করে — rate limit এড়াতে)
            if deficit > 0:
                log(f"pool size {current}/{TARGET_POOL_SIZE} — need {deficit} new accounts", "STEP")
                for _ in range(deficit):
                    ok = await gen_one()
                    if not ok:
                        log("gen_one failed — will retry next loop", "WARN")
                        break
                    await asyncio.sleep(2)   # পরের gen-এর আগে একটু বিরতি

            await asyncio.sleep(POLL_INTERVAL)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log(f"pool_loop error: {type(e).__name__}: {e}", "ERR")
            await asyncio.sleep(10)

# ── ENTRY ─────────────────────────────────────────────────────────────────
async def master_loop():
    ensure_dirs()
    asyncio.create_task(launch_dashboard())
    await asyncio.sleep(0.5)
    log(f"Starting sliding window pool — target {TARGET_POOL_SIZE} accounts", "STEP")
    await launch_workers()
    await pool_loop()

if __name__ == "__main__":
    try:
        asyncio.run(master_loop())
    except KeyboardInterrupt:
        log("stopped by user", "WARN")