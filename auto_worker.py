#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AUTO WORKER - Sliding Window Pool (follow.py based, FULL FIXED)
  * Always keep TARGET_POOL_SIZE (50) guest accounts active
  * When an account completes 20 matches:
      1) Send follow using follow.py execute_craftland_follow
      2) Remove that account from users.json
      3) Auto-generate a new JAMIL BD guest account
  * Recover old IDLE_LOGGED_OUT accounts every loop
  * Dashboard live on $PORT
  * Bulk generate up to TARGET_POOL_SIZE with auto retry/backoff on 429
"""
import asyncio
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Set

# -- THIRD-PARTY --
try:
    import aiohttp
    import socket
except ImportError as e:
    print(f"[FATAL] Missing dependency: {e}")
    print("Run: pip install aiohttp aiohttp-socks pycryptodome")
    sys.exit(1)

# -- PROJECT MODULES --
try:
    import follow as flw
    import gen
    import config
    import craftland_tracker as ct
    import auth_layer as al
    import dashboard_server as ds
except ImportError as e:
    print(f"[FATAL] Project module missing: {e}")
    sys.exit(1)

# -- CONFIG --
TARGET_UID        = getattr(config, "FOLLOW_TARGET_UID", 7733108466)
TARGET_POOL_SIZE  = 50
NAME_PREFIX       = "JAMIL"
REGION            = "BD"
GEN_THREADS       = 2
MIN_MATCHES       = getattr(config, "TOTAL_MATCHES", 20)
POLL_INTERVAL     = 10
REMOVE_AFTER_FOLLOW = True
MAX_GEN_RETRIES   = 5
GEN_DELAY_BETWEEN = 2

DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = int(os.environ.get("PORT", "3334"))

BASE_DIR    = Path(__file__).resolve().parent
DATA_DIR    = BASE_DIR / "data"
USERS_FILE  = DATA_DIR / "users.json"
FOLLOW_LOG  = DATA_DIR / "follow_log.json"

# Separate proxy folder for follow.py
FOLLOW_PROXY_DIR = BASE_DIR / "follow_proxy"
FOLLOW_PROXY_DIR.mkdir(exist_ok=True)


# -- LOG --
def _ts():
    return datetime.now().strftime("%H:%M:%S")


def log(msg: str, level: str = "INFO"):
    icons = {"INFO": ".", "OK": "+", "WARN": "!", "ERR": "x", "STEP": ">"}
    print(f"[{_ts()}] [{level:<4}] {icons.get(level, '.')} {msg}", flush=True)
    try:
        ds.bot_state.log(
            msg,
            {"INFO": "info", "OK": "success", "WARN": "warning", "ERR": "error", "STEP": "info"}.get(level, "info"),
        )
    except Exception:
        pass


# -- FS --
def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    FOLLOW_PROXY_DIR.mkdir(parents=True, exist_ok=True)


def read_users() -> dict:
    if not USERS_FILE.exists():
        return {}
    try:
        return json.loads(USERS_FILE.read_text(encoding="utf-8")) or {}
    except Exception:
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


# -- USERS BRIDGE --
def bridge_accounts_to_users(accounts: list) -> int:
    users = read_users()
    u = users.setdefault(al.GLOBAL_USER, {
        "slots": al.GLOBAL_SLOTS,
        "created_at": time.time(),
        "expires_at": al.GLOBAL_EXPIRES,
        "accounts": [],
        "_expired_flag": False,
    })
    existing = u.setdefault("accounts", [])
    existing_uids = {
        str(a.get("uid", "")).strip()
        for a in existing
        if isinstance(a, dict) and a.get("type") == "guest"
    }
    added = 0
    for acc in accounts:
        if not isinstance(acc, dict):
            continue
        uid = str(acc.get("uid") or "").strip()
        pwd = str(acc.get("password") or "").strip()
        if not uid or not pwd or uid in existing_uids:
            continue
        existing.append({
            "type": "guest",
            "uid": uid,
            "password": pwd,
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
    if not uids:
        return 0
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
    return sum(
        1 for a in u.get("accounts", [])
        if isinstance(a, dict) and a.get("type") == "guest"
    )


def get_guest_credentials(uid_key: str):
    users = read_users()
    u = users.get(al.GLOBAL_USER) or {}
    target = str(uid_key).strip()
    for a in u.get("accounts", []):
        if not isinstance(a, dict) or a.get("type") != "guest":
            continue
        uid = str(a.get("uid", "")).strip()
        if uid == target or str(a.get("account_id", "")) == target or str(a.get("auth_uid", "")) == target:
            return uid, str(a.get("password", "")).strip()
    return None, None


# -- FOLLOW --
async def send_follow_for_uid(uid: str) -> dict:
    g_uid, g_pw = get_guest_credentials(uid)
    if not g_uid or not g_pw:
        res = {"ok": False, "status": 0, "reason": "no credentials in users.json"}
        log_follow(uid, res)
        return res

    cfg = json.loads(json.dumps(flw.BASE_CFG))
    flw.apply_region_profile(cfg, REGION)
    pool = flw.FollowProxyPool(str(FOLLOW_PROXY_DIR))

    conn = aiohttp.TCPConnector(
        family=socket.AF_INET,
        ssl=flw._FAST_SSL,
        limit=64,
        limit_per_host=0,
        ttl_dns_cache=300,
    )
    try:
        async with aiohttp.ClientSession(connector=conn) as session:
            acc, l_err = await flw.login_account(
                session, pool, cfg, g_uid, g_pw, use_proxy=True
            )
            if acc is None:
                res = {"ok": False, "status": 0, "reason": f"login fail: {l_err}"}
                log_follow(uid, res)
                return res

            ok_f, msg_f, px_f = await flw.execute_craftland_follow(
                session=session,
                pool=pool,
                cfg=cfg,
                acc=acc,
                raw_target=str(TARGET_UID),
                manual_creator_uid="",
                use_proxy=True,
            )
            res = {
                "ok": bool(ok_f),
                "status": 200 if ok_f else 0,
                "reason": "" if ok_f else msg_f,
                "message": msg_f,
                "proxy": flw.short_px(px_f),
            }
            log_follow(uid, res)
            return res
    except Exception as e:
        res = {"ok": False, "status": 0, "reason": f"exception: {type(e).__name__}: {e}"}
        log_follow(uid, res)
        return res


# -- DASHBOARD / WORKERS --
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


# -- GEN (bulk batch + auto retry on 429) --
async def gen_batch(count_needed: int) -> int:
    """
    Generate up to count_needed accounts in one batch.
    gen.py internally handles proxy race + direct rate-limit penalty.
    We also retry on failure with exponential backoff.
    """
    if count_needed <= 0:
        return 0

    # Generate in one go up to TARGET_POOL_SIZE; gen.py handles pacing/threads.
    batch_size = min(count_needed, TARGET_POOL_SIZE)

    for attempt in range(1, MAX_GEN_RETRIES + 1):
        try:
            log(f"gen_batch: requesting {batch_size} accounts (attempt {attempt}/{MAX_GEN_RETRIES})", "STEP")
            accounts = await gen.auto_generate_accounts(
                count=batch_size,
                region=REGION,
                name_prefix=NAME_PREFIX,
                threads=GEN_THREADS,
            )
        except Exception as e:
            log(f"gen_batch attempt {attempt} failed: {type(e).__name__}: {e}", "WARN")
            await asyncio.sleep(8 * attempt)
            continue

        got = len(accounts) if accounts else 0
        if got > 0:
            added = bridge_accounts_to_users(accounts)
            log(f"gen_batch OK: got={got} bridged={added}", "OK")
            await launch_workers()
            return got

        # 0 accounts -> likely 429 / proxy issue -> back off and retry
        log(f"gen_batch attempt {attempt} returned 0 - backing off", "WARN")
        await asyncio.sleep(10 * attempt)

    return 0


# -- POOL LOOP --
async def pool_loop():
    tracker = ct.CraftlandProgressTracker()
    followed_processed: Set[str] = set()

    while True:
        try:
            # 0) recover idle-logged-out accounts
            idle_set = al.USER_IDLE_LOGGED_OUT.get(al.GLOBAL_USER, set())
            if idle_set:
                for _uid in list(idle_set):
                    idle_set.discard(_uid)
                    log(f"recovering idle-logged-out account {_uid}", "INFO")
                await launch_workers()

            # 1) pool deficit
            current = active_users_count()
            deficit = TARGET_POOL_SIZE - current

            # 2) find completed accounts
            users = read_users()
            u = users.get(al.GLOBAL_USER) or {}
            guest_uids = [
                str(a.get("uid", "")).strip()
                for a in u.get("accounts", [])
                if isinstance(a, dict) and a.get("type") == "guest"
            ]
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

            # 3) follow -> remove
            for uid in completed_now:
                log(f"* {uid} completed {MIN_MATCHES}/20 - sending follow...", "OK")
                res = await send_follow_for_uid(uid)
                tag = "OK" if res["ok"] else (res.get("reason") or "FAIL")
                log(f"   follow {uid} -> {tag}", "OK" if res["ok"] else "WARN")
                followed_processed.add(uid)
                if REMOVE_AFTER_FOLLOW:
                    removed = remove_accounts_from_users([uid])
                    log(f"   removed {removed} account from users.json", "INFO")

            # 4) generate deficit in bulk
            if deficit > 0:
                log(f"pool size {current}/{TARGET_POOL_SIZE} - need {deficit} new accounts", "STEP")
                got = await gen_batch(deficit)
                if got < deficit:
                    log(f"gen_batch partial: got {got}/{deficit} - remaining will retry next loop", "WARN")
                await asyncio.sleep(GEN_DELAY_BETWEEN)

            await asyncio.sleep(POLL_INTERVAL)
        except asyncio.CancelledError:
            break
        except Exception as e:
            log(f"pool_loop error: {type(e).__name__}: {e}", "ERR")
            await asyncio.sleep(10)


# -- ENTRY --
async def master_loop():
    ensure_dirs()
    asyncio.create_task(launch_dashboard())
    await asyncio.sleep(0.5)
    log(f"Starting auto worker - pool={TARGET_POOL_SIZE}, target_follow={TARGET_UID}", "STEP")
    await launch_workers()
    await pool_loop()


if __name__ == "__main__":
    try:
        asyncio.run(master_loop())
    except KeyboardInterrupt:
        log("stopped by user", "WARN")
    except Exception as e:
        log(f"fatal: {type(e).__name__}: {e}", "ERR")
        raise