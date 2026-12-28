#!/usr/bin/env python3
"""Turn one story (JSON) into a 40-45 second vertical cartoon Reel: 1080x1920, 30 fps, H.264 + AAC.

  python scripts/story_video.py --story story.json --out out/reel.mp4

Voice: Kokoro (Apache 2.0) Hindi voices, run on this machine, no account or key needed.
       The scene lengths, captions and music all follow the spoken voice.
Music and sound effects are synthesised here, so nothing can get a copyright claim.
Caption file: out/caption.txt. Cover frame (ms) is printed and returned.
"""
import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import wave
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cairocffi as cairo
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import story_draw as D  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
MODELS = Path(os.environ.get("STORY_VOICE_DIR", ROOT / ".voice"))
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
W, H, FPS, SR = 1080, 1920, 30, 48000
XF = 0.30                       # cross-fade between scenes
LEAD, TAIL = 0.28, 0.42         # silence before / after the voice in a scene
TARGET = (40.0, 45.0)
X = {"left": 280, "center": 520, "right": 770}
VOICES = {"male": "hm_omega", "female": "hf_alpha"}


# ------------------------------------------------------------------ voice

def fetch_voice():
    import urllib.request
    MODELS.mkdir(parents=True, exist_ok=True)
    for f in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        if not (MODELS / f).exists():
            urllib.request.urlretrieve(MODEL_URL + f, MODELS / (f + ".part"))
            (MODELS / (f + ".part")).rename(MODELS / f)
    return MODELS / "kokoro-v1.0.int8.onnx", MODELS / "voices-v1.0.bin"


