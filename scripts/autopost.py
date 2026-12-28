#!/usr/bin/env python3
"""Generate the next post for a time slot: pick a quote, fetch a matching AI background,
render the Hindi text on it, and write out/post.jpg + out/caption.txt.

Slots (IST): 06 morning(bhakti) | 0730 motivation | 09 motivation | 12 lesson | 1330 family | 15 family |
             18 shayari | 1930 shayari | 21 night(bhakti)      (1630 = story video, made by daily_story.py)

Background sources, tried in order (all free):
  1. Pollinations.ai text-to-image (no account needed)
  2. Pexels stock photo, only if PEXELS_API_KEY is set
  3. Built-in gradient, so a post never fails because of the background
"""
import argparse
import hashlib
import io
import json
import os
import random
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import art  # noqa: E402  backgrounds drawn by code
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, features

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
BANK = ROOT / "content" / "bank.json"
STATE = ROOT / "content" / "state.json"
W, H = 1080, 1350
IST = timezone(timedelta(hours=5, minutes=30))

SLOTS = {"06": "morning", "0730": "motivation", "09": "motivation", "12": "lesson", "1330": "family", "15": "family",
         "18": "shayari", "1930": "shayari", "21": "night"}

STYLE = {
    "morning":    {"header": "॥ शुभ प्रभात ॥", "hl": "#FFC93C", "pos": "top",
                   "fallback": ("#3a1c06", "#c76b16"), "pexels": "temple diya sunrise"},
    "motivation": {"header": None, "hl": "#FFC93C", "pos": "top",
                   "fallback": ("#0f1c3f", "#123c5a"), "pexels": "mountain sunrise hiker"},
    "lesson":     {"header": None, "hl": "#FFB347", "pos": "top",
                   "fallback": ("#1d2a26", "#3e5c50"), "pexels": "lonely bench evening"},
    "family":     {"header": None, "hl": "#FF9A6B", "pos": "top",
                   "fallback": ("#3b1408", "#8a3b12"), "pexels": "indian family warm"},
    "shayari":    {"header": None, "hl": "#FF8FB1", "pos": "top",
                   "fallback": ("#1a0f1f", "#3b1530"), "pexels": "rain window night"},
    "night":      {"header": "॥ शुभ रात्रि ॥", "hl": "#9FD3FF", "pos": "top",
                   "fallback": ("#050b1f", "#1b2a5a"), "pexels": "moon night temple"},
}

CAPTIONS = {
    "morning": "🙏 सुप्रभात! आपका दिन शुभ और मंगलमय हो।\n\nजय श्री राम 🙏 हर हर महादेव 🙏 राधे राधे",
    "motivation": "💪 आज का हौसला — इसे पढ़िए और आगे बढ़िए।",
    "lesson": "📖 ज़िंदगी का एक सबक, जो हर किसी को समझना चाहिए।",
    "family": "❤️ रिश्तों की क़दर कीजिए — माँ, पापा, भाई, बहन… यही असली दौलत है।",
    "shayari": "💔 कुछ बातें दिल से निकलती हैं और दिल तक पहुँचती हैं।",
    "night": "🌙 शुभ रात्रि! भगवान आपको सुकून भरी नींद दें। 🙏",
}
TAGS = {
    "morning": "#सुप्रभात #goodmorning #bhakti #jaishreeram #harharmahadev #radheradhe #suvichar",
    "motivation": "#motivation #hindimotivation #hausla #success #motivationalquotes #suvichar",
    "lesson": "#lifelessons #zindagi #hindiquotes #sachibaatein #lifequotes #suvichar",
    "family": "#maa #papa #family #parents #bhaibehen #rishte #familyquotes",
    "shayari": "#shayari #hindishayari #sadshayari #emotional #dilkibaat #hindipoetry",
    "night": "#शुभरात्रि #goodnight #bhakti #mahadev #jaishreeram #sukoon",
}
COMMON_TAGS = "#baatzindagiki #hindiquotes #hindi #quotes"
NEGATIVE = ("vibrant cinematic digital painting, rich vivid colors, beautiful glowing light, "
            "highly detailed, sharp focus, full-bleed edge-to-edge scene, no frame, no border, main subject in the lower half, "
            "clean uncluttered sky or wall in the upper third, no text, no letters, no words, no watermark")


