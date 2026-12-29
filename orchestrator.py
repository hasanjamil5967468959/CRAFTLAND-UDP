# -*- coding: utf-8 -*-
"""
Master Orchestrator (FINAL)
  gen (100x HASAN BD guest) -> 20 Craftland matches -> auto follow to 7733108466 -> repeat
  Dashboard runs at http://localhost:3334

Requirements in same folder:
  - gen.py
  - auth_layer.py
  - main.py
  - config.py
  - craftland_tracker.py
  - dashboard_server.py
  - matchmaking_protocol.py
  - message_ids.py
  - follow_pb2.py
"""
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# ── THIRD-PARTY ───────────────────────────────────────────────────────────
try:
    import requests
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
except ImportError as e:
    print(f"[FATAL] Missing dependency: {e}")
    print("Run: pip install requests pycryptodome protobuf aiohttp httpx")
    sys.exit(1)

# ── PROJECT MODULES ───────────────────────────────────────────────────────
try:
    import gen
    import config
    import craftland_tracker as ct
    import auth_layer as al
    import dashboard_server as ds
except ImportError as e:
    print(f"[FATAL] Project module missing: {e}")
    print("Make sure gen.py, auth_layer.py, main.py, config.py, craftland_tracker.py,")
    print("dashboard_server.py, matchmaking_protocol.py, message_ids.py are in the SAME folder.")
    sys.exit(1)

# ── CONFIG ────────────────────────────────────────────────────────────────
TARGET_UID       = 7733108466
BATCH_SIZE       = 100
NAME_PREFIX      = "HASAN"
REGION           = "BD"
THREADS          = 4
MIN_MATCHES      = getattr(config, "TOTAL_MATCHES", 20)
CYCLE_PAUSE_SEC  = 60
POLL_INTERVAL    = 15
WAIT_TIMEOUT_HRS = 8.0
REMOVE_AFTER_FOLLOW = False   # True করলে follow-এর পর users.json থেকে সরিয়ে দেবে

DASHBOARD_HOST   = "0.0.0.0"
DASHBOARD_PORT   = int(os.environ.get("PORT", "3334"))

KEY = bytes([52,62,33,63,68,77,70,42,52,85,43,58,84,36,46,52])
IV  = bytes([116,114,117,49,42,101,78,33,116,73,67,46,98,125,106,126])

BD_FOLLOW_URL = "https://clientbp.ppmainecoonghj.com/Follow"

BASE_DIR     = Path(__file__).resolve().parent
DATA_DIR     = BASE_DIR / "data"
USERS_FILE   = DATA_DIR / "users.json"
FOLLOW_LOG   = DATA_DIR / "follow_log.json"
ACCOUNTS_FILE = BASE_DIR / "accounts.json"
ACCOUNTS_TXT  = BASE_DIR / "accounts.txt"

# ── LOGGING ───────────────────────────────────────────────────────────────
def _ts():
    return datetime.now().strftime("%H:%M:%S")


def log(msg: str, level: str = "INFO"):
    icons = {"INFO": "•", "OK": "✓", "WARN": "!", "ERR": "✗", "STEP": "»"}
    ic = icons.get(level, "•")
    print(f"[{_ts()}] [{level:<4}] {ic} {msg}", flush=True)


def banner(text: str):
    line = "═" * 62
    print(f"\n{line}\n  {text}\n{line}", flush=True)


# ── FS HELPERS ────────────────────────────────────────────────────────────
def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def read_users() -> dict:
    if not USERS_FILE.exists():
        return {}
    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8")) or {}
    except Exception as e:
        log(f"users.json read failed: {e}", "WARN")
        return {}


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
        try:
            data = json.loads(FOLLOW_LOG.read_text(encoding="utf-8")) or []
        except Exception:
            data = []
    data.append({
        "timestamp": datetime.now().isoformat(),
        "uid": uid,
        "target": TARGET_UID,
        **result,
    })
    tmp = str(FOLLOW_LOG) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(FOLLOW_LOG))


