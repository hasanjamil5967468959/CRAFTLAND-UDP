# -*- coding: utf-8 -*-
"""
XIRUS MODZ - ULTRA FAST v7.0 SAFE HYPER-PARALLEL EDITION
- Uses 100% of Alive Proxies Fairly (Strict Exclusive FIFO + Latency-Sorted Rotation, 0 Collisions)
- Per-Proxy Persistent Keep-Alive Sessions (Reuses Warm TCP/TLS Tunnels Across Workers -> 2x-3x Faster)
- Exact 30s Rest ONLY on HTTP 429 Proxies (All Other Proxies Keep Firing Non-Stop)
- Async Background Post-Processing (Bio + NewbieChoice never block main ID generation speed)
- Smooth Micro-Staggered Launch (Eliminates Termux Socket Burst / ProxyError Storms)
- Crash-Safe Atomic JSON Writer with Auto-Backup (.bak), UID Deduplication & Auto-Repair
- 10s Smooth Multi-Combo Cinematic Intro + 2-Pass Latency-Sorted Proxy Scan & Save (working.txt)
- Smooth Neon Page-Swipe Transitions + Live Proxy Telemetry (USED / FIRE / REST30s / COOL / READY)
"""

import os, sys, re, json, math, time, uuid, hmac, signal, socket, shutil, base64, random, string, hashlib
import threading, traceback, collections, atexit, queue
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests, urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad as pkcs7_pad, unpad as pkcs7_unpad

# Raise Termux / Linux open file descriptor limit safely for 500+ parallel sockets
try:
    import resource
    _soft, _hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    _target_fd = min(_hard if _hard != resource.RLIM_INFINITY else 16384, 16384)
    if _soft < _target_fd:
        resource.setrlimit(resource.RLIMIT_NOFILE, (_target_fd, _hard))
except Exception:
    pass

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    import urllib3.util.connection as _u3
    _u3.allowed_gai_family = lambda: socket.AF_INET
except Exception:
    pass

# ==================== CONFIG FLAGS ====================
LOGS = True
PROXY_TEST_TIMEOUT = 4
INTRO_DURATION = 10.0     # 10s smooth cinematic intro + live 2-pass proxy scan & save
RL_WAIT = 30.0            # EXACT 30s rest ONLY for proxies that hit HTTP 429
NET_ERR_BASE = 5.0        # progressive cooldown on proxy tunnel drop (5s -> 10s -> 20s)
QUARANTINE_WAIT = 120.0   # 2m rest if a proxy fails 6x straight with 0 successes
FORBIDDEN_WAIT = 300.0    # 5m rest if proxy IP gets BR_GUEST_REGISTER_FORBIDDEN
REQ_TIMEOUT = (3.5, 6.5)  # crisp connect/read timeout to avoid stalled workers
LAUNCH_STAGGER = 0.002    # 2ms ramp per worker prevents socket storm on Termux

# ==================== ANSI / COLORS ====================
R = "\033[0m"
B = "\033[1m"
DIM = "\033[38;2;115;120;135m"
CYAN = "\033[38;2;0;235;255m"
BLUE = "\033[38;2;40;140;255m"
GREEN = "\033[38;2;0;255;150m"
RED = "\033[38;2;255;55;85m"
YELLOW = "\033[38;2;255;225;40m"
MAGENTA = "\033[38;2;255;0;215m"
PURPLE = "\033[38;2;175;75;255m"
ORANGE = "\033[38;2;255;140;30m"
WHITE = "\033[38;2;245;250;255m"
HIDE_CUR = "\033[?25l"
SHOW_CUR = "\033[?25h"

_ANSI = re.compile(r"\033\[[0-9;?]*[A-Za-z]")
def vlen(s): return len(_ANSI.sub("", s))
def rgb(r, g, b): return f"\033[38;2;{int(r)};{int(g)};{int(b)}m"

def term_size():
    try:
        sz = shutil.get_terminal_size((80, 24))
        return max(54, sz.columns), max(20, sz.lines)
    except Exception:
        return 80, 24

def get_box_w():
    cols, _ = term_size()
    return min(82, max(56, cols - 2))

def pad_str(s, w):
    return s + " " * max(0, w - vlen(s))

def clip_ansi(s, max_w):
    if vlen(s) <= max_w:
        return s
    plain = _ANSI.sub("", s)
    return plain[:max(0, max_w - 1)] + "~" if max_w > 1 else plain[:max_w]

def center_str(s, w):
    vl = vlen(s)
    if vl >= w:
        return clip_ansi(s, w)
    left = (w - vl) // 2
    right = w - vl - left
    return (" " * left) + s + (" " * right)

# ==================== PATHS ====================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(CURRENT_DIR, "XIRUS-MODZ")
ACC_DIR = os.path.join(ROOT, "accounts")
EQP_DIR = os.path.join(ROOT, "equipped")
PROXY_FILE = os.path.join(CURRENT_DIR, "working.txt")
EXTRA_PROXY_FILE = os.path.join(CURRENT_DIR, "proxies.txt")
UNBAN_FILE = os.path.join(ROOT, "unban.json")
XIRUS_LOG = os.path.join(CURRENT_DIR, "xirus.txt")
for _d in (ROOT, ACC_DIR, EQP_DIR):
    os.makedirs(_d, exist_ok=True)

# ==================== NON-BLOCKING BUFFERED LOG ====================
_LOG_FH = None
_LOG_LOCK = threading.Lock()

def _open_log():
    global _LOG_FH
    try:
        _LOG_FH = open(XIRUS_LOG, "a", encoding="utf-8", buffering=1)
        _LOG_FH.write(f"\n{'='*74}\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] NEW SESSION (XIRUS v7.0 ULTRA-FAST SAFE)\n{'='*74}\n")
        _LOG_FH.flush()
    except Exception as e:
        print(f"[log open fail] {e}")

def _close_log():
    global _LOG_FH
    with _LOG_LOCK:
        if _LOG_FH:
            try:
                _LOG_FH.flush()
                _LOG_FH.close()
            except Exception:
                pass
            _LOG_FH = None

def dlog(tag, msg=""):
    if not LOGS:
        return
    line = f"[{datetime.now().strftime('%H:%M:%S.%f')[:12]}] [{tag}] {msg}\n"
    with _LOG_LOCK:
        if _LOG_FH:
            try:
                _LOG_FH.write(line)
            except Exception:
                pass

def elog(tag, msg=""):
    line = f"[{datetime.now().strftime('%H:%M:%S')}] [ERR:{tag}] {msg}\n"
    with _LOG_LOCK:
        if _LOG_FH:
            try:
                _LOG_FH.write(line)
                _LOG_FH.flush()
            except Exception:
                pass

def _set_step(n): _TLS.step = n
def _get_step(): return getattr(_TLS, "step", "init")

# ==================== CUSTOM EXCEPTIONS ====================
class RateLimitError(Exception):
    pass

class ProxyTunnelError(Exception):
    pass

class ForbiddenProxyError(Exception):
    pass

# ==================== GLOBAL STATE ====================
_STATS = {
    "created": 0, "saved": 0, "failed": 0, "retries": 0, "rate_limits": 0,
    "net_errs": 0, "bio_ok": 0, "total": 0, "workers": 0,
    "proxies_alive": 0, "proxies_total": 0, "start_time": time.time(),
    "mode": "gen", "region": "IND"
}
_STATS_LOCK = threading.Lock()
_PRINT_LOCK = threading.Lock()
_LAST_ERR = "-"
_ERR_HISTORY = collections.deque(maxlen=4)
_ERR_LOCK = threading.Lock()
_RECENT = collections.deque(maxlen=5)
_RECENT_LOCK = threading.Lock()
_REDRAW_STOP = threading.Event()
_REDRAW_WAKE = threading.Event()
_TLS = threading.local()
STOP = threading.Event()

PROXY_RAW_COUNT = 0

def stats_init(total, workers, pa, pt, mode="gen", region="IND"):
    with _STATS_LOCK:
        _STATS.update({
            "created": 0, "saved": 0, "failed": 0, "retries": 0, "rate_limits": 0,
            "net_errs": 0, "bio_ok": 0, "total": total, "workers": workers,
            "proxies_alive": pa, "proxies_total": pt, "start_time": time.time(),
            "mode": mode, "region": region
        })
    global _LAST_ERR
    with _ERR_LOCK:
        _LAST_ERR = "-"
        _ERR_HISTORY.clear()
    with _RECENT_LOCK:
        _RECENT.clear()

def stats_inc(k, delta=1):
    with _STATS_LOCK:
        _STATS[k] = _STATS.get(k, 0) + delta
    _REDRAW_WAKE.set()

def set_err(msg):
    global _LAST_ERR
    ts = datetime.now().strftime("%H:%M:%S")
    clean = str(msg).replace("\n", " ").replace("\r", " ").strip()
    with _ERR_LOCK:
        _LAST_ERR = clean[:70]
        _ERR_HISTORY.append(f"{DIM}{ts}{R} {RED}{clean[:62]}{R}")
    elog("LIVE_ERR", clean)
    _REDRAW_WAKE.set()

def recent_add(line):
    with _RECENT_LOCK:
        _RECENT.append(line)
    _REDRAW_WAKE.set()

def ascii_nick(n):
    if not n:
        return ""
    m = {'ɪ':'i','ʀ':'r','ᴜ':'u','ꜱ':'s','ᴍ':'m','ᴏ':'o','ᴅ':'d','ᴢ':'z',
         '⁰':'0','¹':'1','²':'2','³':'3','⁴':'4','⁵':'5','⁶':'6','⁷':'7','⁸':'8','⁹':'9'}
    for k, v in m.items():
        n = n.replace(k, v)
    return n

# ==================== FAIR ALL-PROXY MANAGER WITH PERSISTENT KEEP-ALIVE SESSIONS ====================
def _build_proxy_session(proxy):
    s = requests.Session()
    s.verify = False
    s.trust_env = False
    s.proxies = {"http": f"http://{proxy}", "https": f"http://{proxy}"}
    # Compact persistent pool per proxy (2 sockets max) -> zero TLS re-handshake across workers
    adp = requests.adapters.HTTPAdapter(pool_connections=3, pool_maxsize=3, max_retries=0)
    s.mount("http://", adp)
    s.mount("https://", adp)
    return s

class ProxyManager:
    """
    Ultra-Fast Strict Exclusive Fair FIFO Proxy Pool:
    1. Every worker gets exclusive ownership of 1 proxy -> ZERO same-proxy collisions.
    2. After EVERY completed account, the proxy moves to the BACK of the FIFO queue ->
       100% of alive proxies are used fairly & evenly (prevents back-to-back IP 429s).
    3. Each proxy owns its own persistent Keep-Alive requests.Session -> warm TCP/TLS tunnels
       reused seamlessly by whichever worker leases that proxy next!
    4. HTTP 429 puts ONLY that specific proxy into an exact 30.0s rest; all others keep firing.
    5. Progressive safe cooldown on tunnel errors + auto-rebuild of broken sessions.
    """
    def __init__(self):
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._proxies = []
        self._ready_q = collections.deque()   # strict FIFO rotation -> every proxy gets used!
        self._state = {}
        self._used_set = set()                # tracks unique proxies actually fired in current run

    def close_all(self):
        with self._lock:
            for st in self._state.values():
                s = st.get("session")
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
                    st["session"] = None

    def set_pool(self, alive_list):
        self.close_all()
        with self._lock:
            self._proxies = list(alive_list)
            self._ready_q = collections.deque(self._proxies)
            self._state = {
                p: {
                    "in_use": False,
                    "rest_until": 0.0,
                    "reason": "ready",
                    "rl_hits": 0,
                    "ok_count": 0,
                    "err_streak": 0,
                    "session": None,
                }
                for p in self._proxies
            }
            self._used_set.clear()
            self._cond.notify_all()

    def size(self):
        with self._lock:
            return len(self._proxies)

    def reset_for_run(self):
        with self._lock:
            now = time.time()
            self._used_set.clear()
            self._ready_q.clear()
            for p in self._proxies:
                st = self._state[p]
                st["in_use"] = False
                st["err_streak"] = 0
                if st["rest_until"] <= now:
                    st["rest_until"] = 0.0
                    st["reason"] = "ready"
                    self._ready_q.append(p)
            self._cond.notify_all()

    def _promote_woken_locked(self, now):
        """Move any resting proxies whose timer has expired into the back of ready_q."""
        in_q = set(self._ready_q)
        for p in self._proxies:
            st = self._state[p]
            if (not st["in_use"]) and st["rest_until"] > 0.0 and st["rest_until"] <= now:
                st["rest_until"] = 0.0
                st["reason"] = "ready"
                if p not in in_q:
                    self._ready_q.append(p)
                    in_q.add(p)

    def acquire(self, exclude=None, wait_timeout=0.35):
        """
        Atomically checkout the NEXT freshest proxy from the front of the FIFO queue.
        If all proxies are busy or resting, waits cleanly on Condition until one wakes up.
        Returns (proxy, session) or (None, None) if timed out or STOP set.
        """
        deadline = time.time() + wait_timeout
        with self._cond:
            while not STOP.is_set():
                now = time.time()
                self._promote_woken_locked(now)

                chosen = None
                if self._ready_q:
                    if exclude is None or len(self._ready_q) == 1:
                        cand = self._ready_q.popleft()
                        if cand != exclude or len(self._proxies) == 1:
                            chosen = cand
                        else:
                            # Only excluded proxy is ready; keep it ready and wait briefly
                            self._ready_q.append(cand)
                    else:
                        # Rotate past excluded proxy in O(1)
                        n = len(self._ready_q)
                        for _ in range(n):
                            cand = self._ready_q.popleft()
                            if cand != exclude:
                                chosen = cand
                                break
                            self._ready_q.append(cand)

                if chosen is not None:
                    st = self._state[chosen]
                    st["in_use"] = True
                    st["reason"] = "firing"
                    self._used_set.add(chosen)
                    if st["session"] is None:
                        st["session"] = _build_proxy_session(chosen)
                    return chosen, st["session"]

                rem = deadline - now
                if rem <= 0:
                    return None, None
                # Also wake early if a resting proxy's cooldown expires sooner
                wake_waits = [
                    st["rest_until"] - now
                    for st in self._state.values()
                    if (not st["in_use"]) and st["rest_until"] > now
                ]
                sleep_for = min(rem, min(wake_waits)) if wake_waits else rem
                self._cond.wait(timeout=max(0.03, min(0.25, sleep_for)))
        return None, None

    def get_fresh_session(self, p):
        """Rebuilds and returns a fresh Session for an already-leased proxy after a tunnel reset."""
        with self._lock:
            st = self._state.get(p)
            if not st:
                return _build_proxy_session(p)
            old = st.get("session")
            if old is not None:
                try:
                    old.close()
                except Exception:
                    pass
            st["session"] = _build_proxy_session(p)
            return st["session"]

    def release_success(self, p):
        """Account succeeded: put proxy at BACK of FIFO queue so ALL other proxies fire first!"""
        if not p:
            return
        with self._cond:
            st = self._state.get(p)
            if st:
                st["in_use"] = False
                st["rest_until"] = 0.0
                st["reason"] = "ready"
                st["ok_count"] += 1
                st["err_streak"] = 0
                if p not in self._ready_q:
                    self._ready_q.append(p)
                self._cond.notify()

    def release_ready(self, p):
        """Return proxy cleanly to ready queue without changing stats."""
        if not p:
            return
        with self._cond:
            st = self._state.get(p)
            if st:
                st["in_use"] = False
                st["rest_until"] = 0.0
                st["reason"] = "ready"
                if p not in self._ready_q:
                    self._ready_q.append(p)
                self._cond.notify()

    def release_429(self, p, secs=RL_WAIT):
        """EXACT 30.0s rest ONLY for this specific 429 proxy."""
        if not p:
            return
        with self._cond:
            st = self._state.get(p)
            if st:
                st["in_use"] = False
                st["rest_until"] = time.time() + secs
                st["reason"] = "429"
                st["rl_hits"] += 1
                self._cond.notify()

    def release_net_error(self, p):
        """Progressive safe cooldown + discard broken tunnel session."""
        if not p:
            return
        with self._cond:
            st = self._state.get(p)
            if st:
                old = st.get("session")
                if old is not None:
                    try:
                        old.close()
                    except Exception:
                        pass
                    st["session"] = None
                st["in_use"] = False
                st["err_streak"] += 1
                if st["err_streak"] >= 6 and st["ok_count"] == 0:
                    wait = QUARANTINE_WAIT
                    st["reason"] = "dead"
                else:
                    wait = min(25.0, NET_ERR_BASE * (2 ** min(st["err_streak"] - 1, 2)))
                    st["reason"] = "net"
                st["rest_until"] = time.time() + wait
                self._cond.notify()

    def release_cooldown(self, p, secs, reason="cool"):
        if not p:
            return
        with self._cond:
            st = self._state.get(p)
            if st:
                st["in_use"] = False
                st["rest_until"] = time.time() + secs
                st["reason"] = reason
                self._cond.notify()

    def snapshot(self):
        """Returns (firing, rest_429, rest_other, ready, used_unique, total)."""
        now = time.time()
        firing = rest_429 = rest_other = ready = 0
        with self._lock:
            total = len(self._proxies)
            used_unique = len(self._used_set)
            for st in self._state.values():
                if st["in_use"]:
                    firing += 1
                elif st["rest_until"] > now:
                    if st["reason"] == "429":
                        rest_429 += 1
                    else:
                        rest_other += 1
                else:
                    ready += 1
        return firing, rest_429, rest_other, ready, used_unique, total

