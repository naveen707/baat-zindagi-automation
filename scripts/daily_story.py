#!/usr/bin/env python3
"""The daily story video, start to finish: write a new story, check it, animate it.

  python scripts/daily_story.py --out out [--advance] [--bank] [--write-only]

1. A free AI (same providers as gen_quotes.py) writes a new story as JSON, using only the people, places,
   actions and props that story_draw.py can draw. A second AI pass corrects logic and Hindi.
2. Every story goes through check(); a bad one is rejected and asked for again (3 tries).
3. If no AI story passes, a hand-written story from content/stories.json is used, so the slot never stays empty.
4. story_video.py turns it into out/reel.mp4 + out/post.jpg + out/caption.txt.
--advance (live runs only) records it in content/story_history.json so it is never repeated.
"""
import argparse
import json
import os
import random
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("GEMINI_MODEL", "gemini-flash-latest,gemini-flash-lite-latest")   # the stronger model first
import gen_quotes as Q  # noqa: E402
import story_draw as D  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BANK = ROOT / "content" / "stories.json"
HISTORY = ROOT / "content" / "story_history.json"
NEXT = ROOT / "content" / "next_story.json"      # optional: a chosen story, used once instead of a new one
IST = timezone(timedelta(hours=5, minutes=30))
MOODS = ["happy", "neutral", "sad", "cry", "surprised", "worried", "angry", "love"]
TIMES = ["morning", "day", "evening", "night"]
FX = ["rain", "hearts", "sparkles"]
SOLO = {"walk", "carry"}
THEMES = [
    "पिता का चुपचाप किया त्याग", "माँ का झूठ कि भूख नहीं है", "बूढ़े माँ-बाप का इंतज़ार", "ग़रीब की ईमानदारी", "छोटे भाई-बहन का प्यार",
    "शिक्षक ने बदली ज़िंदगी", "अनजान की मदद लौटकर आई", "ग़ुस्से में कही बात का पछतावा", "दादाजी की सीख", "मेहनत का फल देर से मिला",
    "पैसे से बड़ा वक़्त", "दोस्ती की असली परख", "असफलता के बाद दूसरी कोशिश", "घमंड का टूटना", "पेड़ लगाने वाला बूढ़ा", "फ़ोन में खोया परिवार",
    "बेटी का सपना", "माफ़ी माँगने की हिम्मत", "रोटी की क़दर", "बिना बताए की गई नेकी", "पहली कमाई", "पुरानी चिट्ठी", "गाँव छोड़कर शहर गया बेटा",
    "किसी को छोटा मत समझो", "माँ के हाथ का खाना", "उधार और भरोसा", "डर पर जीत", "सच बोलने का इनाम", "दादी की कहानी", "साथ बैठकर खाना",
]


# ------------------------------------------------------------------ checks

def pair(v):
    """Always exactly [first half, second half], whatever shape the AI used."""
    if not isinstance(v, (list, tuple)):
        return [v, v]
    return [v[0], v[-1]] if v else [None, None]


def hindi(t):
    if re.search(r"[A-Za-z@#*_0-9]|http", t):
        return False
    let = [c for c in t if c.isalpha()]
    return bool(let) and sum("ऀ" <= c <= "ॿ" for c in let) / len(let) > .98


NUKTA = {"फोन": "फ़ोन", "आवाज": "आवाज़", "जिंदगी": "ज़िंदगी", "जिम्मेदारी": "ज़िम्मेदारी", "खुश": "ख़ुश", "खुशी": "ख़ुशी", "जरूरत": "ज़रूरत", "जरूर": "ज़रूर",
         "रोज": "रोज़", "मेज": "मेज़", "दरवाजा": "दरवाज़ा", "दरवाजे": "दरवाज़े", "खरीदा": "ख़रीदा", "खरीद": "ख़रीद", "गरीब": "ग़रीब", "इंतजार": "इंतज़ार", "फर्क": "फ़र्क"}


def nukta(t):
    """The voice needs the dots (फ़, ज़) to say these words properly."""
    return re.sub(r"[ऀ-ॣ]+", lambda m: NUKTA.get(m.group(0), m.group(0)), t)


