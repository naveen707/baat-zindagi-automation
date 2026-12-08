#!/usr/bin/env python3
"""Turn a quote + background into a 10-second Instagram Reel (1080x1920, 30 fps, H.264 + AAC).

Picture: slow Ken Burns zoom on the background, a dark scrim, the Hindi lines rising in one by one
(highlighted words in the slot's colour), the "बात ज़िंदगी की" watermark.
Sound: a soft copyright-free instrumental synthesised here (pad + drone), with a gentle bell
on the exact frame each line appears, so music and text stay in sync.
"""
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autopost as A  # noqa: E402

W, H = 1080, 1920
FPS = 30
DUR = 10.0
SR = 48000
FIRST_LINE, LINE_GAP, FADE = 0.9, 0.8, 0.5

# per-slot mood: chord roots (Hz) and scale steps for bells
MOODS = {
    "morning":    {"chords": [[146.8, 220.0, 293.7, 370.0]] * 2 + [[164.8, 246.9, 329.6, 415.3]] * 2, "bell": [587.3, 659.3, 740.0, 880.0, 987.8], "drone": 73.4},
    "night":      {"chords": [[130.8, 196.0, 261.6, 329.6]] * 2 + [[110.0, 164.8, 220.0, 261.6]] * 2, "bell": [523.3, 587.3, 659.3, 784.0, 880.0], "drone": 65.4},
    "motivation": {"chords": [[130.8, 261.6, 329.6, 392.0], [196.0, 293.7, 392.0, 493.9], [220.0, 261.6, 329.6, 440.0], [174.6, 261.6, 349.2, 440.0]], "bell": [523.3, 659.3, 784.0, 880.0, 1046.5], "drone": 0},
    "lesson":     {"chords": [[110.0, 220.0, 261.6, 329.6], [174.6, 261.6, 349.2, 440.0], [130.8, 261.6, 329.6, 392.0], [196.0, 246.9, 293.7, 392.0]], "bell": [440.0, 523.3, 587.3, 659.3, 784.0], "drone": 0},
    "family":     {"chords": [[196.0, 246.9, 293.7, 392.0], [130.8, 261.6, 329.6, 392.0], [146.8, 293.7, 370.0, 440.0], [196.0, 246.9, 293.7, 392.0]], "bell": [587.3, 659.3, 784.0, 880.0, 987.8], "drone": 0},
    "shayari":    {"chords": [[146.8, 220.0, 293.7, 349.2], [116.5, 233.1, 293.7, 349.2], [130.8, 196.0, 261.6, 329.6], [110.0, 220.0, 277.2, 329.6]], "bell": [587.3, 698.5, 784.0, 880.0, 1046.5], "drone": 0},
}


# ------------------------------------------------------------------ sound

def synth(category, line_times, path):
    n = int(SR * DUR)
    t = np.arange(n) / SR
    mood = MOODS[category]
    out = np.zeros(n)
    seg = DUR / len(mood["chords"])
    for ci, chord in enumerate(mood["chords"]):
        s0, s1 = int(ci * seg * SR), int(min(DUR, (ci + 1) * seg + 1.2) * SR)
        tt = t[s0:s1] - ci * seg
        env = np.minimum(1, tt / 1.2) * np.exp(-np.maximum(0, tt - seg) * 2.2)
        for f in chord:
            for det in (-0.6, 0.6):  # gentle chorus
                out[s0:s1] += 0.045 * env * np.sin(2 * np.pi * (f + det) * tt) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.3 * tt))
    if mood["drone"]:  # tanpura-like drone for the devotional slots
        d = mood["drone"]
        out += 0.05 * (np.sin(2 * np.pi * d * t) + 0.5 * np.sin(2 * np.pi * d * 1.5 * t) + 0.3 * np.sin(2 * np.pi * d * 2 * t)) * np.minimum(1, t / 2)
    for i, lt in enumerate(line_times):  # one bell per line, on the frame the line appears
        f = mood["bell"][i % len(mood["bell"])]
        s0 = int(lt * SR)
        tt = t[s0:] - lt
        bell = np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * f * 2.76 * tt) + 0.15 * np.sin(2 * np.pi * f * 5.4 * tt)
        out[s0:] += 0.12 * bell * np.exp(-tt * 2.8) * np.minimum(1, tt / 0.004)
    # small room reverb (two feedback delays)
    for dl, g in ((0.113, 0.32), (0.171, 0.25)):
        k = int(dl * SR)
        for _ in range(3):
            out[k:] += g * out[:-k]
            g *= 0.5
    fade = np.minimum(1, t / 0.4) * np.minimum(1, (DUR - t) / 1.5)
    out *= fade
    out /= max(1e-9, np.max(np.abs(out))) / 0.55  # about -5 dBFS peak; Instagram normalises loudness
    pcm = (np.clip(out, -1, 1) * 32767).astype(np.int16)
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())


# ------------------------------------------------------------------ picture

def line_tile(segs, f, hl_color):
    """One text line (with soft shadow) as its own RGBA tile, centred on a full-width canvas."""
    lh = int(f.size * 1.5)
    tile = Image.new("RGBA", (W, lh + 20), (0, 0, 0, 0))
    tile = A.draw_text_block(tile, [segs], f, lh, int(f.size * 1.05), hl_color)
    return tile


def cover_to(img, w, h):
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    l, t = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((l, t, l + w, t + h))