PX_MGR = ProxyManager()

# ==================== CRASH-SAFE ATOMIC INSTANT JSON WRITER ====================
class InstantJsonWriter:
    """
    Crash-proof background JSON writer:
    - Saves EVERY generated account immediately to valid JSON (no wait for end).
    - UID deduplication prevents duplicate records.
    - Atomic temp-file write + .bak safety backup + auto-repair on corrupt files.
    - Coalesces simultaneous arrivals so 450+ parallel workers run at zero disk latency.
    """
    def __init__(self):
        self._q = queue.Queue()
        self._cache = {}       # path -> list of dicts
        self._seen_uids = {}   # path -> set of uid strings
        self._lock = threading.Lock()
        self._thread = None
        self._started = False

    def _ensure_started(self):
        with self._lock:
            if not self._started or (self._thread and not self._thread.is_alive()):
                self._started = True
                self._thread = threading.Thread(target=self._loop, name="xirus-json-writer", daemon=True)
                self._thread.start()

    def _load_or_repair(self, path):
        if path in self._cache:
            return self._cache[path], self._seen_uids[path]
        data = []
        seen = set()
        for candidate in (path, path + ".bak"):
            if not os.path.exists(candidate):
                continue
            try:
                with open(candidate, "r", encoding="utf-8") as f:
                    raw = f.read().strip()
                if not raw:
                    continue
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    parsed = [parsed]
                if isinstance(parsed, list):
                    for item in parsed:
                        if isinstance(item, dict):
                            u = str(item.get("uid", ""))
                            if u and u not in seen:
                                data.append(item)
                                seen.add(u)
                    break
            except Exception as e:
                elog("JSON_REPAIR", f"fallback from {candidate}: {e}")
                continue
        self._cache[path] = data
        self._seen_uids[path] = seen
        return data, seen

    def _atomic_write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.tmp"
        bak = f"{path}.bak"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        if os.path.exists(path):
            try:
                shutil.copy2(path, bak)
            except Exception:
                pass
        os.replace(tmp, path)

    def _loop(self):
        while True:
            item = self._q.get()
            if item is None:
                self._q.task_done()
                return
            batch = [item]
            # Drain any already-queued items immediately so parallel bursts save in 1 atomic op
            while len(batch) < 60:
                try:
                    nxt = self._q.get_nowait()
                    if nxt is None:
                        self._q.task_done()
                        self._write_batch(batch)
                        return
                    batch.append(nxt)
                except queue.Empty:
                    break
            self._write_batch(batch)

    def _write_batch(self, batch):
        by_region = collections.defaultdict(list)
        for acc in batch:
            reg = str(acc.get("region") or "IND").upper()
            by_region[reg].append(acc)

        for reg, items in by_region.items():
            ap = os.path.join(ACC_DIR, f"Accounts-{reg}.json")
            ep = os.path.join(EQP_DIR, f"Equipped-{reg}.json")
            try:
                acc_list, acc_seen = self._load_or_repair(ap)
                eqp_list, eqp_seen = self._load_or_repair(ep)
                added = 0
                for acc in items:
                    uid = str(acc["uid"])
                    if uid not in acc_seen:
                        ar = {
                            "uid": uid,
                            "password": acc["password"],
                            "account_id": acc["account_id"],
                            "nickname": acc["nickname"],
                            "region": reg,
                            "created_at": acc["created_at"]
                        }
                        acc_list.append(ar)
                        acc_seen.add(uid)
                        added += 1
                    if uid not in eqp_seen:
                        eqp_list.append(acc)
                        eqp_seen.add(uid)
                if added > 0:
                    self._atomic_write(ap, acc_list)
                    self._atomic_write(ep, eqp_list)
                    stats_inc("saved", added)
                    for acc in items:
                        dlog("SAVE_OK", f"uid={acc['uid']} acc_id={acc['account_id']} file={ap} total={len(acc_list)}")
            except Exception as e:
                elog("SAVE_FAIL", f"region={reg} count={len(items)} err={type(e).__name__}: {e}")
                set_err(f"SAVE_FAIL: {type(e).__name__}: {str(e)[:45]}")
        for _ in batch:
            self._q.task_done()

    def enqueue(self, acc):
        self._ensure_started()
        self._q.put(acc)

    def flush(self):
        if self._started:
            self._q.join()

    def clear_cache(self):
        with self._lock:
            self._cache.clear()
            self._seen_uids.clear()

JSON_WRITER = InstantJsonWriter()

def save_instant(acc):
    JSON_WRITER.enqueue(acc)
    return True