def tidy(s):
    """Repair small, harmless mistakes instead of rejecting the whole story."""
    s = {k: s.get(k) for k in ("title", "voice", "hook_caption", "scenes", "moral")}
    s["voice"] = s["voice"] if s["voice"] in ("male", "female") else "male"
    for k in ("title", "moral", "hook_caption"):
        s[k] = re.sub(r"\s+", " ", str(s[k] or "").replace("॥", "")).strip(' "।' if k == "title" else ' "')
        s[k] = nukta(s[k])
    for sc in s["scenes"] or []:
        sc["say"] = re.sub(r"\s+", " ", re.sub(r"[\"'“”‘’\-–—:;]", " ", str(sc.get("say", "")))).strip()
        sc["say"] = nukta(sc["say"])
        if sc["say"] and sc["say"][-1] not in "।!?…":
            sc["say"] += "।"
        if sc.get("fx") not in FX or (sc["fx"] == "rain" and sc.get("set") not in D.OUTDOOR):
            sc.pop("fx", None)
        if sc.get("shot") != "close" or len(sc.get("cast") or []) != 1:
            sc.pop("shot", None)
        for a in sc.get("cast") or []:
            for k in ("act", "mood"):
                a[k] = pair(a.get(k))
            if a.get("prop") is not None:
                p = [x if isinstance(x, str) and x in D.PROPS else None for x in pair(a["prop"])]
                a["prop"] = p if any(p) else None
            if "phone" in pair(a.get("act")):          # a phone call needs a phone in the hand
                a["prop"] = ["phone" if x == "phone" else p for x, p in zip(pair(a["act"]), pair(a.get("prop")))]
            for k in ("at", "face"):
                a.pop(k, None)
            if "hug" in pair(a.get("act")) and len(sc["cast"]) != 2:
                a["act"] = ["stand" if x == "hug" else x for x in pair(a["act"])]
    return s


def check(s, past):
    """Return a reason the story is unusable, or None."""
    if not (4 <= len(s["title"]) <= 30 and hindi(s["title"])):
        return "title"
    if not (20 <= len(s["moral"]) <= 95 and hindi(s["moral"])):
        return "moral"
    if not (15 <= len(s["hook_caption"]) <= 160 and hindi(s["hook_caption"])):
        return "hook_caption"
    sc = s["scenes"]
    if not isinstance(sc, list) or not 6 <= len(sc) <= 8:
        return "needs 6-8 scenes"
    for i, x in enumerate(sc, 1):
        if not (18 <= len(x["say"]) <= 90 and hindi(x["say"])):
            return f"scene {i}: narration length/language"
        if x.get("set") not in D.SETS or x.get("time") not in TIMES:
            return f"scene {i}: unknown place or time"
        cast = x.get("cast")
        if not isinstance(cast, list) or not 1 <= len(cast) <= 3:
            return f"scene {i}: needs 1-3 people"
        if len({a.get("who") for a in cast}) != len(cast):
            return f"scene {i}: same person twice"
        for a in cast:
            if a.get("who") not in D.KINDS:
                return f"scene {i}: unknown person {a.get('who')}"
            for k, ok in (("act", D.POSES), ("mood", MOODS)):
                v = pair(a.get(k))
                if len(v) != 2 or any(q not in ok for q in v):
                    return f"scene {i}: unknown {k} {a.get(k)}"
    if len({x["set"] for x in sc}) < 2:
        return "सब दृश्य एक ही जगह हैं; कम से कम 2-3 अलग set चाहिए"
    n = sum(len(x["say"]) for x in sc) + len(s["moral"])
    if not 300 <= n <= 480:
        return f"narration is {n} characters, needs 330-440"
    if Q.too_similar(Q.norm(s["title"]), [Q.norm(p["title"]) for p in past]) or \
            Q.too_similar(Q.norm(s["moral"]), [Q.norm(p["moral"]) for p in past]):
        return "too similar to an earlier story"
    return None


# ------------------------------------------------------------------ writing

