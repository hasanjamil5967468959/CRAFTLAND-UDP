#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
JXE Auto Worker (FINAL) — Railway-ready
  * Sliding window: সবসময় TARGET_POOL_SIZE (50) guest সচল
  * 20/20 শেষ হলেই -> follow (fresh uid+pass login) -> remove -> নতুন gen
  * Dashboard $PORT-এ লাইভ
  * পুরনো IDLE_LOGGED_OUT অ্যাকাউন্ট রিকভারি
  * Manual mode: --manual ফ্ল্যাগ দিলে
"""
import asyncio
import base64
import getpass
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Set

# ── PROJECT PATH ─────────────────────────────────────────────────────────
_HERE = Path(__file__).resolve().parent
for _d in (_HERE, _HERE / "hasan", Path("/storage/emulated/0/Download/hasan"), Path("/app")):
    if _d.is_dir() and (_d / "main.py").is_file() and str(_d) not in sys.path:
        sys.path.insert(0, str(_d))
        break

# ── THIRD-PARTY ──────────────────────────────────────────────────────────
try:
    import requests
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import pad
    from google.protobuf.json_format import MessageToDict
    import follow_pb2
except ImportError as e:
    print(f"[FATAL] dependency missing: {e}")
    print("Run: pip install requests pycryptodome protobuf aiohttp httpx google-play-scraper protobuf-decoder")
    sys.exit(1)

# ── PROJECT MODULES ──────────────────────────────────────────────────────
try:
    import gen
    import config
    import auth_layer as al
    import dashboard_server as ds
    import craftland_tracker as ct
except ImportError as e:
    print(f"[FATAL] project module missing: {e}")
    sys.exit(1)

# ── CONFIG ───────────────────────────────────────────────────────────────
TARGET_UID         = getattr(config, "FOLLOW_TARGET_UID", 7733108466)
TARGET_POOL_SIZE   = 50
NAME_PREFIX        = "HASAN"
REGION             = "BD"
GEN_THREADS        = 2
MIN_MATCHES        = getattr(config, "TOTAL_MATCHES", 20)
POLL_INTERVAL      = 10
REMOVE_AFTER_FOLLOW = True
GEN_DELAY_BETWEEN  = 2
MAX_GEN_RETRIES    = 5
MAX_FOLLOW_RETRIES = 3

DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = int(os.environ.get("PORT", "3334"))

KEY = bytes([52,62,33,63,68,77,70,42,52,85,43,58,84,36,46,52])
IV  = bytes([116,114,117,49,42,101,78,33,116,73,67,46,98,125,106,126])

SERVER_URLS = {
    "BD":  "https://clientbp.ppmainecoonghj.com",
    "IND": "https://client.ind.freefiremobile.com",
    "SG":  "https://clientbp.ppmainecoonghj.com",
    "ID":  "https://clientbp.ppmainecoonghj.com",
    "PK":  "https://clientbp.ppmainecoonghj.com",
    "ME":  "https://clientbp.ppmainecoonghj.com",
}

DATA_DIR   = _HERE / "data"
USERS_FILE = DATA_DIR / "users.json"
FOLLOW_LOG = DATA_DIR / "follow_log.json"
ACCOUNTS_FILE = _HERE / "accounts.json"

# ── COLOURS ──────────────────────────────────────────────────────────────
R="\033[0m"; B="\033[1m"; RD="\033[91m"; GR="\033[92m"; YL="\033[93m"
BL="\033[94m"; MG="\033[95m"; CY="\033[96m"; WH="\033[97m"; DM="\033[2m"

# ── LOG ──────────────────────────────────────────────────────────────────
def _ts(): return datetime.now().strftime("%H:%M:%S")

def log(msg: str, level: str = "INFO"):
    icons = {"INFO":"•","OK":"✓","WARN":"!","ERR":"✗","STEP":"»"}
    print(f"[{_ts()}] [{level:<4}] {icons.get(level,'•')} {msg}", flush=True)
    try:
        ds.bot_state.log(msg, {"INFO":"info","OK":"success","WARN":"warning","ERR":"error","STEP":"info"}.get(level,"info"))
    except Exception:
        pass

# ── FS ───────────────────────────────────────────────────────────────────
def ensure_dirs(): DATA_DIR.mkdir(parents=True, exist_ok=True)

def read_users() -> dict:
    if not USERS_FILE.exists(): return {}
    try: return json.loads(USERS_FILE.read_text(encoding="utf-8")) or {}
    except Exception: return {}

def write_users(u: dict):
    ensure_dirs()
    tmp = str(USERS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(u, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(USERS_FILE))

def log_follow(uid: str, res: dict):
    ensure_dirs()
    data = []
    if FOLLOW_LOG.exists():
        try: data = json.loads(FOLLOW_LOG.read_text(encoding="utf-8")) or []
        except Exception: data = []
    data.append({"timestamp": datetime.now().isoformat(), "uid": uid, "target": TARGET_UID, **res})
    tmp = str(FOLLOW_LOG) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, str(FOLLOW_LOG))

# ── BRIDGE ───────────────────────────────────────────────────────────────
def bridge_accounts_to_users(accounts: list) -> int:
    users = read_users()
    u = users.setdefault(al.GLOBAL_USER, {
        "slots": al.GLOBAL_SLOTS, "created_at": time.time(),
        "expires_at": al.GLOBAL_EXPIRES, "accounts": [], "_expired_flag": False,
    })
    existing = u.setdefault("accounts", [])
    existing_uids = {str(a.get("uid","")).strip() for a in existing if isinstance(a, dict) and a.get("type")=="guest"}
    added = 0
    for acc in accounts:
        if not isinstance(acc, dict): continue
        uid = str(acc.get("uid") or "").strip()
        pwd = str(acc.get("password") or "").strip()
        if not uid or not pwd or uid in existing_uids: continue
        existing.append({
            "type": "guest", "uid": uid, "password": pwd, "created_at": time.time(),
            "account_id": str(acc.get("account_id") or uid),
            "auth_uid": str(acc.get("account_id") or uid),
        })
        existing_uids.add(uid); added += 1
    u["accounts"] = existing; users[al.GLOBAL_USER] = u
    write_users(users)
    return added

def remove_accounts_from_users(uids: list) -> int:
    if not uids: return 0
    uid_set = {str(x).strip() for x in uids if str(x).strip()}
    users = read_users(); u = users.get(al.GLOBAL_USER) or {}
    existing = u.get("accounts", []); remaining = []; removed = 0
    for a in existing:
        if isinstance(a, dict) and a.get("type")=="guest" and str(a.get("uid","")).strip() in uid_set:
            removed += 1; continue
        remaining.append(a)
    u["accounts"] = remaining; users[al.GLOBAL_USER] = u
    write_users(users)
    return removed

def active_users_count() -> int:
    users = read_users(); u = users.get(al.GLOBAL_USER) or {}
    return sum(1 for a in u.get("accounts",[]) if isinstance(a, dict) and a.get("type")=="guest")

def get_guest_credentials(uid_key: str):
    """users.json থেকে uid+password খুঁজে বের করে।"""
    users = read_users(); u = users.get(al.GLOBAL_USER) or {}
    target = str(uid_key).strip()
    for a in u.get("accounts", []):
        if not isinstance(a, dict) or a.get("type") != "guest": continue
        uid = str(a.get("uid","")).strip()
        if uid == target or str(a.get("account_id",""))==target or str(a.get("auth_uid",""))==target:
            return uid, str(a.get("password","")).strip()
    return None, None

# ── FOLLOW ───────────────────────────────────────────────────────────────
def _encrypt_follow_req(target_id: int) -> bytes:
    req = follow_pb2.CSFollowReq(); req.target_id = int(target_id)
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(req.SerializeToString(), AES.block_size))

def send_follow_once(jwt_token: str, target_uid: int, region: str = "BD") -> dict:
    headers = {
        "User-Agent": "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt_token}", "X-Ga": "v1 1",
        "Releaseversion": "OB56", "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2022.3.47f1",
    }
    url = SERVER_URLS.get(str(region).upper(), SERVER_URLS["BD"]) + "/Follow"
    try:
        r = requests.post(url, headers=headers, data=_encrypt_follow_req(target_uid), timeout=20)
    except Exception as e:
        return {"ok": False, "status": 0, "reason": f"net: {e}"}
    parsed = {}
    try:
        res = follow_pb2.CSFollowRes(); res.ParseFromString(r.content)
        parsed = MessageToDict(res, preserving_proto_field_name=True)
    except Exception: pass
    fail = str(parsed.get("fail_info","") or "")
    ok = (r.status_code==200) and not fail
    return {"ok": ok, "status": r.status_code, "fail_info": fail,
            "reason": fail or (f"HTTP {r.status_code}" if r.status_code!=200 else ""),
            "remaining_capacity": parsed.get("remaining_follow_capacity")}

def get_jwt_for_uid(uid: str) -> str:
    uid_s = str(uid)
    cred = ds.bot_state.account_credentials.get(uid_s) or {}
    if not cred:
        for k, v in list(ds.bot_state.account_credentials.items()):
            if isinstance(v, dict) and (str(v.get("account_id",""))==uid_s or str(v.get("auth_uid",""))==uid_s):
                cred = v; break
    for f in ("auth_token","token","jwt"):
        tok = str(cred.get(f) or "").strip()
        if tok: return tok
    try:
        import main as m
        for key in (uid_s, f"tok_{uid_s[:20]}"):
            c = m.cache_get(key)
            if c and c.get("token"): return str(c["token"]).strip()
    except Exception: pass
    acc = ds.bot_state.accounts.get(uid_s) or {}
    for f in ("auth_token","token","jwt"):
        tok = str(acc.get(f) or "").strip()
        if tok: return tok
    return ""

async def login_with_uid_pass(uid: str, password: str) -> str:
    """uid+pass দিয়ে fresh login করে JWT নেয়।"""
    try:
        import main as m
        ad = await m.process_account_uid_pass(uid, password)
        if not ad: return ""
        return str(ad.get("token") or ad.get("jwt_token") or ad.get("jwt") or "").strip()
    except Exception as e:
        log(f"login {uid} failed: {e}", "WARN"); return ""

def login_sync(uid: str, password: str) -> str:
    try: return asyncio.run(login_with_uid_pass(uid, password))
    except RuntimeError:
        loop = asyncio.new_event_loop()
        try: return loop.run_until_complete(login_with_uid_pass(uid, password))
        finally: loop.close()
    except Exception: return ""

async def send_follow_for_uid(uid: str) -> dict:
    """JWT না পেলে uid+pass দিয়ে fresh login করে follow পাঠায়।"""
    uid_s = str(uid)
    jwt = get_jwt_for_uid(uid_s)

    if not jwt:
        g_uid, g_pw = get_guest_credentials(uid_s)
        if g_uid and g_pw:
            log(f"  no JWT for {uid_s} — fresh login via uid={g_uid}", "INFO")
            loop = asyncio.get_running_loop()
            jwt = await loop.run_in_executor(None, login_sync, g_uid, g_pw)
            if jwt:
                log(f"  fresh login OK (len={len(jwt)})", "OK")

    if not jwt:
        res = {"ok": False, "status": 0, "reason": "no JWT / login failed"}
        log_follow(uid_s, res); return res

    loop = asyncio.get_running_loop()
    res = await loop.run_in_executor(None, send_follow_once, jwt, TARGET_UID)
    log_follow(uid_s, res)
    return res

# ── DASHBOARD / WORKERS ──────────────────────────────────────────────────
async def launch_dashboard():
    try:
        await al.start_web_dashboard(host=DASHBOARD_HOST, port=DASHBOARD_PORT)
        log(f"Dashboard started at http://localhost:{DASHBOARD_PORT}", "OK")
    except Exception as e:
        log(f"dashboard start failed: {type(e).__name__}: {e}", "WARN")

async def launch_workers():
    try:
        await al.start_user_workers(al.GLOBAL_USER)
    except Exception as e:
        log(f"start_user_workers error: {e}", "ERR")

# ── GEN ──────────────────────────────────────────────────────────────────
async def gen_one() -> bool:
    for attempt in range(1, MAX_GEN_RETRIES + 1):
        try:
            accounts = await gen.auto_generate_accounts(count=1, region=REGION, name_prefix=NAME_PREFIX, threads=1)
        except Exception as e:
            log(f"gen_one #{attempt} error: {type(e).__name__}: {e}", "WARN")
            await asyncio.sleep(5); continue
        if accounts:
            added = bridge_accounts_to_users(accounts)
            uid = accounts[0].get("uid","?")
            log(f"gen_one OK: uid={uid} name={accounts[0].get('name','?')} bridged={added}", "OK")
            await launch_workers()
            return True
        log(f"gen_one #{attempt} returned 0", "WARN")
        await asyncio.sleep(3)
    return False

# ── POOL LOOP ────────────────────────────────────────────────────────────
async def pool_loop():
    tracker = ct.CraftlandProgressTracker()
    followed_processed: Set[str] = set()
    follow_retries: dict = {}

    while True:
        try:
            # ০) idle-logged-out রিকভার
            idle_set = al.USER_IDLE_LOGGED_OUT.get(al.GLOBAL_USER, set())
            if idle_set:
                for _uid in list(idle_set):
                    idle_set.discard(_uid)
                    log(f"recovering idle-logged-out account {_uid}", "INFO")
                await launch_workers()

            # ১) pool deficit
            current = active_users_count()
            deficit = TARGET_POOL_SIZE - current

            # ২) completed অ্যাকাউন্ট খুঁজে বের করো
            users = read_users(); u = users.get(al.GLOBAL_USER) or {}
            guest_uids = [str(a.get("uid","")).strip() for a in u.get("accounts",[])
                          if isinstance(a, dict) and a.get("type")=="guest"]
            guest_uids = [x for x in guest_uids if x]

            completed_now = []
            for uid in guest_uids:
                if uid in followed_processed: continue
                done = False
                try:
                    if tracker.is_account_completed(uid, total_required=MIN_MATCHES):
                        done = True
                    if not done:
                        cred = ds.bot_state.account_credentials.get(uid) or {}
                        acc_id = str(cred.get("account_id") or "")
                        if acc_id and acc_id != uid and tracker.is_account_completed(acc_id, total_required=MIN_MATCHES):
                            done = True
                    if not done:
                        g_uid, _ = get_guest_credentials(uid)
                        if g_uid and g_uid != uid and tracker.is_account_completed(g_uid, total_required=MIN_MATCHES):
                            done = True
                except Exception: pass
                if done:
                    completed_now.append(uid)

            # ৩) follow → remove
            for uid in completed_now:
                tries = follow_retries.get(uid, 0)
                if tries >= MAX_FOLLOW_RETRIES:
                    log(f"skip {uid} follow after {tries} retries", "WARN")
                    followed_processed.add(uid); continue

                log(f"★ {uid} completed {MIN_MATCHES}/20 — sending follow...", "OK")
                res = await send_follow_for_uid(uid)
                tag = "OK" if res["ok"] else (res.get("reason") or "FAIL")
                log(f"   follow {uid} -> {tag}", "OK" if res["ok"] else "WARN")

                if res["ok"]:
                    followed_processed.add(uid)
                    if REMOVE_AFTER_FOLLOW:
                        removed = remove_accounts_from_users([uid])
                        log(f"   removed {removed} account from users.json", "INFO")
                else:
                    follow_retries[uid] = tries + 1
                    log(f"   will retry next loop ({follow_retries[uid]}/{MAX_FOLLOW_RETRIES})", "WARN")

            # ৪) gen deficit
            if deficit > 0:
                log(f"pool size {current}/{TARGET_POOL_SIZE} — need {deficit} new accounts", "STEP")
                for _ in range(deficit):
                    ok = await gen_one()
                    if not ok: log("gen_one failed — retry next loop", "WARN"); break
                    await asyncio.sleep(GEN_DELAY_BETWEEN)

            await asyncio.sleep(POLL_INTERVAL)
        except asyncio.CancelledError: break
        except Exception as e:
            log(f"pool_loop error: {type(e).__name__}: {e}", "ERR")
            await asyncio.sleep(10)

# ── MANUAL MODE (--manual) ───────────────────────────────────────────────
def p(txt, *s): print("".join(s) + str(txt) + R, flush=True)

def _ask_uid(default=TARGET_UID):
    p(f"\n  {CY}🎯 TARGET UID [{default}] › {R}")
    raw = input().strip()
    return int(raw) if raw.isdigit() else default

def manual_mode():
    print(f"\n{B}Manual mode — [1] uid+pass  [2] jwt  [3] bulk  [0] auto{R}")
    choice = input(f"{CY}Choose › {R}").strip()
    if choice == "0":
        asyncio.run(master_loop())
    elif choice == "1":
        uid = input("UID: ").strip(); pw = getpass.getpass("Password: ").strip()
        jwt = login_sync(uid, pw)
        if not jwt: print(f"{RD}Login failed{R}"); return
        target = _ask_uid()
        res = send_follow_once(jwt, target)
        print(f"{GR}OK{R}" if res["ok"] else f"{RD}FAIL: {res['reason']}{R}")
    elif choice == "2":
        jwt = getpass.getpass("JWT: ").strip()
        target = _ask_uid()
        res = send_follow_once(jwt, target)
        print(f"{GR}OK{R}" if res["ok"] else f"{RD}FAIL: {res['reason']}{R}")
    elif choice == "3":
        fname = input("File path: ").strip()
        if not os.path.isfile(fname): print("Not found"); return
        items = []
        for line in Path(fname).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"): continue
            if line.startswith("eyJ"): items.append({"token": line}); continue
            for sep in (":", "|", ",", " "):
                if sep in line:
                    u, w = line.split(sep, 1)
                    items.append({"uid": u.strip(), "password": w.strip()}); break
        target = _ask_uid()
        ok = 0
        for i, it in enumerate(items, 1):
            jwt = it.get("token") or login_sync(it.get("uid",""), it.get("password",""))
            if not jwt: print(f"[{i}/{len(items)}] {RD}login fail{R}"); continue
            res = send_follow_once(jwt, target)
            if res["ok"]: ok += 1; print(f"[{i}/{len(items)}] {GR}OK{R} {it.get('uid','tok')}")
            else: print(f"[{i}/{len(items)}] {RD}FAIL{R} {it.get('uid','tok')} → {res['reason']}")
        print(f"\nSuccess: {ok}/{len(items)}")
    else:
        print("Invalid")

# ── ENTRY ────────────────────────────────────────────────────────────────
async def master_loop():
    ensure_dirs()
    asyncio.create_task(launch_dashboard())
    await asyncio.sleep(0.5)
    log(f"Starting JXE Auto Worker — pool={TARGET_POOL_SIZE}, target_follow={TARGET_UID}", "STEP")
    await launch_workers()
    await pool_loop()

if __name__ == "__main__":
    if "--manual" in sys.argv:
        manual_mode()
    else:
        try:
            asyncio.run(master_loop())
        except KeyboardInterrupt:
            log("stopped by user", "WARN")
        except Exception as e:
            log(f"fatal: {type(e).__name__}: {e}", "ERR")
            raise