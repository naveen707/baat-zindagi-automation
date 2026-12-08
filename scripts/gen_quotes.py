#!/usr/bin/env python3
"""Write brand-new Hindi quotes with a free AI and keep a small stock of unused ones per category.

  content/fresh.json    unused new quotes, consumed by autopost.py (oldest first)
  content/history.json  every quote ever written or posted (normalised), so nothing ever repeats

Run after every live post (and by hand):  python scripts/gen_quotes.py --category shayari --target 9
Providers, tried in order (all free):
  gemini        Google AI Studio key in the GEMINI_API_KEY secret (best Hindi; optional)
  pollinations  keyed (POLLINATIONS_KEY) or anonymous text API, no account needed
Every candidate is checked (Hindi only, 2–4 short lines, one *highlight*, no links/hashtags,
not similar to any earlier quote) and rejected otherwise. If all providers fail, nothing changes:
autopost.py then falls back to the hand-written bank, so posting never stops.
"""
import argparse
import difflib
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "content" / "bank.json"
FRESH = ROOT / "content" / "fresh.json"
HISTORY = ROOT / "content" / "history.json"
IST = timezone(timedelta(hours=5, minutes=30))
CATEGORIES = ["morning", "motivation", "lesson", "family", "shayari", "night"]

BRIEF = {
    "morning": "सुबह की शुभकामना + भगवान/भक्ति से जुड़ी सकारात्मक बात (राम, कृष्ण, शिव, हनुमान, माँ दुर्गा, ईश्वर का नाम ले सकते हैं)। दिन अच्छा जाए, ऐसी भावना।",
    "motivation": "हौसला और मेहनत की प्रेरणा — हार न मानना, संघर्ष, सफलता, आत्मविश्वास।",
    "lesson": "ज़िंदगी के सबक — लोग, वक़्त, भरोसा, अनुभव, सच्चाई। थोड़ा गहरा और सोचने पर मजबूर करे।",
    "family": "माँ, पिता, भाई, बहन, परिवार और रिश्तों की क़दर। भावुक, सम्मान भरा, बिल्कुल पारिवारिक (रोमांटिक नहीं)।",
    "shayari": "दर्द/उदासी/अकेलापन/यादें/टूटा भरोसा पर दो-चार पंक्तियों की भावुक शायरी। सभ्य भाषा, कोई अश्लीलता नहीं।",
    "night": "शुभ रात्रि + भगवान/भक्ति से जुड़ी सुकून भरी बात। चिंता भगवान पर छोड़कर चैन की नींद, कल की उम्मीद।",
}
ANGLES = {
    "morning": ["सूरज की पहली किरण", "आरती और दीया", "मंदिर की घंटी", "हनुमान जी का साहस", "राधे-कृष्ण का प्रेम", "शिव का धैर्य",
                "माँ दुर्गा की शक्ति", "राम नाम", "आभार और शुक्रिया", "नई शुरुआत", "माता-पिता का आशीर्वाद", "चाय और सुबह की शांति"],
    "motivation": ["असफलता के बाद उठना", "मेहनत बनाम क़िस्मत", "लोगों की बातें", "अकेले लड़ना", "छोटे क़दम", "धैर्य",
                   "ख़ुद पर भरोसा", "आलस छोड़ना", "सपनों की क़ीमत", "पढ़ाई/करियर", "समय की क़दर", "डर से आगे"],
    "lesson": ["मतलबी लोग", "ख़ामोशी", "वक़्त की पहचान", "भरोसा", "उम्मीदें", "पैसा और रिश्ते", "अहंकार", "माफ़ी",
               "दिखावा", "सही लोग", "अनुभव", "ग़ुस्सा", "दूसरों से तुलना", "सादगी"],
    "family": ["माँ का त्याग", "पिता की ख़ामोश मेहनत", "भाई का साथ", "बहन का प्यार", "बूढ़े माँ-बाप", "घर की रोटी",
               "दादा-दादी", "बचपन की यादें", "परिवार का साथ मुश्किल में", "माँ-बाप की क़दर", "बेटी", "संयुक्त परिवार"],
    "shayari": ["यादें", "अधूरी बातें", "बदलते लोग", "अकेलापन", "मुस्कान के पीछे दर्द", "इंतज़ार", "टूटा भरोसा",
                "रात और आँसू", "ख़ामोशी", "दूरियाँ", "बेवफ़ाई", "ख़ुद से प्यार"],
    "night": ["दिन का शुक्रिया", "चिंता भगवान पर", "चाँद और तारे", "कल की उम्मीद", "माफ़ करके सोना", "शिव/कृष्ण का स्मरण",
              "सुकून की नींद", "थकान और आराम", "माँ की लोरी", "प्रार्थना", "आज के सबक", "दिल हल्का करना"],
}
SCENE_RULE = ("p = an English scene description for an AI background image (12–30 words): a cinematic, warm, "
              "emotional scene that matches the quote; Indian setting; no text, letters, logos or famous people; "
              "faces turned away or silhouettes")