def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size, layout_engine=ImageFont.Layout.RAQM)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ------------------------------------------------------------------ backgrounds

def http_get(url, headers=None, timeout=150):
    req = urllib.request.Request(url, headers={"User-Agent": "baatzindagiki-autopost/1.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cover(img):
    img = img.convert("RGB")
    s = max(W / img.width, H / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    l, t = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((l, t, l + W, t + H))


BACKGROUNDS = ROOT / "content" / "backgrounds"


def premade_path(category, idx):
    return BACKGROUNDS / category / f"{idx:03d}.jpg"


def bg_premade(category, idx):
    """A background generated in advance by the 'Prepare backgrounds' workflow."""
    p = premade_path(category, idx)
    if p.exists():
        try:
            return cover(Image.open(p)), f"premade:{p.relative_to(ROOT)}"
        except Exception as e:  # noqa: BLE001
            print(f"Pre-made background unreadable ({p}): {e}", file=sys.stderr)
    return None, None


def _pollinations_image(data):
    img = Image.open(io.BytesIO(data))
    img.load()
    if img.width < 512:
        raise ValueError(f"image too small ({img.width}px)")
    w, h = img.size  # trim edges (stray frames) and the bottom strip where the free tier stamps its logo
    return cover(img.convert("RGB").crop((int(w * 0.04), int(h * 0.03), int(w * 0.96), int(h * 0.90))))


def bg_pollinations(prompt, seed, attempts=4, wait=20):
    """AI background. With a free POLLINATIONS_KEY (enter.pollinations.ai) it uses the keyed API first;
    otherwise (or if that fails) the anonymous endpoint, which is throttled, so it retries patiently."""
    full = urllib.parse.quote(f"{prompt}, {NEGATIVE}")
    q = f"width={W}&height={H + 140}&seed={seed}&nologo=true&model=flux"
    key = os.environ.get("POLLINATIONS_KEY", "").strip()
    tries = []
    if key:
        tries.append(("pollinations-key", f"https://gen.pollinations.ai/image/{full}?{q}", {"Authorization": f"Bearer {key}"}))
    tries.append(("pollinations", f"https://image.pollinations.ai/prompt/{full}?{q}", {}))
    for name, url, headers in tries:
        for attempt in range(attempts):
            try:
                return _pollinations_image(http_get(url, headers, timeout=120)), name
            except Exception as e:  # noqa: BLE001
                print(f"{name} attempt {attempt + 1}/{attempts} failed: {e}", file=sys.stderr)
            if attempt < attempts - 1:
                time.sleep(wait * (attempt + 1))
    return None, None


STOP = {"a", "an", "the", "of", "on", "in", "at", "with", "and", "by", "for", "to", "from", "into", "its",
        "his", "her", "their", "while", "near", "over", "under", "one", "two", "small", "large", "giant", "soft",
        "warm", "golden", "glowing", "beautiful", "cinematic", "light", "lit", "seen", "another", "being", "away"}


def pexels_queries(prompt, category):
    """Search words picked automatically from the quote's scene prompt, most specific first."""
    scene = prompt.split(",")[0].lower()
    words = [w.strip(".'\"") for w in scene.replace("-", " ").split()]
    words = [w for w in words if w and w not in STOP]
    tries = []
    if words:
        tries.append(" ".join(words[:5]))
        tries.append(" ".join(words[:3]))
    tries.append(STYLE[category]["pexels"])
    seen, out = set(), []
    for q in tries:
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def bg_pexels(prompt, category, seed):
    """A free stock photo from Pexels (needs the free PEXELS_API_KEY secret). Picks a portrait
    photo that matches the quote's scene; the seed (date + slot) keeps the choice varied."""
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return None, None
    for q in pexels_queries(prompt, category):
        try:
            res = json.loads(http_get("https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
                {"query": q, "orientation": "portrait", "size": "large", "per_page": 15}), {"Authorization": key}, 30))
            photos = [p for p in (res.get("photos") or []) if p.get("width", 0) >= 1000]
            if not photos:
                print(f"Pexels: nothing for '{q}', trying broader words", file=sys.stderr)
                continue
            ph = random.Random(seed).choice(photos[:10])
            img = Image.open(io.BytesIO(http_get(ph["src"]["large2x"], timeout=60)))
            return cover(img), f"pexels:{ph['id']} ('{q}', photo by {ph.get('photographer', '?')})"
        except Exception as e:  # noqa: BLE001
            print(f"Pexels failed for '{q}': {e}", file=sys.stderr)
    return None, None


def bg_pixabay(prompt, category, seed):
    """A free stock photo from Pixabay (needs the free PIXABAY_API_KEY secret from pixabay.com/api/docs).
    Same automatic search words as Pexels; photos are downloaded, never hot-linked."""
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return None, None
    for q in pexels_queries(prompt, category):
        try:
            res = json.loads(http_get("https://pixabay.com/api/?" + urllib.parse.urlencode(
                {"key": key, "q": q[:100], "image_type": "photo", "orientation": "vertical",
                 "safesearch": "true", "per_page": 20, "min_width": 800, "order": "popular"}), timeout=30))
            hits = res.get("hits") or []
            if not hits:
                print(f"Pixabay: nothing for '{q}', trying broader words", file=sys.stderr)
                continue
            ph = random.Random(seed).choice(hits[:10])
            img = Image.open(io.BytesIO(http_get(ph["largeImageURL"], timeout=60)))
            return cover(img), f"pixabay:{ph['id']} ('{q}', by {ph.get('user', '?')})"
        except Exception as e:  # noqa: BLE001
            print(f"Pixabay failed for '{q}': {e}", file=sys.stderr)
    return None, None


def bg_gradient(c1, c2):
    a, b = hex_rgb(c1), hex_rgb(c2)
    grad = Image.linear_gradient("L").resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), b), Image.new("RGB", (W, H), a), grad), "gradient"


