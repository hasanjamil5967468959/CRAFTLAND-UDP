#!/usr/bin/env python3
import base64, concurrent.futures, getpass, json, os, shutil, subprocess, sys, time
from datetime import datetime

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from google.protobuf.json_format import MessageToDict
import follow_pb2

# ── CONFIG ───────────────────────────────────────────────────────────────
CHANNEL      = "https://t.me/sagarofficialch"
KEY          = bytes([52,62,33,63,68,77,70,42,52,85,43,58,84,36,46,52])
IV           = bytes([116,114,117,49,42,101,78,33,116,73,67,46,98,125,106,126])
MIN_MATCHES  = 21
OUTPUT_DIR   = "responses"
LINE         = 50
SHOW_RAW     = False
PARALLEL     = 5

SERVER_URLS = {
    "IND":   "https://client.ind.freefiremobile.com",
    "SG":    "https://clientbp.ppmainecoonghj.com",
    "RU":    "https://clientbp.ppmainecoonghj.com",
    "ID":    "https://clientbp.ppmainecoonghj.com",
    "TW":    "https://clientbp.ppmainecoonghj.com",
    "VN":    "https://clientbp.ppmainecoonghj.com",
    "TH":    "https://clientbp.ppmainecoonghj.com",
    "ME":    "https://clientbp.ppmainecoonghj.com",
    "PK":    "https://clientbp.ppmainecoonghj.com",
    "CIS":   "https://clientbp.ppmainecoonghj.com",
    "EU":    "https://clientbp.ppmainecoonghj.com",
    "BD":    "https://clientbp.ppmainecoonghj.com",
    "BR":    "https://client.us.freefiremobile.com",
    "US":    "https://client.us.freefiremobile.com",
    "NA":    "https://client.us.freefiremobile.com",
    "SAC":   "https://client.us.freefiremobile.com",
    "LATAM": "https://client.us.freefiremobile.com",
}

# ── COLOURS ──────────────────────────────────────────────────────────────
R="\033[0m"; B="\033[1m"; RD="\033[91m"; GR="\033[92m"; YL="\033[93m"
BL="\033[94m"; MG="\033[95m"; CY="\033[96m"; WH="\033[97m"; DM="\033[2m"

def p(txt, *s): print("".join(s) + str(txt) + R)

def show(label, value, ts=False):
    if value is None or value == "":
        return
    if ts:
        try:
            value = datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M")
        except Exception:
            pass
    p(f"  {CY}{B}{label}{R} : {WH}{B}{value}{R}")

def show_player(info, stats):
    if info:
        p(f"\n  {CY}{B}👤 TARGET ACCOUNT{R}")
        p("  " + "─"*(LINE-4), DM)
        show("🆔 ID",         info.get("account_id"))
        show("📛 Nickname",   info.get("nickname"))
        show("🌍 Region",     info.get("region"))
        show("⭐ Level",      info.get("level"))
        show("🏆 BR Rank",    info.get("rank"))
        show("💎 BR Points",  info.get("ranking_points"))
        show("🎖️  CS Rank",    info.get("cs_rank"))
        show("❤️  Likes",      info.get("liked"))
        show("🏅 Badges",     info.get("badge_cnt"))
        show("📅 Created",    info.get("create_at"), ts=True)
        show("🕐 Last login", info.get("last_login_at"), ts=True)
    if stats:
        p(f"\n  {CY}{B}📈 CREATOR STATS{R}")
        p("  " + "─"*(LINE-4), DM)
        show("👥 Followers", stats.get("follower_count"))
        show("🗺️  Maps",      stats.get("map_count"))
        show("✨ Points",    stats.get("exp"))
        show("📝 Bio",       stats.get("bio"))

# ── URL OPENER ────────────────────────────────────────────────────────────
def open_url(url: str) -> bool:
    candidates = []
    if shutil.which("termux-open-url"):
        candidates.append(["termux-open-url", url])
    if shutil.which("am"):
        candidates.append(["am", "start", "-a", "android.intent.action.VIEW", "-d", url])
    if shutil.which("xdg-open"):
        candidates.append(["xdg-open", url])
    if shutil.which("open"):
        candidates.append(["open", url])
    for cmd in candidates:
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            continue
    try:
        import webbrowser
        return webbrowser.open(url)
    except Exception:
        return False