FAMILY_SUFFIX = ", wholesome Indian family moment, parents and children, not romantic"


# ------------------------------------------------------------------ storage

def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def norm(text):
    """Comparable form: Devanagari letters only (no punctuation, spaces, nukta or highlights)."""
    t = text.replace("़", "")
    return "".join(ch for ch in t if "ऀ" <= ch <= "ॿ" and ch not in "।॥")


def history_for(category):
    hist = load(HISTORY, {})
    if category not in hist:  # first run: seed with the hand-written bank
        hist[category] = [norm(x["t"]) for x in load(BANK, {}).get(category, [])]
    return hist


# ------------------------------------------------------------------ checks

def clean(t):
    t = t.strip().strip('"').replace("\\n", "\n").replace("\r", "")
    t = re.sub(r"[ \t]+", " ", t)
    t = "\n".join(ln.strip() for ln in t.split("\n") if ln.strip())
    t = t.replace("**", "*")
    lines = t.split("\n")
    # a 1–2 word tail like "होता है।" reads as a broken line: join it to the line above
    while len(lines) > 2 and len(lines[-1].split()) <= 2 and "*" not in lines[-1] \
            and len((lines[-2] + " " + lines[-1]).replace("*", "")) <= 36:
        lines[-2:] = [lines[-2] + " " + lines[-1]]
    return "\n".join(lines)


def check(t, p):
    """Return a reason the quote is unusable, or None if it is fine."""
    if re.search(r"[A-Za-z@#]|http", t):
        return "non-Hindi text"
    lines = t.split("\n")
    if not 2 <= len(lines) <= 4:
        return f"{len(lines)} lines"
    if any(len(ln.replace("*", "")) > 36 for ln in lines):
        return "line too long"
    plain = t.replace("*", "").replace("\n", " ")
    if not 25 <= len(plain) <= 140:
        return f"length {len(plain)}"
    letters = [ch for ch in plain if ch.isalpha()]
    if not letters or sum("ऀ" <= ch <= "ॿ" for ch in letters) / len(letters) < 0.97:
        return "not Devanagari"
    stars = t.count("*")
    if stars not in (2, 4):
        return "highlight missing"
    if any(len(seg) > 20 or not seg.strip() for seg in re.findall(r"\*([^*]*)\*", t)):
        return "bad highlight"
    if any("*" in ln and ln.count("*") % 2 for ln in lines):
        return "highlight crosses a line"
    if not p or not re.fullmatch(r"[\x20-\x7e]{30,400}", p):
        return "bad scene prompt"
    if re.search(r"\b(text|words|letters|caption|logo|quote)\b", p, re.I):
        return "scene asks for text"
    return None


def too_similar(n, pool):
    for old in pool:
        if n == old:
            return True
        if abs(len(n) - len(old)) < 25:
            sm = difflib.SequenceMatcher(None, n, old, autojunk=False)
            if sm.real_quick_ratio() >= 0.72 and sm.quick_ratio() >= 0.72 and sm.ratio() >= 0.72:
                return True
    return False


