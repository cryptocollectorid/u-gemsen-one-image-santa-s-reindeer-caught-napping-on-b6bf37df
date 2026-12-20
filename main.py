#!/usr/bin/env python3
"""One wordless picture: Santa's reindeer asleep on Christmas Eve.

Pure standard library. The scene is drawn as simple vector shapes into a
supersampled pixel buffer (2x, box-downsampled for anti-aliasing) and
written as a PNG with zlib/struct. No text is drawn anywhere; the only
letter-like marks are the floating sleep symbols above the reindeer.
"""
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def C(hexstr, a=255):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


# palette
INK = C("#2a1a2e")
SKY_TOP = C("#0a1c46")
SKY_BOT = C("#2c5a8c")
SNOW = C("#eef4ff")
SNOW_SH = C("#c3d6f2")
PINE = C("#14402f")
PINE_D = C("#0d2f24")
BROWN = C("#9c5c33")
BROWN_D = C("#7c4525")
BROWN_L = C("#b87747")
CREAM = C("#f3dfc2")
TAN = C("#d9a066")
RED = C("#c0273a")
RED_D = C("#8f1a2b")
RED_L = C("#e0485c")
GOLD = C("#f2b83b")
GOLD_D = C("#c98a1d")
GREEN = C("#1f7a4d")
TEAL = C("#1f8a8c")
PINK = C("#e77fa2")
WHITE = C("#ffffff")


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.buf = bytearray(w * h * 3)

    def px(self, x, y, col):
        if 0 <= x < self.w and 0 <= y < self.h:
            r, g, b, a = col
            i = (y * self.w + x) * 3
            if a >= 255:
                self.buf[i], self.buf[i + 1], self.buf[i + 2] = r, g, b
            elif a > 0:
                ia = 255 - a
                self.buf[i] = (r * a + self.buf[i] * ia) // 255
                self.buf[i + 1] = (g * a + self.buf[i + 1] * ia) // 255
                self.buf[i + 2] = (b * a + self.buf[i + 2] * ia) // 255

    def hline(self, x0, x1, y, col):
        if y < 0 or y >= self.h:
            return
        x0, x1 = max(0, x0), min(self.w - 1, x1)
        if x1 < x0:
            return
        r, g, b, a = col
        row = y * self.w * 3
        if a >= 255:
            seg = bytes((r, g, b)) * (x1 - x0 + 1)
            self.buf[row + x0 * 3: row + (x1 + 1) * 3] = seg
        else:
            for x in range(x0, x1 + 1):
                self.px(x, y, col)

    def rect(self, x, y, w, h, col):
        x, y, w, h = x * SS, y * SS, w * SS, h * SS
        for yy in range(int(y), int(y + h)):
            self.hline(int(x), int(x + w) - 1, yy, col)

    def ellipse(self, cx, cy, rx, ry, col, rot=0.0):
        """Filled ellipse, rot in degrees."""
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        th = math.radians(rot)
        ct, st = math.cos(th), math.sin(th)
        ext = math.hypot(rx, ry) + 2
        x0, x1 = int(cx - ext), int(cx + ext)
        y0, y1 = int(cy - ext), int(cy + ext)
        for y in range(y0, y1 + 1):
            dy = y - cy
            # scan the row for the inside span (convex shape)
            lo = None
            for x in range(x0, x1 + 1):
                dx = x - cx
                u = (dx * ct + dy * st) / rx
                v = (-dx * st + dy * ct) / ry
                if u * u + v * v <= 1.0:
                    if lo is None:
                        lo = x
                    hi = x
                elif lo is not None:
                    break
            if lo is not None:
                self.hline(lo, hi, y, col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def poly(self, pts, col):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(pts)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = pts[i]
                x2, yy2 = pts[(i + 1) % n]
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) * (x2 - x1) / (yy2 - yy1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.hline(int(xs[i]), int(xs[i + 1]), y, col)

    def thick_line(self, pts, width, col, cap=True):
        """Polyline with round joints/caps, width in scene units."""
        r = width / 2.0
        for i in range(len(pts) - 1):
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist / max(1.0, r * 0.5)))
            for s in range(steps + 1):
                t = s / steps
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, col)
        if cap:
            self.circle(pts[0][0], pts[0][1], r, col)
            self.circle(pts[-1][0], pts[-1][1], r, col)

    def bezier(self, p0, p1, p2, width, col):
        pts = []
        for i in range(41):
            t = i / 40.0
            mt = 1 - t
            pts.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                        mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
        self.thick_line(pts, width, col)

    def arc(self, cx, cy, rx, ry, a0, a1, width, col, rot=0.0):
        th = math.radians(rot)
        ct, st = math.cos(th), math.sin(th)
        pts = []
        steps = max(8, int(abs(a1 - a0) / 4))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            u, v = rx * math.cos(a), ry * math.sin(a)
            pts.append((cx + u * ct - v * st, cy + u * st + v * ct))
        self.thick_line(pts, width, col)

    def ring(self, cx, cy, rx, ry, width, col, rot=0.0, a0=0, a1=360):
        self.arc(cx, cy, rx, ry, a0, a1, width, col, rot)