def scrim(y0, y1):
    """Dark band behind the text block only (soft edges), so the photo stays bright elsewhere."""
    y = np.arange(H, dtype=np.float32)
    mid, half = (y0 + y1) / 2, (y1 - y0) / 2 + 140
    a = 135 * np.clip(1 - (np.abs(y - mid) - (half - 220)) / 220, 0, 1)
    a += np.where(y > 1600, 120 * ((y - 1600) / (H - 1600)) ** 2, 0)  # keeps Instagram's caption area readable
    col = np.clip(a, 0, 255).astype(np.uint8)
    alpha = Image.fromarray(np.repeat(col[:, None], W, axis=1), "L")
    s = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    s.putalpha(alpha)
    return s


def reel_layout(d, text):
    """Big text for phones: keep the writer's line breaks down to 62 px, otherwise word-wrap at 66 px."""
    given = A.parse(text)
    for size in range(86, 61, -2):
        f = A.font("Mukta-ExtraBold.ttf", size)
        if all(A.line_width(d, ln, f) <= W - 130 for ln in given):
            return f, given, int(size * 1.42)
    f = A.font("Mukta-ExtraBold.ttf", 66)
    out = []
    for ln in given:
        cur = []
        for seg in ln:
            if cur and cur[-1][2] and A.line_width(d, cur + [seg], f) > W - 130:
                cur[-1] = (cur[-1][0], cur[-1][1], False)
                out.append(cur)
                cur = []
            cur.append(seg)
        out.append(cur)
    return f, out, int(66 * 1.42)


def make_reel(bg, category, text, out_path):
    st = A.STYLE[category]
    big = cover_to(bg, int(W * 1.12), int(H * 1.12))
    from PIL import ImageEnhance
    big = ImageEnhance.Contrast(ImageEnhance.Color(big).enhance(1.15)).enhance(1.05)

    d = ImageDraw.Draw(Image.new("RGBA", (W, H)))
    f, lines, lh = reel_layout(d, text)
    head_h = 130 if st["header"] else 0
    block = head_h + lh * len(lines)
    y0 = max(330, 860 - block // 2)  # centred around y≈860: clear of Instagram's top bar and bottom caption
    tiles = []
    if st["header"]:
        hf = A.font("RozhaOne-Regular.ttf", 84)
        tiles.append((line_tile([(st["header"], True, False)], hf, st["hl"]), y0))
    y = y0 + head_h
    for ln in lines:
        tiles.append((line_tile(ln, f, st["hl"]), y))
        y += lh
    times = [FIRST_LINE + i * LINE_GAP for i in range(len(tiles))]

    wm = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wm)
    wf = A.font("RozhaOne-Regular.ttf", 42)
    wy = y + 70
    wd.line((W / 2 - 70, wy - 60, W / 2 + 70, wy - 60), fill=A.hex_rgb(st["hl"]) + (220,), width=4)
    wd.text((W / 2 + 2, wy + 2), "बात ज़िंदगी की", font=wf, fill=(0, 0, 0, 160), anchor="ms")
    wd.text((W / 2, wy), "बात ज़िंदगी की", font=wf, fill=(255, 255, 255, 235), anchor="ms")
    sc = scrim(y0, wy)

    out_path = Path(out_path)
    wav = out_path.with_suffix(".wav")
    synth(category, times, wav)

    ff = subprocess.Popen([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", str(wav),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high",
        "-c:a", "aac", "-b:a", "128k", "-ar", str(SR),
        "-movflags", "+faststart", "-shortest", str(out_path),
    ], stdin=subprocess.PIPE)

    bw, bh = big.size
    frames = int(DUR * FPS)
    for fi in range(frames):
        t = fi / FPS
        z = 1.0 + 0.10 * (t / DUR)  # slow push-in
        cw, ch = bw / 1.12 / z * 1.0, bh / 1.12 / z * 1.0
        cx, cy = bw / 2, bh / 2 - 30 * (t / DUR)
        frame = big.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H), Image.BILINEAR).convert("RGBA")
        frame = Image.alpha_composite(frame, sc)
        for (tile, ty), t0 in zip(tiles, times):
            p = (t - t0) / FADE
            if p <= 0:
                continue
            p = min(1.0, p)
            e = 1 - (1 - p) ** 3
            layer = tile
            if p < 1:
                layer = tile.copy()
                layer.putalpha(tile.getchannel("A").point(lambda v, k=e: int(v * k)))
            frame.alpha_composite(layer, (0, int(ty + 28 * (1 - e))))
        frame = Image.alpha_composite(frame, wm)
        ff.stdin.write(frame.convert("RGB").tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed to encode the reel")
    wav.unlink(missing_ok=True)
    # cover frame (all text visible) for the profile grid, in milliseconds
    return int((times[-1] + FADE + 1.0) * 1000)


if __name__ == "__main__":
    import argparse
    import json
    p = argparse.ArgumentParser()
    p.add_argument("--category", required=True)
    p.add_argument("--index", type=int, default=0)
    p.add_argument("--bg", help="background image (default: pre-made background or gradient)")
    p.add_argument("--out", default="reel.mp4")
    a = p.parse_args()
    item = json.loads(A.BANK.read_text(encoding="utf-8"))[a.category][a.index]
    if a.bg:
        bg = Image.open(a.bg)
    else:
        bg, _ = A.bg_premade(a.category, a.index)
        bg = bg or A.bg_gradient(*A.STYLE[a.category]["fallback"])[0]
    print("thumb_offset_ms", make_reel(bg, a.category, item["t"], a.out))
