#!/usr/bin/env python3
"""Copy older Instagram posts to the Facebook Page, a few at a time, oldest first.

  python scripts/fb_backfill.py --list            count what is left, post nothing
  python scripts/fb_backfill.py --count 2         post the next 2

Range: posts from SINCE to UNTIL (from then on daily-post.yml posts to Facebook itself, so nothing overlaps).
content/fb-backfill.json records every post BEFORE it is sent, so nothing is ever posted twice.
Any Facebook error stops the whole copy ("_paused") until a person looks at it; Instagram is not affected.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEDGER = ROOT / "content" / "fb-backfill.json"
GRAPH = f"{os.environ.get('GRAPH_BASE', 'https://graph.facebook.com')}/{os.environ.get('GRAPH_API_VERSION') or 'v27.0'}"
SINCE = datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc)
UNTIL = datetime(2026, 12, 28, 12, 3, tzinfo=timezone.utc)
MAX_REELS_24H = 20          # Facebook allows 30 API reels a day; the daily posts need some of them


class FbError(Exception):
    pass


def call(method, path, token, secret, body=None, ctype=None, headers=None, **params):
    params["access_token"] = token
    params["appsecret_proof"] = hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()
    url = path if path.startswith("http") else f"{GRAPH}/{path}"
    if headers:                                  # raw upload: the token goes in the header
        req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    elif method == "GET":
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}")
    elif body is not None:
        req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", data=body, method="POST", headers={"Content-Type": ctype})
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(params).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode(errors="replace")
        try:
            er = json.loads(raw).get("error", {})
            raw = f"{er.get('type')} {er.get('code')}/{er.get('error_subcode')}: {er.get('message')}"
        except ValueError:
            pass
        raise FbError(f"{e.code} {raw[:300]}".replace(token, "***")) from None


def when(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")


def instagram_posts():
    tok, sec, ig = os.environ["IG_PAGE_TOKEN"], os.environ["META_APP_SECRET"], os.environ["IG_USER_ID"]
    out, after = [], None
    while True:
        p = {"fields": "id,caption,media_type,media_product_type,media_url,permalink,timestamp", "limit": 50}
        if after:
            p["after"] = after
        r = call("GET", f"{ig}/media", tok, sec, **p)
        for m in r.get("data", []):
            if SINCE <= when(m["timestamp"]) < UNTIL:
                out.append(m)
        after = (r.get("paging", {}).get("cursors") or {}).get("after")
        if not r.get("data") or not r.get("paging", {}).get("next") or when(r["data"][-1]["timestamp"]) < SINCE:
            return sorted(out, key=lambda m: when(m["timestamp"]))


def download(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "baat-zindagi-bot/1.0"}), timeout=180) as r:
        return r.read()


def multipart(fields, name, data):
    b = uuid.uuid4().hex
    out = b""
    for k, v in fields.items():
        out += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    out += f'--{b}\r\nContent-Disposition: form-data; name="source"; filename="{name}"\r\nContent-Type: image/jpeg\r\n\r\n'.encode()
    return out + data + f"\r\n--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def send_video(edge, page, tok, sec, data, **finish):
    """edge = video_reels or video_stories. Sends the file itself, then publishes it and waits."""
    st = call("POST", f"{page}/{edge}", tok, sec, upload_phase="start")
    if not os.environ.get("GRAPH_BASE") and not st["upload_url"].startswith("https://rupload.facebook.com/"):
        raise FbError("unexpected upload address")
    call("POST", st["upload_url"], tok, sec, body=data,
         headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data)), "Content-Type": "application/octet-stream"})
    r = call("POST", f"{page}/{edge}", tok, sec, upload_phase="finish", video_id=st["video_id"], **finish)
    if r.get("success") is False:
        raise FbError(f"not accepted: {json.dumps(r)[:200]}")
    for _ in range(40):
        s = call("GET", st["video_id"], tok, sec, fields="status").get("status", {})
        phase = (s.get("publishing_phase") or {}).get("status")
        if s.get("video_status") == "error" or phase == "error":
            raise FbError(f"video rejected: {json.dumps(s)[:250]}")
        if phase == "complete" or s.get("video_status") == "ready":
            break
        time.sleep(8)
    return st["video_id"]


def to_facebook(m, page, story=False):
    tok, sec = os.environ["FB_PAGE_TOKEN"], os.environ["FB_PAGE_APP_SECRET"]
    text = m.get("caption") or ""
    data = download(m["media_url"])
    if m["media_type"] == "IMAGE":
        body, ct = multipart({"message": text}, "post.jpg", data)
        r = call("POST", f"{page}/photos", tok, sec, body=body, ctype=ct)
        return r.get("post_id") or r["id"]
    vid = send_video("video_reels", page, tok, sec, data, video_state="PUBLISHED", description=text)
    if story:
        try:                                        # the post is already up: a Story problem must not stop the copy
            print(f"FACEBOOK STORY {send_video('video_stories', page, tok, sec, data)}")
        except Exception as e:  # noqa: BLE001
            print(f"::warning::Facebook Story failed: {str(e)[:250]}")
    return vid


def save(led, msg):
    LEDGER.write_text(json.dumps(led, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    if os.environ.get("NO_GIT"):
        return
    subprocess.run(["git", "add", str(LEDGER)], check=True)
    subprocess.run(["git", "commit", "-qm", msg], check=True)
    for i in range(6):
        if subprocess.run(["git", "push", "-q", "origin", "HEAD:main"]).returncode == 0:
            return
        time.sleep(4 * (i + 1))
        subprocess.run(["git", "pull", "-q", "--rebase", "origin", "main"], check=True)
    raise SystemExit("::error::Could not save the record; stopping so nothing is posted twice.")


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=2)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--pick", default="", help="only these posts: Instagram link codes, comma separated")
    ap.add_argument("--story", action="store_true", help="also share the videos to the Page's Story")
    a = ap.parse_args()
    led = json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}
    posts = instagram_posts()
    left = [m for m in posts if m["id"] not in led]
    pick = [x.strip() for x in a.pick.split(",") if x.strip()]
    if pick:
        left = [m for m in left if any(f"/{c}/" in m["permalink"] for c in pick)]
    kinds = {}
    for m in left:
        kinds[m["media_type"]] = kinds.get(m["media_type"], 0) + 1
    print(f"Instagram posts in range: {len(posts)}; still to copy: {len(left)} {kinds}; without a file link: {sum(not m.get('media_url') for m in left)}")
    if posts:
        print(f"range: {posts[0]['timestamp']} .. {posts[-1]['timestamp']}")
    if a.list:
        return
    if led.get("_paused"):
        raise SystemExit(f"::error::Copying is paused: {led['_paused']}")
    page = os.environ["FB_PAGE_ID"]
    me = call("GET", "me", os.environ["FB_PAGE_TOKEN"], os.environ["FB_PAGE_APP_SECRET"], fields="id,name")
    if me["id"] != page:
        raise SystemExit("::error::Token is for another Page.")
    now, done = datetime.now(timezone.utc), 0
    recent = sum(1 for k, v in led.items() if k[0] != "_" and v.get("type") == "VIDEO" and now - datetime.fromisoformat(v["at"]) < timedelta(hours=24))
    for m in left:
        if done >= a.count:
            break
        if m["media_type"] == "VIDEO" and recent >= MAX_REELS_24H:
            print("Reel limit for today reached; continuing tomorrow.")
            break
        rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "type": m["media_type"], "ig": m["permalink"], "fb": "started"}
        if m["media_type"] not in ("IMAGE", "VIDEO") or not m.get("media_url"):
            led[m["id"]] = dict(rec, fb="skipped")
            save(led, "Facebook copy: skipped one post")
            continue
        led[m["id"]] = rec
        save(led, f"Facebook copy: claim {re.sub(r'.*/(p|reel)/', '', m['permalink']).strip('/')}")
        try:
            rec["fb"] = to_facebook(m, page, a.story)
        except Exception as e:  # noqa: BLE001
            rec["fb"], led["_paused"] = "failed", str(e)[:300]
            save(led, "Facebook copy: paused after an error")
            raise SystemExit(f"::error::Facebook copy paused: {str(e)[:300]}")
        print(f"COPIED {m['timestamp'][:10]} {m['media_type']} {m['permalink']} -> {rec['fb']}")
        save(led, "Facebook copy: done")
        done += 1
        recent += m["media_type"] == "VIDEO"
        time.sleep(20)
    print(f"copied now: {done}; left: {len([m for m in posts if m['id'] not in led])}")


if __name__ == "__main__":
    main()