def prompt(theme, past, example, why):
    lst = ", ".join
    return f"""आप भारतीय परिवारों के लिए छोटी, दिल छू लेने वाली कहानियाँ लिखते हैं। Instagram पेज "बात ज़िंदगी की" के लिए 40-45 सेकंड की कार्टून वीडियो की एक बिल्कुल नई, मौलिक कहानी लिखिए।

विषय: {theme}

कहानी:
- पहला दृश्य ही जिज्ञासा जगाए (कोई अजीब बात, राज़ या तकलीफ़)। बीच में मुश्किल, अंत से पहले भावुक मोड़, फिर सुकून भरा अंत।
- 7 दृश्य। हर दृश्य का "say" वही है जो आवाज़ में बोला जाएगा: 40 से 65 अक्षर, एक सरल वाक्य, बोलचाल की हिंदी।
- सभी "say" और "moral" मिलाकर 350 से 430 अक्षर।
- सिर्फ़ देवनागरी। अंक भी शब्दों में लिखें (दो, दस)। अंग्रेज़ी अक्षर, इमोजी, उद्धरण चिह्न नहीं।
- हर दृश्य पिछले से तर्क के साथ जुड़े; सुनने वाले को बिना देखे भी पूरी कहानी समझ आए। व्याकरण और लिंग (गया/गई) सही हों।
- हिंसा, मौत का दृश्य, राजनीति, धर्म या जाति की तुलना, किसी असली व्यक्ति का नाम, रोमांस: कुछ नहीं। किसी मशहूर कहानी या फ़िल्म की नक़ल नहीं।
- moral: एक पंक्ति, 35 से 80 अक्षर, जो दिल में रह जाए। title: 2 से 5 शब्द।

चित्र: "say" में जो हो रहा है वही दिखे। सिर्फ़ ये मान इस्तेमाल करें:
- set: {lst(D.SETS)}
- time: {lst(TIMES)}
- who: {lst(D.KINDS)} (एक किरदार पूरी कहानी में एक ही who रखे; दो किरदारों का who अलग हो; एक दृश्य में 1 से 3 लोग)
- act: {lst(D.POSES)}
- mood: {lst(MOODS)}
- prop (ज़रूरत हो तो, हाथ में): {lst(D.PROPS)}
- fx (कभी-कभी): rain (सिर्फ़ बाहर), hearts, sparkles
- shot: "close" (सिर्फ़ जब दृश्य में एक ही व्यक्ति हो, भावुक पल)
- act, mood, prop को दो मानों की सूची भी दे सकते हैं: [दृश्य का पहला आधा, दूसरा आधा]। hug के लिए दोनों लोगों का act hug हो। carry के साथ prop load हो।
- कम से कम 3 अलग set इस्तेमाल करें, ताकि वीडियो एक ही कमरे में न अटके (जैसे office, street, park, village से शुरू होकर home तक)।
- cast का पहला व्यक्ति बाईं ओर खड़ा होता है, दूसरा दाईं ओर, आमने-सामने।
- voice: "female" अगर कहानी माँ, दादी या बेटी की हो, वरना "male"।

पहले आ चुकी कहानियाँ (इनसे अलग लिखें): {"; ".join(p["title"] for p in past[-60:]) or "कोई नहीं"}
{f"पिछली कोशिश इस कारण अस्वीकार हुई, इसे सुधारें: {why}" if why else ""}

ढाँचे का उदाहरण (कहानी मत दोहराइए):
{json.dumps(example, ensure_ascii=False)}

सिर्फ़ एक JSON object लौटाइए, इन्हीं keys के साथ: title, voice, hook_caption, scenes, moral."""