# ── BRIDGE: gen.py accounts -> data/users.json ────────────────────────────
def bridge_accounts_to_users(accounts: list) -> int:
    """gen.py-এর অ্যাকাউন্টগুলোকে auth_layer-এর users.json ফরম্যাটে বসায়।"""
    users = read_users()
    u = users.setdefault(al.GLOBAL_USER, {
        "slots": al.GLOBAL_SLOTS,
        "created_at": time.time(),
        "expires_at": al.GLOBAL_EXPIRES,
        "accounts": [],
        "_expired_flag": False,
    })
    existing = u.setdefault("accounts", [])
    existing_uids = set()
    for a in existing:
        if not isinstance(a, dict):
            continue
        if a.get("type") == "guest":
            existing_uids.add(str(a.get("uid", "")).strip())
        else:
            existing_uids.add(str(a.get("token", ""))[:20])

    added = 0
    for acc in accounts:
        if not isinstance(acc, dict):
            continue
        uid = str(acc.get("uid") or "").strip()
        pwd = str(acc.get("password") or "").strip()
        if not uid or not pwd or uid in existing_uids:
            continue
        entry = {
            "type": "guest",
            "uid": uid,
            "password": pwd,
            "created_at": time.time(),
            "account_id": str(acc.get("account_id") or uid),
            "auth_uid": str(acc.get("account_id") or uid),
        }
        existing.append(entry)
        existing_uids.add(uid)
        added += 1

    u["accounts"] = existing
    users[al.GLOBAL_USER] = u
    write_users(users)
    return added


def remove_accounts_from_users(uids: list) -> int:
    """follow শেষ হলে users.json থেকে সরিয়ে দেয় (পরের সাইকেলে ডুপ্লিকেট এড়াতে)।"""
    if not uids:
        return 0
    uid_set = {str(x).strip() for x in uids if str(x).strip()}
    users = read_users()
    u = users.get(al.GLOBAL_USER) or {}
    existing = u.get("accounts", [])
    remaining = []
    removed = 0
    for a in existing:
        if isinstance(a, dict) and a.get("type") == "guest" and str(a.get("uid", "")).strip() in uid_set:
            removed += 1
            continue
        remaining.append(a)
    u["accounts"] = remaining
    users[al.GLOBAL_USER] = u
    write_users(users)
    return removed


# ── FOLLOW SENDER ─────────────────────────────────────────────────────────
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
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt_token}",
        "X-Ga": "v1 1",
        "Releaseversion": "OB56",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2022.3.47f1",
    }
    try:
        body_bytes = _encrypt_follow_req(TARGET_UID)
        r = requests.post(BD_FOLLOW_URL, headers=headers, data=body_bytes, timeout=20)
    except Exception as e:
        return {"ok": False, "status": 0, "reason": f"net: {e}"}

    parsed = {}
    try:
        res = follow_pb2.CSFollowRes()
        res.ParseFromString(r.content)
        parsed = MessageToDict(res, preserving_proto_field_name=True)
    except Exception:
        parsed = {}

    fail = str(parsed.get("fail_info", "") or "")
    ok = (r.status_code == 200) and not fail
    remaining_cap = parsed.get("remaining_follow_capacity")
    reason = fail or (f"HTTP {r.status_code}" if r.status_code != 200 else "")
    return {
        "ok": ok,
        "status": r.status_code,
        "fail_info": fail,
        "reason": reason,
        "remaining_capacity": remaining_cap,
    }


def get_jwt_for_uid(uid: str) -> str:
    """auth_layer/main runtime থেকে JWT বের করে (একাধিক fallback)।"""
    uid_s = str(uid)

    cred = ds.bot_state.account_credentials.get(uid_s)
    if not cred:
        for k, v in list(ds.bot_state.account_credentials.items()):
            if not isinstance(v, dict):
                continue
            if str(v.get("account_id", "")) == uid_s or str(v.get("auth_uid", "")) == uid_s:
                cred = v
                break
    if isinstance(cred, dict):
        tok = str(cred.get("auth_token") or cred.get("token") or "").strip()
        if tok:
            return tok

    try:
        import main as m
        cached = m.cache_get(uid_s)
        if cached:
            tok = str(cached.get("token") or "").strip()
            if tok:
                return tok
    except Exception:
        pass

    acc = ds.bot_state.accounts.get(uid_s)
    if isinstance(acc, dict):
        tok = str(acc.get("auth_token") or acc.get("token") or "").strip()
        if tok:
            return tok

    return ""


async def send_follow_for_account(acc: dict) -> dict:
    uid = str(acc.get("uid") or "")
    jwt = get_jwt_for_uid(uid)
    if not jwt:
        res = {"ok": False, "status": 0, "reason": "no JWT"}
        log_follow(uid, res)
        return res
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(None, send_follow_once, jwt)
    log_follow(uid, result)
    return result


# ── WAIT FOR 20 MATCHES (PARALLEL) ────────────────────────────────────────
async def wait_until_20_matches(uid: str, timeout_hours: float) -> bool:
    tracker = ct.CraftlandProgressTracker()
    deadline = time.time() + timeout_hours * 3600
    while time.time() < deadline:
        try:
            if tracker.is_account_completed(uid, total_required=MIN_MATCHES):
                return True
        except Exception:
            pass
        await asyncio.sleep(POLL_INTERVAL)
    return False


