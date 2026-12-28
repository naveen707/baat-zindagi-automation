#!/usr/bin/env python3
"""Instagram auto-publisher for @baatzindgiki.official (Meta app: Account Automation).

Standard library only. Subcommands:
  setup     exchange a short-lived user token -> long-lived user token -> Page token,
            verify the Instagram account, and store the results as GitHub secrets.
  refresh   renew the long-lived user token + Page token (run weekly by Actions).
  check     verify the token and the connected account; no writes to Instagram.
  post      publish the next queued item. With --dry-run (the default until you
            approve) it builds an UNPUBLISHED media container and stops before
            media_publish, so nothing appears on the profile.
"""
import argparse
import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_VERSION = os.environ.get("GRAPH_API_VERSION", "v27.0")
GRAPH = f"{os.environ.get('GRAPH_BASE', 'https://graph.facebook.com')}/{API_VERSION}"
EXPECTED_USERNAME = os.environ.get("EXPECTED_IG_USERNAME", "baatzindgiki.official").lower().lstrip("@")
BLOCKED_USERNAMES = {"xpertwebcoder"}  # never publish to these, whatever the token says

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "content" / "queue.json"
POSTED = ROOT / "content" / "posted.json"


def die(msg):
    print(f"::error::{msg}")
    sys.exit(1)


def mask(value):
    """Hide a runtime-generated secret from GitHub Actions logs."""
    if value and os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::add-mask::{value}")


def env(name, required=True):
    val = os.environ.get(name, "").strip()
    if required and not val:
        die(f"Missing required secret/variable: {name}")
    return val


def appsecret_proof(token):
    secret = os.environ.get("META_APP_SECRET", "").strip()
    if not secret:
        return {}
    return {"appsecret_proof": hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()}