# ------------------------------------------------------------------ text layout

def parse(text):
    """'a *b c*। d' -> lines of [(segment, highlighted, space_after)]; '*' may sit mid-word."""
    lines, on = [], False
    for raw in text.split("\n"):
        segs = []
        words = raw.split()
        for wi, w in enumerate(words):
            parts = w.split("*")
            for pi, part in enumerate(parts):
                if pi > 0:
                    on = not on
                if part:
                    segs.append([part, on, False])
            if segs:
                segs[-1][2] = wi < len(words) - 1
        lines.append([tuple(x) for x in segs])
    return lines


def line_text(segs):
    return "".join(t + (" " if sp else "") for t, _, sp in segs)


def line_width(d, segs, f):
    return d.textlength(line_text(segs), font=f)


def layout(d, text, font_name, max_w, max_h):
    lines = parse(text)
    for size in range(76, 39, -2):
        f = font(font_name, size)
        lh = int(size * 1.38)
        if all(line_width(d, ln, f) <= max_w for ln in lines) and lh * len(lines) <= max_h:
            return f, lines, lh
    # fallback: word wrap at the smallest size
    f = font(font_name, 40)
    out = []
    for ln in lines:
        cur = []
        for seg in ln:
            if cur and cur[-1][2] and line_width(d, cur + [seg], f) > max_w:
                cur[-1] = (cur[-1][0], cur[-1][1], False)
                out.append(cur)
                cur = []
            cur.append(seg)
        out.append(cur)
    return f, out, int(40 * 1.38)


def draw_text_block(base, lines, f, lh, top, hl_color):
    """Draw centered lines with a soft shadow; highlighted words in hl_color."""
    shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    fg = Image.new("RGBA", base.size, (0, 0, 0, 0))
    fd = ImageDraw.Draw(fg)
    space = fd.textlength(" ", font=f)
    y = top
    for ln in lines:
        x = (W - line_width(fd, ln, f)) / 2
        for word, hl, sp in ln:
            col = hex_rgb(hl_color) if hl else (255, 255, 255)
            sd.text((x + 3, y + 4), word, font=f, fill=(0, 0, 0, 230), anchor="ls")
            fd.text((x, y), word, font=f, fill=col + (255,), anchor="ls")
            x += fd.textlength(word, font=f) + (space if sp else 0)
        y += lh
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))
    return Image.alpha_composite(Image.alpha_composite(base, shadow), fg)