def trim(a, sr):
    loud = np.where(np.abs(a) > 0.012)[0]
    return a[max(0, loud[0] - sr // 50): loud[-1] + sr // 12] if len(loud) else a


def speak(lines, voice):
    """One 48 kHz clip per line; the speed is chosen so the whole video lands in 40-45 s."""
    from kokoro_onnx import Kokoro
    k = Kokoro(*map(str, fetch_voice()))

    def run(speed):
        out = []
        for ln in lines:
            a, sr = k.create(ln, voice=VOICES[voice], speed=speed, lang="hi")
            a = trim(np.asarray(a, dtype=np.float32).squeeze(), sr)
            n = int(len(a) * SR / sr)
            out.append(np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a))
        return out

    def total(cl):
        return sum(len(c) / SR + LEAD + TAIL for c in cl) + 1.0

    clips = run(1.0)
    tot = total(clips)
    print(f"voice: {tot:.1f}s at normal speed")
    if not TARGET[0] <= tot <= TARGET[1]:
        fixed = (LEAD + TAIL) * len(lines) + 1.0
        speed = min(1.22, max(0.86, (tot - fixed) / ((43.0 if tot > TARGET[1] else 41.5) - fixed)))
        clips = run(speed)
        print(f"voice: {total(clips):.1f}s at speed {speed:.2f}")
    return clips


# ------------------------------------------------------------------ timeline

def build(story, clips):
    scenes, t = [], 0.0
    for i, s in enumerate(story["scenes"]):
        v = len(clips[i]) / SR
        d = LEAD + v + TAIL
        scenes.append({"i": i, "t0": t, "t1": t + d, "v0": t + LEAD, "v1": t + LEAD + v, **s})
        t += d
    v = len(clips[-1]) / SR
    end = {"t0": t, "t1": t + LEAD + v + TAIL + 1.0, "v0": t + LEAD, "v1": t + LEAD + v}
    # too short even at the slowest speed: hold the last card a little longer
    end["t1"] = max(end["t1"], min(TARGET[0] + .2, end["t1"] + 3))
    return scenes, end


# ------------------------------------------------------------------ text

def font(name, size):
    return ImageFont.truetype(str(FONTS / name), size, layout_engine=ImageFont.Layout.RAQM)


def to_surface(img):
    a = np.array(img.convert("RGBA"), dtype=np.uint16)
    al = a[..., 3:4]
    out = np.empty(a.shape, np.uint8)
    out[..., :3] = (a[..., 2::-1] * al + 127) // 255
    out[..., 3] = al[..., 0]
    buf = bytearray(out.tobytes())
    return cairo.ImageSurface(cairo.FORMAT_ARGB32, img.width, img.height, buf, img.width * 4), buf


def wrap(words, f, maxw):
    d = ImageDraw.Draw(Image.new("L", (4, 4)))
    lines, cur = [], []
    for w in words:
        if cur and d.textlength(" ".join(cur + [w]), font=f) > maxw:
            lines.append(cur)
            cur = []
        cur.append(w)
    lines.append(cur)
    if len(lines) > 1 and len(lines[-1]) == 1 and len(lines[-2]) > 2:
        lines[-1].insert(0, lines[-2].pop())
    return lines


def text_tile(lines, f, lh, hot=None, col="#FFFFFF", hotcol="#FFD23F", edge="#1C1226", sw=12):
    img = Image.new("RGBA", (W, lh * len(lines) + 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    n = 0
    sp = d.textlength(" ", font=f)
    for li, ws in enumerate(lines):
        x = (W - d.textlength(" ".join(ws), font=f)) / 2
        y = 12 + li * lh
        d.text((x, y), " ".join(ws), font=f, fill=edge, stroke_width=sw, stroke_fill=edge)
        for w in ws:
            d.text((x, y), w, font=f, fill=hotcol if hot is not None and n == hot else col)
            x += d.textlength(w, font=f) + sp
            n += 1
    return img


def phrases(text, maxc=34):
    """Split a sentence into caption-sized pieces at punctuation or length."""
    out = []
    for part in re.findall(r"[^,।!?…]+[,।!?…]*", text):
        ws, cur = part.split(), []
        parts = max(1, math.ceil(len(part.strip()) / maxc))
        goal = len(part.strip()) / parts
        for w in ws:
            cur.append(w)
            if len(" ".join(cur)) >= goal - 2 and len(out) >= 0:
                out.append(cur)
                cur = []
        if cur:
            if out and len(cur) == 1 and len(" ".join(out[-1])) < maxc and parts > 1:
                out[-1] += cur
            else:
                out.append(cur)
    merged = []
    for p in out:                       # do not leave a one-word caption alone
        if merged and len(" ".join(merged[-1] + p)) <= 26:
            merged[-1] = merged[-1] + p
        else:
            merged.append(p)
    return merged


class Captions:
    def __init__(self, text, v0, v1):
        ph = phrases(text)
        size = sum(len(w) + 1 + (3 if w[-1] in ",।!?…" else 0) for p in ph for w in p)
        t, self.items = v0, []
        f = font("Mukta-ExtraBold.ttf", 74)
        for p in ph:
            t0, starts = t, []
            for w in p:
                starts.append(t)
                t += (v1 - v0) * (len(w) + 1 + (3 if w[-1] in ",।!?…" else 0)) / size
            lines = wrap(p, f, 900)
            self.items.append((t0, t, starts, [to_surface(text_tile(lines, f, 98, k)) for k in range(len(p))], len(lines)))

    def draw(self, c, t):
        for i, (a, b, starts, tiles, n) in enumerate(self.items):
            last = i == len(self.items) - 1
            if a - .06 <= t < (b + .5 if last else self.items[i + 1][0] - .06):
                k = max([j for j, s in enumerate(starts) if s <= t] or [0])
                q = min(1, max(0, (t - a + .06) / .16))
                z = .9 + .1 * q * (2 - q)
                y = 1476
                c.save()
                c.translate(W / 2, y)
                c.scale(z, z)
                c.set_source_surface(tiles[k][0], -W / 2, -(98 * n + 40) / 2)
                c.paint_with_alpha(q)
                c.restore()
                return


# ------------------------------------------------------------------ picture

def as_list(v):
    """Always exactly [first half, second half], whatever shape the AI used."""
    if not isinstance(v, (list, tuple)):
        return [v, v]
    return [v[0], v[-1]] if v else [None, None]


def ease(k):
    k = min(1, max(0, k))
    return k * k * (3 - 2 * k)


class Scene:
    def __init__(self, sc, title=None):
        self.sc, self.d = sc, sc["t1"] - sc["t0"]
        self.tod = sc.get("time", "day")
        self.zoom = 1.4 if sc.get("shot") == "close" else 1.13 if len(sc["cast"]) < 3 else 1.0
        k = 1.3
        self.k = k
        self.bg = cairo.ImageSurface(cairo.FORMAT_RGB24, int(W * k), int(H * k))
        c = cairo.Context(self.bg)
        c.scale(k, k)
        D.draw_set(c, sc["set"], self.tod)
        self.out = sc["set"] in D.OUTDOOR
        self.cap = Captions(sc["say"], sc["v0"], sc["v1"])
        self.title = title
        cast = sc["cast"]
        close = {i for i, a in enumerate(cast) if "hug" in as_list(a["act"])}
        self.cast = []
        slots = {1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}[len(cast)]
        for i, a in enumerate(cast):
            pos = a.get("at") or slots[i]
            x = X[pos]
            if len(cast) == 2 and len({b.get("at") for b in cast}) < 2:
                x = X[slots[i]]
            if len(cast) == 1:
                x = 520
            if close and len(cast) == 2:
                x = 445 if i == 0 else 640
            face = a.get("face") or ("right" if x < 520 or (x == 520 and len(cast) == 1) else "left")
            if len(cast) == 3 and pos == "center":
                face = a.get("face", "right")
            self.cast.append(dict(a, x=x, f=1 if face == "right" else -1, act=as_list(a["act"]), mood=as_list(a["mood"]),
                                  prop=as_list(a.get("prop")), seed=i * 1.37))
        # short people are drawn last so nobody hides them
        self.cast.sort(key=lambda a: -D.KINDS[a["who"]]["s"])

    def draw(self, c, t, seconds):
        """t = global time"""
        lt = t - self.sc["t0"]
        u = lt / self.d
        c.save()
        z = self.zoom * (1.02 + .055 * u)
        fx = 520 if len(self.cast) != 1 else 540
        fy = 900 if self.zoom > 1.3 else 1080
        c.translate(W / 2, fy)
        c.scale(z, z)
        c.translate(-fx - 8 * math.sin(u * 3), -fy)
        c.save()
        c.scale(1 / self.k, 1 / self.k)
        c.set_source_surface(self.bg, 0, 0)
        c.get_source().set_filter(cairo.FILTER_BILINEAR)
        c.paint()
        c.restore()
        if self.out and self.sc["set"] != "station":
            c.save(); c.rectangle(0, 0, W, 560); c.clip(); D.clouds(c, self.tod, seconds + self.sc["i"] * 31); c.restore()
        half = self.d * .5
        for a in self.cast:
            self.actor(c, a, lt, half, seconds)
        fxn = self.sc.get("fx")
        if fxn in ("hearts", "sparkles"):
            self.particles(c, fxn, lt)
        c.restore()
        if self.tod in D.TINT and (self.out or self.tod == "night"):
            col, al = D.TINT[self.tod]
            c.set_operator(cairo.OPERATOR_MULTIPLY)
            c.set_source_rgba(*D.rgb(col), al * (1 if self.out else .75)); c.paint()
            c.set_operator(cairo.OPERATOR_OVER)
        if fxn == "rain" and self.out:
            c.set_source_rgba(.12, .16, .3, .25); c.paint()
            for i in range(110):
                sp = 1500 + (i * 53) % 700
                y = (i * 197 + seconds * sp) % (H + 200) - 100
                x = (i * 131 - y * .18) % (W + 100) - 50
                c.move_to(x, y); c.line_to(x - 9, y + 50)
            D.stroke(c, "#CFE6F7", 3.4, .55)
        g = cairo.LinearGradient(0, 1300, 0, 1760)
        g.add_color_stop_rgba(0, .1, .06, .14, 0); g.add_color_stop_rgba(.45, .1, .06, .14, .42); g.add_color_stop_rgba(1, .1, .06, .14, .62)
        c.rectangle(0, 1300, W, H - 1300); c.set_source(g); c.fill()
        self.cap.draw(c, t)
        if self.title:
            self.title(c, lt)

    def actor(self, c, a, lt, half, sec):
        k = D.KINDS[a["who"]]
        a1, a2 = a["act"]
        m = a["mood"][0] if lt < half else a["mood"][1]
        prop = a["prop"][0] if lt < half else a["prop"][1]
        x, f, u = a["x"], a["f"], lt / self.d
        act = a1 if lt < half else a2
        if a.get("enter") and not (a1 in ("walk", "carry") and len(self.cast) == 1):
            te = 1.15                      # walk in from the side they stand on
            if lt < te + .3:
                side = -260 if a["x"] < 520 else W + 260
                x = side + (a["x"] - side) * min(1, lt / te)
                w = D.POSES["walk"](sec + a["seed"], u)
                p = D.blend(w, D.POSES[a1](sec + a["seed"], 0), ease((lt - te + .1) / .3))
                fw = (1 if side < 0 else -1) if lt < te else f
                D.person(c, x, D.GROUND, a["who"], fw, p, m, sec, prop=prop, seed=a["seed"])
                return
            lt2 = lt - te
        else:
            lt2 = lt
        walker = act in ("walk", "carry")
        if walker and len(self.cast) == 1:   # one walker crosses the picture
            x = a["x"] + f * (-300 + 480 * u)
        elif walker:
            x = a["x"] + (-120 + 150 * u)
            f = 1
        p1 = D.POSES[a1](sec + a["seed"], min(1, lt2 / 1.2))
        p = p1
        if a1 != a2:
            q = ease((lt - half + .2) / .4)
            if q > 0:
                p2 = D.POSES[a2](sec + a["seed"], min(1, max(0, lt - half) / 1.2))
                p = D.blend(p1, p2, q)
        if prop == "umbrella":
            p = dict(p, hF=(66, 26))
        s = k["s"]
        seated = a1 in D.SEATED or a2 in D.SEATED
        if seated:
            D.seat(c, x, D.GROUND, f, s, self.out)
        D.person(c, x, D.GROUND, a["who"], f, p, m, sec, prop=prop if act != "study" else None,
                 talking=act == "talk", seed=a["seed"])
        if act == "study":
            D.desk(c, x, D.GROUND, f, s)

    def particles(self, c, kind, lt):
        for i in range(9):
            q = (lt * .42 + i * .137) % 1
            if lt * .42 + .02 < i * .06:
                continue
            x = 540 + (i % 5 - 2) * 120 + 26 * math.sin(lt * 2 + i)
            y = 760 - 330 * q + (i % 3) * 40
            r = (15 + 5 * (i % 3)) * (1 if q > .12 else q / .12)
            al = .95 * (1 - q) ** .7
            c.save(); c.translate(x, y)
            if kind == "hearts":
                c.scale(r / 15, r / 15); c.move_to(0, 14); c.curve_to(-30, -8, -14, -28, 0, -12); c.curve_to(14, -28, 30, -8, 0, 14); D.fill(c, "#F2557A", al)
            else:
                c.rotate(lt + i)
                for h in range(4):
                    c.rotate(math.pi / 2); c.move_to(0, -r * 1.5); c.line_to(r * .3, -r * .3); c.line_to(-r * .3, -r * .3); c.close_path()
                D.fill(c, "#FFE27A", al)
            c.restore()


def title_drawer(title):
    f = font("Mukta-ExtraBold.ttf", 104)
    for size in range(112, 70, -4):
        f = font("Mukta-ExtraBold.ttf", size)
        lines = wrap(title.split(), f, 860)
        if len(lines) <= 2:
            break
    lh = int(f.size * 1.32)
    tile = to_surface(text_tile(lines, f, lh, col="#FFE14A", edge="#7A1F2B", sw=16))
    n = len(lines)
    small = to_surface(text_tile([["आज", "की", "कहानी"]], font("Mukta-ExtraBold.ttf", 46), 60, col="#FFFFFF", edge="#7A1F2B", sw=9))

    def draw(c, lt):
        if lt > 3.0:
            return
        a = 1 - ease((lt - 2.7) / .3)
        z = 1 + .10 * math.exp(-lt * 7) * math.cos(lt * 18)      # already readable on frame 0
        c.save(); c.translate(W / 2, 330); c.scale(z, z)
        c.set_source_surface(small[0], -W / 2, -lh * n / 2 - 70); c.paint_with_alpha(a)
        c.set_source_surface(tile[0], -W / 2, -lh * n / 2); c.paint_with_alpha(a)
        c.restore()
    return draw


class EndCard:
    def __init__(self, story, end):
        self.e = end
        last = story["scenes"][-1]
        self.who = [a["who"] for a in last["cast"]][:2]
        self.bg = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
        c = cairo.Context(self.bg)
        D.vgrad(c, 0, 0, W, H, "#F7B267", "#F4845F", "#8C2F4B")
        for i in range(18):                 # soft sun rays
            a0 = i * D.TAU / 18
            c.move_to(540, 1010); c.line_to(540 + 1900 * math.cos(a0), 1010 + 1900 * math.sin(a0)); c.line_to(540 + 1900 * math.cos(a0 + .17), 1010 + 1900 * math.sin(a0 + .17)); c.close_path()
        D.fill(c, "#FFE9B8", .13)
        c.move_to(0, 1290); c.curve_to(300, 1230, 780, 1230, W, 1290); c.line_to(W, H); c.line_to(0, H); c.close_path(); D.fill(c, "#6B2140")
        for size in range(84, 56, -3):
            f = font("Mukta-ExtraBold.ttf", size)
            lines = wrap(story["moral"].split(), f, 880)
            if len(lines) <= 4:
                break
        self.lh = int(f.size * 1.36)
        self.n = len(lines)
        self.moral = to_surface(text_tile(lines, f, self.lh, edge="#5A1A33", sw=13))
        self.tag = to_surface(text_tile([["ऐसी", "ही", "कहानियों", "के", "लिए"], ["फ़ॉलो", "करें"]], font("Mukta-ExtraBold.ttf", 54), 76, edge="#4A1530", sw=8))
        self.name = to_surface(text_tile([["बात", "ज़िंदगी", "की"]], font("Mukta-ExtraBold.ttf", 82), 110, col="#FFE14A", edge="#4A1530", sw=11))

    def draw(self, c, t, sec):
        lt = t - self.e["t0"]
        c.set_source_surface(self.bg, 0, 0); c.paint()
        xs = [540] if len(self.who) == 1 else [400, 680]
        for i, w in enumerate(self.who):
            c.save(); c.translate(xs[i], 1330); c.scale(.8, .8)
            p = D.POSES["wave" if i == len(self.who) - 1 else "stand"](sec + i, 1)
            D.person(c, 0, 0, w, 1 if i == 0 and len(self.who) > 1 else -1 if len(self.who) > 1 else 1, p, "happy", sec, seed=i * 1.3)
            c.restore()
        k = ease(lt / .4)
        c.set_source_surface(self.moral[0], 0, 420 - self.lh * self.n / 2 + 30 * (1 - k)); c.paint_with_alpha(k)
        k = ease((lt - .9) / .4)
        c.set_source_surface(self.name[0], 0, 1375 + 20 * (1 - k)); c.paint_with_alpha(k)
        c.set_source_surface(self.tag[0], 0, 1492 + 20 * (1 - k)); c.paint_with_alpha(k)


class Film:
    def __init__(self, story, scenes, end):
        self.sc, self.end, self.story, self.cache = scenes, end, story, {}

    def part(self, i):
        if i not in self.cache:
            for j in [j for j in self.cache if j < i - 1]:
                del self.cache[j]
            self.cache[i] = EndCard(self.story, self.end) if i == len(self.sc) else \
                Scene(self.sc[i], title_drawer(self.story["title"]) if i == 0 else None)
        return self.cache[i]

    def frame(self, c, t):
        i = next((k for k, s in enumerate(self.sc) if t < s["t1"]), len(self.sc))
        t0 = self.end["t0"] if i == len(self.sc) else self.sc[i]["t0"]
        self.part(i).draw(c, t, t)
        if i and t < t0 + XF:
            c.push_group(); self.part(i - 1).draw(c, t, t); c.pop_group_to_source()
            c.paint_with_alpha(1 - ease((t - t0) / XF))


def render_chunk(args):
    story, scenes, end, f0, f1, path = args
    film = Film(story, scenes, end)
    tmp = path + ".tmp.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-g", "60", "-threads", "2", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", tmp], stdin=subprocess.PIPE)
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, H)
    c = cairo.Context(s)
    for f in range(f0, f1):
        c.identity_matrix()
        film.frame(c, f / FPS)
        s.flush()
        enc.stdin.write(s.get_data())
    enc.stdin.close()
    if enc.wait():
        raise RuntimeError("ffmpeg failed")
    os.replace(tmp, path)
    return path


# ------------------------------------------------------------------ sound

SAD = [[220.0, 261.6, 329.6], [174.6, 220.0, 261.6], [146.8, 220.0, 293.7], [164.8, 207.7, 246.9]]        # Am F Dm E
WARM = [[130.8, 261.6, 329.6, 392.0], [196.0, 246.9, 293.7], [220.0, 261.6, 329.6], [174.6, 261.6, 349.2]]  # C G Am F
SAD_SC = [440.0, 493.9, 523.3, 587.3, 659.3, 784.0]
WARM_SC = [523.3, 587.3, 659.3, 784.0, 880.0, 1046.5]
LOW = {"sad", "cry", "worried"}


def music(scenes, end, clips, seed):
    dur = end["t1"]
    n = int(dur * SR)
    out = np.zeros(n)
    rng = np.random.default_rng(seed)

    def add(t0, sig, g=1.0):
        a = int(t0 * SR)
        if a < 0 or a >= n:
            return
        m = min(n - a, len(sig))
        out[a:a + m] += g * sig[:m]

    def pluck(f, d=1.6):
        t = np.arange(int(d * SR)) / SR
        return sum(np.sin(2 * np.pi * f * h * t) * np.exp(-t * (2.6 + 1.7 * h)) / h ** 1.25 for h in range(1, 7)) * np.minimum(1, t / .003)

    def pad(f, d):
        t = np.arange(int((d + .8) * SR)) / SR
        e = np.minimum(1, t / .7) * np.clip((d + .8 - t) / .8, 0, 1)
        return e * (np.sin(2 * np.pi * (f - .4) * t) + np.sin(2 * np.pi * (f + .4) * t) + .3 * np.sin(4 * np.pi * f * t))

    def mood_at(t):
        for i, s in enumerate(scenes):
            if t < s["t1"]:
                if i == len(scenes) - 1:
                    return "warm"
                late = t > (s["t0"] + s["t1"]) / 2
                m = [as_list(a["mood"])[1 if late else 0] for a in s["cast"]]
                return "sad" if any(x in LOW for x in m) else "warm"
        return "warm"

    beat, b, bar, note = .42, 0.0, 0, 2
    while b < dur - .5:
        m = mood_at(b + .1)
        ch, sc = (SAD, SAD_SC) if m == "sad" else (WARM, WARM_SC)
        chord = ch[bar % 4]
        for f in chord:
            add(b, pad(f, beat * 8), .028)
        for k in range(8):
            add(b + k * beat, pluck(chord[(0, 2, 1, 2, 0, 2, 1, 2)[k] % len(chord)]), .085 if m == "warm" else .06)
            if (k % 2 == 0 and rng.random() < (.8 if m == "warm" else .62)):
                note = int(np.clip(note + rng.choice([-2, -1, 1, 2]), 0, 5))
                add(b + k * beat, pluck(sc[note], 2.0), .13)
        b += beat * 8
        bar += 1
    for dl, g in ((.137, .30), (.211, .22), (.331, .14)):
        k = int(dl * SR)
        wet = np.zeros(n); wet[k:] = out[:-k] * g
        out += wet
    out *= .30 / max(1e-9, np.sqrt(np.mean(out ** 2)) * 4)

    sfx = np.zeros(n)

    def adds(t0, sig, g):
        a = int(max(0, t0) * SR); m = min(n - a, len(sig))
        if m > 0:
            sfx[a:a + m] += g * sig[:m]
    for s in scenes[1:] + [end]:                         # soft whoosh on each cut
        t = np.arange(int(.5 * SR)) / SR
        nz = np.convolve(rng.standard_normal(len(t)), np.ones(24) / 24, "same")
        adds(s["t0"] - .2, nz * np.sin(np.pi * t / .5) ** 2, .14)
    for s in scenes:
        d = s["t1"] - s["t0"]
        if s.get("fx") == "rain" and s["set"] in D.OUTDOOR:
            nz = rng.standard_normal(int(d * SR)); nz = np.convolve(nz, np.ones(5) / 5, "same")
            e = np.minimum(1, np.minimum(np.arange(len(nz)), np.arange(len(nz))[::-1]) / (.3 * SR))
            adds(s["t0"], nz * e, .035)
        if s.get("fx") in ("hearts", "sparkles"):
            for i, f in enumerate((1046.5, 1318.5, 1568.0, 2093.0)):
                adds(s["t0"] + .35 + i * .09, pluck(f, 1.4), .07)
        for a in s["cast"]:
            if any(x in ("walk", "carry") for x in as_list(a["act"])) or a.get("enter"):
                q = s["t0"] + .15
                stop = s["t1"] - .2 if "walk" in as_list(a["act"])[0] or "carry" in as_list(a["act"])[0] else s["t0"] + 1.1
                while q < stop:
                    t = np.arange(int(.09 * SR)) / SR
                    adds(q, np.sin(2 * np.pi * (95 - 300 * t) * t) * np.exp(-t * 55), .10)
                    q += math.pi / 7.2
    for i, f in enumerate((523.3, 659.3, 784.0, 1046.5)):   # end chime
        adds(end["t0"] + .1 + i * .1, pluck(f, 2.2), .09)

    voice = np.zeros(n)
    for s, cl in zip(scenes + [end], clips):
        a = int(s["v0"] * SR)
        cl = cl / max(1e-6, np.sqrt(np.mean(cl ** 2))) * .115
        voice[a:a + len(cl)] += cl[:n - a]
    env = np.zeros(n)
    for s in scenes + [end]:
        env[int(max(0, s["v0"] - .12) * SR):int((s["v1"] + .1) * SR)] = 1
    w = int(.2 * SR)
    env = np.convolve(np.pad(env, w, "edge")[::48], np.ones(w // 48) / (w // 48), "same")
    env = np.interp(np.arange(n), np.arange(len(env)) * 48 - w, env)
    mix = voice + (out + sfx) * (1 - .52 * env)
    mix *= np.minimum(1, (dur - np.arange(n) / SR) / 1.0)
    mix = np.tanh(mix * 1.15) / 1.15
    return mix / max(1e-9, np.max(np.abs(mix))) * .89


def write_wav(x, path):
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


# ------------------------------------------------------------------ main

def caption_text(story):
    return (f"📖 {story['title']}\n\n{story['hook_caption']}\n\n💛 {story['moral']}\n\n"
            "आपको कहानी कैसी लगी? कमेंट में ज़रूर बताइए और उसे भेजिए जिसकी याद आई।\n\n"
            "#baatzindagiki #hindistory #kahani #moralstory #hindikahani #animation #zindagi #family")


def make(story, out_path, seed=7):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    clips = speak([s["say"] for s in story["scenes"]] + [story["moral"]], story.get("voice", "male"))
    scenes, end = build(story, clips)
    frames = int(round(end["t1"] * FPS))
    print(f"story '{story['title']}': {len(scenes)} scenes, {end['t1']:.1f}s, {frames} frames")
    with tempfile.TemporaryDirectory() as td:
        write_wav(music(scenes, end, clips, seed), f"{td}/a.wav")
        cuts = [0] + [int(round(s["t0"] * FPS)) for s in scenes[1:]] + [int(round(end["t0"] * FPS)), frames]
        jobs = [(story, scenes, end, cuts[i], cuts[i + 1], f"{td}/p{i}.mp4") for i in range(len(cuts) - 1)]
        with ProcessPoolExecutor(max(1, min(4, os.cpu_count() or 1))) as ex:
            parts = list(ex.map(render_chunk, jobs))
        Path(f"{td}/l.txt").write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", f"{td}/l.txt", "-i", f"{td}/a.wav",
                        "-c:v", "copy", "-af", "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000", "-c:a", "aac", "-b:a", "160k", "-ac", "2",
                        "-shortest", "-movflags", "+faststart", str(out_path)], check=True)
    (out_path.parent / "caption.txt").write_text(caption_text(story), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "0.8", "-i", str(out_path), "-frames:v", "1", "-q:v", "3",
                    str(out_path.parent / "post.jpg")], check=True)
    return 800


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--story", required=True, help="story JSON file")
    p.add_argument("--out", default="out/reel.mp4")
    a = p.parse_args()
    print("cover_ms", make(json.loads(Path(a.story).read_text(encoding="utf-8")), a.out))