# ------------------------------------------------------------------ providers

def post_json(url, body, headers, timeout=100):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "baat-zindagi-bot/1.0", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def gemini_models(key):
    """Preferred model names first, then any text 'flash' model the key can use (names change over time)."""
    wanted = [m.strip() for m in (os.environ.get("GEMINI_MODEL") or "gemini-flash-lite-latest,gemini-flash-latest").split(",") if m.strip()]
    try:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                                     headers={"x-goog-api-key": key})
        with urllib.request.urlopen(req, timeout=60) as r:
            listed = json.loads(r.read().decode())["models"]
        names = [m["name"].split("/", 1)[1] for m in listed
                 if "generateContent" in m.get("supportedGenerationMethods", [])
                 and "flash" in m["name"] and not re.search(r"image|tts|audio|live|thinking|robotics|computer", m["name"])]
        names.sort(key=lambda n: ("lite" not in n, [-int(x) for x in re.findall(r"\d+", n)]))
        wanted += [n for n in names if n not in wanted][:3]
    except Exception as e:  # noqa: BLE001
        print(f"gemini model list failed: {str(e)[:160]}", file=sys.stderr)
    return wanted


def ask_gemini(prompt):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return None
    for m in gemini_models(key):
        for attempt in range(2):
            try:
                r = post_json(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                              {"contents": [{"parts": [{"text": prompt}]}],
                               "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"}},
                              {"x-goog-api-key": key})
                return "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"]), f"gemini:{m}"
            except urllib.error.HTTPError as e:
                print(f"gemini {m} failed: HTTP {e.code} {e.read()[:200]!r}", file=sys.stderr)
                if e.code not in (429, 500, 503):
                    break
                time.sleep(30)
            except Exception as e:  # noqa: BLE001
                print(f"gemini {m} failed: {str(e)[:160]}", file=sys.stderr)
                break
    return None


def ask_pollinations(prompt):
    key = os.environ.get("POLLINATIONS_KEY", "").strip()
    msgs = [{"role": "system", "content": "You are a skilled Hindi poet and copywriter. Reply with JSON only."},
            {"role": "user", "content": prompt}]
    tries = []
    if key:
        tries.append(("pollinations-key", "https://gen.pollinations.ai/v1/chat/completions", {"Authorization": f"Bearer {key}"}))
    tries.append(("pollinations", "https://text.pollinations.ai/openai", {}))
    for name, url, headers in tries:
        for attempt in range(3):
            try:
                r = post_json(url, {"model": "openai", "messages": msgs, "temperature": 1.0,
                                    "seed": random.randint(1, 10**9)}, headers)
                return r["choices"][0]["message"]["content"], name
            except Exception as e:  # noqa: BLE001
                print(f"{name} attempt {attempt + 1} failed: {str(e)[:160]}", file=sys.stderr)
                if getattr(e, "code", None) in (401, 402, 403):
                    break  # needs a key or credits; retrying will not help
                time.sleep(15 * (attempt + 1))
    return None


PROVIDERS = {"gemini": ask_gemini, "pollinations": ask_pollinations}


def extract(raw):
    m = re.search(r"\{.*\}|\[.*\]", raw, re.S)
    if not m:
        return []
    data = json.loads(m.group(0))
    if isinstance(data, dict):
        data = data.get("quotes") or next((v for v in data.values() if isinstance(v, list)), [])
    return [x for x in data if isinstance(x, dict)]