async def wait_all_parallel(accounts: list) -> list:
    results = await asyncio.gather(
        *(wait_until_20_matches(str(a.get("uid")), WAIT_TIMEOUT_HRS) for a in accounts),
        return_exceptions=True,
    )
    completed = []
    for acc, res in zip(accounts, results):
        if res is True:
            completed.append(acc)
    return completed


# ── START WORKERS SAFELY ──────────────────────────────────────────────────
async def launch_workers():
    try:
        await al.start_user_workers(al.GLOBAL_USER)
        log("start_user_workers called", "OK")
    except Exception as e:
        log(f"start_user_workers error: {e}", "ERR")


# ── START DASHBOARD ───────────────────────────────────────────────────────
async def launch_dashboard():
    try:
        await al.start_web_dashboard(host=DASHBOARD_HOST, port=DASHBOARD_PORT)
        log(f"Dashboard started at http://localhost:{DASHBOARD_PORT}", "OK")
    except Exception as e:
        log(f"dashboard start failed: {type(e).__name__}: {e}", "WARN")


# ── MASTER LOOP ───────────────────────────────────────────────────────────
async def master_loop():
    ensure_dirs()

    # Dashboard একবারই চালু করো
    asyncio.create_task(launch_dashboard())
    await asyncio.sleep(0.5)

    cycle = 0
    while True:
        cycle += 1
        banner(f"CYCLE #{cycle} — gen {BATCH_SIZE} {NAME_PREFIX} guests ({REGION})")

        # ── STEP 1: gen.py ────────────────────────────────────────────────
        log(f"Calling gen.auto_generate_accounts(count={BATCH_SIZE}, region={REGION}, prefix={NAME_PREFIX})", "STEP")
        try:
            accounts = await gen.auto_generate_accounts(
                count=BATCH_SIZE,
                region=REGION,
                name_prefix=NAME_PREFIX,
                threads=THREADS,
            )
        except Exception as e:
            log(f"gen failed: {type(e).__name__}: {e}", "ERR")
            await asyncio.sleep(30)
            continue

        if not accounts:
            log("gen returned 0 accounts — retrying in 30s", "WARN")
            await asyncio.sleep(30)
            continue

        log(f"gen returned {len(accounts)} accounts", "OK")

        # ── STEP 2: bridge to users.json ──────────────────────────────────
        added = bridge_accounts_to_users(accounts)
        log(f"bridged {added}/{len(accounts)} accounts -> data/users.json", "OK" if added else "WARN")

        # ── STEP 3: launch workers ────────────────────────────────────────
        await launch_workers()

        # ── STEP 4: wait for 20 matches (parallel) ────────────────────────
        log(f"waiting for {len(accounts)} accounts to finish {MIN_MATCHES} matches...", "STEP")
        completed = await wait_all_parallel(accounts)
        log(f"{len(completed)}/{len(accounts)} accounts completed {MIN_MATCHES}/20", "OK" if completed else "WARN")

        # ── STEP 5: send follow ───────────────────────────────────────────
        ok_cnt = 0
        fail_cnt = 0
        for i, acc in enumerate(completed, 1):
            res = await send_follow_for_account(acc)
            tag = "OK" if res["ok"] else (res.get("reason") or "FAIL")
            log(f"[{i}/{len(completed)}] follow uid={acc['uid']} -> {tag}",
                "OK" if res["ok"] else "WARN")
            if res["ok"]:
                ok_cnt += 1
            else:
                fail_cnt += 1
            await asyncio.sleep(0.5)

        log(f"follow summary: ok={ok_cnt}, fail={fail_cnt}", "OK" if ok_cnt else "WARN")

        # ── STEP 6 (optional): remove completed from users.json ───────────
        if REMOVE_AFTER_FOLLOW and completed:
            removed = remove_accounts_from_users([str(a.get("uid")) for a in completed])
            log(f"removed {removed} completed accounts from users.json", "INFO")

        # ── STEP 7: pause before next cycle ───────────────────────────────
        log(f"cycle #{cycle} done — sleeping {CYCLE_PAUSE_SEC}s before next cycle", "INFO")
        await asyncio.sleep(CYCLE_PAUSE_SEC)


# ── ENTRY ─────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    try:
        asyncio.run(master_loop())
    except KeyboardInterrupt:
        log("stopped by user", "WARN")
    except Exception as e:
        log(f"fatal: {type(e).__name__}: {e}", "ERR")
        raise
