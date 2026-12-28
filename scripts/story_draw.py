#!/usr/bin/env python3
"""Vector drawing for the daily story video: people, places, props and acting. Everything is drawn by
code (cairo), so there are no AI images and nothing to license.

  person(ctx, x, ground_y, kind, facing, pose, mood, t, ...)   one jointed character
  draw_set(ctx, name, time_of_day)                             one background (1080x1920)
  POSES[act](t, u)                                             body pose for an action
"""
import math

import cairocffi as cairo

W, H = 1080, 1920
GROUND = 1290          # where feet stand
TAU = 2 * math.pi


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def mix(a, b, k):
    a, b = rgb(a) if isinstance(a, str) else a, rgb(b) if isinstance(b, str) else b
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def fill(c, color, alpha=1.0):
    r = rgb(color) if isinstance(color, str) else color
    c.set_source_rgba(*r, alpha)
    c.fill()


def stroke(c, color, w, alpha=1.0):
    r = rgb(color) if isinstance(color, str) else color
    c.set_source_rgba(*r, alpha)
    c.set_line_width(w)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    c.stroke()


def ell(c, x, y, rx, ry, rot=0.0):
    c.save()
    c.translate(x, y)
    c.rotate(rot)
    c.scale(max(rx, .01), max(ry, .01))
    c.new_sub_path()
    c.arc(0, 0, 1, 0, TAU)
    c.restore()