def lerp_col(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,)


def outlined_ellipse(cv, cx, cy, rx, ry, col, rot=0.0, ow=5):
    cv.ellipse(cx, cy, rx + ow, ry + ow, INK, rot)
    cv.ellipse(cx, cy, rx, ry, col, rot)


def bell(cv, x, y, r=13):
    cv.circle(x, y, r + 3, INK)
    cv.circle(x, y, r, GOLD)
    cv.circle(x - r * 0.35, y - r * 0.35, r * 0.32, C("#ffe9a8"))
    cv.thick_line([(x - r * 0.55, y + r * 0.45), (x + r * 0.55, y + r * 0.45)], 4, GOLD_D)


def pine(cv, x, base_y, h, col=PINE):
    w = h * 0.42
    cv.rect(x - 7, base_y - h * 0.12, 14, h * 0.14, C("#5a3a22"))
    for i, (fy, fw) in enumerate([(0.0, 1.0), (0.30, 0.78), (0.58, 0.55)]):
        yb = base_y - h * fy
        yt = yb - h * 0.48
        cv.poly([(x - w * fw, yb), (x + w * fw, yb), (x, yt)], col if i % 2 == 0 else PINE_D)
        # snow dusting on the tier
        cv.poly([(x - w * fw * 0.55, yb - h * 0.16), (x + w * fw * 0.55, yb - h * 0.16),
                 (x, yt + h * 0.10)], C("#dcebfb", 80))


def gift(cv, cx, cy, w, h, col, rot=0.0, ribbon=GOLD):
    th = math.radians(rot)
    ct, st = math.cos(th), math.sin(th)

    def pt(u, v):
        return (cx + u * ct - v * st, cy + u * st + v * ct)

    corners = [pt(-w / 2, -h / 2), pt(w / 2, -h / 2), pt(w / 2, h / 2), pt(-w / 2, h / 2)]
    big = [pt(-w / 2 - 4, -h / 2 - 4), pt(w / 2 + 4, -h / 2 - 4),
           pt(w / 2 + 4, h / 2 + 4), pt(-w / 2 - 4, h / 2 + 4)]
    cv.poly(big, INK)
    cv.poly(corners, col)
    cv.thick_line([pt(0, -h / 2), pt(0, h / 2)], 9, ribbon)
    cv.thick_line([pt(-w / 2, 0), pt(w / 2, 0)], 9, ribbon)