def graph(method, path, token=None, **params):
    if token:
        params["access_token"] = token
        params.update(appsecret_proof(token))
    data = urllib.parse.urlencode(params)
    url = f"{GRAPH}/{path.lstrip('/')}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data}")
    else:
        req = urllib.request.Request(url, data=data.encode(), method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            err = json.loads(body).get("error", {})
            body = f"{err.get('type')} {err.get('code')}: {err.get('message')}"
        except ValueError:
            pass
        die(f"Graph API {method} /{path.split('?')[0]} failed ({e.code}): {body}")


# ---------------------------------------------------------------- tokens

def exchange_long_lived(user_token):
    res = graph("GET", "oauth/access_token",
                grant_type="fb_exchange_token",
                client_id=env("META_APP_ID"),
                client_secret=env("META_APP_SECRET"),
                fb_exchange_token=user_token)
    tok = res["access_token"]
    mask(tok)
    return tok, res.get("expires_in")


def find_page_and_ig(user_token):
    """Return (page_id, page_token, ig_user_id, ig_username) for the expected account only."""
    res = graph("GET", "me/accounts", user_token,
                fields="id,name,access_token,instagram_business_account{id,username}", limit=100)
    seen = []
    for page in res.get("data", []):
        ig = page.get("instagram_business_account") or {}
        uname = (ig.get("username") or "").lower()
        if uname:
            seen.append(uname)
        if uname == EXPECTED_USERNAME:
            mask(page["access_token"])
            return page["id"], page["access_token"], ig["id"], uname
    die(f"@{EXPECTED_USERNAME} not found on any Page this token can see "
        f"(saw: {', '.join('@' + s for s in seen) or 'none'}). Re-authorize and select it.")


def debug_token(token):
    app_token = f"{env('META_APP_ID')}|{env('META_APP_SECRET')}"
    return graph("GET", "debug_token", input_token=token, access_token=app_token)["data"]


def set_github_secret(name, value):
    if not os.environ.get("GH_TOKEN"):
        die("GH_TOKEN (from the GH_PAT secret) is needed to save secrets back to the repo.")
    subprocess.run(["gh", "secret", "set", name, "--repo", env("GITHUB_REPOSITORY")],
                   input=value.encode(), check=True)
    print(f"Saved secret {name}")


def set_github_variable(name, value):
    subprocess.run(["gh", "variable", "set", name, "--repo", env("GITHUB_REPOSITORY"),
                    "--body", value], check=True)
    print(f"Saved variable {name}={value}")


def cmd_setup(_):
    user_token = env("FB_USER_TOKEN")
    long_user, expires = exchange_long_lived(user_token)
    days = round(int(expires) / 86400) if expires else "?"
    print(f"Long-lived user token obtained (about {days} days).")
    page_id, page_token, ig_id, uname = find_page_and_ig(long_user)
    print(f"Matched @{uname} (IG user {ig_id}) via Page {page_id}.")
    info = debug_token(page_token)
    exp = info.get("expires_at", 0)
    print(f"Page token valid={info.get('is_valid')} expires_at={'never' if not exp else exp}")
    print("Facebook Page posting: " + ("allowed" if "pages_manage_posts" in info.get("scopes", []) else "NOT allowed (pages_manage_posts missing)"))
    set_github_secret("FB_USER_TOKEN", long_user)
    set_github_secret("IG_PAGE_TOKEN", page_token)
    set_github_variable("IG_USER_ID", ig_id)
    print("Setup complete. Run the 'Daily Instagram post' workflow in dry-run mode to test.")


def cmd_refresh(_):
    long_user, expires = exchange_long_lived(env("FB_USER_TOKEN"))
    page_id, page_token, ig_id, uname = find_page_and_ig(long_user)
    set_github_secret("FB_USER_TOKEN", long_user)
    set_github_secret("IG_PAGE_TOKEN", page_token)
    if os.environ.get("IG_USER_ID") != ig_id:
        set_github_variable("IG_USER_ID", ig_id)
    print(f"Tokens renewed for @{uname}; user token good for ~{round(int(expires or 0) / 86400)} more days.")


# ---------------------------------------------------------------- account guard

def verify_account(token, ig_id):
    me = graph("GET", ig_id, token, fields="id,username,media_count")
    uname = (me.get("username") or "").lower()
    if uname in BLOCKED_USERNAMES:
        die(f"Token is connected to blocked account @{uname}. Aborting.")
    if uname != EXPECTED_USERNAME:
        die(f"Token is connected to @{uname}, expected @{EXPECTED_USERNAME}. Aborting.")
    print(f"Account OK: @{uname} (id {me['id']}, {me.get('media_count', '?')} posts)")
    return me


def publishing_quota(token, ig_id):
    res = graph("GET", f"{ig_id}/content_publishing_limit", token, fields="quota_usage,config")
    d = (res.get("data") or [{}])[0]
    used, total = d.get("quota_usage", 0), (d.get("config") or {}).get("quota_total", 100)
    print(f"Publishing quota used in last 24h: {used}/{total}")
    return used, total


def cmd_check(_):
    token, ig_id = env("IG_PAGE_TOKEN"), env("IG_USER_ID")
    verify_account(token, ig_id)
    publishing_quota(token, ig_id)
    if os.environ.get("META_APP_SECRET"):
        info = debug_token(token)
        if not info.get("is_valid"):
            die("Page token is no longer valid; run the token setup workflow again.")
        missing = {"instagram_content_publish", "instagram_basic", "pages_show_list"} - set(info.get("scopes", []))
        if missing:
            die(f"Token is missing permissions: {', '.join(sorted(missing))}")
        print("Token valid with required permissions.")


# ---------------------------------------------------------------- publishing

def media_url(item):
    if item.get("url"):
        return item["url"]
    base = os.environ.get("MEDIA_BASE_URL", "").rstrip("/")
    if not base:
        repo = env("GITHUB_REPOSITORY")
        ref = os.environ.get("GITHUB_SHA") or "main"
        base = f"https://raw.githubusercontent.com/{repo}/{ref}"
    return f"{base}/{item['file'].lstrip('/')}"


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def wait_for_container(token, cid, timeout=300):
    start = time.time()
    while time.time() - start < timeout:
        st = graph("GET", cid, token, fields="status_code,status")
        code = st.get("status_code")
        print(f"Container {cid}: {code}")
        if code == "FINISHED":
            return
        if code in ("ERROR", "EXPIRED"):
            die(f"Instagram rejected the media: {st.get('status')}")
        time.sleep(10)
    die("Timed out waiting for Instagram to process the media.")


def cmd_post(args):
    token, ig_id = env("IG_PAGE_TOKEN"), env("IG_USER_ID")
    queue = load_json(QUEUE, [])
    if not queue:
        print("::warning::Queue is empty; nothing to post today. Add items to content/queue.json.")
        return
    item = queue[0]
    verify_account(token, ig_id)
    used, total = publishing_quota(token, ig_id)
    if used >= total:
        die("Daily publishing limit reached.")

    kind = item.get("type", "image").lower()
    url = media_url(item)
    caption = item.get("caption", "")
    print(f"Next item: {kind} {url}\nCaption ({len(caption)} chars): {caption[:120]}")
    if len(caption) > 2200:
        die("Caption exceeds Instagram's 2,200 character limit.")

    params = {"caption": caption}
    if kind == "image":
        params["image_url"] = url
    elif kind == "reel":
        params.update(media_type="REELS", video_url=url, share_to_feed="true")
    else:
        die(f"Unsupported type '{kind}' (use image or reel).")

    cid = graph("POST", f"{ig_id}/media", token, **params)["id"]
    print(f"Created unpublished container {cid}")
    wait_for_container(token, cid)

    if args.dry_run:
        print("DRY RUN: media accepted by Instagram; stopped before media_publish. Nothing was posted.")
        print("(The unpublished container expires on its own within 24 hours.)")
        return

    media_id = graph("POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]
    link = graph("GET", media_id, token, fields="permalink").get("permalink", "")
    print(f"PUBLISHED media {media_id} {link}")
    posted = load_json(POSTED, [])
    posted.append({**item, "media_id": media_id, "permalink": link,
                   "posted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    POSTED.write_text(json.dumps(posted, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    QUEUE.write_text(json.dumps(queue[1:], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def cmd_publish(args):
    """Publish one already-rendered image (used by the 6-times-a-day autopost workflow)."""
    token, ig_id = env("IG_PAGE_TOKEN"), env("IG_USER_ID")
    caption = Path(args.caption_file).read_text(encoding="utf-8").strip()
    if len(caption) > 2200:
        die("Caption exceeds Instagram's 2,200 character limit.")
    verify_account(token, ig_id)
    used, total = publishing_quota(token, ig_id)
    if used >= total:
        die("Daily publishing limit reached.")
    if not (args.image_url or args.video_url):
        die("Give --image-url or --video-url.")
    print(f"Image: {args.image_url}")
    if args.video_url:
        print(f"Reel: {args.video_url}")
        cid = graph("POST", f"{ig_id}/media", token, media_type="REELS", video_url=args.video_url,
                    caption=caption, share_to_feed="true", thumb_offset=str(args.thumb_offset))["id"]
    else:
        cid = graph("POST", f"{ig_id}/media", token, image_url=args.image_url, caption=caption)["id"]
    print(f"Created unpublished container {cid}")
    wait_for_container(token, cid, timeout=600 if args.video_url else 300)  # reels take longer to process
    if args.dry_run:
        print("DRY RUN: media accepted by Instagram; stopped before media_publish. Nothing was posted.")
        return
    media_id = graph("POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]
    link = graph("GET", media_id, token, fields="permalink").get("permalink", "")
    print(f"PUBLISHED media {media_id} {link}")


def cmd_facebook(args):
    """Post the same image or video on the Facebook Page linked to the Instagram account.

    Uses its own Meta app ("Baat Zindagi Page"): the workflow passes that app's ID, secret and token.
    Stays off, without an error, until the "Facebook Page setup" workflow has saved a token."""
    token = env("IG_PAGE_TOKEN", required=False)
    if not token:
        print("::notice::Facebook Page posting is off: run the 'Facebook Page setup' workflow first.")
        return
    scopes = set(debug_token(token).get("scopes", []))
    if "pages_manage_posts" not in scopes:
        print("::notice::Facebook Page posting is off: the token has no pages_manage_posts permission.")
        return
    page = graph("GET", "me", token, fields="id,name")
    if page["id"] != env("FB_PAGE_ID"):
        die(f"Token is for the Page '{page.get('name')}', not the expected one. Aborting.")
    print(f"Facebook Page OK: {page['name']} ({page['id']})")
    caption = Path(args.caption_file).read_text(encoding="utf-8").strip()
    if args.dry_run:
        print("DRY RUN: Facebook Page and permission are fine. Nothing was posted.")
        return
    if not args.video_url:
        res = graph("POST", f"{page['id']}/photos", token, url=args.image_url, message=caption)
        print(f"PUBLISHED on Facebook: photo {res.get('post_id') or res['id']}")
        return
    start = graph("POST", f"{page['id']}/video_reels", token, upload_phase="start")
    vid, up = start["video_id"], start["upload_url"]
    if not os.environ.get("GRAPH_BASE") and not up.startswith("https://rupload.facebook.com/"):
        die("Unexpected Facebook upload address.")
    req = urllib.request.Request(up, data=b"", method="POST",
                                 headers={"Authorization": f"OAuth {token}", "file_url": args.video_url})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            r.read()
    except urllib.error.HTTPError as e:
        die(f"Facebook video upload failed ({e.code}): {e.read()[:300]!r}")
    graph("POST", f"{page['id']}/video_reels", token, upload_phase="finish", video_id=vid,
          video_state="PUBLISHED", description=caption)
    for _ in range(40):                       # Facebook processes the video after accepting it
        st = graph("GET", vid, token, fields="status").get("status", {})
        phase = (st.get("publishing_phase") or {}).get("status")
        print(f"Facebook reel {vid}: {st.get('video_status')} / publishing {phase}")
        if st.get("video_status") == "error" or phase == "error":
            die(f"Facebook rejected the video: {json.dumps(st)[:300]}")
        if phase == "complete" or st.get("video_status") == "ready":
            print(f"PUBLISHED on Facebook: reel {vid}")
            return
        time.sleep(10)
    print("::warning::Facebook accepted the video but is still processing it.")


def cmd_fb_setup(_):
    """Short-lived user token of the Page app -> long-lived -> Page token that does not expire."""
    long_user, _exp = exchange_long_lived(env("FB_USER_TOKEN"))
    want = env("FB_PAGE_ID")
    pages = graph("GET", "me/accounts", long_user, fields="id,name,access_token", limit=100).get("data", [])
    page = next((p for p in pages if p["id"] == want), None)
    if not page:
        die(f"The Baat Zindagi Ki Page was not ticked when the token was made (saw: {', '.join(p['name'] for p in pages) or 'none'}).")
    mask(page["access_token"])
    info = debug_token(page["access_token"])
    if "pages_manage_posts" not in info.get("scopes", []):
        die("The token has no pages_manage_posts permission. Add it in Graph API Explorer and make the token again.")
    print(f"Page OK: {page['name']}; token expires: {info.get('expires_at') or 'never'}")
    set_github_secret("FB_PAGE_TOKEN", page["access_token"])
    print("Facebook Page setup complete.")


def cmd_story(args):
    """Share an already-hosted MP4 to the account's Instagram Story (24 hours)."""
    token, ig_id = env("IG_PAGE_TOKEN"), env("IG_USER_ID")
    verify_account(token, ig_id)
    used, total = publishing_quota(token, ig_id)
    if used >= total:
        die("Daily publishing limit reached.")
    cid = graph("POST", f"{ig_id}/media", token, media_type="STORIES", video_url=args.video_url)["id"]
    print(f"Created unpublished Story container {cid}")
    wait_for_container(token, cid, timeout=600)
    if args.dry_run:
        print("DRY RUN: Story accepted by Instagram; stopped before media_publish. Nothing was posted.")
        return
    media_id = graph("POST", f"{ig_id}/media_publish", token, creation_id=cid)["id"]
    print(f"PUBLISHED Story {media_id}")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup")
    sub.add_parser("refresh")
    sub.add_parser("check")
    pp = sub.add_parser("post")
    pp.add_argument("--dry-run", action="store_true")
    pb = sub.add_parser("publish")
    pb.add_argument("--image-url", default="")
    pb.add_argument("--video-url", default="", help="publish a Reel from this MP4 instead of the image")
    pb.add_argument("--thumb-offset", type=int, default=4000, help="Reel cover frame, in ms")
    pb.add_argument("--caption-file", required=True)
    pb.add_argument("--dry-run", action="store_true")
    pf = sub.add_parser("facebook")
    pf.add_argument("--image-url", default="")
    pf.add_argument("--video-url", default="")
    pf.add_argument("--caption-file", required=True)
    pf.add_argument("--dry-run", action="store_true")
    sub.add_parser("fb-setup")
    ps = sub.add_parser("story")
    ps.add_argument("--video-url", required=True)
    ps.add_argument("--dry-run", action="store_true")
    args = p.parse_args()
    {"setup": cmd_setup, "refresh": cmd_refresh, "check": cmd_check, "post": cmd_post,
     "publish": cmd_publish, "story": cmd_story, "facebook": cmd_facebook, "fb-setup": cmd_fb_setup}[args.cmd](args)


if __name__ == "__main__":
    main()