def compose(bg, category, text):
    st = STYLE[category]
    img = ImageEnhance.Contrast(ImageEnhance.Color(bg).enhance(1.18)).enhance(1.06).convert("RGBA")

    # Dark scrim behind the text area so any background stays readable.
    scrim = Image.new("L", (1, H))
    for y in range(H):
        if y < 760:
            a = 150 - int(60 * (y / 760))
        elif y < 980:
            a = int(90 * (1 - (y - 760) / 220))
        else:
            a = int(90 * ((y - 980) / (H - 980)) ** 2)
        scrim.putpixel((0, y), max(0, a))
    img = Image.alpha_composite(img, Image.merge("RGBA", [Image.new("L", (W, H), 0)] * 3 + [scrim.resize((W, H))]))

    d = ImageDraw.Draw(img)
    top = 150
    if st["header"]:
        hf = font("RozhaOne-Regular.ttf", 64)
        img = draw_text_block(img, [[(st["header"], True, False)]], hf, 80, 170, st["hl"])
        top = 260
    f, lines, lh = layout(d, text, "Mukta-ExtraBold.ttf", W - 160, 760 - top)
    img = draw_text_block(img, lines, f, lh, top + f.size, st["hl"])

    # Watermark bottom-right, like the existing posts.
    wf = font("RozhaOne-Regular.ttf", 34)
    wd = ImageDraw.Draw(img)
    wd.text((W - 48 + 2, H - 52 + 2), "बात ज़िंदगी की", font=wf, fill=(0, 0, 0, 160), anchor="rs")
    wd.text((W - 48, H - 52), "बात ज़िंदगी की", font=wf, fill=(255, 255, 255, 235), anchor="rs")
    return img.convert("RGB")


def caption_for(category, text):
    plain = text.replace("*", "").replace("\n", " ").replace("  ", " ")
    return (f"{plain}\n\n{CAPTIONS[category]}\n\n"
            f"अगर ये बात दिल को छू गई, तो अपनों के साथ ज़रूर शेयर करें और @baatzindgiki.official को फ़ॉलो करें।\n\n"
            f"{TAGS[category]} {COMMON_TAGS}")


# ------------------------------------------------------------------ quotes

FRESH = ROOT / "content" / "fresh.json"


def pick_quotes(category, n, bank, state, force_index=None):
    """New AI-written quotes first (content/fresh.json, see gen_quotes.py), oldest first;
    if there are not enough, the hand-written bank fills in (rotating, oldest-used first)."""
    items = []
    if force_index is None and FRESH.exists():
        pool = json.loads(FRESH.read_text(encoding="utf-8")).get(category, [])
        items = [dict(x) for x in pool[:n]]
    i = force_index if force_index is not None else state.get(category, 0)
    while len(items) < n:
        j = i % len(bank)
        items.append({"t": bank[j]["t"], "p": bank[j]["p"], "idx": j})
        i += 1
    return items