def draw():
    cv = Canvas(W * SS, H * SS)
    rng = random.Random(20261224)

    # ---- sky -------------------------------------------------------------
    for y in range(0, 700 * SS):
        t = y / (700 * SS)
        cv.hline(0, W * SS - 1, y, lerp_col(SKY_TOP, SKY_BOT, t))
    cv.rect(0, 700, W, H - 700, SKY_BOT)
    # stars
    for _ in range(170):
        x, y = rng.uniform(0, W), rng.uniform(0, 600)
        r = rng.choice([1.6, 2.2, 3.0, 4.2])
        cv.circle(x, y, r, C("#ffffff", rng.choice([120, 180, 255])))
    for _ in range(14):  # sparkle crosses
        x, y = rng.uniform(30, W - 30), rng.uniform(30, 480)
        s = rng.uniform(7, 13)
        cv.thick_line([(x - s, y), (x + s, y)], 3, C("#fff6d8", 200))
        cv.thick_line([(x, y - s), (x, y + s)], 3, C("#fff6d8", 200))

    # moon + glow (top right)
    for r, a in [(176, 12), (148, 18), (122, 26), (100, 34)]:
        cv.circle(862, 148, r, C("#ffeec2", a))
    cv.circle(862, 148, 74, C("#fdf3cf"))
    cv.circle(862, 148, 74, C("#000000", 0))
    for (x, y, r) in [(830, 120, 13), (892, 178, 10), (858, 196, 7), (905, 112, 8)]:
        cv.circle(x, y, r, C("#ecd9a4"))

    # distant hills + tree line
    cv.poly([(0, 640), (180, 585), (380, 630), (560, 580), (760, 625),
             (1024, 575), (1024, 720), (0, 720)], C("#1d3a63"))
    for x, h in [(40, 150), (120, 105), (520, 120), (600, 90), (985, 165)]:
        pine(cv, x, 665, h, C("#16324a"))

    # ---- snow ground ------------------------------------------------------
    ground = [(0, 672), (150, 648), (340, 668), (520, 650), (720, 672),
              (900, 652), (1024, 668), (1024, 1024), (0, 1024)]
    cv.poly(ground, SNOW)
    cv.ellipse(240, 940, 330, 90, C("#dbe9fb"))
    cv.ellipse(830, 880, 300, 80, C("#dbe9fb"))
    cv.ellipse(520, 760, 430, 60, C("#ffffff", 120))

    # big decorated pine, left
    pine(cv, 78, 700, 430)
    light_cols = [RED_L, GOLD, TEAL, PINK, C("#7fd4ff")]
    for i in range(26):
        t = i / 25.0
        y = 320 + t * 350
        spread = 26 + t * 120
        x = 78 + math.sin(t * 9.0) * spread * 0.82
        cv.circle(x, y, 9, C("#ffffff", 70))
        cv.circle(x, y, 5.5, light_cols[i % len(light_cols)])
    cv.poly([(78, 238), (88, 266), (116, 266), (94, 282), (102, 310),
             (78, 294), (54, 310), (62, 282), (40, 266), (68, 266)], GOLD)

    # footprints wandering from the sleigh to the sleeper
    for i in range(7):
        x = 905 - i * 58
        y = 800 + (18 if i % 2 else -6) + i * 10
        cv.ellipse(x, y, 17, 9, SNOW_SH, rot=-18)
        cv.ellipse(x - 8, y + 20, 15, 8, SNOW_SH, rot=-18)

    # ---- the waiting sleigh (right) ---------------------------------------
    # warm lantern glow behind it
    for r, a in [(96, 10), (70, 16), (48, 24)]:
        cv.circle(638, 512, r, C("#ffca6a", a))

    # sack of gifts
    outlined_ellipse(cv, 862, 478, 112, 100, C("#7a2d4d"), rot=8)
    cv.ellipse(862, 430, 70, 55, C("#8f3a5f"), rot=8)
    gift(cv, 800, 392, 78, 66, TEAL, rot=-14)
    gift(cv, 882, 372, 88, 74, RED_L, rot=10)
    gift(cv, 938, 420, 64, 56, GOLD, rot=22, ribbon=RED)
    # candy cane poking out
    cv.arc(770, 420, 26, 26, 180, 360, 15, WHITE)
    cv.thick_line([(744, 420), (744, 492)], 15, WHITE)
    for yy in range(428, 492, 18):
        cv.thick_line([(737, yy), (751, yy + 8)], 7, RED)

    # sleigh body: a plump curved hull
    hull = [(648, 548), (676, 632), (760, 672), (880, 668), (952, 618),
            (972, 512), (930, 540), (812, 562), (712, 552), (664, 528)]
    cv.poly([(x, y + 7) for x, y in hull], INK)
    cv.poly(hull, RED)
    cv.poly([(676, 600), (770, 640), (880, 636), (940, 592), (952, 540),
              (820, 576), (712, 574)], RED_L)
    # gold trim along the top edge + scroll at the front
    cv.thick_line([(664, 532), (760, 556), (880, 548), (958, 512)], 11, GOLD)
    cv.ring(652, 528, 30, 30, 13, GOLD)
    cv.circle(652, 528, 9, GOLD_D)
    # side medallion
    cv.circle(812, 606, 26, GOLD)
    cv.poly([(812, 588), (818, 600), (831, 600), (821, 608), (825, 621),
             (812, 613), (799, 621), (803, 608), (793, 600), (806, 600)], RED_D)
    # seat back
    cv.poly([(918, 540), (972, 512), (978, 452), (940, 436), (916, 478)], RED_D)
    cv.thick_line([(940, 440), (974, 456), (970, 510)], 10, GOLD)

    # runners + struts
    cv.thick_line([(700, 668), (706, 716)], 13, GOLD_D)
    cv.thick_line([(892, 660), (898, 716)], 13, GOLD_D)
    cv.thick_line([(612, 700), (700, 726), (920, 726), (978, 706)], 14, GOLD)
    cv.arc(618, 676, 34, 30, 90, 300, 14, GOLD)  # front curl
    cv.thick_line([(612, 700), (920, 726)], 5, GOLD_D)

    # lantern hanging at the front of the sleigh
    cv.thick_line([(656, 540), (638, 462)], 9, GOLD_D)
    cv.thick_line([(638, 462), (638, 482)], 6, INK)
    outlined_ellipse(cv, 638, 514, 24, 30, C("#ffd98a"))
    cv.circle(638, 514, 12, C("#fff3c4"))
    cv.rect(622, 478, 32, 10, INK)
    cv.rect(624, 540, 28, 9, INK)

    # ---- slack reins: collar -> sagging into the snow -> sleigh -----------
    cv.bezier((352, 640), (470, 800), (646, 600), 10, C("#6e3b1e"))
    cv.bezier((360, 668), (500, 852), (640, 640), 8, C("#8a4f27"))

    # ---- the reindeer, fast asleep (foreground, left/centre) --------------
    cv.ellipse(455, 862, 300, 52, C("#b9cff0"))  # soft shadow in the snow

    # far hind leg kicked up in the air (the funny one)
    cv.thick_line([(618, 700), (700, 592), (742, 512)], 66, INK)
    cv.thick_line([(618, 700), (700, 592), (742, 512)], 54, BROWN)
    cv.thick_line([(716, 556), (742, 512)], 50, CREAM)
    outlined_ellipse(cv, 752, 492, 34, 24, C("#4a2c1c"), rot=-38)
    # sleepy twitch marks by the raised hoof
    cv.arc(796, 452, 30, 30, -70, 40, 7, C("#9fc6ee"))
    cv.arc(812, 446, 48, 48, -70, 40, 7, C("#9fc6ee", 170))

    # tail
    outlined_ellipse(cv, 706, 648, 44, 30, CREAM, rot=-30)

    # body, rolled onto its side
    outlined_ellipse(cv, 452, 722, 268, 148, BROWN, rot=-7, ow=6)
    cv.ellipse(470, 768, 196, 96, CREAM, rot=-7)          # pale belly up
    cv.ellipse(452, 668, 220, 78, BROWN_L, rot=-7)       # back highlight
    cv.ellipse(452, 722, 268, 148, C("#000000", 0), rot=-7)

    # folded legs resting on the snow
    cv.thick_line([(330, 812), (470, 852), (580, 838)], 56, INK)
    cv.thick_line([(330, 812), (470, 852), (580, 838)], 44, BROWN_D)
    outlined_ellipse(cv, 606, 834, 36, 22, C("#4a2c1c"), rot=-6)
    # front leg draped lazily over the belly
    cv.thick_line([(352, 742), (452, 806), (548, 796)], 58, INK)
    cv.thick_line([(352, 742), (452, 806), (548, 796)], 46, BROWN)
    cv.thick_line([(506, 802), (548, 796)], 42, CREAM)
    outlined_ellipse(cv, 578, 792, 34, 22, C("#4a2c1c"), rot=8)

    # ---- harness, half on --------------------------------------------------
    # chest strap: still on, diagonal across the body, bells and all
    cv.thick_line([(318, 612), (398, 742), (452, 848)], 40, INK)
    cv.thick_line([(318, 612), (398, 742), (452, 848)], 30, RED)
    for (x, y) in [(336, 660), (368, 726), (402, 792)]:
        bell(cv, x, y, 15)
    # collar around the neck: still on
    cv.ring(300, 650, 92, 104, 34, INK, rot=18, a0=-70, a1=215)
    cv.ring(300, 650, 92, 104, 24, RED, rot=18, a0=-70, a1=215)
    for a in (30, 75, 120, 165):
        th = math.radians(18)
        u, v = 92 * math.cos(math.radians(a)), 104 * math.sin(math.radians(a))
        bell(cv, 300 + u * math.cos(th) - v * math.sin(th),
             650 + u * math.sin(th) + v * math.cos(th), 14)
    # second strap slipped right down around the belly, sagging loose
    cv.ring(548, 756, 150, 104, 30, INK, rot=-7, a0=-15, a1=200)
    cv.ring(548, 756, 150, 104, 20, RED_D, rot=-7, a0=-15, a1=200)
    bell(cv, 612, 852, 14)
    bell(cv, 486, 862, 13)
    # third strap given up entirely: a loop lying in the snow, buckle open
    cv.ring(300, 922, 168, 40, 26, INK)
    cv.ring(300, 922, 168, 40, 17, RED)
    cv.rect(430, 902, 44, 34, GOLD)
    cv.rect(440, 911, 24, 16, SNOW)
    bell(cv, 168, 936, 14)
    bell(cv, 262, 958, 13)
    cv.thick_line([(452, 918), (560, 946), (648, 918)], 15, RED_D)  # strap tail
    bell(cv, 660, 914, 13)

    # ---- head, resting on the snow -----------------------------------------
    # far antler (behind)
    cv.thick_line([(322, 548), (372, 452), (402, 372)], 20, C("#8a5a34"))
    cv.thick_line([(372, 452), (430, 424)], 15, C("#8a5a34"))
    cv.thick_line([(390, 410), (448, 398)], 13, C("#8a5a34"))
    # ear flopped back
    outlined_ellipse(cv, 348, 578, 52, 26, BROWN_D, rot=38)
    cv.ellipse(348, 578, 32, 14, PINK, rot=38)

    outlined_ellipse(cv, 238, 648, 128, 106, BROWN, rot=16, ow=6)
    cv.ellipse(238, 612, 104, 70, BROWN_L, rot=16)
    # muzzle
    outlined_ellipse(cv, 138, 706, 78, 56, TAN, rot=14)
    cv.ellipse(128, 724, 52, 34, CREAM, rot=14)
    # the famous nose, glowing softly
    for r, a in [(58, 40), (42, 60)]:
        cv.circle(76, 682, r, C("#ff5a5a", a))
    cv.circle(76, 682, 31, INK)
    cv.circle(76, 682, 27, C("#e0232e"))
    cv.circle(66, 672, 9, C("#ffb3b3"))
    # contented smile + closed eye + rosy cheek
    cv.arc(150, 716, 34, 26, 15, 130, 8, INK)
    cv.arc(252, 632, 30, 22, 15, 165, 10, INK)       # shut eye, curved down
    cv.thick_line([(286, 648), (300, 640)], 7, INK)  # lash flick
    cv.arc(250, 592, 34, 20, 200, 330, 8, BROWN_D)   # sleepy brow
    cv.ellipse(206, 688, 30, 19, C("#f2a0a0", 150), rot=10)

    # near antler, with Santa's hat slipped over it
    cv.thick_line([(268, 556), (238, 446), (232, 348)], 22, C("#a06a3c"))
    cv.thick_line([(244, 470), (184, 438)], 16, C("#a06a3c"))
    cv.thick_line([(236, 402), (176, 388)], 14, C("#a06a3c"))
    cv.thick_line([(240, 446), (296, 414)], 15, C("#a06a3c"))
    # hat flopped over the antler tip
    cv.poly([(196, 372), (272, 344), (300, 404), (238, 440), (196, 420)], INK)
    cv.poly([(202, 374), (268, 350), (292, 400), (238, 432), (204, 414)], RED)
    cv.thick_line([(204, 414), (238, 432), (292, 400)], 22, WHITE)
    cv.circle(196, 368, 20, WHITE)
    cv.circle(196, 368, 20, C("#000000", 0))

    # a pillow of snow under the cheek, and a sprig of holly by the ear
    cv.ellipse(196, 786, 96, 20, C("#dbe9fb", 160))
    for (x, y, rot) in [(352, 540, -30), (368, 556, 25)]:
        cv.ellipse(x, y, 24, 11, GREEN, rot=rot)
    for (x, y) in [(356, 552), (370, 544), (364, 562)]:
        cv.circle(x, y, 8, C("#d92b3a"))

    cv.bezier((372, 726), (520, 898), (688, 668), 9, C("#6e3b1e"))
    bell(cv, 520, 862, 12)

    # ---- floating sleep symbols, growing as they rise ----------------------
    def zzz(cx, cy, s, col):
        pts = [(cx - s / 2, cy - s / 2), (cx + s / 2, cy - s / 2),
               (cx - s / 2, cy + s / 2), (cx + s / 2, cy + s / 2)]
        cv.thick_line(pts, s * 0.30, INK)
        cv.thick_line(pts, s * 0.19, col)

    zzz(372, 486, 44, C("#bfe0ff"))
    zzz(478, 392, 64, C("#d8ecff"))
    zzz(606, 272, 92, WHITE)

    # falling snow in front
    for _ in range(130):
        x, y = rng.uniform(0, W), rng.uniform(0, H)
        cv.circle(x, y, rng.choice([2.5, 3.5, 5.0]), C("#ffffff", rng.choice([90, 140, 200])))

    # gentle vignette
    for i in range(30):
        a = int(42 * (1 - i / 30.0))
        col = C("#060f2c", a)
        cv.rect(0, i * 2, W, 2, col)
        cv.rect(0, H - i * 2 - 2, W, 2, col)
        cv.rect(i * 2, 0, 2, H, col)
        cv.rect(W - i * 2 - 2, 0, 2, H, col)

    return cv


def downsample(cv):
    """Box-downsample the supersampled buffer to W x H RGB bytes."""
    sw = W * SS
    out = bytearray(W * H * 3)
    src = cv.buf
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 3
            for ch in range(3):
                total = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * sw + x * SS) * 3 + ch
                    for dx in range(SS):
                        total += src[base + dx * 3]
                out[i + ch] = total // (SS * SS)
    return bytes(out)


def write_png(path, rgb):
    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    rgb = downsample(draw())
    write_png(os.path.join(out_dir, "entry.png"), rgb)


if __name__ == "__main__":
    main()