def review_prompt(s):
    return f"""आप हिंदी कहानी के सख़्त संपादक हैं। नीचे 40-45 सेकंड की कार्टून कहानी का JSON है। इसे जाँचकर सुधारा हुआ पूरा JSON लौटाइए:
1. व्याकरण, लिंग, वर्तनी और अटपटे वाक्य ठीक करें। वाक्य छोटे और बोलचाल के रहें (हर say 40 से 65 अक्षर)।
2. कहानी में तर्क की कमी हो तो जोड़ें। हर दृश्य का set, cast, act, mood, prop वही दिखाए जो say में कहा गया है।
3. keys और अंग्रेज़ी मान (set, who, act, mood, prop, time) उसी सूची के रहें, नए मान मत बनाइए। दृश्यों की संख्या वही रहे।
सिर्फ़ JSON लौटाइए।

{json.dumps(s, ensure_ascii=False)}"""


def parse(raw):
    m = re.search(r"\{.*\}", raw, re.S)
    d = json.loads(m.group(0))
    return tidy(d.get("story", d) if isinstance(d.get("story", d), dict) else d)


def ask(text, order):
    for name in order:
        got = Q.PROVIDERS[name](text)
        if got:
            return got
    return None


def write_story(past, bank, order, tries=3):
    why, theme = None, None
    recent = {p.get("theme") for p in past[-20:]}
    theme = random.choice([t for t in THEMES if t not in recent] or THEMES)
    for n in range(tries):
        got = ask(prompt(theme, past, random.choice(bank), why), order)
        if not got:
            print("No AI provider answered.")
            return None
        raw, src = got
        try:
            s = parse(raw)
            why = check(s, past)
        except Exception as e:  # noqa: BLE001
            s, why = None, f"unreadable JSON ({str(e)[:80]})"
        print(f"try {n + 1} ({src}, {theme}): {why or 'ok: ' + s['title']}")
        if why:
            continue
        try:                                           # second pass; keep the first draft if it gets worse
            again = ask(review_prompt(s), order)
            better = parse(again[0]) if again else None
            bad = check(better, past) if better else "no reply"
            print(f"review: {bad or 'ok'}")
            s = s if bad else better
        except Exception as e:  # noqa: BLE001
            print(f"review skipped: {str(e)[:100]}")
        return dict(s, by=src, theme=theme)
    return None


def from_bank(past, bank):
    used = [p["title"] for p in past]
    s = min(bank, key=lambda b: max([i for i, t in enumerate(used) if t == b["title"]], default=-1))
    return dict(s, by="bank", theme="bank")


def main():
    sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--advance", action="store_true")
    ap.add_argument("--bank", action="store_true", help="use a hand-written story, no AI")
    ap.add_argument("--write-only", action="store_true", help="write the story, skip the video")
    a = ap.parse_args()
    bank, past = Q.load(BANK, []), Q.load(HISTORY, [])
    order = [x.strip() for x in (os.environ.get("QUOTE_PROVIDERS") or "gemini,pollinations").split(",") if x.strip() in Q.PROVIDERS]
    story, chosen = None, False
    if NEXT.exists():
        try:
            s = tidy(json.loads(NEXT.read_text(encoding="utf-8")))
            why = check(s, past)
            print(f"chosen story: {why or 'ok: ' + s['title']}")
            if not why:
                story, chosen = dict(s, by="chosen", theme="chosen"), True
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    if not a.bank and not story:
        try:
            story = write_story(past, bank, order)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    story = story or from_bank(past, bank)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    thumb = 800
    if not a.write_only:
        import story_video
        seed = int(datetime.now(IST).strftime("%Y%m%d"))
        try:
            thumb = story_video.make(story, out / "reel.mp4", seed)
        except Exception:  # noqa: BLE001
            if story["by"] == "bank":
                raise
            traceback.print_exc()
            print("The new story could not be animated; using a hand-written one.")
            story = from_bank(past, bank)
            thumb = story_video.make(story, out / "reel.mp4", seed)
    (out / "story.json").write_text(json.dumps(story, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.advance:
        if chosen:
            NEXT.unlink()
        past.append({"date": datetime.now(IST).strftime("%Y-%m-%d"), "title": story["title"], "moral": story["moral"], "theme": story["theme"], "by": story["by"]})
        Q.save(HISTORY, past)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a") as fh:
            fh.write(f"slot=17\ncategory=story\nbackground=story\nkind=reel\nthumb={thumb}\n")


if __name__ == "__main__":
    main()
