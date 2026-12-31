#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AUTO WORKER - Sliding Window Pool (XIRUS GEN + ZX FOLLOW PRO) - FINAL FIX
  - Uses xirus.py's ProxyManager (FIFO rotation, persistent session, 429 handling)
  - FIRST: Send follow (PARALLEL) for ALL completed 20/20 accounts
  - SECOND: Remove followed accounts from users.json (ONLY if follow succeeded)
  - THIRD: Generate new accounts via xirus.create_account (FIFO proxy rotation)
  - Retries failed follow up to MAX_FOLLOW_RETRIES times
  - Dashboard live on 0.0.0.0:$PORT (Railway ready)
"""
import asyncio
import json
import os
import sys
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Set

# -- THIRD-PARTY --
try:
    import aiohttp
    import socket
except ImportError as e:
    print(f"[FATAL] Missing dependency: {e}")
    sys.exit(1)

# -- PROJECT MODULES --
try:
    import xirus                # xirus.py (gen engine)
    import follow as flw        # follow.py (ZX FOLLOW PRO)
    import config
    import craftland_tracker as ct
    import auth_layer as al
    import dashboard_server as ds
except ImportError as e:
    print(f"[FATAL] Project module missing: {e}")
    sys.exit(1)

# -- CONFIG --
TARGET_UID        = getattr(config, "FOLLOW_TARGET_UID", 7733108466)
TARGET_POOL_SIZE  = 20
NAME_PREFIX       = "PRONEX"
REGION            = "BD"
MIN_MATCHES       = getattr(config, "TOTAL_MATCHES", 20)
POLL_INTERVAL     = 5
REMOVE_AFTER_FOLLOW = True

# Generation tuning
GEN_BATCH_SIZE    = 5
GEN_THREADS       = 3
MAX_GEN_RETRIES   = 3
GEN_DELAY_BETWEEN = 2

# Follow tuning
FOLLOW_PARALLEL_WORKERS = 10
FOLLOW_BATCH_DELAY      = 0.10
FOLLOW_USE_PROXY        = false     # DIRECT mode (Railway IP)
MAX_FOLLOW_RETRIES      = 3

DASHBOARD_HOST = "0.0.0.0"
DASHBOARD_PORT = int(os.environ.get("PORT", "3334"))

BASE_DIR    = Path(__file__).resolve().parent
DATA_DIR    = BASE_DIR / "data"
USERS_FILE  = DATA_DIR / "users.json"
FOLLOW_LOG  = DATA_DIR / "follow_log.json"

FOLLOW_PROXY_DIR = BASE_DIR / "follow_proxy"
FOLLOW_PROXY_DIR.mkdir(exist_ok=True)

_follow_retries: dict = {}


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
        if isinstance(a, dict) and a.get("type") == "guest":
            auid = str(a.get("uid", "")).strip()
            aaid = str(a.get("account_id", "")).strip()
            aauid = str(a.get("auth_uid", "")).strip()
            if auid in uid_set or aaid in uid_set or aauid in uid_set:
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


# -- FOLLOW (PARALLEL using follow.py) --
async def send_follow_batch_parallel(uids: list) -> dict:
    if not uids:
        return {"ok": 0, "fail": 0}

    accounts = []
    for uid in uids:
        g_uid, g_pw = get_guest_credentials(uid)
        if g_uid and g_pw:
            accounts.append({"uid": g_uid, "password": g_pw})
        else:
            log(f"no credentials in users.json for {uid}", "WARN")

    if not accounts:
        return {"ok": 0, "fail": len(uids)}

    try:
        stats = await flw.run_follow_batch(
            accounts=accounts,
            target_uid=str(TARGET_UID),
            region=REGION,
            use_proxy=FOLLOW_USE_PROXY,
            workers_n=FOLLOW_PARALLEL_WORKERS,
            delay_sec=FOLLOW_BATCH_DELAY,
            force_all=True,
            base_dir=str(FOLLOW_PROXY_DIR),
        )
        log(f"follow batch result: {stats}", "OK" if stats.get("ok", 0) > 0 else "WARN")
        return stats
    except Exception as e:
        log(f"send_follow_batch_parallel error: {type(e).__name__}: {e}", "ERR")
        return {"ok": 0, "fail": len(accounts)}


# -- DASHBOARD / WORKERS --
async def launch_dashboard():
    try:
        await al.start_web_dashboard(host=DASHBOARD_HOST, port=DASHBOARD_PORT)
        log(f"Dashboard started at http://{DASHBOARD_HOST}:{DASHBOARD_PORT}", "OK")
    except Exception as e:
        log(f"dashboard start failed: {type(e).__name__}: {e}", "ERR")


async def launch_workers():
    try:
        await al.start_user_workers(al.GLOBAL_USER)
    except Exception as e:
        log(f"start_user_workers error: {e}", "ERR")


# -- XIRUS-BASED GEN --
def _xirus_scan_proxies_safe():
    all_proxies = xirus.load_all_proxies()
    if not all_proxies:
        log("xirus: no proxies found!", "ERR")
        return []
    log(f"xirus: scanning {len(all_proxies)} proxies...", "STEP")
    alive = []
    done = 0
    total = len(all_proxies)
    lock = threading.Lock()

    def _check(p):
        nonlocal done
        try:
            ms = xirus._test_double_ms(p)
        except Exception:
            ms = None
        with lock:
            done += 1
            if ms is not None:
                alive.append((ms, p))
            if done % 10 == 0 or done == total:
                log(f"xirus scan: {done}/{total} | alive: {len(alive)}", "INFO")
        return ms

    with ThreadPoolExecutor(max_workers=30) as pool:
        futs = {pool.submit(_check, p): p for p in all_proxies}
        for fut in as_completed(futs):
            try:
                fut.result()
            except Exception:
                pass

    alive.sort(key=lambda x: x[0])
    alive_proxies = [p for _, p in alive]
    log(f"xirus: {len(alive_proxies)} alive proxies (sorted by latency)", "OK")
    return alive_proxies


def _xirus_generate_sync(count: int, region: str, threads: int) -> list:
    results = []
    results_lock = threading.Lock()
    stop_evt = threading.Event()

    if xirus.PX_MGR.size() == 0:
        alive = _xirus_scan_proxies_safe()
        if not alive:
            log("xirus: no alive proxies!", "ERR")
            return []
        xirus.PX_MGR.set_pool(alive)

    xirus.PX_MGR.reset_for_run()
    workers = max(1, min(int(threads or 3), 40, max(count, 1), xirus.PX_MGR.size()))

    def worker(idx):
        while not stop_evt.is_set():
            with results_lock:
                if len(results) >= count:
                    stop_evt.set()
                    return
            proxy, sess = xirus.PX_MGR.acquire(wait_timeout=0.5)
            if not proxy:
                time.sleep(0.2)
                continue
            xirus._TLS.fixed_proxy = proxy
            xirus._TLS.fixed_session = sess
            try:
                acc = xirus.create_account(region=region)
                with results_lock:
                    if len(results) < count:
                        results.append(acc)
                xirus.PX_MGR.release_success(proxy)
                nick = xirus.ascii_nick(acc.get("nickname", ""))[:14]
                log(f"xirus ✓ {acc['uid']} {nick} (via={proxy.split('@')[-1]})", "OK")
            except xirus.RateLimitError:
                xirus.PX_MGR.release_429(proxy)
                log(f"xirus 429 ({proxy.split('@')[-1]}) -> 30s rest", "WARN")
            except xirus.ForbiddenProxyError:
                xirus.PX_MGR.release_cooldown(proxy, xirus.FORBIDDEN_WAIT, "forbidden")
                log(f"xirus forbidden ({proxy.split('@')[-1]}) -> 5m cool", "WARN")
            except (xirus.ProxyTunnelError, Exception) as e:
                xirus.PX_MGR.release_net_error(proxy)
                log(f"xirus fail ({proxy.split('@')[-1]}): {str(e)[:60]}", "WARN")
            finally:
                xirus._TLS.fixed_proxy = None
                xirus._TLS.fixed_session = None

    tlist = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(workers)]
    for t in tlist:
        t.start()
    for t in tlist:
        t.join()

    try:
        xirus.BIO_POOL.drain(timeout=2.0)
    except Exception:
        pass
    try:
        xirus.PX_MGR.close_all()
    except Exception:
        pass
    return results


async def gen_batch(count_needed: int) -> int:
    if count_needed <= 0:
        return 0
    batch_size = min(count_needed, GEN_BATCH_SIZE)

    for attempt in range(1, MAX_GEN_RETRIES + 1):
        try:
            log(f"gen_batch: requesting {batch_size} accounts via xirus (attempt {attempt}/{MAX_GEN_RETRIES})", "STEP")
            loop = asyncio.get_running_loop()
            accounts = await loop.run_in_executor(
                None, _xirus_generate_sync,
                batch_size, REGION, GEN_THREADS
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

        log(f"gen_batch attempt {attempt} returned 0 - backing off", "WARN")
        await asyncio.sleep(12 * attempt)

    return 0


# -- COMPLETION CHECK (FIXED) --
def find_completed_accounts(tracker, guest_uids: list, followed_processed: Set[str]) -> list:
    success_aliases = set()
    try:
        for item in tracker.get_all_success_accounts():
            if isinstance(item, dict):
                for field in ("uid", "account_id", "auth_uid"):
                    val = str(item.get(field) or "").strip()
                    if val:
                        success_aliases.add(val)
    except Exception:
        pass

    completed_now = []
    for uid in guest_uids:
        if uid in followed_processed:
            continue
        done = False
        try:
            if tracker.is_account_completed(uid, total_required=MIN_MATCHES):
                done = True
            if not done:
                g_uid, _ = get_guest_credentials(uid)
                if uid in success_aliases or (g_uid and g_uid in success_aliases):
                    done = True
                else:
                    users = read_users()
                    u = users.get(al.GLOBAL_USER) or {}
                    for a in u.get("accounts", []):
                        if isinstance(a, dict) and str(a.get("uid", "")).strip() == uid:
                            aid = str(a.get("account_id", "")).strip()
                            if aid and aid in success_aliases:
                                done = True
                            break
        except Exception:
            pass
        if done:
            completed_now.append(uid)
    return completed_now


# -- POOL LOOP (FIXED) --
async def pool_loop():
    tracker = ct.CraftlandProgressTracker()
    followed_processed: Set[str] = set()

    while True:
        try:
            idle_set = al.USER_IDLE_LOGGED_OUT.get(al.GLOBAL_USER, set())
            if idle_set:
                for _uid in list(idle_set):
                    idle_set.discard(_uid)
                    log(f"recovering idle-logged-out account {_uid}", "INFO")
                await launch_workers()

            current = active_users_count()
            deficit = TARGET_POOL_SIZE - current

            users = read_users()
            u = users.get(al.GLOBAL_USER) or {}
            guest_uids = [
                str(a.get("uid", "")).strip()
                for a in u.get("accounts", [])
                if isinstance(a, dict) and a.get("type") == "guest"
            ]
            guest_uids = [x for x in guest_uids if x]

            completed_now = find_completed_accounts(tracker, guest_uids, followed_processed)

            # FIRST: FOLLOW
            if completed_now:
                log(f"* {len(completed_now)} accounts completed {MIN_MATCHES}/20 - sending follow in parallel...", "OK")
                stats = await send_follow_batch_parallel(completed_now)
                ok_count = stats.get("ok", 0)
                fail_count = stats.get("fail", 0)
                log(f"follow batch done: ok={ok_count} fail={fail_count}", "OK" if ok_count > 0 else "WARN")

                if ok_count > 0:
                    for uid in completed_now:
                        followed_processed.add(uid)
                        _follow_retries.pop(uid, None)
                    if REMOVE_AFTER_FOLLOW:
                        removed = remove_accounts_from_users(completed_now)
                        log(f"removed {removed} completed accounts from users.json", "INFO")
                    current = active_users_count()
                    deficit = TARGET_POOL_SIZE - current
                else:
                    for uid in completed_now:
                        _follow_retries[uid] = _follow_retries.get(uid, 0) + 1
                        if _follow_retries[uid] >= MAX_FOLLOW_RETRIES:
                            log(f"follow failed {MAX_FOLLOW_RETRIES}x for {uid} — skipping", "WARN")
                            followed_processed.add(uid)
                    log(f"follow failed — will retry next loop (retries: {dict(_follow_retries)})", "WARN")

            # SECOND: GEN deficit
            if deficit > 0:
                log(f"pool size {current}/{TARGET_POOL_SIZE} - need {deficit} new accounts", "STEP")
                got = await gen_batch(deficit)
                if got < deficit:
                    log(f"gen_batch partial: got {got}/{deficit}", "WARN")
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
    await launch_dashboard()
    await asyncio.sleep(0.5)
    log(f"Starting auto worker - pool={TARGET_POOL_SIZE}, follow_workers={FOLLOW_PARALLEL_WORKERS}", "STEP")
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