def _atomic_write_json_direct(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp.{threading.get_ident()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
    os.replace(tmp, path)

def load_all_accounts(region=None):
    JSON_WRITER.flush()
    accs = []
    seen = set()
    if not os.path.exists(ACC_DIR):
        return accs
    for fn in sorted(os.listdir(ACC_DIR)):
        if not fn.startswith("Accounts-"):
            continue
        is_json = fn.endswith(".json")
        is_jsonl = fn.endswith(".jsonl")
        if not (is_json or is_jsonl):
            continue
        if region:
            reg_u = region.upper()
            if fn not in (f"Accounts-{reg_u}.json", f"Accounts-{reg_u}.jsonl"):
                continue
        fp = os.path.join(ACC_DIR, fn)
        try:
            if is_json:
                with open(fp, "r", encoding="utf-8") as f:
                    items = json.load(f)
                if isinstance(items, list):
                    for a in items:
                        if not isinstance(a, dict):
                            continue
                        uid = str(a.get("uid", ""))
                        if uid and uid not in seen:
                            accs.append(a)
                            seen.add(uid)
            else:
                with open(fp, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            a = json.loads(line)
                            uid = str(a.get("uid", ""))
                            if uid and uid not in seen:
                                accs.append(a)
                                seen.add(uid)
                        except json.JSONDecodeError:
                            continue
        except Exception:
            continue
    return accs

# ==================== PROXIES (MULTI-FORMAT + DEDUP) ====================
PROXIES_EOF = """
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.12.41:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.174.138:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.46.137:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.224.162:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.39.118:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.44.77:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.188.86:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.230.12:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.188.244:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.45.231:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.40.54:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.44.129:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.252.147:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.49.185:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.47.109:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.46.85:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.42.41:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.55.94:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.40.150:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.47.127:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.1.88:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.25.15:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.175.74:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.177.51:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.45.85:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.187.222:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.168.111:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.2.225:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.1.138:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.38.14:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.56.134:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.164.74:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.253.200:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.43.198:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.249.172:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.47.221:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.188.90:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.46.18:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.171.40:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.23.114:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.240.211:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.44.50:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.243.108:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.50.8:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.172.35:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.167.81:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.62.138:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@193.56.28.221:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.40.133:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.236.134:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.21.137:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.234.78:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.164.164:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.47.249:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.58.77:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@151.123.178.220:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.0.74:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.234.60:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.0.146:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.40.49:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.53.145:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.35.117:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.175.3:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.33.39:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.44.147:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.162.117:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@151.123.177.90:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.7.119:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.10.179:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.44.38:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.35.36:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.238.237:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.171.35:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.41.177:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.181.199:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.48.47:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.61.5:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.41.251:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.240.233:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.167.25.18:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.237.37:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.247.102:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.49.52:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@209.50.174.67:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.57.23:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.238.43:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.251.125:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.32.252:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.230.238:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.167.19.161:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.58.143:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.6.36:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.62.28:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.226.143:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@104.207.55.102:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@45.3.52.51:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@216.26.229.77:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.3.11:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.15.212:3129
g2w2382orj1o:bcjv6zpjpnbpnnk@65.111.9.178:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.245.161:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.234.188:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.34.77:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.54.118:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.234.28:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.52.83:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.46.52:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.2.136:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.12.228:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.180.34:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.160.113:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.10.207:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.9.247:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.48.119:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.41.69:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.46.177:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.59.229:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.241.15:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.3.44:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.30.186:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.58.184:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.168.158:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.62.116:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.30.236:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.163.242:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.235.137:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.28.69:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.33.104:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.239.192:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.250.43:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.45.29:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.45.193:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@193.56.28.243:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.29.43:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.35.81:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.189.162:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.167.19.46:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.22.99:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.62.170:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.179.70:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.51.33:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.43.223:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.191.87:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.227.245:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.52.9:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.181.26:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.225.203:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.24.122:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.4.90:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.53.123:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.0.240:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.242.168:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.253.4:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.9.20:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.51.152:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.28.76:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.224.14:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.40.33:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.51.34:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.232.255:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.187.33:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@217.181.92.52:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.176.246:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.242.139:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.9.140:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.46.183:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.39.73:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.247.76:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.62.23:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.49.166:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.37.130:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.187.147:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@151.123.178.200:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.190.238:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.231.54:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.252.130:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.233.69:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.39.12:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.11.183:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.224.53:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@195.63.31.148:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.3.66:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.23.241:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.11.15:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.49.181:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.229.12:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.225.174:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.55.233:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.167.10:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@45.3.47.190:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.169.79:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.248.118:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.243.187:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@104.207.62.186:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.170.5:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@209.50.172.223:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.30.37:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.23.123:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@216.26.251.120:3129
u3an0wbxdm0s:bntt85r7jfgdjq6@65.111.21.208:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.9.99:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.5.221:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.237.155:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.7.9:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.173.30:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.183.67:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.240.156:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.255.34:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.166.20:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.36.94:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.54.24:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.52.20:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.29.80:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.179.223:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.50.207:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.41.181:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.48.206:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.249.90:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.29.9:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.249.70:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.62.66:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.36.138:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.174.41:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.49.239:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.0.242:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.255.64:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.25.71:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.168.91:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.160.244:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.245.56:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.28.253:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.8.222:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.33.131:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.237.198:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.186.107:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.7.194:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.184.5:3129
pinmg140oxf4:oc05fgwyogqhz7f@217.181.90.19:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.178.71:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.50.21:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.2.2:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.51.7:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.10.43:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.46.150:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.226.162:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.186.61:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.46.19:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.253.211:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.227.84:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.233.127:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.62.250:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.225.83:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.176.122:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.57.232:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.37.208:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.229.179:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.44.85:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.178.220:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.53.225:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.241.164:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.4.190:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.14.249:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.165.91:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.187.3:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.4.91:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.23.20:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.179.17:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.35.168:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.243.136:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.188.76:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.228.3:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.20.162:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.233.234:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.33.198:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.185.19:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.186.105:3129
pinmg140oxf4:oc05fgwyogqhz7f@217.181.90.125:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.174.222:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.170.166:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.52.117:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.55.99:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.187.16:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.4.133:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.28.104:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.35.246:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.181.18:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.44.132:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.229.252:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.235.164:3129
pinmg140oxf4:oc05fgwyogqhz7f@151.123.178.177:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.177.189:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.53.142:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.186.228:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.20.47:3129
pinmg140oxf4:oc05fgwyogqhz7f@216.26.242.140:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.28.91:3129
pinmg140oxf4:oc05fgwyogqhz7f@65.111.1.43:3129
pinmg140oxf4:oc05fgwyogqhz7f@209.50.186.21:3129
pinmg140oxf4:oc05fgwyogqhz7f@45.3.50.85:3129
pinmg140oxf4:oc05fgwyogqhz7f@104.207.47.112:3129
""".strip()

def _normalize_proxy(raw):
    p = raw.strip()
    if not p or p.startswith("#"):
        return None
    for prefix in ("http://", "https://"):
        if p.lower().startswith(prefix):
            p = p[len(prefix):]
    if "@" in p:
        return p
    parts = p.split(":")
    if len(parts) == 4:
        # ip:port:user:pass -> user:pass@ip:port
        return f"{parts[2]}:{parts[3]}@{parts[0]}:{parts[1]}"
    if len(parts) == 2 and parts[1].isdigit():
        return p
    return None

def load_all_proxies():
    """Loads built-in + working.txt + proxies.txt (if present), deduplicating by exit IP:PORT."""
    lst = []
    seen_ip = set()
    sources = [PROXIES_EOF.splitlines()]
    for pf in (PROXY_FILE, EXTRA_PROXY_FILE):
        if os.path.exists(pf):
            try:
                with open(pf, "r", encoding="utf-8") as f:
                    sources.append(f.read().splitlines())
            except Exception:
                pass
    for src in sources:
        for raw in src:
            p = _normalize_proxy(raw)
            if not p:
                continue
            ip_port = p.split("@", 1)[-1].strip()
            if ip_port and ip_port not in seen_ip:
                lst.append(p)
                seen_ip.add(ip_port)
    return lst

def save_working_proxies(alive):
    try:
        tmp = PROXY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("\n".join(alive))
            f.flush()
        os.replace(tmp, PROXY_FILE)
        dlog("PROXIES_SAVED", f"count={len(alive)} path={PROXY_FILE}")
        return True
    except Exception as e:
        elog("PROXY_SAVE_ERR", str(e))
        return False

# ==================== PERSISTENT PROXY SESSION EXECUTOR ====================
class ProxySession:
    def __init__(self, retries=2):
        self.retries = retries
    def __enter__(self):
        return self
    def __exit__(self, *a):
        pass
    def post(self, url, **kw):
        fixed = getattr(_TLS, "fixed_proxy", None)
        sess = getattr(_TLS, "fixed_session", None)
        if not fixed:
            raise RuntimeError("no_fixed_proxy")
        if sess is None:
            sess = PX_MGR.get_fresh_session(fixed)
            _TLS.fixed_session = sess
        kw.setdefault("timeout", REQ_TIMEOUT)
        kw.setdefault("verify", False)
        ip_lbl = fixed.split("@")[-1]
        last_e = None
        for attempt in range(self.retries):
            try:
                sess.cookies.clear()
                r = sess.post(url, **kw)
                sess.cookies.clear()
                if r.status_code == 429:
                    raise RateLimitError(f"429 proxy={ip_lbl}")
                return r
            except RateLimitError:
                raise
            except requests.exceptions.ProxyError as e:
                last_e = e
                dlog("NET_ERR", f"proxy={ip_lbl} err=ProxyError: {str(e)[:90]}")
                sess = PX_MGR.get_fresh_session(fixed)
                _TLS.fixed_session = sess
                if attempt + 1 < self.retries:
                    time.sleep(0.15)
            except Exception as e:
                last_e = e
                dlog("NET_ERR", f"proxy={ip_lbl} err={type(e).__name__}: {str(e)[:90]}")
                sess = PX_MGR.get_fresh_session(fixed)
                _TLS.fixed_session = sess
                if attempt + 1 < self.retries:
                    time.sleep(0.2)
        raise ProxyTunnelError(f"proxy_net_fail({ip_lbl}): {type(last_e).__name__}")

# ==================== CONFIG / CRYPTO ====================
class Config:
    API_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    APP_ID = 100067
    API_BASE = "https://100067.connect.garena.com"
    API_FALLBACK_BASE = "https://ffmconnect.ppmainecoonghj.com"
    REGISTER_AES_KEY = b'4>!?DMF*4U+:T$.4'
    REGISTER_AES_IV = b'tru1*eN!tIC.b}j~'
    DEFAULT_AES_KEY = bytes([89,103,38,116,99,37,68,69,117,104,54,37,90,99,94,56])
    DEFAULT_AES_IV = bytes([54,111,121,90,68,114,50,50,69,51,121,99,104,106,77,37])
    APP_VERSION = "2.136.1"
    CLIENT_VERSION = "1.135.3"
    CLIENT_VERSION_CODE = "2019118645"
    RELEASE_VERSION = "OB56"
    GAME_VERSION = "1.135.2"
    UNITY_VERSION = "2018.4.12f1"
    UNITY_UA = f"UnityPlayer/{UNITY_VERSION} (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
    EQUIP_UNITY_VERSION = "2022.3.47f1"
    EQUIP_UA = "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
    REGION_LANG = {
        "BD":"bn","IND":"hi","IN":"hi","PK":"ur","SG":"en","ID":"id","ME":"ar","MENA":"ar",
        "CIS":"ru","RU":"ru","TH":"th","EU":"en","EUROPE":"en","US":"en","USA":"en",
        "SAC":"es","LK":"en","VN":"vi","BR":"pt","NA":"en","TW":"zh"
    }
    BRAND = "XIRUS MODZ"
    BIO_TEXT = "[FF0000]JOIN TELEGRAM - @XIRUSMODZ"

API_KEY = Config.API_KEY
APP_ID = Config.APP_ID
REGISTER_AES_KEY = Config.REGISTER_AES_KEY
REGISTER_AES_IV = Config.REGISTER_AES_IV
DEFAULT_AES_KEY = Config.DEFAULT_AES_KEY
DEFAULT_AES_IV = Config.DEFAULT_AES_IV
APP_VERSION = Config.APP_VERSION
CLIENT_VERSION = Config.CLIENT_VERSION
CLIENT_VERSION_CODE = Config.CLIENT_VERSION_CODE
UNITY_VERSION = Config.UNITY_VERSION
RELEASE_VERSION = Config.RELEASE_VERSION

_SUP = "⁰¹²³⁴⁵⁶⁷⁸⁹"
def _sup(n): return "".join(_SUP[int(d)] for d in str(n))
def gen_name():
    if random.random() < 0.6:
        return f"HASAN{_sup(random.randint(100,99999))}", "A"
    return f"x{random.choice(_SUP)}ɪᴇʀᴜ{random.choice(_SUP)}ꜱᵗ", "B"
def _lang(r): return Config.REGION_LANG.get(str(r or "IND").upper(), "en")
def gen_pwd(): return "".join(random.choice("0123456789ABCDEF") for _ in range(64))

MIDX_MODELS = ["SM-S918B", "realme RMX2189"]
ANDROID_VERS = ["12", "13"]

FIELD_22 = bytes.fromhex("4747524501010100620200001052aa0d669c6a368f08338060d2ee0690053af84a41edcd3558556ec10f24f46c93ac64ca41a16732c46a2cb071246a79b8929032f9e1b6f4ef331bd53cabf29b09b97349a46e9863c0314e1a0d80819fef8aabf03876b3d037db354a7ccb5c1bce96411fb3753f6f50e44c69c4ed617fa30efb8ffc0517ff2f636739be1f304d999cfd6fd48bf69454199794c3dc88f55a4bdbd66534d5a061359cdfd1fb680cd37918df9fdb3cf7d80067b0a3506c90063cf62b2ccec11e23913a2fd7c4ef091331967bb518a5ad1e551146b90821be800883abadde39d6c80a5d798611466c748f075481806c5842ce45e6bd4e3368ec08fe2ec41ceb880cd86249eb71693f79f0bccf9e590c3fae12519fe08c7a1905d0927690109e0df28574bb14847225db1a59230e6662ed7730e15ff9a6c815cb41b420edeada735a4b03e181037c37c2c850257311df2f07b0a56e759372cbd0268e3f13a292ee4373e38ab5096e0342a5e0d7fec6da2bbc265d74baadd2b24ee4f74862f82c21d6694bac53f8ce80312a30068a6276a641c19b11d0305c6fe2f531ac7de578b29f543697f5c73663e6f23aa15277b6122dcd4d4171e38f9ac0b173f39c58416a16c5c1f4a35acd065ce78f449cf538a249339e763272d458e4ed86c976591a9c066b3a37111e44091eb6b5a795249f3e5145db022a6055f2cc675936391312f688f89627845df222a91156555225be36f9714a0ba50246d0f003bda3c9c1292ab73b4f79635ddd023218eda93a302d79e023404c14396544a930b98ed54771aca7fec10d095587685b473e81a9619764fad9256529dcd6e911f4f4629612287d4ee3ec5389f6ec4ec020b0e2aac017232a9197be9e46239ce690fe5d4872b2e98e651510c971667f3aca8b59f3e9d50e43")
KEYSTREAM = bytes([0x30,0x30,0x30,0x32,0x30,0x31,0x37,0x30,0x30,0x30,0x30,0x30,0x32,0x30,0x31,0x37,
                   0x30,0x30,0x30,0x30,0x30,0x32,0x30,0x31,0x37,0x30,0x30,0x30,0x30,0x30,0x32,0x30])
COOKIE_POOL = [
    "datadome=y23Z3X17pgkMHEt5zY8dqxC6BIf7WJMgC0RXNbqifHT7t9zajKe_hegFb1Ie9_7JixXpz7FRGVodOn~mWPk_NrqIIhUOXDYqKOahzoRQcyEy77GWEMcdA9_MqPJeM5qv",
    "datadome=oYpIhVco_RFvLHe_T9KFd5wuY0gcQuNfrlt4rHJY5QOkwv4TGt8gPMK32MbHuBdzJyfXnXlfzNZT_2tHr2kys8AMYT2~T71QP1S78_7Pdx4JLOXdSrflPT6cOX2vsyJh",
    "datadome=xJ8LmPnQvRtYbKc2dWfGhS4eZa9iUjM3oXpN6qT1vR7yL5kC8mB0nD4fH2gE6aJ"
]

REGION_URLS = {
    "IND": {"server":"https://loginbp.ppmainecoonghj.com/","client":"https://clientbp.freefireind.in/","fallback_client":"https://clientbp.freefireind.in/"},
    "AMERICA": {"server":"https://loginbp.ppmainecoonghj.com/","client":"https://client.us.freefiremobile.com/","fallback_client":"https://client.us.freefiremobile.com/"},
    "OTHERS": {"server":"https://loginbp.ppmainecoonghj.com/","client":"https://clientbp.ppmainecoonghj.com/","fallback_client":"https://clientbp.ppmainecoonghj.com/"}
}
AMERICA_REGIONS = {"AMERICA","US","USA","NA","BR","SAC","CA","MX","LATAM"}
LOGIN_REGION_OVERRIDES = {"BR":"SAC"}
_CHOOSE_ALIASES = {"USA":"US","NA":"US","EUROPE":"EU","CIS":"RU"}

def region_group(r):
    r = str(r or "").upper()
    if r in ("IND", "IN"): return "IND"
    if r in AMERICA_REGIONS: return "AMERICA"
    return "OTHERS"
def region_urls(r): return REGION_URLS[region_group(r)]
def region_server(r): return region_urls(r)["server"].rstrip("/")
def _clean_base(u):
    b = str(u or "").strip().rstrip("/")
    for s in ("/MajorLogin","/GetLoginData","/ChooseNewbieChoice","/MajorRegister","/ChooseRegion"):
        if b.endswith(s):
            b = b[:-len(s)]
            break
    if b and "://" not in b:
        b = f"https://{b}"
    return b

def sign(p): return hmac.new(API_KEY.encode(), p.encode(), hashlib.sha256).hexdigest()
def aes_encrypt(p, k=None, iv=None):
    return AES.new(k or REGISTER_AES_KEY, AES.MODE_CBC, iv or REGISTER_AES_IV).encrypt(pkcs7_pad(p, AES.block_size))

def encode_varint(n):
    if n < 0: n &= (1 << 64) - 1
    r = bytearray()
    while True:
        b = n & 0x7F; n >>= 7
        if n: r.append(b | 0x80)
        else: r.append(b); break
    return bytes(r)

def create_proto(fields):
    buf = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        v = fields[fn] if fn in fields else fields.get(str(fn))
        if v is None: continue
        if isinstance(v, dict) and not v: continue
        if isinstance(v, bool):
            buf.extend(encode_varint((fn << 3) | 0)); buf.extend(encode_varint(int(v)))
        elif isinstance(v, int):
            buf.extend(encode_varint((fn << 3) | 0)); buf.extend(encode_varint(v))
        elif isinstance(v, str):
            e = v.encode("utf-8"); buf.extend(encode_varint((fn << 3) | 2)); buf.extend(encode_varint(len(e))); buf.extend(e)
        elif isinstance(v, (bytes, bytearray)):
            buf.extend(encode_varint((fn << 3) | 2)); buf.extend(encode_varint(len(v))); buf.extend(v)
        elif isinstance(v, dict):
            sub = create_proto(v); buf.extend(encode_varint((fn << 3) | 2)); buf.extend(encode_varint(len(sub))); buf.extend(sub)
    return bytes(buf)

def _xor_oid(o):
    b = o.encode("utf-8")
    return bytes(x ^ KEYSTREAM[i % len(KEYSTREAM)] for i, x in enumerate(b))
field14 = _xor_oid

def _read_varint(d, p):
    r = 0; s = 0
    while p < len(d):
        b = d[p]; p += 1; r |= (b & 0x7F) << s
        if not (b & 0x80): break
        s += 7
    return r, p

def _parse_proto_try(raw):
    if not raw: return None
    out = {}; pos = 0; seen = 0
    try:
        while pos < len(raw):
            tag, pos = _read_varint(raw, pos)
            if tag == 0: return None
            fn, wt = tag >> 3, tag & 7
            if fn == 0 or fn > 536870911: return None
            if wt == 0:
                v, pos = _read_varint(raw, pos); out[fn] = v
            elif wt == 2:
                ln, pos = _read_varint(raw, pos)
                if pos + ln > len(raw): return None
                val = raw[pos:pos + ln]; pos += ln
                n = _parse_proto_try(val)
                if n: out[fn] = n
                else:
                    try: out[fn] = val.decode("utf-8")
                    except Exception: out[fn] = val.hex()
            elif wt == 5:
                if pos + 4 > len(raw): return None
                out[fn] = raw[pos:pos + 4].hex(); pos += 4
            elif wt == 1:
                if pos + 8 > len(raw): return None
                out[fn] = raw[pos:pos + 8].hex(); pos += 8
            else:
                return None
            seen += 1
        return out if seen else None
    except Exception:
        return None

def _aes_decrypt(d, k=None, iv=None):
    if not d or len(d) % 16 != 0: return d
    try:
        raw = AES.new(k or REGISTER_AES_KEY, AES.MODE_CBC, iv or REGISTER_AES_IV).decrypt(d)
        try: return pkcs7_unpad(raw, AES.block_size)
        except ValueError: return raw
    except Exception:
        return d

def decode_response_proto(raw):
    if not raw: return None
    for off in (0, 64, 65, 48, 32, 16, 8, 4):
        if off >= len(raw): continue
        c = _parse_proto_try(raw[off:])
        if c: return c
    for k, v in ((REGISTER_AES_KEY, REGISTER_AES_IV), (DEFAULT_AES_KEY, DEFAULT_AES_IV)):
        dec = _aes_decrypt(raw, k, v)
        if dec != raw:
            for off in (0, 64, 48, 32):
                if off >= len(dec): continue
                c = _parse_proto_try(dec[off:])
                if c: return c
    return None

# Pre-encoded static bio payload (computed once, reused on every account!)
_BIO_BODY = None
def _get_bio_body():
    global _BIO_BODY
    if _BIO_BODY is None:
        _BIO_BODY = aes_encrypt(
            create_proto({5:"",6:"",8:str(Config.BIO_TEXT),9:1,11:"",12:"",16:""}),
            REGISTER_AES_KEY, REGISTER_AES_IV
        )
    return _BIO_BODY

# ==================== ASYNC POST-PROCESS POOL (BIO & NEWBIE NEVER SLOW DOWN GEN) ====================
class AsyncBioWorker:
    """Applies Bio & NewbieChoice asynchronously so main workers save & launch next ID immediately."""
    def __init__(self, max_workers=24):
        self._q = queue.Queue()
        self._max_workers = max_workers
        self._started = False
        self._lock = threading.Lock()
        self._direct_sess = None

    def _get_direct(self):
        if self._direct_sess is None:
            s = requests.Session()
            s.verify = False
            s.trust_env = False
            adp = requests.adapters.HTTPAdapter(pool_connections=24, pool_maxsize=24, max_retries=0)
            s.mount("http://", adp)
            s.mount("https://", adp)
            self._direct_sess = s
        return self._direct_sess

    def _ensure_started(self):
        with self._lock:
            if not self._started:
                self._started = True
                for _ in range(self._max_workers):
                    threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            job = self._q.get()
            if job is None:
                self._q.task_done()
                return
            try:
                kind = job[0]
                if kind == "bio":
                    _, jwt, region = job
                    base = region_urls(region)["client"].rstrip("/")
                    h = {
                        "Host": base.replace("https://","").replace("http://","").split("/")[0],
                        "User-Agent": Config.EQUIP_UA, "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
                        "Authorization": f"Bearer {jwt}", "X-GA": "v1 1", "X-GA-SV": str(int(time.time())),
                        "ReleaseVersion": RELEASE_VERSION, "Content-Type": "application/x-www-form-urlencoded",
                        "X-Unity-Version": Config.EQUIP_UNITY_VERSION
                    }
                    r = self._get_direct().post(f"{base}/UpdateSocialBasicInfo", headers=h, data=_get_bio_body(), timeout=(3, 5))
                    if r.status_code == 200:
                        stats_inc("bio_ok")
                    dlog("BIO_ASYNC", f"status={r.status_code}")
                elif kind == "newbie":
                    _, reg_acc, used = job
                    nb = aes_encrypt(create_proto({1: int(reg_acc), 2: 1, 3: 3}), REGISTER_AES_KEY, REGISTER_AES_IV)
                    nh = dict(MAJOR_HEADERS)
                    nh["Host"] = used.split("//", 1)[-1].split("/", 1)[0]
                    nh["X-GA-SV"] = str(int(time.time()))
                    self._get_direct().post(f"{used}/ChooseNewbieChoice", headers=nh, data=nb, timeout=(3, 5))
            except Exception as e:
                dlog("POST_ASYNC", f"skip: {type(e).__name__}: {str(e)[:50]}")
            finally:
                self._q.task_done()

    def submit_bio(self, jwt, region):
        self._ensure_started()
        self._q.put(("bio", jwt, region))

    def submit_newbie(self, reg_acc, used):
        self._ensure_started()
        self._q.put(("newbie", reg_acc, used))

    def drain(self, timeout=3.0):
        t0 = time.time()
        while not self._q.empty() and (time.time() - t0) < timeout:
            time.sleep(0.05)

BIO_POOL = AsyncBioWorker(max_workers=24)

# ==================== REGISTER / LOGIN ====================
REG_HEADERS = {
    "Connection": "Keep-Alive", "Accept": "application/json", "Accept-Encoding": "gzip",
    "Content-Type": "application/json; charset=utf-8", "Host": "100067.connect.garena.com"
}
MAJOR_HEADERS = {
    "User-Agent": Config.UNITY_UA, "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
    "X-GA-SV": "1789535859", "Authorization": "Bearer ", "X-GA": "v1 1",
    "ReleaseVersion": RELEASE_VERSION, "Content-Type": "application/x-www-form-urlencoded",
    "X-Unity-Version": UNITY_VERSION
}

def ua(region="IND"):
    reg = str(region or "IND").upper(); lang = _lang(reg)
    return f"GarenaMSDK/4.0.44({random.choice(MIDX_MODELS)} ;Android {random.choice(ANDROID_VERS)};{lang};{reg};app {APP_VERSION} {CLIENT_VERSION_CODE};)"

def _oauth_post(path, headers, data):
    last = None
    for base in (Config.API_BASE, Config.API_FALLBACK_BASE):
        try:
            h = dict(headers); h["Host"] = base.split("//", 1)[-1].split("/", 1)[0]
            with ProxySession(retries=2) as ps:
                return ps.post(f"{base}{path}", headers=h, data=data)
        except (RateLimitError, ProxyTunnelError):
            raise
        except Exception as e:
            last = e
    raise last

def _register(reg, password, name):
    reg = str(reg or "IND").upper()
    ip_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
    lang = _lang(ip_reg)
    dlog("REG_START", f"region={reg} name={name}")
    _set_step("reg_api")
    reg_payload = json.dumps({"app_id": APP_ID, "client_type": 2, "password": password, "source": 2}, separators=(",", ":"))
    h = dict(REG_HEADERS)
    h["User-Agent"] = ua(ip_reg)
    h["Cookie"] = random.choice(COOKIE_POOL)
    h["Authorization"] = f"Signature {sign(reg_payload)}"
    r = _oauth_post("/api/v2/oauth/guest:register", h, reg_payload)
    dlog("REG_API_RESP", f"status={r.status_code} body={r.text[:120] if r.text else ''}")
    if r.status_code == 429: raise RateLimitError("reg_api 429")
    if r.status_code == 401: raise RuntimeError(f"auth_401 body={r.text[:80]}")
    if r.status_code != 200: raise RuntimeError(f"HTTP_{r.status_code} body={r.text[:80]}")
    j = r.json()
    if j.get("code") != 0: raise RuntimeError(f"api_{j.get('code')} msg={j.get('msg','')}")
    data = j.get("data")
    if not isinstance(data, dict) or "uid" not in data: raise RuntimeError("no_uid")
    uid = str(data["uid"])
    dlog("REG_OK", f"uid={uid}")

    hx = "0123456789abcdef"
    device_id = ("02-" + "".join(random.choice(hx) for _ in range(8)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(12)))

    _set_step("token_grant")
    tok = json.dumps({
        "client_id": APP_ID, "client_secret": API_KEY, "client_type": 2,
        "device_id": device_id, "password": password, "response_type": "token", "uid": int(uid)
    }, separators=(",", ":"))
    th = dict(h)
    th["Authorization"] = f"Signature {sign(tok)}"
    th["Cookie"] = random.choice(COOKIE_POOL)
    r = _oauth_post("/api/v2/oauth/guest/token:grant", th, tok)
    dlog("TOKEN_RESP", f"status={r.status_code} body={r.text[:120] if r.text else ''}")
    if r.status_code == 429: raise RateLimitError("token_grant 429")
    if r.status_code != 200: raise RuntimeError(f"token_HTTP_{r.status_code} body={r.text[:80]}")
    j = r.json()
    if j.get("code") != 0: raise RuntimeError(f"token_api_{j.get('code')} msg={j.get('msg','')}")
    td = j.get("data") or {}
    if "access_token" not in td: raise RuntimeError("no_access_token")
    at = td["access_token"]; oid = td["open_id"]
    dlog("TOKEN_OK", f"open_id={oid[:20]}")

    proto = create_proto({1:name,2:at,3:oid,4:device_id,5:102000007,6:4,7:1,9:"guest",13:1,14:field14(oid),15:lang,16:1,22:FIELD_22})
    reg_servers = []
    for s in (region_server(ip_reg), region_urls(ip_reg).get("fallback_server", "").rstrip("/")):
        if s and s not in reg_servers: reg_servers.append(s)

    r = None; used = None; last_err = "MR_fail"
    for mbase in reg_servers:
        _set_step("majorreg")
        mh = dict(MAJOR_HEADERS)
        mh["Host"] = mbase.split("//", 1)[-1].split("/", 1)[0]
        mh["X-GA-SV"] = str(int(time.time()))
        mh["Content-Type"] = "application/octet-stream"
        mh["Authorization"] = f"Bearer {at}"
        try:
            with ProxySession(retries=2) as ps:
                rr = ps.post(f"{mbase}/MajorRegister", headers=mh, data=aes_encrypt(proto, REGISTER_AES_KEY, REGISTER_AES_IV))
            dlog("MAJORREG_RESP", f"base={mbase} status={rr.status_code} size={len(rr.content)}")
            if rr.status_code == 429: raise RateLimitError("majorreg 429")
            if rr.status_code == 400 and "GUEST_REGISTER_FORBIDDEN" in (rr.text or ""):
                raise ForbiddenProxyError(f"MR_HTTP_400 {rr.text[:60]}")
            if rr.status_code == 200: r = rr; used = mbase; break
            last_err = f"MR_HTTP_{rr.status_code} body={rr.text[:60]}"
        except (RateLimitError, ProxyTunnelError, ForbiddenProxyError):
            raise
        except Exception as e:
            last_err = f"MR_exc: {type(e).__name__}: {str(e)[:60]}"
    if r is None:
        raise RuntimeError(last_err)

    assigned = None; reg_acc = None; resp = r.content or b""
    p1 = decode_response_proto(resp)
    if isinstance(p1, dict):
        if p1.get(3) and str(p1.get(3)).isdigit(): reg_acc = str(p1[3])
        if isinstance(p1.get(9), str) and p1.get(9): assigned = p1[9]
    if not assigned and resp[:1] == b"\x4a" and len(resp) >= 2:
        n = resp[1]; assigned = resp[2:2 + n].decode("utf-8", "replace")
    dlog("MAJORREG_PARSED", f"assigned={assigned} reg_acc={reg_acc}")

    if assigned:
        p2 = create_proto({1:assigned,2:at,3:oid,4:device_id,5:102000007,6:4,7:1,9:"guest",13:1,14:field14(oid),15:lang,16:1,22:FIELD_22})
        mh = dict(MAJOR_HEADERS)
        mh["Host"] = used.split("//", 1)[-1].split("/", 1)[0]
        mh["X-GA-SV"] = str(int(time.time()))
        mh["Content-Type"] = "application/octet-stream"
        mh["Authorization"] = f"Bearer {at}"
        try:
            with ProxySession(retries=2) as ps:
                r2 = ps.post(f"{used}/MajorRegister", headers=mh, data=aes_encrypt(p2, REGISTER_AES_KEY, REGISTER_AES_IV))
            dlog("MAJORREG_CONFIRM", f"status={r2.status_code}")
            if r2.status_code == 200:
                p2d = decode_response_proto(r2.content or b"")
                if isinstance(p2d, dict) and p2d.get(3) and str(p2d.get(3)).isdigit():
                    reg_acc = str(p2d[3])
        except Exception as e:
            dlog("MAJORREG_CONFIRM", f"exc: {str(e)[:60]}")

    if reg_acc:
        # Fire newbie choice asynchronously so main worker never stalls
        BIO_POOL.submit_newbie(reg_acc, used)

    dlog("REG_DONE", f"uid={uid} nick={assigned or name} reg_acc={reg_acc}")
    return uid, device_id, (assigned or name), reg_acc, used, at, oid

def _parse_login(body):
    if not body or len(body) < 20:
        raise RuntimeError("empty_body")
    token = None; parsed = None
    cands = [_aes_decrypt(body, REGISTER_AES_KEY, REGISTER_AES_IV), _aes_decrypt(body, DEFAULT_AES_KEY, DEFAULT_AES_IV)]
    if len(body) > 64: cands.append(body[64:])
    cands.append(body)
    for off in (48, 32, 16, 8):
        if len(body) > off: cands.append(body[off:])
    for buf in cands:
        if not buf: continue
        p = _parse_proto_try(buf)
        if isinstance(p, dict):
            c = p.get(8)
            if isinstance(c, str) and c.startswith("eyJ") and c.count(".") == 2:
                token = c; parsed = p; break
    if not token:
        m = re.search(rb"eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+", body)
        if not m: raise RuntimeError("no_JWT")
        token = m.group(0).decode("utf-8", "ignore")
    try:
        pb = token.split(".")[1]
        dj = json.loads(base64.urlsafe_b64decode(pb + "=" * (4 - len(pb) % 4)))
    except Exception:
        raise RuntimeError("JWT_decode_fail")
    acc = dj.get("account_id") or dj.get("external_id") or dj.get("uid")
    if not acc: raise RuntimeError("no_account_id")
    lock = str(dj.get("lock_region") or dj.get("noti_region") or "")
    surl = ""; st = int(time.time())
    if isinstance(parsed, dict):
        u = parsed.get(10)
        if isinstance(u, str) and u: surl = u
        stt = parsed.get(21)
        if stt and str(stt).isdigit(): st = int(stt)
    return {"account_id": str(acc), "lock_region": lock, "jwt": token, "server_url": surl, "server_time": st}

def _login_fields(profile, oid, at, lang, region, device_id, login_data=False):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    reg = str(region or "IND").upper()
    if profile == "max_profile":
        f = {3:now,4:"free fire",5:1,7:"2.133.21",8:"Android OS 10 / API-29 (QP1A.190711.020/1617006012)",9:"Handheld",10:"Vi India",11:"WIFI",12:1600,13:720,14:"320",15:"ARM64 FP ASIMD AES | 2301 | 8",16:2799,17:"PowerVR Rogue GE8320",18:"OpenGL ES 3.2 build 1.11@5425693",19:f"Google|{uuid.uuid4()}",20:"27.59.76.116",21:lang or "en",22:str(oid),23:"4",24:"Handheld",25:"realme RMX2189",26:reg,29:str(at),30:1,41:"Vi India",42:"WIFI",57:"1ac4b80ecf0478a44203bf8fac6120f5",60:19799,61:398,62:5056,64:630,65:19999,66:398,67:19799,73:1,74:"/data/app/com.dts.freefiremax-wM_nCGkPxQvCg13Ysj9JlQ==/lib/arm64",76:2,77:"38f4751a330688ab124c2c804cec90a5|/data/app/com.dts.freefiremax-wM_nCGkPxQvCg13Ysj9JlQ==/base.apk",78:2,79:2,81:"64",83:"2019118527",85:3,86:"OpenGLES3",87:3071,88:4,92:26920,93:"android_max",94:"KqsHT6NSaJMIoBpF19ueWylT2LLilQWlyDB5nQyQ2jsLu3lEd8JXKTxMx65YpoRiQkxpKiSBnUtmwpxCc5vDg6wfBGbnRWlykj7m2+kr9/ErkBD9",95:111207,96:'{"cur_rate":null,"support_etc2":true}',97:1,99:"0" if login_data else "4",100:"4",104:13135,105:1,106:"https://dl-tata.freefireind.in/live/ABHotUpdates/|https://core-tata.freefireind.in/live/ABHotUpdates/|b6756df94c9ff39b46f783f0998378a7",107:"1.ba9dc3de1bf701c3"}
        if login_data: f[90] = "New Delhi"; f[91] = "DL"
        return aes_encrypt(create_proto(f), REGISTER_AES_KEY, REGISTER_AES_IV)
    if profile == "v3_th":
        f = {3:now,4:"free fire",5:1,7:"1.132.21",8:"Android OS 10 / API-29 (QKQ1.190910.002/V12.5.3.0.QFGMIXM)",9:"Handheld",10:"Banglalink",11:"WIFI",12:1625,13:750,14:"480",15:"ARM64 FP ASIMD AES | 2208 | 8",16:3736,17:"Adreno (TM) 512",18:"OpenGL ES 3.2 V@415.0 (GIT@389f9e1, I4b4012dc33, 1605186217) (Date:11/12/20)",19:device_id,20:"103.123.168.247",21:"en",22:str(oid),23:"4",24:"Handheld",25:"Xiaomi Redmi Note 7",26:reg,29:str(at),30:1,41:"Banglalink",42:"WIFI",57:"7428b253defc164018c604a1ebbfebdf",60:51013,61:5607,62:3471,63:10,64:5751,65:51013,66:5751,67:51013,73:2,74:"/data/app/com.dts.freefireth-nEgDZj5QvYYPnCotpnFl8A==/lib/arm64",76:1,77:"2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-nEgDZj5QvYYPnCotpnFl8A==/base.apk",78:3,79:2,81:"64",83:"2019121489",86:"OpenGLES2",87:3071,88:4,92:8643,93:"android",94:"KqsHT0ON/tZL2/nZlhh0IpPba+i/fp/yRzmQMPDHXf3mvkLFBQrsme6WHtOLXga9MRCt7wXdiOEuyfWvj0kHjjpmth0=",95:1111107,96:'{"cur_rate":null,"support_etc2":false}',97:1,98:1,99:"0" if login_data else "4",100:"4",102:bytes.fromhex("165d4d15560a0f0537"),104:2910,105:1,106:"https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",107:"1.d730388340c30660"}
        if login_data: f[90] = "Oran"; f[91] = "31"; f[103] = 1
        return aes_encrypt(create_proto(f), REGISTER_AES_KEY, REGISTER_AES_IV)
    if profile == "v2_th":
        f = {3:now,4:"free fire",5:1,7:"1.135.2",8:"Android OS 9 / API-28 (PQ3A.190605.07291804/3793265)",9:"Handheld",10:"Grameenphone",11:"WIFI",12:1334,13:750,14:"240",15:"x86-64 SSE3 SSE4.1 SSE4.2 AVX | 2865 | 6",16:3003,17:"Adreno (TM) 750",18:"OpenGL ES 3.1 v1",19:f"Google|{uuid.uuid4()}",20:"127.0.0.1",21:"en",22:str(oid),23:"4",24:"Handheld",25:"Honor PGT-AN10",26:reg,29:str(at),30:1,41:"Grameenphone",42:"WIFI",57:"7428b253defc164018c604a1ebbfebdf",60:52692,61:47931,62:2519,63:726,64:24262,65:28234,66:50255,67:52692,73:2,74:"/data/app/com.dts.freefireth-VPWGe-4P0G_LGL5yj69Irw==/lib/arm64",76:1,77:"2005116b63d621a3d42d55a46afff998|/data/app/com.dts.freefireth-VPWGe-4P0G_LGL5yj69Irw==/base.apk",78:3,79:2,81:"64",83:"2019121489",85:3,86:"OpenGLES2",87:4095,88:4,92:14785,93:"android",94:"KqsHTxvCCrOkHI486SLJ8ykx7WNQBWhjELz2pcN2nc5mjG3DjK/bqKDt/GtxSvHwh9k2rre5VTnCP7gQoNJI3xwWxy4=",95:1111107,96:'{"cur_rate":[60,45,30],"support_etc2":false}',97:1,98:1,99:"0" if login_data else "4",100:"4",102:b"D\x01B\x15\x02ZYT\x19P^A_UC_\x11<\n\x03[\\\f)]_\"X\x04Ya\b\x046",104:9164,105:1,106:"https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|6a424c8e961f5b2ca2bb70259b5a2685",107:"1.ca0297f5195a4bdf"}
        if login_data: f[90] = "Oran"; f[91] = "31"; f[103] = 1
        return aes_encrypt(create_proto(f), REGISTER_AES_KEY, REGISTER_AES_IV)
    return None

_WORKING_PROF = {}
_PROF_LOCK = threading.Lock()

def _post_majorlogin(at, oid, lang, reg, device_id, preferred=None):
    login_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
    login_lang = _lang(login_reg) if login_reg != reg else lang
    grp = region_group(reg)
    with _PROF_LOCK:
        cached = _WORKING_PROF.get(grp)
    dflt = ["max_profile", "v3_th", "v2_th"] if grp == "IND" else ["v3_th", "v2_th", "max_profile"]
    order = ([cached] + [p for p in dflt if p != cached]) if cached in dflt else dflt
    servers = []
    for s in (preferred, region_server(reg), region_urls(reg).get("fallback_server", "").rstrip("/")):
        if s and s not in servers: servers.append(s)
    last = "ML_fail"
    for mbase in servers:
        for prof in order:
            _set_step(f"majorlogin_{prof}")
            body = _login_fields(prof, oid, at, login_lang, login_reg, device_id)
            if not body: continue
            mh = dict(MAJOR_HEADERS)
            mh["Host"] = mbase.split("//", 1)[-1].split("/", 1)[0]
            mh["X-GA-SV"] = str(int(time.time()))
            try:
                with ProxySession(retries=2) as ps:
                    r = ps.post(f"{mbase}/MajorLogin", headers=mh, data=body)
                dlog("MAJORLOGIN_RESP", f"prof={prof} base={mbase} status={r.status_code} size={len(r.content)}")
            except (RateLimitError, ProxyTunnelError):
                raise
            except Exception as e:
                last = f"ML_{prof}_exc: {type(e).__name__}: {str(e)[:60]}"
                dlog("MAJORLOGIN_EXC", f"prof={prof} {last}")
                continue
            if r.status_code == 200:
                try:
                    info = _parse_login(r.content)
                    with _PROF_LOCK:
                        _WORKING_PROF[grp] = prof
                    dlog("MAJORLOGIN_OK", f"acc={info['account_id']} prof={prof}")
                    return info, prof, mbase
                except Exception as e:
                    last = f"ML_parse_fail: {str(e)[:60]}"
                    dlog("MAJORLOGIN_PARSE_FAIL", f"prof={prof} {last}")
                    continue
            last = f"ML_{prof}_HTTP_{r.status_code} body={r.text[:60]}"
            dlog("MAJORLOGIN_FAIL", last)
    raise RuntimeError(last)

def _post_choose_region(jwt, region, mbase=None):
    _set_step("choose_region")
    region = str(region or "IND").upper()
    reg = _CHOOSE_ALIASES.get(region, region)
    cbase = (mbase or region_server(region)).rstrip("/")
    body = aes_encrypt(create_proto({1: reg}), REGISTER_AES_KEY, REGISTER_AES_IV)
    h = {
        "Host": cbase.split("//", 1)[-1].split("/", 1)[0], "User-Agent": Config.UNITY_UA,
        "Connection": "Keep-Alive", "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
        "Content-Type": "application/x-www-form-urlencoded", "Authorization": f"Bearer {jwt}",
        "X-Unity-Version": UNITY_VERSION, "X-GA": "v1 1", "X-GA-SV": str(int(time.time())),
        "ReleaseVersion": RELEASE_VERSION
    }
    with ProxySession(retries=2) as ps:
        r = ps.post(f"{cbase}/ChooseRegion", data=body, headers=h)
    dlog("CHOOSE_REGION", f"status={r.status_code}")
    if r.status_code != 200: raise RuntimeError(f"CR_HTTP_{r.status_code}")
    return True

def _majorlogin_lock(at, oid, lang, reg, device_id, preferred=None, bind_region=None):
    info, prof, used = _post_majorlogin(at, oid, lang, reg, device_id, preferred)
    if bind_region and (not info.get("lock_region") or info.get("lock_region", "").upper() != bind_region.upper()):
        try:
            _post_choose_region(info["jwt"], bind_region, used)
            info, prof, used = _post_majorlogin(at, oid, lang, reg, device_id, used)
        except (RateLimitError, ProxyTunnelError):
            raise
        except Exception as e:
            dlog("CHOOSE_REGION", f"skip: {str(e)[:50]}")
    return info, prof, used

def _getlogindata(jwt, oid, lang, reg, device_id, profile, server_url=None):
    _set_step("getlogindata")
    login_reg = LOGIN_REGION_OVERRIDES.get(reg, reg)
    login_lang = _lang(login_reg) if login_reg != reg else lang
    ru = region_urls(reg)
    bases = []
    for c in (_clean_base(ru.get("client", "")), _clean_base(server_url or ""), _clean_base(ru.get("fallback_client", ""))):
        if c and c not in bases: bases.append(c)
    body = _login_fields(profile, oid, jwt, login_lang, login_reg, device_id, login_data=True)
    if not body:
        body = _login_fields("v3_th", oid, jwt, login_lang, login_reg, device_id, login_data=True)
    last = "GLD_fail"
    for cbase in bases:
        gh = {
            "Host": cbase.replace("https://","").replace("http://","").split("/")[0],
            "User-Agent": Config.EQUIP_UA, "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
            "Authorization": f"Bearer {jwt}", "X-GA": "v1 1", "X-GA-SV": str(int(time.time())),
            "ReleaseVersion": RELEASE_VERSION, "Content-Type": "application/octet-stream",
            "X-Unity-Version": Config.EQUIP_UNITY_VERSION
        }
        try:
            with ProxySession(retries=2) as ps:
                r = ps.post(f"{cbase}/GetLoginData", headers=gh, data=body)
            dlog("GLD_RESP", f"base={cbase} status={r.status_code} size={len(r.content)}")
        except (RateLimitError, ProxyTunnelError):
            raise
        except Exception as e:
            last = f"GLD_exc: {type(e).__name__}: {str(e)[:60]}"
            dlog("GLD_EXC", last)
            continue
        if r.status_code == 200 and len(r.content) >= 20:
            dlog("GLD_OK", f"size={len(r.content)}")
            return True
        last = f"GLD_HTTP_{r.status_code} body={r.text[:60]}"
        dlog("GLD_FAIL", last)
    raise RuntimeError(last)

# ==================== CREATE ACCOUNT ====================
def create_account(region="IND"):
    reg = str(region or "IND").upper()
    lang = _lang(reg)
    password = gen_pwd()
    name, ntype = gen_name()
    proxy = getattr(_TLS, "fixed_proxy", "?")
    ip_lbl = proxy.split("@")[-1]
    dlog("CREATE_START", f"proxy={ip_lbl} region={reg} name={name}")
    try:
        uid, device_id, assigned, reg_acc, used_mbase, access_token, open_id = _register(reg, password, name)
        ml_info, used_prof, used_mbase = _majorlogin_lock(access_token, open_id, lang, reg, device_id, used_mbase, reg)
        acc_id = ml_info["account_id"] or reg_acc or ""
        mjwt = ml_info["jwt"]
        lock = ml_info["lock_region"] or reg
        final_nick = assigned or name
        if final_nick != name:
            ntype = "AUTO"
        # Fire bio asynchronously so worker immediately saves JSON & fires next proxy!
        BIO_POOL.submit_bio(mjwt, reg)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        acc = {
            "provider": Config.BRAND, "uid": str(uid), "password": password, "account_id": str(acc_id),
            "name": final_nick, "nickname": final_nick, "region": reg, "lock_region": lock,
            "created_at": ts, "date_created": ts, "jwt_token": mjwt,
            "server_url": region_urls(reg)["client"].rstrip("/"), "login_url": used_mbase,
            "client_url": region_urls(reg)["client"].rstrip("/"), "open_id": open_id,
            "access_token": access_token, "device_id": device_id, "bio": Config.BIO_TEXT,
            "name_type": ntype, "activation": True, "activated": True, "status": "ACTIVE"
        }
        dlog("CREATE_OK", f"uid={uid} acc_id={acc_id} proxy={ip_lbl}")
        return acc
    except RateLimitError as e:
        dlog("CREATE_RL", f"step={_get_step()} proxy={ip_lbl} {str(e)[:60]}")
        raise
    except (ProxyTunnelError, ForbiddenProxyError) as e:
        elog("CREATE_FAIL", f"step={_get_step()} proxy={ip_lbl} {type(e).__name__}: {str(e)[:120]}")
        raise
    except Exception as e:
        elog("CREATE_FAIL", f"step={_get_step()} proxy={ip_lbl} {type(e).__name__}: {str(e)[:120]}")
        raise RuntimeError(str(e))

# ==================== BAN CHECK ====================
def check_ban(acc):
    region = str(acc.get("region") or "IND").upper()
    uid = str(acc.get("uid", ""))
    password = acc.get("password", "")
    if not uid or not password:
        return False
    ip_reg = LOGIN_REGION_OVERRIDES.get(region, region)
    lang = _lang(ip_reg)
    hx = "0123456789abcdef"
    device_id = ("02-" + "".join(random.choice(hx) for _ in range(8)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(4)) + "-"
                 + "".join(random.choice(hx) for _ in range(12)))
    _set_step("ban_token")
    tok = json.dumps({
        "client_id": APP_ID, "client_secret": API_KEY, "client_type": 2,
        "device_id": device_id, "password": password, "response_type": "token", "uid": int(uid)
    }, separators=(",", ":"))
    h = dict(REG_HEADERS)
    h["User-Agent"] = ua(ip_reg)
    h["Cookie"] = random.choice(COOKIE_POOL)
    h["Authorization"] = f"Signature {sign(tok)}"
    r = _oauth_post("/api/v2/oauth/guest/token:grant", h, tok)
    if r.status_code == 429:
        raise RateLimitError("ban_token 429")
    if r.status_code != 200:
        return False
    j = r.json()
    if j.get("code") != 0:
        return False
    td = j.get("data") or {}
    if "access_token" not in td:
        return False
    at = td["access_token"]; oid = td["open_id"]
    try:
        ml_info, prof, mbase = _post_majorlogin(at, oid, lang, region, device_id)
    except (RateLimitError, ProxyTunnelError):
        raise
    except Exception:
        return False
    try:
        _getlogindata(ml_info["jwt"], oid, lang, region, device_id, prof, ml_info.get("server_url"))
        return True
    except (RateLimitError, ProxyTunnelError):
        raise
    except Exception:
        return False

# ==================== LATENCY-SORTED 2-PASS PROXY SCANNER ====================
def _test_single_ms(p, timeout=PROXY_TEST_TIMEOUT):
    t0 = time.time()
    s = None
    try:
        s = requests.Session()
        s.verify = False
        s.trust_env = False
        s.proxies = {"http": f"http://{p}", "https": f"http://{p}"}
        r = s.get("https://api.ipify.org/?format=json", timeout=timeout)
        if r.status_code == 200:
            return (time.time() - t0) * 1000.0
        return None
    except Exception:
        return None
    finally:
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

def _test_double_ms(p):
    ms = _test_single_ms(p)
    if ms is not None:
        return ms
    time.sleep(0.15)
    return _test_single_ms(p)

# ==================== CINEMATIC GRAPHICS & ANIMATIONS ====================
XIRUS_LOGO = [
    "██╗  ██╗ ██╗ ██████╗  ██╗   ██╗ ███████╗",
    "╚██╗██╔╝ ██║ ██╔══██╗ ██║   ██║ ██╔════╝",
    " ╚███╔╝  ██║ ██████╔╝ ██║   ██║ ███████╗",
    " ██╔██╗  ██║ ██╔══██╗ ██║   ██║ ╚════██║",
    "██╔╝ ██╗ ██║ ██║  ██║ ╚██████╔╝ ███████║",
    "╚═╝  ╚═╝ ╚═╝ ╚═╝  ╚═╝  ╚═════╝  ╚══════╝",
]

PALETTES = [
    ("CYBER NEON",    (0, 240, 255),  (120, 90, 255), (255, 0, 220)),
    ("CRIMSON PULSE", (255, 35, 75),  (255, 130, 30), (0, 220, 255)),
    ("HYPER EMERALD", (0, 255, 160),  (0, 210, 255),  (165, 80, 255)),
    ("ROYAL PLASMA",  (255, 0, 190),  (125, 65, 255), (0, 245, 255)),
]

def _lerp_rgb(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (
        c1[0] + (c2[0] - c1[0]) * t,
        c1[1] + (c2[1] - c1[1]) * t,
        c1[2] + (c2[2] - c1[2]) * t,
    )

def _tri_color(pal, t):
    _, c1, c2, c3 = pal
    t = t % 1.0
    if t < 0.5:
        return _lerp_rgb(c1, c2, t * 2.0)
    return _lerp_rgb(c2, c3, (t - 0.5) * 2.0)

def _colorize_logo_line(line, row_idx, t, pal, scan_x=-10, glitch=False):
    out = []
    n = len(line)
    glitch_chars = "░▒▓█╬╠╣╩╦"
    for i, ch in enumerate(line):
        if ch == " ":
            out.append(" ")
            continue
        if glitch and random.random() < 0.22:
            ch = random.choice(glitch_chars)
        dist = abs(i - scan_x)
        if dist < 2.2:
            out.append(f"{B}{WHITE}{ch}{R}")
        elif dist < 4.5:
            out.append(f"{B}{CYAN}{ch}{R}")
        else:
            phase = (i / max(1, n)) * 0.65 + row_idx * 0.08 + t * 0.35
            cr, cg, cb = _tri_color(pal, phase)
            out.append(f"{B}{rgb(cr, cg, cb)}{ch}{R}")
    return "".join(out)

def _wave_line(width, t, pal, phase_shift=0.0):
    chars = "·.:-=+*#%@"
    out = []
    for x in range(width):
        v = 0.5 + 0.5 * math.sin(x * 0.22 - t * 6.0 + phase_shift) * math.cos(x * 0.07 + t * 2.3)
        idx = int(v * (len(chars) - 1))
        cr, cg, cb = _tri_color(pal, (x / max(1, width)) + t * 0.25)
        out.append(f"{rgb(cr, cg, cb)}{chars[idx]}")
    return "".join(out) + R

def clear_screen():
    sys.stdout.write("\033[2J\033[H")
    sys.stdout.flush()

def page_swipe(title="LOADING", direction="right", accent=CYAN):
    cols, rows = term_size()
    w = min(cols, 84)
    h = min(rows, 22)
    steps = 14
    mid_row = h // 2
    sys.stdout.write(HIDE_CUR)
    try:
        for step in range(steps + 1):
            frac = step / float(steps)
            pos = int(frac * w) if direction == "right" else int((1.0 - frac) * w)
            buf = ["\033[H"]
            for r in range(h):
                line = []
                if r == mid_row - 1:
                    bar_txt = center_str(f"═══  XIRUS MODZ  ::  {title}  ═══", w)
                    raw_bar = _ANSI.sub("", bar_txt)
                    for x in range(w):
                        d = abs(x - pos)
                        ch = raw_bar[x] if x < len(raw_bar) else " "
                        if d == 0:
                            line.append(f"{B}{WHITE}█{R}")
                        elif d <= 2:
                            line.append(f"{B}{accent}▓{R}")
                        elif d <= 5:
                            line.append(f"{B}{MAGENTA}{ch}{R}")
                        elif (direction == "right" and x < pos) or (direction != "right" and x > pos):
                            line.append(f"{B}{WHITE}{ch}{R}")
                        else:
                            line.append(" ")
                else:
                    edge = max(0, min(w - 1, pos + (r - mid_row) // 2))
                    for x in range(w):
                        d = x - edge
                        if d == 0:
                            line.append(f"{B}{WHITE}┃{R}")
                        elif -2 <= d <= 2:
                            line.append(f"{accent}░{R}")
                        elif -4 <= d <= 4:
                            line.append(f"{PURPLE}·{R}")
                        else:
                            line.append(" ")
                buf.append("".join(line) + "\033[K\r\n")
            buf.append("\033[J")
            sys.stdout.write("".join(buf))
            sys.stdout.flush()
            time.sleep(0.018)
    finally:
        sys.stdout.write("\033[2J\033[H" + SHOW_CUR)
        sys.stdout.flush()

def render_intro_frame(elapsed, duration, scan_state):
    cols, _ = term_size()
    bw = min(78, max(54, cols - 2))
    inner = bw - 2
    pct = min(1.0, elapsed / max(0.001, duration))

    pal_idx = int((elapsed / 2.5)) % len(PALETTES)
    pal = PALETTES[pal_idx]
    pal_name = pal[0]

    if elapsed < 2.2:
        phase_txt = "INITIALIZING HYPER-SAFE CORE"
        glitch = True
        reveal = min(len(XIRUS_LOGO), int((elapsed / 2.0) * len(XIRUS_LOGO)) + 1)
        scan_x = -10
    elif elapsed < 5.2:
        phase_txt = "SORTING FASTEST PROXIES BY MS"
        glitch = (elapsed < 2.6)
        reveal = len(XIRUS_LOGO)
        scan_x = ((elapsed - 2.2) / 1.5) * 46 % 52 - 4
    elif elapsed < 8.4:
        phase_txt = "ARMING FAIR FIFO + 30s 429 SHIELD"
        glitch = False
        reveal = len(XIRUS_LOGO)
        scan_x = ((elapsed - 5.2) / 1.2) * 46 % 52 - 4
    else:
        phase_txt = "ALL PROXIES ARMED :: HYPER READY"
        glitch = False
        reveal = len(XIRUS_LOGO)
        scan_x = 20 if int(elapsed * 12) % 2 == 0 else -10

    border_c = rgb(*_tri_color(pal, elapsed * 0.35))
    top_border = f"{border_c}╔{'═'*inner}╗{R}"
    mid_border = f"{border_c}╠{'═'*inner}╣{R}"
    bot_border = f"{border_c}╚{'═'*inner}╝{R}"

    def frame_row(content):
        return f"{border_c}║{R}{pad_str(clip_ansi(content, inner), inner)}{border_c}║{R}"

    tested = scan_state["tested"]
    total = scan_state["total"]
    alive = scan_state["alive_count"]
    saved = scan_state["saved"]
    done = scan_state["done"]

    bar_w = max(20, min(38, inner - 24))
    filled = int(bar_w * pct)
    bar_parts = []
    for i in range(bar_w):
        if i < filled:
            cr, cg, cb = _tri_color(pal, i / max(1, bar_w) + elapsed * 0.4)
            bar_parts.append(f"{rgb(cr, cg, cb)}█")
        else:
            bar_parts.append(f"{DIM}░")
    bar = "".join(bar_parts) + R

    wave_top = _wave_line(inner - 2, elapsed, pal, 0.0)
    wave_bot = _wave_line(inner - 2, elapsed, pal, 1.8)

    if saved:
        px_status = f"{GREEN}{B}SAVED working.txt ({alive}/{total} ALIVE -> SPEED SORTED){R}"
    elif done:
        px_status = f"{CYAN}{B}RANKING & SAVING {alive} ALIVE PROXIES...{R}"
    else:
        spin = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[int(elapsed * 14) % 10]
        px_status = f"{YELLOW}{spin} SCANNING {tested}/{total}  {GREEN}ALIVE: {alive}{R}"

    lines = [
        top_border,
        frame_row(" " + wave_top),
        frame_row(center_str(f"{DIM}▸{R} {B}{WHITE}X I R U S   H Y P E R - S A F E   P A R A L L E L   v7.0{R} {DIM}◂{R}", inner)),
        frame_row(""),
    ]
    for r_idx, raw_line in enumerate(XIRUS_LOGO):
        if r_idx < reveal:
            colored = _colorize_logo_line(raw_line, r_idx, elapsed, pal, scan_x=scan_x, glitch=glitch)
            lines.append(frame_row(center_str(colored, inner)))
        else:
            rain = "".join(random.choice("01·: ") for _ in range(40))
            lines.append(frame_row(center_str(f"{DIM}{rain}{R}", inner)))

    lines.extend([
        frame_row(""),
        frame_row(center_str(f"{B}{MAGENTA}HASAN ᴍᴏᴅᴢ{R}  {DIM}|{R}  {CYAN}100% ALL PROXIES{R}  {DIM}|{R}  {YELLOW}429=30s{R}  {DIM}|{R}  {GREEN}SAFE JSON{R}", inner)),
        frame_row(" " + wave_bot),
        mid_border,
        frame_row(f"  {B}{WHITE}THEME  :{R} {border_c}{B}{pal_name:<15}{R}  {B}{WHITE}STAGE :{R} {CYAN}{phase_txt}{R}"),
        frame_row(f"  {B}{WHITE}PROXIES:{R} {px_status}"),
        frame_row(f"  {B}{WHITE}BOOT   :{R} [{bar}] {YELLOW}{B}{pct*100:5.1f}%{R} {DIM}({elapsed:4.1f}s/{duration:.0f}s){R}"),
        bot_border,
    ])
    return lines

def run_cinematic_intro_and_scan(raw_proxies):
    """Plays 10s smooth cinematic XIRUS intro while 2-pass latency-scanning & saving proxies."""
    global PROXY_RAW_COUNT
    PROXY_RAW_COUNT = len(raw_proxies)
    state = {"alive_pairs": [], "alive_count": 0, "tested": 0, "total": len(raw_proxies), "done": False, "saved": False}
    rlock = threading.Lock()

    def _check_one(p):
        ms = _test_double_ms(p)
        with rlock:
            state["tested"] += 1
            if ms is not None:
                state["alive_pairs"].append((ms, p))
                state["alive_count"] = len(state["alive_pairs"])

    def _bg_scan():
        if raw_proxies:
            with ThreadPoolExecutor(max_workers=min(300, max(60, len(raw_proxies)))) as pool:
                futs = [pool.submit(_check_one, p) for p in raw_proxies]
                for _ in as_completed(futs):
                    pass
        with rlock:
            # Fastest proxies first!
            pairs = sorted(state["alive_pairs"], key=lambda x: x[0])
            alive_sorted = [p for _, p in pairs]
            state["done"] = True
        if alive_sorted:
            save_working_proxies(alive_sorted)
            PX_MGR.set_pool(alive_sorted)
        else:
            PX_MGR.set_pool(raw_proxies)
        with rlock:
            state["saved"] = True

    threading.Thread(target=_bg_scan, daemon=True).start()

    sys.stdout.write("\033[2J\033[H" + HIDE_CUR)
    sys.stdout.flush()
    t0 = time.time()
    try:
        while True:
            elapsed = time.time() - t0
            with rlock:
                snap = {
                    "tested": state["tested"],
                    "total": state["total"],
                    "alive_count": state["alive_count"],
                    "done": state["done"],
                    "saved": state["saved"]
                }
            lines = render_intro_frame(min(elapsed, INTRO_DURATION), INTRO_DURATION, snap)
            _, rows = term_size()
            top_pad = max(0, (rows - len(lines)) // 3)
            out = ["\033[H"] + ["\033[K\r\n"] * top_pad
            for ln in lines:
                out.append(" " + ln + "\033[K\r\n")
            out.append("\033[J")
            sys.stdout.write("".join(out))
            sys.stdout.flush()

            if elapsed >= INTRO_DURATION and snap["saved"]:
                break
            time.sleep(0.05)
    finally:
        sys.stdout.write(SHOW_CUR)
        sys.stdout.flush()

    return PX_MGR.size()

# ==================== LIVE DASHBOARD UI ====================
def box_line(txt, bw):
    inner = bw - 2
    clipped = clip_ansi(txt, inner)
    return f"{CYAN}│{R}{pad_str(clipped, inner)}{CYAN}│{R}"

def render_dashboard_lines():
    bw = get_box_w()
    inner = bw - 2
    with _STATS_LOCK:
        s = dict(_STATS)
    with _ERR_LOCK:
        err_hist = list(_ERR_HISTORY)
    with _RECENT_LOCK:
        recent = list(_RECENT)

    firing, rest_429, rest_other, ready, used_uniq, px_total = PX_MGR.snapshot()
    elapsed = max(0.001, time.time() - s["start_time"])
    done_cnt = s["created"] if s["mode"] == "gen" else (s["created"] + s["failed"])
    speed = s["created"] / elapsed
    pct = (done_cnt / s["total"] * 100.0) if s["total"] > 0 else 0.0
    bar_w = max(14, min(32, inner - 36))
    filled = int(bar_w * min(1.0, pct / 100.0))
    pbar = f"{GREEN}{'█'*filled}{DIM}{'░'*(bar_w-filled)}{R}"

    mode_tag = "ULTRA-FAST ALL-PROXY GEN" if s["mode"] == "gen" else "ALL-PROXY BAN CHECK"
    lines = [
        f"{CYAN}┌{'─'*inner}┐{R}",
        box_line(f"  {B}{WHITE}XIRUS MODZ v7.0{R}  {MAGENTA}[{mode_tag}]{R}  {DIM}|{R}  {CYAN}REG:{s['region']}{R}", bw),
        f"{CYAN}├{'─'*inner}┤{R}",
        box_line(f"  {WHITE}PROG   :{R} [{pbar}] {GREEN}{B}{done_cnt}/{s['total']}{R} ({YELLOW}{pct:5.1f}%{R})", bw),
        box_line(f"  {WHITE}SPEED  :{R} {CYAN}{B}{speed:.2f}/s{R} ({speed*60:.0f}/m)  {WHITE}JSON:{R} {GREEN}{B}{s['saved']}{R}  {WHITE}BIO:{R} {MAGENTA}{s['bio_ok']}{R}  {WHITE}TIME:{R} {elapsed:.0f}s", bw),
        box_line(f"  {WHITE}PROXIES:{R} {GREEN}FIRE:{firing}{R}  {YELLOW}REST30s:{rest_429}{R}  {ORANGE}COOL:{rest_other}{R}  {CYAN}READY:{ready}{R}  {WHITE}USED:{B}{used_uniq}/{px_total}{R}", bw),
        box_line(f"  {WHITE}EVENTS :{R} {YELLOW}429s:{s['rate_limits']}{R}  {ORANGE}NET:{s['net_errs']}{R}  {RED}RETRIES:{s['retries']} (∞){R}  {WHITE}WORKERS:{R} {s['workers']}", bw),
        f"{CYAN}├{'─'*inner}┤{R}",
        box_line(f"  {GREEN}{B}LIVE FEED (INSTANT SAFE JSON + ASYNC BIO):{R}", bw),
    ]
    rec_slice = recent[-5:]
    for r in rec_slice:
        lines.append(box_line(r, bw))
    for _ in range(5 - len(rec_slice)):
        lines.append(box_line("", bw))

    lines.append(f"{CYAN}├{'─'*inner}┤{R}")
    lines.append(box_line(f"  {RED}{B}LIVE ERRORS (LAST 3):{R}  {DIM}[Full log -> xirus.txt]{R}", bw))
    eh = err_hist[-3:]
    if not eh:
        lines.append(box_line(f"  {GREEN}Clean run — zero errors{R}", bw))
        lines.append(box_line("", bw))
        lines.append(box_line("", bw))
    else:
        for e_line in eh:
            lines.append(box_line("  " + e_line, bw))
        for _ in range(3 - len(eh)):
            lines.append(box_line("", bw))
    lines.append(f"{CYAN}└{'─'*inner}┘{R}")
    lines.append(f"  {DIM}Ctrl+C stops safely, saves 100% valid JSON + .bak backup{R}")
    return lines

def redraw():
    with _PRINT_LOCK:
        try:
            lines = render_dashboard_lines()
            buf = ["\033[H"]
            for line in lines:
                buf.append(line + "\033[K\r\n")
            buf.append("\033[J")
            sys.stdout.write("".join(buf))
            sys.stdout.flush()
        except Exception:
            pass

def _redraw_loop():
    while not _REDRAW_STOP.is_set():
        _REDRAW_WAKE.wait(timeout=0.15)
        _REDRAW_WAKE.clear()
        redraw()

def start_dashboard():
    _REDRAW_STOP.clear()
    with _PRINT_LOCK:
        sys.stdout.write("\033[2J\033[H" + HIDE_CUR)
        sys.stdout.flush()
    threading.Thread(target=_redraw_loop, daemon=True).start()
    _REDRAW_WAKE.set()
    time.sleep(0.12)

def stop_dashboard():
    _REDRAW_STOP.set()
    _REDRAW_WAKE.set()
    time.sleep(0.22)
    with _PRINT_LOCK:
        sys.stdout.write(SHOW_CUR)
        sys.stdout.flush()

# ==================== BANNER & MENU ====================
def banner():
    bw = get_box_w()
    inner = bw - 2
    print(f"{CYAN}╔{'═'*inner}╗{R}")
    for i, ln in enumerate(XIRUS_LOGO):
        colored = _colorize_logo_line(ln, i, 0.2, PALETTES[0], scan_x=-10, glitch=False)
        print(f"{CYAN}║{R}{pad_str(center_str(colored, inner), inner)}{CYAN}║{R}")
    print(f"{CYAN}╠{'═'*inner}╣{R}")
    status = f"{GREEN}PROXIES: {PX_MGR.size()}/{PROXY_RAW_COUNT}{R}  {DIM}|{R}  {CYAN}FAIR ALL-PROXY FIFO{R}  {DIM}|{R}  {YELLOW}429=30s{R}  {DIM}|{R}  {MAGENTA}SAFE JSON{R}"
    print(f"{CYAN}║{R}{pad_str(center_str(status, inner), inner)}{CYAN}║{R}")
    print(f"{CYAN}╚{'═'*inner}╝{R}\n")

def menu():
    bw = min(60, get_box_w())
    inner = bw - 2
    print(f"{CYAN}┌{'─'*inner}┐{R}")
    print(f"{CYAN}│{R}{pad_str(center_str(f'{MAGENTA}{B}XIRUS MODZ CONTROL PANEL v7.0 ULTRA{R}', inner), inner)}{CYAN}│{R}")
    print(f"{CYAN}├{'─'*inner}┤{R}")
    items = [
        (GREEN,   "[1]", "ULTRA-FAST ALL-PROXY GEN (SAFE JSON)"),
        (YELLOW,  "[2]", "VIEW SAVED ACCOUNTS (JSON)"),
        (MAGENTA, "[3]", "BAN CHECK (ALL PROXIES) -> UNBAN.JSON"),
        (CYAN,    "[4]", "RE-SCAN & RANK PROXIES BY SPEED (10s)"),
        (RED,     "[0]", "EXIT"),
    ]
    for col, key, label in items:
        row = f"  {col}{B}{key}{R}  {WHITE}{label}{R}"
        print(f"{CYAN}│{R}{pad_str(clip_ansi(row, inner), inner)}{CYAN}│{R}")
    print(f"{CYAN}└{'─'*inner}┘{R}\n")

def prompt(m):
    return input(f"{YELLOW}{B}▸ {m}{R} ")

# ==================== HYPER-PARALLEL FAIR ALL-PROXY ENGINE ====================
def run_all_proxy_generation(total_count, region, max_workers):
    """
    Hyper-Fast Fair All-Proxy Engine:
    - Fires ALL alive proxies in parallel with micro-staggered safe ramp-up (0 socket burst).
    - Strict FIFO rotation: after EVERY account, proxy goes to back of queue and worker
      picks the NEXT freshest proxy -> EVERY SINGLE PROXY is used evenly, slashing 429s!
    - Persistent per-proxy Keep-Alive sessions -> zero wasted TLS re-handshakes!
    - Exact 30s rest ONLY on proxies that hit HTTP 429; all other proxies keep firing.
    - Unlimited retries until total_count accounts are created & atomically saved to JSON.
    """
    PX_MGR.reset_for_run()
    task_q = queue.Queue()
    for i in range(total_count):
        task_q.put(i)

    workers_n = min(max_workers, PX_MGR.size(), total_count)
    if workers_n <= 0:
        return

    def worker(worker_idx):
        # Smooth micro-stagger prevents Android/Termux socket burst on first 0.5s
        if worker_idx > 0 and LAUNCH_STAGGER > 0:
            delay = min(1.0, worker_idx * LAUNCH_STAGGER)
            if STOP.wait(delay):
                return

        last_proxy = None
        while not STOP.is_set():
            try:
                task_q.get_nowait()
            except queue.Empty:
                return

            # Unlimited retries until this 1 account succeeds or STOP
            while not STOP.is_set():
                cur_proxy, cur_sess = PX_MGR.acquire(exclude=last_proxy, wait_timeout=0.35)
                if cur_proxy is None:
                    continue

                _TLS.fixed_proxy = cur_proxy
                _TLS.fixed_session = cur_sess
                ip_lbl = cur_proxy.split("@")[-1]
                released = False
                try:
                    acc = create_account(region=region)
                    # Release proxy to BACK of FIFO immediately so next worker rotates cleanly
                    PX_MGR.release_success(cur_proxy)
                    released = True
                    last_proxy = cur_proxy

                    save_instant(acc)
                    stats_inc("created")
                    nick = ascii_nick(acc["nickname"])[:14]
                    recent_add(f"  {GREEN}[OK]{R} {WHITE}{acc['uid']}{R} {CYAN}{nick:<14}{R} {DIM}ID={acc['account_id']}{R} {GREEN}{B}JSON{R}")
                    break
                except RateLimitError:
                    stats_inc("rate_limits")
                    stats_inc("retries")
                    step = _get_step()
                    set_err(f"{step} 429 ({ip_lbl}) -> 30s rest")
                    recent_add(f"  {YELLOW}[429]{R} {step} {ip_lbl} {DIM}rest 30s{R}")
                    PX_MGR.release_429(cur_proxy, RL_WAIT)
                    released = True
                    last_proxy = cur_proxy
                except ForbiddenProxyError:
                    stats_inc("retries")
                    set_err(f"majorreg FORBIDDEN ({ip_lbl}) -> 5m cool")
                    recent_add(f"  {ORANGE}[BLK]{R} {ip_lbl} {DIM}geo-blocked (5m){R}")
                    PX_MGR.release_cooldown(cur_proxy, FORBIDDEN_WAIT, reason="blk")
                    released = True
                    last_proxy = cur_proxy
                except ProxyTunnelError as e:
                    stats_inc("net_errs")
                    stats_inc("retries")
                    step = _get_step()
                    set_err(f"{step}: {str(e)[:54]}")
                    PX_MGR.release_net_error(cur_proxy)
                    released = True
                    last_proxy = cur_proxy
                except Exception as e:
                    stats_inc("retries")
                    step = _get_step()
                    err_s = str(e).replace("\n", " ")[:50]
                    set_err(f"{step}: {err_s}")
                    recent_add(f"  {RED}[RETRY]{R} {step}: {err_s[:36]}")
                    PX_MGR.release_ready(cur_proxy)
                    released = True
                    last_proxy = cur_proxy
                    time.sleep(0.25)
                finally:
                    if not released:
                        PX_MGR.release_ready(cur_proxy)

    worker_threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(workers_n)]
    for w in worker_threads:
        w.start()
    try:
        while any(w.is_alive() for w in worker_threads):
            for w in worker_threads:
                w.join(timeout=0.15)
    except KeyboardInterrupt:
        STOP.set()
        set_err("Stopped safely (Ctrl+C) — flushing JSON & backups...")
        for w in worker_threads:
            w.join(timeout=1.5)

    # Flush 100% of created accounts to valid JSON + brief drain for pending async bios
    JSON_WRITER.flush()
    BIO_POOL.drain(timeout=2.5)

# ==================== FLOWS ====================
def view_accounts():
    page_swipe("SAVED ACCOUNTS", direction="right", accent=YELLOW)
    banner()
    print(f"{MAGENTA}{B}  SAVED ACCOUNTS (JSON){R}\n")
    accs = load_all_accounts()
    if not accs:
        print(f"  {YELLOW}No accounts saved yet.{R}")
        prompt("\nPress Enter to return...")
        page_swipe("MAIN MENU", direction="left", accent=CYAN)
        return
    byr = {}
    for a in accs:
        byr.setdefault(a.get("region", "?"), []).append(a)
    for r in sorted(byr):
        fp = os.path.join(ACC_DIR, f"Accounts-{r}.json")
        print(f"  {CYAN}{B}Region {r} ({len(byr[r])}) -> {DIM}{fp}{R}")
        for i, a in enumerate(byr[r], 1):
            print(f"    {GREEN}{i:>4}.{R} {WHITE}UID={a.get('uid','?')}  NICK={ascii_nick(a.get('nickname','?'))}  ID={a.get('account_id','?')}{R}")
    print(f"\n  {GREEN}{B}TOTAL SAVED: {len(accs)}{R}")
    prompt("\nPress Enter to return...")
    page_swipe("MAIN MENU", direction="left", accent=CYAN)

def generate_flow():
    page_swipe("ULTRA GENERATOR", direction="right", accent=GREEN)
    banner()
    if PX_MGR.size() == 0:
        print(f"  {RED}No proxies loaded. Running 10s scan...{R}")
        run_cinematic_intro_and_scan(load_all_proxies())
        if PX_MGR.size() == 0:
            print(f"  {RED}No alive proxies available.{R}")
            prompt("\nPress Enter...")
            return

    total_alive = PX_MGR.size()
    print(f"  {GREEN}{B}ULTRA-FAST SAFE ALL-PROXY SETUP{R}")
    print(f"  {CYAN}Alive Proxies : {GREEN}{B}{total_alive}{R}  {DIM}|  Rotation: {CYAN}100% Fair FIFO{R}  {DIM}|  429 Rest: {YELLOW}30s{R}\n")

    region = prompt("Region (default BD):").strip().upper() or "IND"
    while True:
        try:
            count = int(prompt("Total Count:").strip())
            if count > 0:
                break
        except ValueError:
            pass
        print(f"  {RED}Invalid count! Number daalo.{R}")

    # Default fires ALL alive proxies in parallel (up to count)
    dflt_workers = min(total_alive, count)
    while True:
        try:
            raw_w = prompt(f"Parallel Proxies to Fire (Enter = ALL {dflt_workers}):").strip()
            workers = int(raw_w) if raw_w else dflt_workers
            if workers > 0:
                workers = min(workers, total_alive, count)
                break
        except ValueError:
            pass
        print(f"  {RED}Invalid number!{R}")

    STOP.clear()
    stats_init(
        total=count,
        workers=workers,
        pa=total_alive,
        pt=max(PROXY_RAW_COUNT, total_alive),
        mode="gen",
        region=region
    )

    page_swipe(f"FIRING {workers} PROXIES", direction="right", accent=CYAN)
    start_dashboard()
    try:
        run_all_proxy_generation(count, region, workers)
    except KeyboardInterrupt:
        STOP.set()
        JSON_WRITER.flush()
    time.sleep(0.25)
    stop_dashboard()

    with _STATS_LOCK:
        s = dict(_STATS)
    _, _, _, _, used_uniq, px_tot = PX_MGR.snapshot()
    elapsed = max(0.001, time.time() - s["start_time"])
    speed = s["saved"] / elapsed
    saved_path = os.path.join(ACC_DIR, f"Accounts-{region}.json")
    eqp_path = os.path.join(EQP_DIR, f"Equipped-{region}.json")

    page_swipe("COMPLETE", direction="left", accent=GREEN)
    banner()
    bw = min(70, get_box_w())
    inner = bw - 2
    print(f"{GREEN}{B}┌{'─'*inner}┐{R}")
    print(f"{GREEN}{B}│{pad_str(center_str('GENERATION COMPLETE (SAFE JSON VERIFIED)', inner), inner)}│{R}")
    print(f"{GREEN}{B}├{'─'*inner}┤{R}")
    rows_out = [
        ("Saved JSON  ", f"{GREEN}{B}{s['saved']}/{s['total']}{R}  {DIM}(+ .bak backup){R}"),
        ("Bio Updated ", f"{MAGENTA}{s['bio_ok']}{R}  {DIM}(async non-blocking){R}"),
        ("Proxies Used", f"{CYAN}{B}{used_uniq}/{px_tot}{R}  {DIM}(fair FIFO, 0 collisions){R}"),
        ("429 Rests   ", f"{YELLOW}{s['rate_limits']} (30s per-proxy only){R}"),
        ("Net Drops   ", f"{ORANGE}{s['net_errs']}{R}"),
        ("Retries     ", f"{WHITE}{s['retries']} (Unlimited Mode){R}"),
        ("Time        ", f"{WHITE}{elapsed:.1f}s{R}"),
        ("Speed       ", f"{CYAN}{B}{speed:.2f}/s ({speed*60:.0f}/min){R}"),
        ("Accounts    ", f"{WHITE}{saved_path}{R}"),
        ("Equipped    ", f"{WHITE}{eqp_path}{R}"),
        ("Log file    ", f"{DIM}{XIRUS_LOG}{R}"),
    ]
    for k, v in rows_out:
        line = f"  {YELLOW}{k}: {v}"
        print(f"{GREEN}│{R}{pad_str(clip_ansi(line, inner), inner)}{GREEN}│{R}")
    print(f"{GREEN}{B}└{'─'*inner}┘{R}")
    prompt("\nPress Enter to return...")
    page_swipe("MAIN MENU", direction="left", accent=CYAN)

def ban_check_flow():
    page_swipe("BAN CHECKER", direction="right", accent=MAGENTA)
    banner()
    print(f"  {MAGENTA}{B}ALL-PROXY BAN CHECK  ->  UNBAN.JSON{R}\n")
    accounts = load_all_accounts()
    if not accounts:
        print(f"  {RED}No saved accounts found.{R}")
        prompt("\nPress Enter to return...")
        page_swipe("MAIN MENU", direction="left", accent=CYAN)
        return
    if PX_MGR.size() == 0:
        run_cinematic_intro_and_scan(load_all_proxies())

    total_alive = PX_MGR.size()
    print(f"  {WHITE}Total accounts : {B}{len(accounts)}{R}")
    print(f"  {WHITE}Alive proxies  : {GREEN}{B}{total_alive}{R}\n")

    dflt_w = min(total_alive, len(accounts))
    while True:
        try:
            raw_w = prompt(f"Parallel Proxies (Enter = ALL {dflt_w}):").strip()
            workers = int(raw_w) if raw_w else dflt_w
            if workers > 0:
                workers = min(workers, total_alive, len(accounts))
                break
        except ValueError:
            pass

    STOP.clear()
    PX_MGR.reset_for_run()
    stats_init(
        total=len(accounts),
        workers=workers,
        pa=total_alive,
        pt=max(PROXY_RAW_COUNT, total_alive),
        mode="ban",
        region="ALL"
    )

    page_swipe(f"CHECKING {len(accounts)} IDs", direction="right", accent=MAGENTA)
    start_dashboard()
    unbanned = []
    banned = []
    lock = threading.Lock()
    task_q = queue.Queue()
    for a in accounts:
        task_q.put(a)

    def worker(worker_idx):
        if worker_idx > 0 and LAUNCH_STAGGER > 0:
            if STOP.wait(min(1.0, worker_idx * LAUNCH_STAGGER)):
                return
        last_proxy = None
        while not STOP.is_set():
            try:
                acc = task_q.get_nowait()
            except queue.Empty:
                return
            while not STOP.is_set():
                cur_proxy, cur_sess = PX_MGR.acquire(exclude=last_proxy, wait_timeout=0.35)
                if cur_proxy is None:
                    continue
                _TLS.fixed_proxy = cur_proxy
                _TLS.fixed_session = cur_sess
                ip_lbl = cur_proxy.split("@")[-1]
                released = False
                try:
                    ok = check_ban(acc)
                    PX_MGR.release_success(cur_proxy)
                    released = True
                    last_proxy = cur_proxy
                    if ok:
                        with lock:
                            unbanned.append(acc)
                        stats_inc("created")
                        stats_inc("saved")
                        nick = ascii_nick(acc.get("nickname", ""))[:14]
                        recent_add(f"  {GREEN}[UNB]{R} {acc.get('uid')} {nick} {GREEN}UNBANNED{R}")
                    else:
                        with lock:
                            banned.append(acc)
                        stats_inc("failed")
                        recent_add(f"  {RED}[BAN]{R} {acc.get('uid')} {DIM}banned{R}")
                    break
                except RateLimitError:
                    stats_inc("rate_limits")
                    stats_inc("retries")
                    set_err(f"ban 429 ({ip_lbl}) -> 30s rest")
                    PX_MGR.release_429(cur_proxy, RL_WAIT)
                    released = True
                    last_proxy = cur_proxy
                except ProxyTunnelError as e:
                    stats_inc("net_errs")
                    stats_inc("retries")
                    set_err(f"ban net ({ip_lbl}): {str(e)[:40]}")
                    PX_MGR.release_net_error(cur_proxy)
                    released = True
                    last_proxy = cur_proxy
                except Exception as e:
                    stats_inc("retries")
                    set_err(f"ban err: {str(e)[:45]}")
                    PX_MGR.release_ready(cur_proxy)
                    released = True
                    last_proxy = cur_proxy
                    time.sleep(0.3)
                finally:
                    if not released:
                        PX_MGR.release_ready(cur_proxy)

    worker_threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(workers)]
    for w in worker_threads:
        w.start()
    try:
        while any(w.is_alive() for w in worker_threads):
            for w in worker_threads:
                w.join(timeout=0.15)
    except KeyboardInterrupt:
        STOP.set()
        for w in worker_threads:
            w.join(timeout=1.5)

    time.sleep(0.25)
    stop_dashboard()

    existing = {}
    if os.path.exists(UNBAN_FILE):
        try:
            with open(UNBAN_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    for a in data:
                        existing[str(a.get("uid"))] = a
        except Exception:
            pass
    for a in unbanned:
        existing[str(a["uid"])] = a
    try:
        _atomic_write_json_direct(UNBAN_FILE, list(existing.values()))
    except Exception as e:
        elog("UNBAN_SAVE_ERR", str(e))

    page_swipe("BAN CHECK DONE", direction="left", accent=MAGENTA)
    banner()
    bw = min(58, get_box_w())
    inner = bw - 2
    print(f"{MAGENTA}{B}┌{'─'*inner}┐{R}")
    print(f"{MAGENTA}{B}│{pad_str(center_str('BAN CHECK COMPLETE', inner), inner)}│{R}")
    print(f"{MAGENTA}{B}├{'─'*inner}┤{R}")
    print(f"{MAGENTA}│{R}{pad_str(f'  {GREEN}Unbanned : {WHITE}{B}{len(unbanned)}{R}', inner)}{MAGENTA}│{R}")
    print(f"{MAGENTA}│{R}{pad_str(f'  {RED}Banned   : {WHITE}{B}{len(banned)}{R}', inner)}{MAGENTA}│{R}")
    print(f"{MAGENTA}│{R}{pad_str(f'  {CYAN}Saved    : {WHITE}{B}unban.json ({len(existing)}){R}', inner)}{MAGENTA}│{R}")
    print(f"{MAGENTA}{B}└{'─'*inner}┘{R}")
    prompt("\nPress Enter to return...")
    page_swipe("MAIN MENU", direction="left", accent=CYAN)

def rescan_proxies_flow():
    page_swipe("PROXY SCANNER", direction="right", accent=CYAN)
    run_cinematic_intro_and_scan(load_all_proxies())
    page_swipe("MAIN MENU", direction="left", accent=CYAN)

def _shutdown():
    STOP.set()
    try:
        JSON_WRITER.flush()
    except Exception:
        pass
    try:
        PX_MGR.close_all()
    except Exception:
        pass
    _close_log()
    sys.stdout.write(SHOW_CUR + R)
    sys.stdout.flush()

def _handle_sigterm(signum, frame):
    _shutdown()
    sys.exit(0)

def main():
    atexit.register(_shutdown)
    try:
        signal.signal(signal.SIGTERM, _handle_sigterm)
    except Exception:
        pass
    _open_log()
    # 10s smooth cinematic intro + simultaneous 2-pass latency-sorted proxy scan & save
    run_cinematic_intro_and_scan(load_all_proxies())
    page_swipe("MAIN MENU", direction="right", accent=CYAN)

    while True:
        clear_screen()
        banner()
        menu()
        try:
            ch = prompt("Choose option:").strip()
            if ch == "1":
                generate_flow()
            elif ch == "2":
                view_accounts()
            elif ch == "3":
                ban_check_flow()
            elif ch == "4":
                rescan_proxies_flow()
            elif ch == "0":
                page_swipe("GOODBYE", direction="left", accent=RED)
                _shutdown()
                print(f"\n  {GREEN}{B}XIRUS MODZ closed cleanly. Bye!{R}\n")
                sys.exit(0)
            else:
                print(f"  {RED}Invalid option!{R}")
                time.sleep(0.4)
        except KeyboardInterrupt:
            _shutdown()
            print(f"\n  {GREEN}{B}Bye!{R}\n")
            sys.exit(0)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        _shutdown()
        print(f"\n  {GREEN}{B}Bye!{R}\n")
        sys.exit(0)
    except Exception as e:
        _shutdown()
        print(f"{RED}Fatal: {e}{R}")
        traceback.print_exc()
        sys.exit(1)