# ── JOIN CHECK ────────────────────────────────────────────────────────────
def force_join():
    open_url(CHANNEL)
    p("\n" + "═"*LINE, CY, B)
    p("  🔥  FREE FIRE CRAFTLAND FOLLOW SENDER  🔥", MG, B)
    p("═"*LINE, CY, B)
    p(f"\n  📢  Channel: {YL}{B}{CHANNEL}{R}", BL, B)
    while True:
        ans = input(f"\n  {B}{CY}Have you joined the channel? [y/n] › {R}").strip().lower()
        if ans == "y":
            p("  ✔ Verified. Continuing…", GR, B)
            return
        p("  ✖ Not joined — reopening channel…", RD, B)
        open_url(CHANNEL)
        time.sleep(1)

# ── CRYPTO ────────────────────────────────────────────────────────────────
def encrypt(data: bytes) -> bytes:
    return AES.new(KEY, AES.MODE_CBC, IV).encrypt(pad(data, AES.block_size))

# ── JWT ───────────────────────────────────────────────────────────────────
def jwt_payload(tok):
    try:
        b = tok.split(".")[1]
        b += "=" * (-len(b) % 4)
        return json.loads(base64.urlsafe_b64decode(b))
    except Exception:
        return None

def get_region(token):
    pl = jwt_payload(token) or {}
    return pl.get("lock_region") or pl.get("noti_region") or "IND"

def get_url(token):
    return SERVER_URLS.get(get_region(token), SERVER_URLS["IND"]) + "/Follow"

# ── INPUTS ────────────────────────────────────────────────────────────────
def ask_mode():
    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 1 — MODE{R}", BL, B)
    p("─"*LINE, BL, B)
    p(f"  {WH}{B}[1]{R} {WH}Single token{R}")
    p(f"  {WH}{B}[2]{R} {WH}Bulk tokens (from file){R}")
    while True:
        ans = input(f"  {CY}{B}Choose › {R}").strip().lower()
        if ans in ("1", "single"): return "single"
        if ans in ("2", "bulk"):   return "bulk"
        p("  ✖ Enter 1 or 2", RD)

def ask_jwt():
    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 2 — JWT{R}  ({YL}{MIN_MATCHES}+ matches{R})", BL, B)
    p("─"*LINE, BL, B)
    while True:
        tok = getpass.getpass(f"  {CY}{B}🔑 JWT › {R}").strip()
        if not tok:
            p("  ✖ Empty.", RD); continue
        pl = jwt_payload(tok)
        if pl and pl.get("exp") and pl["exp"] < time.time():
            p(f"  ⚠ JWT expired ({datetime.fromtimestamp(pl['exp'])})", YL, B)
            if input(f"  {YL}Continue anyway? [y/N] › {R}").strip().lower() != "y":
                continue
        elif pl:
            region = pl.get("lock_region") or pl.get("noti_region") or "?"
            p(f"  ✔ id={pl.get('account_id','?')}  region={region}", GR)  # ← region back
        return tok

def ask_tokens_file():
    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 2 — TOKENS FILE{R}", BL, B)
    p("─"*LINE, BL, B)
    p(f"  {DM}JSON array: [{{'uid': '...', 'token': 'eyJ...'}}, ...]{R}")
    while True:
        fname = input(f"  {CY}{B}📁 File path › {R}").strip()
        if not fname:
            p("  ✖ Empty.", RD); continue
        if not os.path.isfile(fname):
            p(f"  ✖ Not found: {fname}", RD); continue
        return fname