def rr(c, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def poly(c, pts):
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    c.close_path()


def vgrad(c, x, y, w, h, *stops):
    g = cairo.LinearGradient(0, y, 0, y + h)
    for i, s in enumerate(stops):
        g.add_color_stop_rgba(i / (len(stops) - 1), *rgb(s), 1)
    c.rectangle(x, y, w, h)
    c.set_source(g)
    c.fill()


def glow(c, x, y, r, color, a=.6):
    g = cairo.RadialGradient(x, y, 0, x, y, r)
    g.add_color_stop_rgba(0, *rgb(color), a)
    g.add_color_stop_rgba(1, *rgb(color), 0)
    c.set_source(g)
    c.arc(x, y, r, 0, TAU)
    c.fill()


# ------------------------------------------------------------------ people

SK, SK2, SK3 = "#C98A5E", "#B97849", "#DBA177"
KINDS = {
    # scale, head size, skin, hair, hair style, outfit, main colour, second colour, extras
    "father":     dict(s=1.0, hd=1.0, skin=SK2, hair="#2B1D18", style="short", fit="shirt", a="#4E86B5", b="#59493F", ex=("moustache",)),
    "mother":     dict(s=.94, hd=1.0, skin=SK, hair="#2B1D18", style="bun", fit="saree", a="#C8443F", b="#F0B94A", ex=("bindi",)),
    "son":        dict(s=.68, hd=1.32, skin=SK, hair="#2B1D18", style="boy", fit="tee", a="#F2A33A", b="#3F5C86", ex=()),
    "daughter":   dict(s=.67, hd=1.32, skin=SK3, hair="#33211A", style="pigtails", fit="frock", a="#E5637D", b="#FBD0D6", ex=()),
    "grandfather": dict(s=.95, hd=1.0, skin=SK2, hair="#ECE7DF", style="old", fit="kurta", a="#F3EADA", b="#E7DAC2", ex=("moustache", "glasses", "vest")),
    "grandmother": dict(s=.86, hd=1.04, skin=SK, hair="#E4DED6", style="bun", fit="saree", a="#7E9C86", b="#F1E6CF", ex=("glasses", "bindi")),
    "young_man":  dict(s=1.0, hd=1.0, skin=SK, hair="#251914", style="youth", fit="shirt", a="#3E9B84", b="#34405C", ex=()),
    "young_woman": dict(s=.94, hd=1.0, skin=SK3, hair="#33211A", style="long", fit="salwar", a="#8A5FB0", b="#F4C24F", ex=("bindi",)),
    "teacher":    dict(s=1.0, hd=1.0, skin=SK, hair="#3A2A22", style="short", fit="kurta", a="#B9643F", b="#F2E7D3", ex=("glasses",)),
    "poor_man":   dict(s=.97, hd=1.0, skin="#A86B40", hair="#4A3A31", style="short", fit="kurta", a="#A58D6B", b="#D8C6A5", ex=("moustache", "gamcha")),
    "rich_man":   dict(s=1.02, hd=1.0, skin=SK3, hair="#2B1D18", style="short", fit="suit", a="#33415F", b="#33415F", ex=()),
    "shopkeeper": dict(s=.98, hd=1.02, skin=SK, hair="#2B1D18", style="short", fit="kurta", a="#E3B04B", b="#F2E7D3", ex=("moustache", "cap")),
    "doctor":     dict(s=.97, hd=1.0, skin=SK3, hair="#33211A", style="bun", fit="coat", a="#FFFFFF", b="#5A7FA3", ex=("glasses",)),
    "schoolboy":  dict(s=.70, hd=1.32, skin=SK2, hair="#251914", style="boy", fit="shirt", a="#FFFFFF", b="#35507E", ex=("tie", "bag")),
    "schoolgirl": dict(s=.69, hd=1.32, skin=SK, hair="#251914", style="pigtails", fit="uniform", a="#FFFFFF", b="#35507E", ex=("tie", "bag")),
}


def ik(ax, ay, bx, by, l1, l2, sign):
    dx, dy = bx - ax, by - ay
    d = math.hypot(dx, dy) or .001
    m = (l1 + l2) * .999
    if d > m:
        bx, by = ax + dx / d * m, ay + dy / d * m
        dx, dy, d = bx - ax, by - ay, m
    k = (l1 * l1 - l2 * l2 + d * d) / (2 * d)
    h = math.sqrt(max(0, l1 * l1 - k * k))
    return ax + dx / d * k - dy / d * h * sign, ay + dy / d * k + dx / d * h * sign, bx, by


STAND = dict(hy=0, lean=0, head=0, hN=(-76, 226), hF=(80, 224), fN=(-34, 0), fF=(34, 0), hx=0, hop=0)


def P(**k):
    return {**STAND, **k}


def _breathe(t):
    return 3 * math.sin(t * 2.1)


def pose_stand(t, u):
    b = _breathe(t)
    return P(hy=-b * .4 + 1, hN=(-76, 226 + b), hF=(80, 224 + b), head=1.5 * math.sin(t * .9))


def pose_walk(t, u):
    p = t * 7.2
    s, k = math.sin(p), math.cos(p)
    return P(hy=6 * abs(s), lean=3, fN=(66 * s, -34 * max(0, k)), fF=(-66 * s, -34 * max(0, -k)),
             hN=(-20 - 62 * s, 196), hF=(26 + 62 * s, 194), head=1.5 * math.sin(2 * p))


def pose_talk(t, u):
    g = math.sin(t * 3.1) + .5 * math.sin(t * 5.3)
    return P(hN=(-74, 226), hF=(120 + 14 * g, 92 - 26 * g), head=3 * math.sin(t * 2.6), hy=_breathe(t) * .3)


def pose_sit(t, u):
    b = _breathe(t)
    return P(hy=112, fN=(118, 0), fF=(150, 0), hN=(78, 176 + b), hF=(112, 172 + b), head=2 * math.sin(t))


def pose_sit_sad(t, u):
    b = _breathe(t)
    return P(hy=112, lean=13, head=17 + 2 * math.sin(t * 1.4), fN=(118, 0), fF=(150, 0), hN=(66, 150 + b), hF=(98, 146 + b))


def pose_sad(t, u):
    b = _breathe(t)
    return P(lean=4, head=15 + 1.5 * math.sin(t * 1.3), hN=(-42, 220 + b), hF=(56, 218 + b), hy=3)


def pose_cry(t, u):
    q = 3 * math.sin(t * 13) * max(0, math.sin(t * 2.2))
    return P(lean=6, head=12 + q * .5, hN=(-44, 214), hF=(66 + q, -62 + q), hy=4 + q)


def pose_give(t, u):
    k = min(1, u * 3.2)
    k = k * k * (3 - 2 * k)
    return P(lean=5 * k, hN=(-76 + 176 * k, 226 - 134 * k), hF=(80 + 76 * k, 224 - 140 * k), head=4 * k, hy=_breathe(t) * .3)


def pose_hold(t, u):
    b = _breathe(t)
    return P(hN=(58, 118 + b), hF=(96, 112 + b), head=7 + 2 * math.sin(t * 1.1))


def pose_hug(t, u):
    b = _breathe(t)
    return P(lean=7, head=9, hN=(138, 78 + b), hF=(142, 40 + b), hy=2)


def pose_cheer(t, u):
    j = abs(math.sin(t * 5.6))
    return P(hop=46 * j, hN=(-168, -92 - 26 * j), hF=(172, -96 - 26 * j), fN=(-40, 0), fF=(42, 0), hy=8 * (1 - j), head=-4)


def pose_wave(t, u):
    return P(hN=(-76, 226), hF=(168 + 22 * math.sin(t * 8), -78), head=-2 + 2 * math.sin(t * 2))


def pose_pray(t, u):
    b = _breathe(t)
    return P(hN=(56, 66 + b), hF=(62, 60 + b), head=10, lean=2)


def pose_phone(t, u):
    return P(hN=(-76, 226), hF=(100, -76), head=4 + 2 * math.sin(t * 1.9))


def pose_work(t, u):
    s = math.sin(t * 4.4)
    return P(lean=15 + 4 * s, head=8, hN=(74 + 34 * s, 164 + 12 * s), hF=(112 + 34 * s, 132 + 12 * s), fN=(-46, 0), fF=(52, 0), hy=12)


def pose_carry(t, u):
    q = pose_walk(t * .8, u)
    q.update(hN=(-74, -168), hF=(82, -168), lean=0, head=0)
    return q


def pose_study(t, u):
    s = math.sin(t * 6)
    return P(hy=112, lean=14, head=15, fN=(110, 0), fF=(142, 0), hN=(118, 104), hF=(146 + 6 * s, 100 + 2 * s))


def pose_eat(t, u):
    k = .5 + .5 * math.sin(t * 2.6)
    return P(hy=112, fN=(118, 0), fF=(150, 0), hN=(84, 128), hF=(104 - 40 * k, 112 - 142 * k), head=6)


def pose_bow(t, u):
    k = min(1, u * 2.6)
    k = k * k * (3 - 2 * k)
    return P(lean=66 * k, head=-8 * k, hN=(-66 + 130 * k, 212 + 12 * k), hF=(74 + 26 * k, 208 + 16 * k), hy=26 * k, hx=-34 * k)


POSES = dict(stand=pose_stand, walk=pose_walk, talk=pose_talk, sit=pose_sit, sit_sad=pose_sit_sad, sad=pose_sad,
             cry=pose_cry, give=pose_give, hold=pose_hold, hug=pose_hug, cheer=pose_cheer, wave=pose_wave, pray=pose_pray,
             phone=pose_phone, work=pose_work, carry=pose_carry, study=pose_study, eat=pose_eat, touch_feet=pose_bow)
SEATED = {"sit", "sit_sad", "study", "eat"}


def blend(a, b, k):
    out = {}
    for key in a:
        x, y = a[key], b[key]
        out[key] = tuple(p + (q - p) * k for p, q in zip(x, y)) if isinstance(x, tuple) else x + (y - x) * k
    return out


def limb(c, pts, color, w):
    c.move_to(*pts[0])
    for p in pts[1:]:
        c.line_to(*p)
    stroke(c, color, w)


def person(c, x, gy, kind, facing, pose, mood, t, prop=None, talking=False, seed=0.0):
    k = KINDS[kind]
    s, hd = k["s"], k["hd"]
    A, B, skin, fit = k["a"], k["b"], k["skin"], k["fit"]
    dark, adark, skind = mix(B, "#1B1426", .28), mix(A, "#2A1830", .20), mix(skin, "#5A2A1A", .25)
    skirt = fit in ("saree", "frock", "uniform")
    # shadow
    ell(c, x + facing * 10, gy + 6, 118 * s, 17 * s)
    fill(c, "#1B1020", .20)
    c.save()
    c.translate(x, gy - pose["hop"] * s)
    c.scale(facing * s, s)
    hx, hy = pose["hx"], -262 + pose["hy"]
    ln = math.radians(pose["lean"])
    cs, sn = math.cos(ln), math.sin(ln)

    def body(px, py):       # torso space (origin = hip) -> character space
        return hx + px * cs - py * sn, hy + px * sn + py * cs

    shx, shy = body(0, -212)
    fN, fF = pose["fN"], pose["fF"]
    legs = []
    for (fx, fy), off in ((fF, 24), (fN, -24)):
        kx, ky, ax, ay = ik(hx + off, hy - 4, fx, fy - 30, 118, 115, -1)
        legs.append((hx + off, hy - 4, kx, ky, ax, ay))
    arms = []
    for (px, py), off in ((pose["hF"], 50), (pose["hN"], -52)):
        sx, sy = body(off, -196)
        tx, ty = shx + px, shy + py
        ex, ey, wx, wy = ik(sx, sy, tx, ty, 112, 108, 1 if px > -20 or py > 0 else -1)
        arms.append((sx, sy, ex, ey, wx, wy))
    legc = skin if fit in ("frock", "uniform") else B
    short = fit in ("tee",)

    def leg(i, shade):
        x0, y0, kx, ky, ax, ay = legs[i]
        col = mix(legc, "#1B1426", shade)
        if skirt and fit == "saree":
            col = mix(A, "#2A1830", .3)
        limb(c, [(x0, y0), (kx, ky), (ax, ay)], mix(skin, "#5A2A1A", shade) if short else col, 40 if fit in ("frock", "uniform") else 50)
        if short:
            limb(c, [(x0, y0), (x0 + (kx - x0) * .92, y0 + (ky - y0) * .92)], col, 56)
        shoe = "#3A2B2B" if fit in ("suit", "shirt", "uniform", "coat") else "#7A4B2E"
        c.save()
        c.translate(ax, ay + 10)
        c.move_to(-22, 20)
        c.curve_to(-26, -8, 16, -12, 24, 0)
        c.curve_to(46, 2, 52, 12, 48, 20)
        c.close_path()
        fill(c, mix(shoe, "#120A14", shade))
        c.restore()

    def arm(i, shade):
        sx, sy, ex, ey, wx, wy = arms[i]
        col = mix(A if fit != "saree" else B, "#2A1830", shade)
        sk = mix(skin, "#5A2A1A", shade)
        limb(c, [(sx, sy), (ex, ey), (wx, wy)], sk, 33)
        if fit in ("tee", "saree", "frock", "uniform"):
            limb(c, [(sx, sy), (sx + (ex - sx) * .62, sy + (ey - sy) * .62)], col, 45)
        else:
            limb(c, [(sx, sy), (ex, ey), (ex + (wx - ex) * .72, ey + (wy - ey) * .72)], col, 43)
        ell(c, wx, wy, 21, 20)
        fill(c, sk)
        ang = math.atan2(wy - ey, wx - ex)
        ell(c, wx + 12 * math.cos(ang + .9), wy + 12 * math.sin(ang + .9), 12, 8, ang + .5)
        fill(c, sk)
        if fit == "saree" or kind in ("daughter", "young_woman"):
            c.arc(wx - 20 * math.cos(ang), wy - 20 * math.sin(ang), 16, ang - 1.2, ang + 1.2)
            stroke(c, "#F0B94A", 6)

    # bag behind the back
    if "bag" in k["ex"]:
        c.save(); c.translate(*body(-62, -118)); c.rotate(ln)
        rr(c, -52, -78, 74, 150, 24); fill(c, "#B8433F")
        rr(c, -50, -8, 46, 62, 14); fill(c, "#93302F")
        c.restore()
    # hair that hangs behind
    hcx, hcy = body(8, -212 - 98 * (1 + (hd - 1) * .72))
    ht = ln * .5 + math.radians(pose["head"])

    def head_space():
        c.save(); c.translate(hcx, hcy); c.rotate(ht); c.scale(hd, hd)

    if k["style"] in ("long",):
        head_space()
        c.move_to(-88, -30); c.curve_to(-130, 90, -116, 190, -76, 214); c.curve_to(-20, 200, 0, 120, 40, 40); c.close_path()
        fill(c, mix(k["hair"], "#000000", .18)); c.restore()

    arm(0, .20)
    leg(0, .22)
    leg(1, 0)
    # lower garment
    if skirt:
        pts = [l[4] for l in legs] + [l[2] for l in legs]
        lo, hi = min(pts), max(pts)
        hem = -16 if fit == "saree" else min(hy + 118, -90)
        sway = 5 * math.sin(t * 2.4)
        col = A if fit != "uniform" else B
        c.move_to(*body(-54, -30))
        c.curve_to(lo - 62, hy + 60, lo - 58 + sway, hem - 60, lo - 52 + sway, hem)
        c.curve_to(lo, hem + 13, hi, hem + 13, hi + 48 + sway, hem - 2)
        c.curve_to(hi + 50, hem - 90, hi * .5 + 58, hy + 10, *body(54, -30))
        c.close_path()
        fill(c, col)
        if fit == "saree":
            c.move_to(lo - 52 + sway, hem - 8); c.curve_to(lo, hem + 5, hi, hem + 5, hi + 48 + sway, hem - 10); stroke(c, B, 15)
            for q in (.3, .5, .7):
                c.move_to(hx - 30 + 60 * q, hy + 20); c.line_to(lo + (hi - lo) * q + sway, hem - 22); stroke(c, adark, 4, .5)
    c.save(); c.translate(hx, hy); c.rotate(ln)
    if fit in ("kurta", "salwar") :
        ln2 = 96 if fit == "kurta" else 112
        if pose["hy"] < 70:
            c.move_to(-62, -60); c.curve_to(-70, 10, -78, ln2 - 30, -80, ln2); c.curve_to(-30, ln2 + 10, 40, ln2 + 10, 80, ln2)
            c.curve_to(74, 30, 64, -10, 60, -60); c.close_path(); fill(c, A)
            c.move_to(34, 20); c.line_to(42, ln2); stroke(c, adark, 5)
        else:
            c.restore(); limb(c, [(hx, hy), (legs[1][2], legs[1][3])], A, 66); c.save(); c.translate(hx, hy); c.rotate(ln)
    # torso
    wt = 60 if fit != "saree" else 52
    c.move_to(-34, -222)
    c.curve_to(-70, -216, -80, -190, -76, -160)
    c.curve_to(-70, -90, -wt - 4, -50, -wt, 14)
    c.curve_to(-20, 26, 24, 26, wt, 12)
    c.curve_to(wt + 4, -50, 72, -90, 76, -160)
    c.curve_to(80, -192, 66, -216, 36, -222)
    c.close_path()
    tc = B if fit == "saree" else A
    fill(c, tc)
    c.move_to(-34, -222); c.curve_to(-70, -216, -80, -190, -76, -160); c.curve_to(-70, -90, -wt - 4, -50, -wt, 14)
    c.curve_to(-46, 16, -38, 18, -34, 18); c.curve_to(-46, -60, -56, -150, -34, -222); c.close_path(); fill(c, "#2A1830", .13)
    if fit == "saree":
        c.move_to(-wt - 2, -34); c.curve_to(-30, -70, 20, -150, 34, -224); c.curve_to(64, -220, 82, -196, 78, -160)
        c.curve_to(72, -90, wt + 6, -50, wt + 2, 16); c.line_to(-wt - 2, 18); c.close_path(); fill(c, A)
        c.move_to(-wt, -34); c.curve_to(-30, -70, 20, -150, 34, -222); stroke(c, k["b"], 11)
    if fit in ("shirt", "coat", "suit", "uniform"):
        if fit in ("coat", "suit"):
            poly(c, [(2, -222), (36, -222), (30, -90), (22, -60), (6, -120)]); fill(c, "#FFFFFF" if fit == "suit" else B)
            if fit == "suit":
                poly(c, [(16, -206), (28, -206), (28, -110), (21, -94), (14, -110)]); fill(c, "#B8433F")
        else:
            c.move_to(20, -214); c.line_to(18, 14); stroke(c, adark if A != "#FFFFFF" else "#D5DAE4", 4)
            for by in (-170, -125, -80, -35):
                ell(c, 24, by, 3.6, 3.6); fill(c, adark if A != "#FFFFFF" else "#B9C0CE")
        poly(c, [(-14, -228), (18, -200), (-6, -186)]); fill(c, mix(A, "#FFFFFF", .35) if A != "#FFFFFF" else "#E6EAF2")
        poly(c, [(46, -228), (18, -200), (42, -186)]); fill(c, mix(A, "#FFFFFF", .35) if A != "#FFFFFF" else "#E6EAF2")
        if fit in ("shirt",):
            rr(c, -58, -4, 116, 20, 6); fill(c, "#3A2B2B"); rr(c, 8, -4, 22, 20, 4); fill(c, "#D9B45A")
    if "tie" in k["ex"]:
        poly(c, [(12, -204), (28, -204), (32, -120), (21, -100), (12, -120)]); fill(c, "#B8433F")
    if fit == "kurta":
        c.move_to(18, -216); c.line_to(18, -128); stroke(c, adark, 6)
        for by in (-196, -170, -144):
            ell(c, 18, by, 3.4, 3.4); fill(c, "#FFF4DA")
    if "vest" in k["ex"]:
        for sg in ((-76, -40), (40, 76)):
            c.move_to(sg[0], -176); c.line_to(sg[0] * .8, 14); c.line_to(sg[1] * .8, 16); c.line_to(sg[1] * .9, -206); c.close_path(); fill(c, "#7B5A48")
    if fit in ("frock", "tee"):
        c.arc(12, -222, 30, .1, math.pi - .1); stroke(c, mix(A, "#FFFFFF", .45), 8)
    if fit == "frock":
        rr(c, -58, -22, 116, 18, 8); fill(c, B)
    if fit == "salwar" or "gamcha" in k["ex"]:
        dc = B if fit == "salwar" else "#B8433F"
        c.move_to(-46, -214); c.curve_to(-20, -176, 40, -176, 58, -210); stroke(c, dc, 24)
        c.move_to(-46, -210); c.curve_to(-64, -150, -58, -90, -62, -40 + 6 * math.sin(t * 2)); stroke(c, dc, 24)
    if "bag" in k["ex"]:
        c.move_to(-40, -214); c.curve_to(-54, -170, -58, -120, -56, -76); stroke(c, "#93302F", 13)
    c.restore()
    # neck + head
    nx, ny = body(6, -214)
    limb(c, [(nx, ny + 4), (nx + (hcx - nx) * .5, ny + (hcy - ny) * .5)], skind, 40)
    head_space()
    head(c, k, skin, skind, mood, t + seed, talking)
    c.restore()
    if prop:
        hold = arms[0] if prop not in ("load",) else None
        if prop == "load":
            c.save(); c.translate(hcx, hcy - 128 * hd); draw_prop(c, "load", t); c.restore()
        else:
            c.save(); c.translate(hold[4], hold[5]); c.scale(facing, 1); draw_prop(c, prop, t); c.restore()
    arm(1, 0)
    c.restore()


def head(c, k, skin, skind, mood, t, talking):
    hair, st = k["hair"], k["style"]
    hd_ = mix(hair, "#000000", .15)
    if st == "bun":
        ell(c, -74, -30, 42, 40); fill(c, hd_)
        ell(c, -78, -34, 20, 18); stroke(c, mix(hair, "#FFFFFF", .16), 4, .6)
    if st == "pigtails":
        for sx in (-1, 1):
            q = 4 * math.sin(t * 3 + sx)
            c.move_to(sx * 76, 4); c.curve_to(sx * 126, 10 + q, sx * 122, 84 + q, sx * 92, 98 + q); c.curve_to(sx * 74, 70, sx * 70, 40, sx * 66, 18); c.close_path(); fill(c, hd_)
            ell(c, sx * 80, 12, 13, 13); fill(c, "#F0B94A")
    # ears + face
    ell(c, -74, 14, 17, 22); fill(c, skind)
    c.move_to(-78, -20)
    c.curve_to(-80, -106, 88, -108, 86, -18)
    c.curve_to(88, 48, 60, 92, 12, 94)
    c.curve_to(-40, 92, -76, 48, -78, -20)
    c.close_path(); fill(c, skin)
    c.move_to(-78, -20); c.curve_to(-76, 48, -40, 92, 12, 94); c.curve_to(-22, 80, -52, 40, -54, -20); c.close_path(); fill(c, skind, .35)
    # hair cap
    if st == "old":
        c.move_to(-82, 6); c.curve_to(-104, -40, -86, -92, -48, -92); c.curve_to(-66, -60, -62, -20, -64, 8); c.close_path(); fill(c, hair)
        c.move_to(74, -56); c.curve_to(88, -60, 94, -20, 86, -2); c.close_path(); fill(c, hair)
    elif st in ("short", "youth", "boy"):
        c.move_to(-82, 12); c.curve_to(-108, -70, -56, -124, 14, -120)
        c.curve_to(76, -120, 104, -76, 86, -22)
        if st == "short":
            c.curve_to(76, -50, 66, -62, 52, -66); c.curve_to(10, -58, -28, -60, -50, -62)
        elif st == "youth":
            c.curve_to(80, -48, 70, -64, 60, -72); c.curve_to(30, -40, -20, -44, -54, -66)
        else:
            c.curve_to(78, -44, 72, -52, 62, -56); c.curve_to(46, -34, 40, -46, 30, -58); c.curve_to(12, -30, 4, -44, -6, -58); c.curve_to(-22, -34, -40, -44, -52, -56)
        c.curve_to(-62, -36, -64, -10, -66, 12); c.close_path(); fill(c, hair)
        c.move_to(-46, -98); c.curve_to(-14, -112, 22, -110, 48, -98); stroke(c, mix(hair, "#FFFFFF", .22), 6, .6)
    else:
        c.move_to(-84, 22); c.curve_to(-110, -76, -50, -124, 14, -120); c.curve_to(82, -118, 106, -60, 88, 6)
        c.curve_to(80, -30, 62, -58, 24, -80); c.curve_to(-14, -60, -56, -40, -64, 22); c.close_path(); fill(c, hair)
        c.move_to(-52, -92); c.curve_to(-20, -110, 0, -112, 14, -110); stroke(c, mix(hair, "#FFFFFF", .22), 6, .6)
    if "cap" in k["ex"]:
        c.move_to(-84, -52); c.curve_to(-70, -130, 74, -136, 88, -54); c.curve_to(30, -74, -30, -72, -84, -52); c.close_path(); fill(c, "#F7F1E4")
    # face
    off = 14
    blink = (t % 3.4) < .12
    eyey = 2
    shut = mood in ("happy",) and (t % 5.0) > 3.2 or mood == "love"
    for sx in (-1, 1):
        ex = off + sx * 33
        w = 15 if sx > 0 else 16
        if blink or mood == "asleep":
            c.arc(ex, eyey - 2, 14, .25, math.pi - .25); stroke(c, "#2A1A18", 6)
        elif shut or (mood == "cry" and (t % 2.4) < 1.3):
            if mood == "cry":
                c.arc(ex, eyey - 4, 14, .25, math.pi - .25)
            else:
                c.arc(ex, eyey + 8, 14, math.pi + .25, TAU - .25)
            stroke(c, "#2A1A18", 6)
        else:
            hh = {"surprised": 24, "angry": 15, "sad": 17, "worried": 20, "cry": 17}.get(mood, 20)
            ell(c, ex, eyey, w, hh); fill(c, "#FFFFFF")
            dy = 5 if mood in ("sad", "cry") else 0
            pr = 8 if mood == "surprised" else 10.5
            ell(c, ex + 4, eyey + dy, pr, pr * 1.15); fill(c, "#2A1A18")
            ell(c, ex + 7.5, eyey + dy - 5, 3.6, 3.6); fill(c, "#FFFFFF")
            if mood in ("sad", "cry", "worried"):
                ell(c, ex - 4, eyey + 10, 3, 3); fill(c, "#FFFFFF", .8)
            c.arc(ex, eyey, w + 1, math.pi + .35, TAU - .35); stroke(c, "#2A1A18", 5)
        # brows
        by = eyey - 34 - (7 if mood == "surprised" else 0)
        tilt = {"sad": -9, "cry": -10, "worried": -9, "angry": 10}.get(mood, 0) * sx * -1
        curve = 7 if mood in ("happy", "love", "neutral", "surprised") else 2
        c.move_to(ex - 17, by + tilt * -.8); c.curve_to(ex - 6, by - curve, ex + 6, by - curve, ex + 17, by + tilt * .8)
        bc = hair if hair[1] < "9" else "#B9B1A6"
        stroke(c, bc, 7.5 if k["fit"] != "saree" else 5.5)
    c.move_to(off + 8, 18); c.curve_to(off + 20, 30, off + 14, 38, off + 2, 36); stroke(c, skind, 5)
    if mood in ("happy", "love", "cry"):
        for sx in (-50, 56):
            ell(c, off + sx, 36, 15, 9); fill(c, "#E5637D", .28)
    mx, my = off + 4, 60
    if talking and mood not in ("cry",):
        o = 4 + 11 * abs(math.sin(t * 9.5)) * (.6 + .4 * math.sin(t * 3.7))
        ell(c, mx, my, 16, o); fill(c, "#6B1F28")
        if o > 9:
            ell(c, mx, my + o * .5, 9, o * .4); fill(c, "#E0707A")
    elif mood in ("happy", "love"):
        c.move_to(mx - 27, my - 9); c.curve_to(mx - 18, my + 24, mx + 18, my + 24, mx + 27, my - 9); c.close_path(); fill(c, "#6B1F28")
        c.move_to(mx - 23, my - 8); c.curve_to(mx - 18, my + 3, mx + 18, my + 3, mx + 23, my - 8); c.close_path(); fill(c, "#FFFFFF")
    elif mood == "surprised":
        ell(c, mx, my + 2, 10, 14); fill(c, "#6B1F28")
    elif mood in ("sad", "worried", "cry", "angry"):
        q = 2.5 * math.sin(t * 16) if mood == "cry" else 0
        c.move_to(mx - 19, my + 8 + q); c.curve_to(mx - 8, my - 8, mx + 8, my - 8, mx + 19, my + 8 - q); stroke(c, "#6B1F28", 6.5)
    else:
        c.move_to(mx - 18, my - 3); c.curve_to(mx - 8, my + 9, mx + 8, my + 9, mx + 18, my - 3); stroke(c, "#6B1F28", 6.5)
    if "moustache" in k["ex"]:
        c.move_to(mx - 34, my - 8); c.curve_to(mx - 22, my - 26, mx - 6, my - 24, mx, my - 17); c.curve_to(mx + 6, my - 24, mx + 22, my - 26, mx + 34, my - 8)
        c.curve_to(mx + 16, my - 8, mx + 8, my - 8, mx, my - 9); c.curve_to(mx - 8, my - 8, mx - 16, my - 8, mx - 34, my - 8); c.close_path(); fill(c, hair)
    if "glasses" in k["ex"]:
        for sx in (-1, 1):
            rr(c, off + sx * 33 - 25, eyey - 25, 50, 48, 20); stroke(c, "#3A2B2B", 5)
        c.move_to(off - 8, eyey - 4); c.line_to(off + 8, eyey - 4); stroke(c, "#3A2B2B", 5)
        c.move_to(off - 58, eyey - 4); c.line_to(-72, eyey); stroke(c, "#3A2B2B", 5)
    if "bindi" in k["ex"]:
        ell(c, off, -38, 6.5, 6.5); fill(c, "#B3202B")
    if mood == "cry":
        for sx, ph in ((-36, 0), (38, .45)):
            q = (t * .9 + ph) % 1
            a = 1 - q ** 3
            yy = 22 + 62 * q
            c.move_to(off + sx, yy - 15); c.curve_to(off + sx + 13, yy + 2, off + sx + 8, yy + 12, off + sx, yy + 12)
            c.curve_to(off + sx - 8, yy + 12, off + sx - 13, yy + 2, off + sx, yy - 15); c.close_path(); fill(c, "#7CC8F2", a)


# ------------------------------------------------------------------ props (origin = hand)

def p_letter(c, t):
    c.rotate(-.12); rr(c, -36, -66, 82, 104, 5); fill(c, "#FFF8E7")
    for i in range(5):
        c.move_to(-22, -46 + i * 16); c.line_to(32 - (i == 4) * 24, -46 + i * 16); stroke(c, "#A59A8A", 4)


def p_phone(c, t):
    c.rotate(.12); rr(c, -17, -48, 36, 72, 8); fill(c, "#23232E"); rr(c, -12, -41, 26, 54, 3); fill(c, "#8FD3F4")


def p_tiffin(c, t):
    for i in range(3):
        rr(c, -34, 6 + i * 27, 70, 25, 6); fill(c, ("#D9DEE6", "#C3CAD6", "#D9DEE6")[i])
    c.move_to(-26, 8); c.curve_to(-26, -26, 28, -26, 28, 8); stroke(c, "#8C94A3", 6)


def p_shoes(c, t):
    for dx, dy, col in ((14, -4, "#A33A36"), (-10, 6, "#CF4B45")):
        c.save(); c.translate(dx, dy)
        c.move_to(-46, 0); c.line_to(-46, -40); c.curve_to(-30, -48, -16, -44, -10, -34); c.curve_to(6, -16, 44, -20, 48, 0); c.close_path(); fill(c, col)
        rr(c, -48, -2, 98, 12, 6); fill(c, "#FFFFFF"); c.move_to(-12, -30); c.line_to(4, -20); stroke(c, "#FFFFFF", 5); c.restore()


def p_old_shoes(c, t):
    for dx, dy, col in ((14, -4, "#5E4636"), (-10, 6, "#7A5B45")):
        c.save(); c.translate(dx, dy)
        c.move_to(-46, 0); c.line_to(-44, -34); c.curve_to(-30, -42, -16, -38, -10, -30); c.curve_to(6, -14, 40, -18, 46, 0); c.close_path(); fill(c, col)
        c.move_to(28, -2); c.curve_to(34, -14, 44, -12, 48, 0); stroke(c, "#2B1D18", 6); rr(c, -26, -26, 18, 16, 3); fill(c, "#A98C70"); c.restore()


def p_plate(c, t):
    ell(c, 10, -8, 62, 17); fill(c, "#C3CAD6"); ell(c, 10, -11, 52, 13); fill(c, "#E6EAF0")
    ell(c, -6, -16, 32, 10); fill(c, "#E8C07A"); ell(c, -4, -21, 32, 10); fill(c, "#F2D398"); ell(c, 38, -16, 14, 7); fill(c, "#D9822B")


def p_money(c, t):
    for i in (0, 1, 2):
        c.save(); c.rotate(-.35 + i * .2); rr(c, -14, -56, 40, 74, 4); fill(c, ("#8FB98A", "#7CA877", "#A5CBA0")[i]); ell(c, 6, -20, 10, 13); fill(c, "#E9F3E6"); c.restore()


def p_piggy(c, t):
    ell(c, 4, -26, 46, 40); fill(c, "#C8713F"); rr(c, -14, -64, 36, 12, 5); fill(c, "#A85A2F"); rr(c, -10, -50, 28, 6, 3); fill(c, "#4B2414")
    c.move_to(-34, -20); c.curve_to(-14, -8, 24, -8, 44, -20); stroke(c, "#F0B94A", 6)


def p_medicine(c, t):
    rr(c, -20, -44, 42, 62, 8); fill(c, "#A34E2A"); rr(c, -14, -60, 30, 18, 4); fill(c, "#FFFFFF"); rr(c, -20, -28, 42, 28, 0); fill(c, "#FFFFFF")
    rr(c, -3, -24, 8, 20, 1); fill(c, "#D8403C"); rr(c, -9, -18, 20, 8, 1); fill(c, "#D8403C")


def p_gift(c, t):
    rr(c, -46, -62, 96, 80, 7); fill(c, "#E5637D"); rr(c, -52, -70, 108, 24, 6); fill(c, "#EF8298"); rr(c, -7, -70, 18, 88, 0); fill(c, "#F7CE55")
    for sx in (-1, 1):
        ell(c, 2 + sx * 18, -80, 19, 11, sx * -.5); stroke(c, "#F7CE55", 8)


def p_book(c, t):
    c.move_to(2, -30); c.curve_to(-20, -46, -44, -42, -54, -36); c.line_to(-54, 16); c.curve_to(-40, 8, -16, 8, 2, 20); c.close_path(); fill(c, "#FFF8E7")
    c.move_to(2, -30); c.curve_to(24, -46, 48, -42, 58, -36); c.line_to(58, 16); c.curve_to(44, 8, 20, 8, 2, 20); c.close_path(); fill(c, "#F1E6CF")
    c.move_to(-56, 20); c.curve_to(-40, 12, -16, 12, 2, 25); c.curve_to(20, 12, 44, 12, 60, 20); stroke(c, "#3F5C86", 8)


def p_diya(c, t):
    glow(c, 4, -36, 120 + 8 * math.sin(t * 11), "#FFC65A", .55)
    c.move_to(-36, -12); c.curve_to(-26, 22, 34, 22, 48, -14); c.curve_to(20, -6, -10, -6, -36, -12); c.close_path(); fill(c, "#B65A2C")
    q = 3 * math.sin(t * 12)
    c.move_to(6 + q, -56); c.curve_to(24, -30, 18, -12, 6, -12); c.curve_to(-8, -12, -10, -32, 6 + q, -56); c.close_path(); fill(c, "#FFB02E")
    ell(c, 6, -22, 6, 10); fill(c, "#FFF3B8")


def p_cup(c, t):
    rr(c, -18, -30, 40, 42, 8); fill(c, "#FFFFFF"); c.arc(26, -10, 11, -1.4, 1.4); stroke(c, "#FFFFFF", 6); rr(c, -18, -30, 40, 9, 4); fill(c, "#A8683A")
    for i in (0, 1):
        q = (t * .7 + i * .5) % 1
        c.move_to(-4 + i * 12, -38 - 26 * q); c.curve_to(6 + i * 12, -50 - 26 * q, -12 + i * 12, -56 - 26 * q, -2 + i * 12, -68 - 26 * q); stroke(c, "#FFFFFF", 5, .6 * (1 - q))


def p_broom(c, t):
    c.rotate(.35); c.move_to(0, -110); c.line_to(0, 92); stroke(c, "#A8753F", 11)
    poly(c, [(-14, 84), (14, 84), (40, 168), (-40, 168)]); fill(c, "#D9B45A"); rr(c, -17, 80, 34, 15, 4); fill(c, "#B8433F")


def p_umbrella(c, t):
    c.move_to(0, 24); c.line_to(0, -250); stroke(c, "#4A3A31", 9)
    c.move_to(-170, -236); c.curve_to(-140, -390, 140, -390, 170, -236)
    for i in range(4):
        x0 = 170 - i * 85
        c.curve_to(x0 - 18, -262, x0 - 67, -262, x0 - 85, -236)
    c.close_path(); fill(c, "#D8403C"); c.move_to(-42, -248); c.curve_to(-36, -320, -10, -346, 0, -352); stroke(c, "#A82C2B", 5)


def p_load(c, t):
    rr(c, -96, -92, 192, 104, 36); fill(c, "#C9A36B"); c.move_to(-90, -40); c.curve_to(-30, -26, 30, -26, 90, -40); stroke(c, "#8C6A3C", 8)
    c.move_to(0, -92); c.line_to(0, 10); stroke(c, "#8C6A3C", 8)


def p_trophy(c, t):
    for sx in (-1, 1):
        c.arc(4 + sx * 32, -62, 17, 0, TAU); stroke(c, "#D9A12E", 8)
    c.move_to(-34, -92); c.line_to(42, -92); c.curve_to(42, -40, 22, -24, 4, -22); c.curve_to(-14, -24, -34, -40, -34, -92); c.close_path(); fill(c, "#F7CE55")
    rr(c, -4, -24, 16, 24, 2); fill(c, "#D9A12E"); rr(c, -24, -2, 56, 18, 5); fill(c, "#6B4430")


def p_sapling(c, t):
    c.move_to(2, -18); c.curve_to(-2, -44, 6, -64, 2, -88); stroke(c, "#5C8A45", 7)
    for sx, y in ((-1, -50), (1, -64), (-1, -82), (1, -92)):
        ell(c, 2 + sx * 20, y, 21, 10, sx * -.5); fill(c, "#79B35A")
    poly(c, [(-28, -20), (32, -20), (24, 26), (-20, 26)]); fill(c, "#B65A2C"); rr(c, -33, -28, 70, 14, 4); fill(c, "#CC6C39")


def p_water(c, t):
    poly(c, [(-18, -46), (24, -46), (18, 16), (-12, 16)]); fill(c, "#DDEFF8", .95); poly(c, [(-16, -28), (22, -28), (18, 16), (-12, 16)]); fill(c, "#7CC8F2", .9)


def p_flower(c, t):
    c.move_to(2, 20); c.line_to(2, -48); stroke(c, "#5C8A45", 7)
    for i in range(6):
        a = i * TAU / 6 + .15 * math.sin(t); ell(c, 2 + 18 * math.cos(a), -62 + 18 * math.sin(a), 13, 13); fill(c, "#E5637D")
    ell(c, 2, -62, 11, 11); fill(c, "#F7CE55")


PROPS = dict(letter=p_letter, phone=p_phone, tiffin=p_tiffin, shoes=p_shoes, old_shoes=p_old_shoes, food=p_plate, money=p_money,
             piggybank=p_piggy, medicine=p_medicine, gift=p_gift, book=p_book, diya=p_diya, tea=p_cup, broom=p_broom, umbrella=p_umbrella,
             load=p_load, trophy=p_trophy, sapling=p_sapling, water=p_water, flower=p_flower)


def draw_prop(c, name, t):
    PROPS[name](c, t)


def seat(c, x, gy, facing, s, outdoor):
    c.save(); c.translate(x, gy); c.scale(facing * s, s)
    if outdoor:
        rr(c, -120, -150, 250, 24, 6); fill(c, "#A8753F"); rr(c, -120, -128, 250, 8, 3); fill(c, "#7D5429")
        for lx in (-100, 92):
            rr(c, lx, -126, 20, 128, 4); fill(c, "#6B4430")
    else:
        rr(c, -86, -330, 20, 332, 8); fill(c, "#7D4B2E"); rr(c, -88, -322, 24, 130, 10); fill(c, "#A8683A")
        rr(c, -86, -148, 158, 26, 8); fill(c, "#A8683A"); rr(c, 48, -126, 18, 128, 5); fill(c, "#7D4B2E")
    c.restore()


def desk(c, x, gy, facing, s):
    c.save(); c.translate(x, gy); c.scale(facing * s, s)
    rr(c, 86, -222, 250, 24, 6); fill(c, "#B97B45"); rr(c, 98, -200, 18, 202, 4); fill(c, "#8A5730"); rr(c, 304, -200, 18, 202, 4); fill(c, "#8A5730")
    c.translate(188, -226); c.scale(.9, .7); p_book(c, 0)
    c.restore()


# ------------------------------------------------------------------ places

SKY = {
    "morning": ("#FFB676", "#FFD9A0", "#FFF0CF"), "day": ("#6FC3EA", "#A9DFF2", "#E6F6F4"),
    "evening": ("#7A4A8C", "#E8735A", "#FFC27A"), "night": ("#101A44", "#243370", "#4A5596"),
}


def sky(c, tod, h=1120):
    vgrad(c, 0, 0, W, h, *SKY[tod])
    if tod == "night":
        for i in range(70):
            x, y = (i * 397) % W, (i * 233) % 820
            ell(c, x, y, 1.6 + i % 3, 1.6 + i % 3); fill(c, "#FFFFFF", .35 + .13 * (i % 5))
        glow(c, 820, 420, 210, "#DDE6FF", .35); ell(c, 820, 420, 66, 66); fill(c, "#F6F1DA"); ell(c, 842, 408, 12, 10); fill(c, "#DDD6BC")
    elif tod == "day":
        glow(c, 850, 400, 260, "#FFF6C9", .9); ell(c, 850, 400, 62, 62); fill(c, "#FFE98A")
    else:
        sy = 880 if tod == "evening" else 840
        glow(c, 540, sy, 470, "#FFE3A0", .85); ell(c, 540, sy, 86, 86); fill(c, "#FFF1C4")


def cloud(c, x, y, s, a=.9, col="#FFFFFF"):
    for dx, dy, r in ((-70, 8, 38), (-26, -18, 52), (30, -10, 46), (74, 10, 34)):
        ell(c, x + dx * s, y + dy * s, r * s, r * s)
    rr(c, x - 104 * s, y + 4 * s, 210 * s, 42 * s, 21 * s)
    fill(c, col, a)


def clouds(c, tod, t):
    if tod == "night":
        return
    col = {"day": "#FFFFFF", "morning": "#FFF3DE", "evening": "#F7A98C"}[tod]
    for i, (x, y, s) in enumerate(((180, 330, 1.05), (720, 560, .8), (1080, 260, .9))):
        cloud(c, (x + t * (7 + 3 * i)) % (W + 320) - 160, y, s, .85, col)


def tree(c, x, y, s, col="#4F9A57", trunk="#7D5232"):
    c.save(); c.translate(x, y); c.scale(s, s)
    c.move_to(-20, 0); c.curve_to(-10, -90, -14, -150, -34, -210); c.line_to(34, -210); c.curve_to(14, -150, 12, -90, 22, 0); c.close_path(); fill(c, trunk)
    for dx, dy, r in ((-90, -250, 80), (80, -250, 84), (0, -330, 100), (-50, -300, 80), (54, -210, 66), (-50, -205, 62)):
        ell(c, dx, dy, r, r)
    fill(c, col)
    for dx, dy, r in ((-40, -350, 48), (40, -290, 44), (-90, -270, 34)):
        ell(c, dx, dy, r, r * .8)
    fill(c, mix(col, "#FFFFFF", .16)); c.restore()


def hills(c, y, col, amp=70, ph=0.0):
    c.move_to(0, H); c.line_to(0, y)
    for x in range(0, W + 41, 40):
        c.line_to(x, y - amp * (.5 + .5 * math.sin(x / 170 + ph)) - amp * .3 * math.sin(x / 71 + ph * 2))
    c.line_to(W, H); c.close_path(); fill(c, col)


def lit(tod):
    return tod in ("night", "evening")


def hut(c, x, y, s, tod, wall="#D99A62", roof="#8C4F2D"):
    c.save(); c.translate(x, y); c.scale(s, s)
    rr(c, -170, -230, 340, 232, 4); fill(c, wall); rr(c, -170, -36, 340, 38, 0); fill(c, mix(wall, "#5A2A1A", .3))
    poly(c, [(-215, -215), (-130, -360), (130, -360), (215, -215)]); fill(c, roof)
    for i in range(1, 5):
        c.move_to(-215 + i * 22, -215 - i * 30); c.line_to(215 - i * 22, -215 - i * 30); stroke(c, mix(roof, "#000000", .2), 4)
    rr(c, -40, -160, 84, 162, 6); fill(c, "#5E3A26"); rr(c, 78, -160, 66, 62, 5); fill(c, "#FFD27A" if lit(tod) else "#6B4A3A")
    rr(c, -140, -160, 66, 62, 5); fill(c, "#FFD27A" if lit(tod) else "#6B4A3A")
    c.restore()


def ground(c, y, top, bottom):
    vgrad(c, 0, y, W, H - y, top, bottom)


def set_village(c, tod):
    sky(c, tod); hills(c, 1010, mix("#7FB889", SKY[tod][1], .45), 90, .6); hills(c, 1070, "#74AE68", 50, 2)
    ground(c, 1090, "#D9A866", "#B9824A")
    tree(c, 120, 1120, 1.15); hut(c, 800, 1130, 1.05, tod); hut(c, 420, 1100, .7, tod, "#E3B27C", "#A05F36")
    c.move_to(420, H); c.curve_to(480, 1500, 420, 1250, 500, 1100); c.line_to(560, 1100); c.curve_to(560, 1250, 760, 1500, 860, H); c.close_path(); fill(c, "#E8C08A", .7)


def set_field(c, tod):
    sky(c, tod); hills(c, 1000, mix("#6EA87C", SKY[tod][1], .4), 80, 1.2)
    tree(c, 940, 1060, 1.0, "#5AA05A"); ground(c, 1050, "#A7C65A", "#6E9A3C")
    for i in range(9):
        c.move_to(540 + (i - 4) * 40, 1050); c.line_to(540 + (i - 4) * 330, H); stroke(c, "#5E8A34", 10, .55)
    for i in range(60):
        x, y = (i * 173) % W, 1065 + (i * 61) % 150
        for q in (-7, 0, 7):
            c.move_to(x, y); c.line_to(x + q, y - 26); stroke(c, "#E2C250" if i % 3 == 0 else "#7FB04A", 5)


def building(c, x, y, w, h, col, tod, rows, cols):
    rr(c, x, y - h, w, h, 6); fill(c, col); rr(c, x - 8, y - h - 14, w + 16, 22, 5); fill(c, mix(col, "#2A1830", .2))
    gw, gh = w / cols, (h - 40) / rows
    for r in range(rows):
        for q in range(cols):
            on = lit(tod) and (r * 5 + q * 3 + int(x)) % 3
            rr(c, x + q * gw + gw * .22, y - h + 26 + r * gh, gw * .56, gh * .58, 4)
            fill(c, "#FFD98A" if on else mix(col, "#22304F", .55))


def set_street(c, tod):
    sky(c, tod)
    for i, (x, w, h) in enumerate(((-20, 200, 520), (190, 170, 640), (380, 190, 460), (600, 180, 600), (800, 300, 500))):
        building(c, x, 1100, w, h, mix(("#E3A277", "#8FB4C4", "#E8C68A", "#B58FB5", "#D98B7A")[i], SKY[tod][1], .22), tod, int(h / 110), int(w / 75))
    rr(c, 40, 930, 230, 175, 4); fill(c, "#8A5A3C"); rr(c, 60, 985, 190, 120, 3); fill(c, "#FFE3A8" if lit(tod) else "#5E4030")
    for i in range(6):
        poly(c, [(24 + i * 44, 930), (68 + i * 44, 930), (68 + i * 44, 975), (46 + i * 44, 990), (24 + i * 44, 975)]); fill(c, "#D8403C" if i % 2 else "#FFF4E0")
    rr(c, 0, 1100, W, 70, 0); fill(c, "#C9BBA8"); rr(c, 0, 1164, W, 14, 0); fill(c, "#978A7A"); ground(c, 1178, "#6A6672", "#4A4754")
    for i in range(4):
        poly(c, [(60 + i * 300, 1395), (230 + i * 300, 1395), (220 + i * 300, 1412), (44 + i * 300, 1412)]); fill(c, "#E8DDC4", .55)
    c.move_to(960, 1110); c.line_to(960, 640); c.curve_to(960, 590, 900, 590, 880, 610); stroke(c, "#4A4754", 13); ell(c, 872, 620, 24, 13); fill(c, "#FFE9B0")
    if lit(tod):
        glow(c, 872, 640, 200, "#FFD98A", .6)


def set_home(c, tod):
    vgrad(c, 0, 0, W, 1130, "#E9B98A", "#F4D3A6"); rr(c, 0, 940, W, 190, 0); fill(c, "#C98A5E"); rr(c, 0, 930, W, 14, 0); fill(c, "#8A5730")
    ground(c, 1130, "#A8603C", "#7D4329")
    for i in range(7):
        c.move_to(540 + (i - 3) * 150, 1130); c.line_to(540 + (i - 3) * 380, H); stroke(c, "#8A4A2C", 5, .6)
    c.save(); rr(c, 100, 520, 290, 330, 10); c.clip(); c.translate(100, 480); c.scale(.34, .34); sky(c, tod); hills(c, 1060, "#74AE68", 60); c.restore()
    rr(c, 100, 520, 290, 330, 10); stroke(c, "#7D4B2E", 20); c.move_to(245, 520); c.line_to(245, 850); c.move_to(100, 685); c.line_to(390, 685); stroke(c, "#7D4B2E", 11)
    for sx in (0, 1):
        c.save(); c.translate(80 if not sx else 410, 500); c.scale(1 if not sx else -1, 1); c.move_to(-20, 0); c.line_to(90, 0); c.curve_to(80, 160, 30, 230, 10, 390); c.line_to(-20, 390); c.close_path(); fill(c, "#C8443F"); c.restore()
    rr(c, 60, 486, 370, 16, 8); fill(c, "#7D4B2E")
    for x, y, w, h, col in ((560, 560, 130, 160, "#7E9C86"), (720, 530, 110, 130, "#4E86B5")):
        rr(c, x, y, w, h, 5); fill(c, "#7D4B2E"); rr(c, x + 11, y + 11, w - 22, h - 22, 2); fill(c, "#FBEBD0")
        ell(c, x + w / 2, y + h * .42, w * .16, w * .18); fill(c, col); ell(c, x + w / 2, y + h * .82, w * .28, h * .2); fill(c, col)
    rr(c, 850, 760, 190, 380, 8); fill(c, "#8A5730"); rr(c, 864, 776, 162, 160, 4); fill(c, "#A8683A"); rr(c, 864, 950, 162, 170, 4); fill(c, "#A8683A")
    rr(c, 895, 690, 46, 70, 8); fill(c, "#4E86B5"); ell(c, 990, 722, 26, 38); fill(c, "#B65A2C")
    c.save(); c.translate(540, 1420); c.scale(1, .24); ell(c, 0, 0, 430, 430); fill(c, "#C8443F"); ell(c, 0, 0, 370, 370); stroke(c, "#F0B94A", 16); ell(c, 0, 0, 210, 210); fill(c, "#D96A4E"); c.restore()
    if lit(tod):
        c.move_to(640, 0); c.line_to(640, 330); stroke(c, "#4A3A31", 6); poly(c, [(590, 390), (690, 390), (664, 326), (616, 326)]); fill(c, "#D8403C"); glow(c, 640, 420, 430, "#FFD98A", .5); ell(c, 640, 396, 20, 13); fill(c, "#FFF6D0")


def set_school(c, tod):
    vgrad(c, 0, 0, W, 1130, "#F2DDB0", "#F8EBCB"); rr(c, 0, 960, W, 170, 0); fill(c, "#7FA8A0"); ground(c, 1130, "#C49A6C", "#94683F")
    rr(c, 150, 520, 780, 400, 10); fill(c, "#8A5730"); rr(c, 172, 542, 736, 356, 4); fill(c, "#2F5D50")
    for i, w in enumerate((420, 520, 300)):
        c.move_to(230, 630 + i * 74); c.curve_to(230 + w * .3, 618 + i * 74, 230 + w * .6, 642 + i * 74, 230 + w, 630 + i * 74); stroke(c, "#EAF3EC", 7, .6)
    ell(c, 810, 800, 46, 46); stroke(c, "#EAF3EC", 6, .6); rr(c, 400, 915, 130, 14, 4); fill(c, "#D9B45A")
    for x in (30, 960):
        rr(c, x, 560, 90, 210, 6); fill(c, "#BDE3F0"); rr(c, x, 560, 90, 210, 6); stroke(c, "#8A5730", 12)
    for x in (20, 800):
        rr(c, x, 1050, 270, 22, 5); fill(c, "#A8683A"); rr(c, x + 20, 1070, 16, 110, 3); fill(c, "#7D4B2E"); rr(c, x + 234, 1070, 16, 110, 3); fill(c, "#7D4B2E")


def set_office(c, tod):
    vgrad(c, 0, 0, W, 1130, "#BFD3DC", "#DDE8EA"); ground(c, 1130, "#7A8794", "#56616E")
    c.save(); rr(c, 90, 500, 900, 400, 8); c.clip(); c.translate(0, 250); c.scale(1, .62); sky(c, tod)
    for i in range(8):
        building(c, 60 + i * 125, 1080, 105, 240 + (i * 97) % 300, mix("#6C86A3", SKY[tod][1], .3), tod, 5, 3)
    c.restore(); rr(c, 90, 500, 900, 400, 8); stroke(c, "#F4F7F8", 18)
    for x in (390, 690):
        c.move_to(x, 500); c.line_to(x, 900); stroke(c, "#F4F7F8", 12)
    rr(c, 640, 1000, 400, 26, 6); fill(c, "#8A5730"); rr(c, 664, 1024, 24, 160, 4); fill(c, "#6B4430"); rr(c, 990, 1024, 24, 160, 4); fill(c, "#6B4430")
    rr(c, 790, 880, 170, 110, 8); fill(c, "#2E3644"); rr(c, 862, 988, 26, 14, 2); fill(c, "#2E3644")
    ell(c, 90, 960, 52, 90, -.4); ell(c, 150, 940, 46, 96, .3); fill(c, "#4F9A57"); poly(c, [(70, 1030), (176, 1030), (160, 1150), (86, 1150)]); fill(c, "#CC6C39")


def set_hospital(c, tod):
    vgrad(c, 0, 0, W, 1130, "#D3E9E6", "#EEF7F3"); rr(c, 0, 940, W, 190, 0); fill(c, "#9CCBC3"); ground(c, 1130, "#C9D5D6", "#98A9AC")
    c.save(); rr(c, 90, 540, 250, 300, 8); c.clip(); c.translate(80, 470); c.scale(.34, .36); sky(c, tod); c.restore(); rr(c, 90, 540, 250, 300, 8); stroke(c, "#FFFFFF", 18)
    rr(c, 505, 560, 26, 90, 3); rr(c, 473, 592, 90, 26, 3); fill(c, "#D8403C")
    rr(c, 640, 980, 440, 60, 16); fill(c, "#FFFFFF"); rr(c, 650, 940, 110, 60, 22); fill(c, "#DCE9F2"); rr(c, 760, 960, 320, 70, 14); fill(c, "#7FB0CE")
    for x in (660, 1040):
        rr(c, x, 1036, 16, 120, 4); fill(c, "#7A8794")
    c.move_to(620, 1150); c.line_to(620, 640); stroke(c, "#7A8794", 9); rr(c, 596, 640, 50, 80, 12); fill(c, "#D9F0FA")


def set_station(c, tod):
    sky(c, tod); hills(c, 960, mix("#7FB889", SKY[tod][1], .5), 60, 2)
    rr(c, -20, 760, W + 40, 300, 12); fill(c, "#3C6EA8"); rr(c, -20, 950, W + 40, 26, 0); fill(c, "#F0B94A")
    for i in range(6):
        rr(c, 24 + i * 180, 800, 130, 104, 10); fill(c, "#FFE3A8" if lit(tod) else "#CFE6EF")
    rr(c, -20, 1058, W + 40, 50, 0); fill(c, "#3A3742"); rr(c, -20, 1100, W + 40, 36, 0); fill(c, "#F2D24F"); ground(c, 1132, "#B7A48D", "#8A7763")
    for x in (120, 920):
        rr(c, x, 420, 34, 716, 4); fill(c, "#8C3D33")
    poly(c, [(-20, 330), (W + 20, 330), (W + 20, 420), (-20, 450)]); fill(c, "#B5503F")
    ell(c, 540, 560, 62, 62); fill(c, "#FFFFFF"); ell(c, 540, 560, 62, 62); stroke(c, "#3A2B2B", 9); c.move_to(540, 560); c.line_to(540, 522); c.move_to(540, 560); c.line_to(566, 572); stroke(c, "#3A2B2B", 7); c.move_to(540, 440); c.line_to(540, 498); stroke(c, "#3A2B2B", 8)


def set_temple(c, tod):
    sky(c, tod); hills(c, 1020, mix("#7FB889", SKY[tod][1], .4), 60, .3); ground(c, 1100, "#E0B988", "#B98A5A")
    c.save(); c.translate(540, 1110)
    rr(c, -330, -40, 660, 44, 4); fill(c, "#C98A5E"); rr(c, -290, -80, 580, 44, 4); fill(c, "#D99A6A")
    rr(c, -230, -320, 460, 244, 4); fill(c, "#F2D3A4"); rr(c, -80, -270, 160, 194, 70); fill(c, "#6B3A2A"); glow(c, 0, -160, 130, "#FFC65A", .8)
    for x in (-210, -130, 100, 180):
        rr(c, x, -310, 30, 232, 5); fill(c, "#E3A95F")
    c.move_to(-200, -320); c.curve_to(-170, -480, -80, -600, 0, -680); c.curve_to(80, -600, 170, -480, 200, -320); c.close_path(); fill(c, "#E8914A")
    c.move_to(-90, -320); c.curve_to(-70, -480, -40, -580, 0, -680); c.curve_to(40, -580, 70, -480, 90, -320); c.close_path(); fill(c, "#F2AA62")
    ell(c, 0, -690, 26, 22); fill(c, "#F7CE55"); c.move_to(0, -700); c.line_to(0, -790); stroke(c, "#8A5730", 7); poly(c, [(2, -788), (92, -764), (2, -736)]); fill(c, "#E5542E")
    c.restore(); tree(c, 80, 1120, 1.0); tree(c, 1000, 1120, 1.05, "#5AA05A")


def set_shop(c, tod):
    vgrad(c, 0, 0, W, 1130, "#D9A46C", "#EBC592"); ground(c, 1130, "#A8764A", "#7D5432")
    for r in range(3):
        y = 640 + r * 130
        rr(c, 60, y, 960, 18, 3); fill(c, "#7D4B2E")
        for i in range(10):
            hh, col = 62 + (i * 37 + r * 23) % 34, ("#D8403C", "#4E86B5", "#F0B94A", "#5AA05A", "#E5637D", "#8A5FB0")[(i + r * 2) % 6]
            rr(c, 84 + i * 94, y - hh, 62, hh, 9); fill(c, col); rr(c, 90 + i * 94, y - hh * .62, 50, hh * .3, 3); fill(c, "#FFF4E0", .85)
    for i in range(9):
        poly(c, [(i * 120, 420), (i * 120 + 120, 420), (i * 120 + 120, 510), (i * 120 + 60, 540), (i * 120, 510)]); fill(c, "#C8443F" if i % 2 else "#FFF4E0")
    rr(c, 0, 404, W, 26, 0); fill(c, "#7D4B2E")


def set_park(c, tod):
    sky(c, tod); hills(c, 1010, mix("#6EA87C", SKY[tod][1], .35), 80, 2.2); tree(c, 150, 1100, 1.25); tree(c, 930, 1090, 1.1, "#62A862"); tree(c, 560, 1050, .62, "#6EB06A")
    ground(c, 1080, "#8CC05C", "#5F963E")
    c.move_to(0, 1210); c.curve_to(300, 1180, 700, 1250, W, 1200); c.line_to(W, 1420); c.curve_to(700, 1450, 300, 1390, 0, 1430); c.close_path(); fill(c, "#E3C795")
    for i in range(16):
        x, y = (i * 211) % W, 1120 + (i * 47) % 60
        ell(c, x, y, 8, 8); fill(c, ("#E5637D", "#F7CE55", "#FFFFFF")[i % 3])


SETS = dict(village=set_village, field=set_field, street=set_street, home=set_home, school=set_school, office=set_office,
            hospital=set_hospital, station=set_station, temple=set_temple, shop=set_shop, park=set_park)
OUTDOOR = {"village", "field", "street", "station", "temple", "park"}
TINT = {"night": ("#3A4488", .34), "evening": ("#F0875A", .13), "morning": ("#FFC07A", .10)}


def draw_set(c, name, tod):
    SETS[name](c, tod)