def mark_used(category, items, bank, state):
    used_ids = {it["id"] for it in items if "id" in it}
    if used_ids and FRESH.exists():
        fresh = json.loads(FRESH.read_text(encoding="utf-8"))
        fresh[category] = [x for x in fresh.get(category, []) if x.get("id") not in used_ids]
        FRESH.write_text(json.dumps(fresh, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    from_bank = [it for it in items if "idx" in it]
    if from_bank:
        state[category] = (from_bank[-1]["idx"] + 1) % len(bank)
        STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def premade_any(category, key):
    """A ready-made background of the same category, chosen by the quote, for new quotes."""
    files = sorted((BACKGROUNDS / category).glob("*.jpg"))
    if not files:
        return None, None
    p = files[int(hashlib.sha1(key.encode()).hexdigest(), 16) % len(files)]
    try:
        return cover(Image.open(p)), f"premade-pool:{p.relative_to(ROOT)}"
    except Exception:  # noqa: BLE001
        return None, None


def background_for(item, category, order, seed, no_network, first=True):
    """Background for one quote, without AI images (Instagram labels those "AI info"):
    a real stock photo (Pixabay / Pexels) when a key is set, otherwise a background drawn by code.
    AI sources (premade, pollinations) are used only if someone adds them to BG_ORDER on purpose."""
    for source in order:
        bg, src = None, None
        if source == "art":
            bg, src = art.art_background(category, item["t"]), "art"
        elif source == "premade":
            bg, src = bg_premade(category, item["idx"]) if "idx" in item else premade_any(category, item["t"])
        elif no_network:
            continue
        elif source == "pexels":
            bg, src = bg_pexels(item["p"], category, seed)
        elif source == "pixabay":
            bg, src = bg_pixabay(item["p"], category, seed)
        elif source == "pollinations":
            bg, src = bg_pollinations(item["p"], seed, attempts=3 if first else 2)
        if bg is not None:
            return bg, src
    return art.art_background(category, item["t"]), "art"


# ------------------------------------------------------------------ slot + state

def slot_minutes(s):
    """Minutes after midnight: "09" -> 540, "0730" -> 450."""
    return int(s[:2]) * 60 + int(s[2:] or 0)


def current_slot():
    now = datetime.now(IST)
    mins = now.hour * 60 + now.minute
    return min(SLOTS, key=lambda s: abs(slot_minutes(s) - mins))


def main():
    if not features.check("raqm"):
        sys.exit("Pillow is missing libraqm, so Hindi text would render incorrectly. Install libraqm.")
    p = argparse.ArgumentParser()
    p.add_argument("--slot", default="auto")
    p.add_argument("--out", default="out")
    p.add_argument("--index", type=int, help="force a quote index (preview)")
    p.add_argument("--no-network", action="store_true", help="skip AI/Pexels, use gradient (local preview)")
    p.add_argument("--advance", action="store_true", help="save the rotation position (live runs only)")
    p.add_argument("--no-reel", action="store_true", help="never make a reel, even for reel slots")
    a = p.parse_args()

    slot = current_slot() if a.slot in ("auto", "") else a.slot.zfill(2)
    if slot not in SLOTS:
        sys.exit(f"Unknown slot {slot}")
    category = SLOTS[slot]
    bank = json.loads(BANK.read_text(encoding="utf-8"))[category]
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    seed = int(datetime.now(IST).strftime("%Y%m%d")) * 10 + (int(slot) // 3 if len(slot) == 2 else 1 + 2 * (int(slot) // 600))
    reel_slots = {x.strip().zfill(2) for x in (os.environ.get("REEL_SLOTS", "").strip() or "06,12,18").split(",") if x.strip()}
    want_reel = slot in reel_slots and not a.no_reel
    items = pick_quotes(category, 3 if want_reel else 1, bank, state, a.index)

    # Background sources, tried in order (repo variable BG_ORDER can change it):
    #   pexels       - free stock photo matched to the quote (needs PEXELS_API_KEY)
    #   pixabay      - free stock photo matched to the quote (needs PIXABAY_API_KEY)
    #   art          - background drawn by code (always works, no AI label)
    #   premade, pollinations - AI images: NOT used by default, Instagram tags them "AI info"
    order = [x.strip() for x in (os.environ.get("BG_ORDER", "").strip() or "pixabay,pexels,art").split(",") if x.strip()]
    bgs = [background_for(it, category, order, seed + k, a.no_network, first=(k == 0)) for k, it in enumerate(items)]
    bg, src = bgs[0]

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    item = items[0]
    compose(bg, category, item["t"]).save(out / "post.jpg", "JPEG", quality=92, optimize=True)
    (out / "caption.txt").write_text(caption_for(category, item["t"]), encoding="utf-8")
    print(f"slot={slot} category={category} quote={item.get('id', item.get('idx'))} background={src}")

    # Reels: these slots get a ~35-second "3 बातें" video using 3 quotes of the category
    # (repo variable REEL_SLOTS changes which slots)
    kind, thumb = "image", 0
    if want_reel:
        import make_reel  # local module; imports this one, so it is loaded only when needed
        pairs = [(it["t"], b if b is not None else bg) for it, (b, _) in zip(items, bgs)]
        thumb = make_reel.make_reel(pairs, category, out / "reel.mp4", seed=seed)
        (out / "caption.txt").write_text(make_reel.reel_caption(category, [t for t, _ in pairs]), encoding="utf-8")
        kind = "reel"
        print(f"reel: {out / 'reel.mp4'} (cover at {thumb} ms, quotes {[it.get('id', it.get('idx')) for it in items]})")

    if a.advance:
        mark_used(category, items, bank, state)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as fh:
            fh.write(f"slot={slot}\ncategory={category}\nbackground={src}\nkind={kind}\nthumb={thumb}\n")


if __name__ == "__main__":
    main()