def load_tokens(path):
    """Load JWTs from a JSON file. Accepts:
       [ {"uid": "...", "token": "eyJ..."}, ... ]
       or [ "eyJ...", "eyJ..." ]
       or { "tokens": [ {"token": "..."} , ... ] }
       Only the 'token' field is used."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        p(f"  ✖ Could not read JSON: {e}", RD); return []

    tokens = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("token"):
                tokens.append(str(item["token"]).strip())
            elif isinstance(item, str):
                tokens.append(item.strip())
    elif isinstance(data, dict) and isinstance(data.get("tokens"), list):
        for item in data["tokens"]:
            if isinstance(item, dict) and item.get("token"):
                tokens.append(str(item["token"]).strip())
            elif isinstance(item, str):
                tokens.append(item.strip())

    return [t for t in tokens if t]

def ask_uid():
    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 3 — TARGET UID{R}", BL, B)
    p("─"*LINE, BL, B)
    while True:
        raw = input(f"  {CY}{B}🎯 TARGET UID › {R}").strip()
        if raw.isdigit():
            return int(raw)
        p("  ✖ Digits only.", RD)

# ── NETWORK ───────────────────────────────────────────────────────────────
def send_to(url, uid, jwt):
    req = follow_pb2.CSFollowReq()
    req.target_id = uid
    headers = {
        "User-Agent": "UnityPlayer/2022.3.47f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip",
        "Authorization": f"Bearer {jwt}",
        "X-Ga": "v1 1",
        "Releaseversion": "OB56",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Unity-Version": "2022.3.47f1",
    }
    return requests.post(url, headers=headers,
                         data=encrypt(req.SerializeToString()), timeout=20)

# ── SINGLE MODE ───────────────────────────────────────────────────────────
def single_mode():
    jwt = ask_jwt()
    uid = ask_uid()
    url = get_url(jwt)

    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 4 — SENDING…{R}", BL, B)
    p("─"*LINE, BL, B)

    try:
        t0 = time.time()
        r = send_to(url, uid, jwt)
        ms = (time.time() - t0) * 1000
    except requests.RequestException as e:
        p(f"  ✖ Network error: {e}", RD, B); return

    ok = r.status_code == 200
    p(f"  {'✔' if ok else '✖'} {B}HTTP {r.status_code}{R}  {DM}({ms:.0f} ms){R}",
      GR if ok else RD, B)

    body = None
    try:
        res = follow_pb2.CSFollowRes()
        res.ParseFromString(r.content)
        body = MessageToDict(res, preserving_proto_field_name=True)
    except Exception:
        body = None

    p("\n" + "─"*LINE, MG, B)
    p(f"  {B}RESPONSE{R}", MG, B)
    p("─"*LINE, MG, B)

    if body is not None:
        fail = body.get("fail_info", "")
        if fail:
            p(f"  ❌ {RD}{B}fail_info: {fail}{R}")
        else:
            p(f"  ✅ {GR}{B}Follow accepted{R}")

        show("📊 Remaining capacity", body.get("remaining_follow_capacity"))
        show("🎮 Remaining plays",    body.get("remaining_play_count"))
        show_player(body.get("info") or {}, body.get("creator_stats") or {})

        if SHOW_RAW:
            p(f"\n  {DM}Raw JSON:{R}")
            print(json.dumps(body, indent=4, ensure_ascii=False))
    else:
        p(f"  {RD}Could not parse protobuf.{R}")
        p(f"  Raw: {r.text[:500]}", WH)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fn = os.path.join(OUTPUT_DIR, f"follow_{uid}_{datetime.now():%Y%m%d_%H%M%S}.json")
    with open(fn, "w", encoding="utf-8") as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "target_id": uid,
            "http_status": r.status_code,
            "elapsed_ms": round(ms),
            "parsed_response": body,
            "raw_text": None if body else r.text,
        }, f, indent=4, ensure_ascii=False)
    p(f"\n  💾 Saved → {fn}", GR, B)

    if not ok:
        p("\n  💡 Possible causes:", YL, B)
        p("     • JWT expired / wrong release version", YL)
        p(f"     • Sender has not completed {MIN_MATCHES} Craftland matches", YL)
        p("     • Target UID invalid or blocked", YL)
        p("     • Daily follow capacity exhausted", YL)
    else:
        fail = (body or {}).get("fail_info", "") if body else ""
        if fail:
            p(f"\n  ⚠ Server fail_info: {YL}{B}{fail}{R}")

# ── BULK MODE ─────────────────────────────────────────────────────────────
def process_token(token, uid):
    url = get_url(token)
    try:
        r = send_to(url, uid, token)
    except requests.RequestException as e:
        return {"token": token, "ok": False, "reason": "net error",
                "status": 0, "follower_count": None, "fail_info": str(e),
                "info": None, "creator_stats": None}

    ok = r.status_code == 200
    fail, fc, info, stats = "", None, None, None
    try:
        res = follow_pb2.CSFollowRes()
        res.ParseFromString(r.content)
        body = MessageToDict(res, preserving_proto_field_name=True)
        fail = body.get("fail_info", "")
        info = body.get("info") or None
        stats = body.get("creator_stats") or None
        fc = (stats or {}).get("follower_count")
    except Exception:
        pass

    success = ok and not fail
    reason = ""
    if not success:
        if fail: reason = fail
        elif r.status_code != 200: reason = f"HTTP {r.status_code}"
        else: reason = "failed"

    return {"token": token, "ok": success, "reason": reason,
            "status": r.status_code, "follower_count": fc, "fail_info": fail,
            "info": info, "creator_stats": stats}

def bulk_mode():
    fname = ask_tokens_file()
    tokens = load_tokens(fname)
    if not tokens:
        p("  ✖ No tokens found in file.", RD); return
    p(f"  ✔ Found {WH}{B}{len(tokens)}{R} {GR}tokens{R}", GR, B)

    uid = ask_uid()

    p("\n" + "─"*LINE, BL, B)
    p(f"  {B}STEP 4 — SENDING ({len(tokens)} tokens, {PARALLEL} parallel)…{R}", BL, B)
    p("─"*LINE, BL, B)

    results, total, done = [], len(tokens), 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=PARALLEL) as ex:
        futures = [ex.submit(process_token, t, uid) for t in tokens]
        for f in concurrent.futures.as_completed(futures):
            res = f.result()
            done += 1
            short = res["token"][:6] + "…"
            if res["ok"]:
                p(f"  {DM}[{done}/{total}]{R} {GR}{B}✔{R} {CY}{short}{R}  {DM}→ OK{R}")
            else:
                p(f"  {DM}[{done}/{total}]{R} {RD}{B}✖{R} {CY}{short}{R}  {DM}→ {res['reason']}{R}")
            results.append(res)

    ok_count = sum(1 for r in results if r["ok"])
    fail_count = total - ok_count
    fcs = [r["follower_count"] for r in results if r["follower_count"] is not None]
    before = min(fcs) if fcs else None
    after = max(fcs) if fcs else None

    player_info = next((r["info"] for r in results
                        if r["ok"] and r["info"]), None) \
               or next((r["info"] for r in results if r["info"]), None)
    creator_stats = next((r["creator_stats"] for r in results
                          if r["ok"] and r["creator_stats"]), None) \
                 or next((r["creator_stats"] for r in results if r["creator_stats"]), None)

    p("\n" + "═"*LINE, MG, B)
    p(f"  {B}📊 FINAL SUMMARY{R}", MG, B)
    p("═"*LINE, MG, B)
    p(f"  {CY}{B}🔑 Total tokens{R}      : {WH}{B}{total}{R}")
    p(f"  {GR}{B}✅ Success{R}          : {GR}{B}{ok_count}{R}")
    p(f"  {RD}{B}❌ Failed{R}           : {RD}{B}{fail_count}{R}")
    p(f"  {YL}{B}👥 Followers gained{R} : {YL}{B}+{ok_count}{R}")
    if fcs:
        if before != after:
            p(f"  {CY}{B}📈 Follower count{R}   : {WH}{B}{before}{R} → {WH}{B}{after}{R}")
        else:
            p(f"  {CY}{B}📈 Follower count{R}   : {WH}{B}{before}{R}")

    show_player(player_info or {}, creator_stats or {})
    p("\n" + "═"*LINE, MG, B)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    fn = os.path.join(OUTPUT_DIR, f"bulk_{uid}_{datetime.now():%Y%m%d_%H%M%S}.json")
    with open(fn, "w", encoding="utf-8") as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "target_id": uid,
            "total": total,
            "success": ok_count,
            "failed": fail_count,
            "followers_gained": ok_count,
            "before": before,
            "after": after,
            "player_info": player_info,
            "creator_stats": creator_stats,
            "results": results,
        }, f, indent=4, ensure_ascii=False)
    p(f"  💾 Saved → {fn}", GR, B)

# ── MAIN ──────────────────────────────────────────────────────────────────
def main():
    force_join()
    mode = ask_mode()
    if mode == "single":
        single_mode()
    else:
        bulk_mode()

    p("\n" + "═"*LINE, MG, B)
    p(f"  {MG}{B}⚡ Thank you for using SAGAR FF ⚡ Script{R}", MG, B)
    p("═"*LINE, MG, B)
    p("")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        p("\n  ✖ Aborted.", RD, B)
        sys.exit(130)