def build_prompt(category, n, examples, angle):
    ex = "\n".join(json.dumps({"t": e["t"], "p": e["p"]}, ensure_ascii=False) for e in examples)
    return f"""Instagram पेज "बात ज़िंदगी की" के लिए {n} बिल्कुल नए, मौलिक हिंदी कोट्स लिखिए।

विषय: {BRIEF[category]}
इस बार का खास पहलू: {angle} (हर कोट अलग बात कहे, एक-दूसरे को दोहराए नहीं)

नियम:
- सिर्फ़ देवनागरी हिंदी (आम बोलचाल की, जैसे उर्दू-हिंदी मिश्रित शब्द चलेंगे)। कोई अंग्रेज़ी शब्द, इमोजी, हैशटैग या नाम नहीं।
- हर कोट 2 से 4 छोटी पंक्तियों में, पंक्तियाँ "\\n" से अलग। हर पंक्ति 30 अक्षरों से छोटी।
- सबसे असरदार 1–3 शब्दों को *तारों* के बीच रखें, जैसे *सबसे अमीर* — सिर्फ़ एक जगह।
- हर कोट अपने आप में पूरी, साफ़ और गहरी बात कहे — पढ़ते ही दिल को छू जाए। व्याकरण सही हो, बात अटपटी न लगे।
- पंक्तियाँ अर्थ के हिसाब से तोड़ें; आख़िरी पंक्ति सिर्फ़ "होता है।" जैसी अधूरी न हो।
- मौलिक हो: किसी मशहूर शायर/किताब/गाने की पंक्ति नहीं। सकारात्मक और सभ्य, किसी धर्म/जाति/व्यक्ति का अपमान नहीं, राजनीति नहीं।
- {SCENE_RULE}

उदाहरण (स्टाइल के लिए, इन्हें दोहराइए नहीं):
{ex}

सिर्फ़ JSON लौटाइए: {{"quotes": [{{"t": "...", "p": "..."}}]}}"""


# ------------------------------------------------------------------ main

def top_up(category, target, order, max_calls=3):
    fresh = load(FRESH, {})
    pool = fresh.setdefault(category, [])
    hist = history_for(category)
    seen = hist[category]
    bank = load(BANK, {}).get(category, [])
    calls = 0
    while len(pool) < target and calls < max_calls:
        calls += 1
        need = min(12, target - len(pool) + 4)  # ask for a few extra; some get rejected
        examples = random.sample(bank, min(4, len(bank))) + pool[-2:]
        prompt = build_prompt(category, need, examples, random.choice(ANGLES[category]))
        got = None
        for name in order:
            got = PROVIDERS[name](prompt)
            if got:
                break
        if not got:
            print("No AI provider answered (add the free GEMINI_API_KEY secret); keeping the current stock.")
            break
        raw, src = got
        try:
            cands = extract(raw)
        except Exception as e:  # noqa: BLE001
            print(f"{src}: unreadable reply ({e})")
            continue
        added = 0
        for c in cands:
            t, p = clean(str(c.get("t", ""))), str(c.get("p", "")).strip()
            why = check(t, p)
            n = norm(t)
            if not why and too_similar(n, seen):
                why = "too similar to an earlier quote"
            if why:
                print(f"  rejected ({why}): {t.replace(chr(10), ' / ')[:70]}")
                continue
            if category == "family" and "not romantic" not in p:
                p = p.rstrip(". ") + FAMILY_SUFFIX
            qid = datetime.now(IST).strftime("%Y%m%d") + "-" + hashlib.sha1(n.encode()).hexdigest()[:8]
            pool.append({"id": qid, "t": t, "p": p, "by": src})
            seen.append(n)
            added += 1
            print(f"  + {t.replace(chr(10), ' / ')}")
        print(f"{category}: {added}/{len(cands)} accepted from {src}; stock {len(pool)}")
    save(FRESH, fresh)
    save(HISTORY, hist)
    return len(pool)


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--category", action="append", help="category to top up (repeatable; default all)")
    ap.add_argument("--target", type=int, default=9, help="keep at least this many unused quotes per category")
    ap.add_argument("--providers", default=os.environ.get("QUOTE_PROVIDERS") or "gemini,pollinations")
    a = ap.parse_args()
    order = [x.strip() for x in a.providers.split(",") if x.strip() in PROVIDERS]
    for c in a.category or CATEGORIES:
        if c not in BRIEF:
            sys.exit(f"Unknown category {c}")
        top_up(c, a.target, order)


if __name__ == "__main__":
    main()
