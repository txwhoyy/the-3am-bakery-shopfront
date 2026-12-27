#!/usr/bin/env python3
"""THE 3AM BAKERY No.486 - a croissant-roof oven shopfront, drawn in code.

Pure standard library: a small raster canvas (rendered at 2x and box-averaged
down for anti-aliasing), a hand-drawn stroke font, and a PNG encoder built on
zlib + struct. Writes entry.png (600x800) to $MAKEFUN_OUTPUT_DIR, else /output.
"""
import math
import os
import struct
import zlib

W, H = 600, 800
SS = 2  # supersampling factor


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w * SS, h * SS
        self.px = bytearray(self.w * self.h * 3)

    def _row(self, y, x0, x1, color):
        y = int(y)
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(x0))
        x1 = min(self.w, int(x1))
        if x1 <= x0:
            return
        off = (y * self.w + x0) * 3
        self.px[off:off + (x1 - x0) * 3] = bytes(color) * (x1 - x0)

    def rect(self, x, y, w, h, color):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._row(yy, x * SS, (x + w) * SS, color)

    def vgrad(self, x, y, w, h, top, bottom):
        steps = max(1, int(h * SS))
        for i in range(steps):
            self._row(y * SS + i, x * SS, (x + w) * SS,
                      mix(top, bottom, i / steps))

    def ellipse(self, cx, cy, rx, ry, color):
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            t = ((yy / SS) - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._row(yy, (cx - dx) * SS, (cx + dx) * SS, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def blend_ellipse(self, cx, cy, rx, ry, color, alpha):
        """Alpha-blended ellipse, for glows and soft shadows."""
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            if yy < 0 or yy >= self.h:
                continue
            t = ((yy / SS) - cy) / ry
            if abs(t) >= 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            x0 = max(0, int((cx - dx) * SS))
            x1 = min(self.w, int((cx + dx) * SS))
            base = yy * self.w * 3
            for xx in range(x0, x1):
                o = base + xx * 3
                for i in range(3):
                    self.px[o + i] = int(self.px[o + i] * (1 - alpha)
                                         + color[i] * alpha)

    def polygon(self, pts, color):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            y = yy / SS
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    nodes.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._row(yy, nodes[i] * SS, nodes[i + 1] * SS, color)

    def line(self, x1, y1, x2, y2, width, color):
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist * SS))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                        width / 2, color)

    def polyline(self, pts, width, color):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color)

    def rounded(self, x, y, w, h, r, color):
        self.rect(x + r, y, w - 2 * r, h, color)
        self.rect(x, y + r, w, h - 2 * r, color)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.circle(cx, cy, r, color)

    def arch(self, x, y, w, h, color):
        """Rectangle with a semicircular top (an oven mouth / arched door)."""
        r = w / 2
        self.ellipse(x + r, y + r, r, r, color)
        self.rect(x, y + r, w, h - r, color)

    def downscale_png(self):
        raw = bytearray()
        stride = self.w * 3
        for y in range(H):
            raw.append(0)
            r0 = (2 * y) * stride
            r1 = r0 + stride
            for x in range(W):
                o = x * 6
                for i in range(3):
                    raw.append((self.px[r0 + o + i] + self.px[r0 + o + 3 + i]
                                + self.px[r1 + o + i]
                                + self.px[r1 + o + 3 + i]) // 4)

        def chunk(kind, data):
            c = struct.pack(">I", len(data)) + kind + data
            return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


# --- stroke font: glyphs as polylines in a 0.62 x 1.0 box -------------------
def _arc(cx, cy, rx, ry, a0, a1, n=14):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
            for i in range(n + 1)]


GLYPHS = {
    "A": [[(0, 1), (0.31, 0), (0.62, 1)], [(0.13, 0.64), (0.49, 0.64)]],
    "B": [[(0.05, 0), (0.05, 1)], [(0.05, 0), (0.36, 0), (0.52, 0.12),
          (0.52, 0.34), (0.36, 0.47), (0.05, 0.47)],
          [(0.05, 0.47), (0.42, 0.47), (0.58, 0.62), (0.58, 0.85),
           (0.42, 1), (0.05, 1)]],
    "C": [_arc(0.34, 0.5, 0.30, 0.5, -55, -305)],
    "D": [[(0.05, 0), (0.05, 1)], [(0.05, 0), (0.32, 0), (0.56, 0.22),
          (0.56, 0.78), (0.32, 1), (0.05, 1)]],
    "E": [[(0.55, 0), (0.05, 0), (0.05, 1), (0.55, 1)],
          [(0.05, 0.5), (0.45, 0.5)]],
    "F": [[(0.55, 0), (0.05, 0), (0.05, 1)], [(0.05, 0.5), (0.45, 0.5)]],
    "G": [_arc(0.34, 0.5, 0.30, 0.5, -50, -320),
          [(0.62, 0.55), (0.38, 0.55)], [(0.62, 0.55), (0.62, 0.92)]],
    "H": [[(0.05, 0), (0.05, 1)], [(0.57, 0), (0.57, 1)],
          [(0.05, 0.5), (0.57, 0.5)]],
    "I": [[(0.31, 0), (0.31, 1)], [(0.08, 0), (0.54, 0)],
          [(0.08, 1), (0.54, 1)]],
    "K": [[(0.05, 0), (0.05, 1)], [(0.55, 0), (0.08, 0.52)],
          [(0.22, 0.38), (0.57, 1)]],
    "L": [[(0.05, 0), (0.05, 1), (0.55, 1)]],
    "M": [[(0, 1), (0, 0), (0.31, 0.55), (0.62, 0), (0.62, 1)]],
    "N": [[(0.03, 1), (0.03, 0), (0.59, 1), (0.59, 0)]],
    "O": [_arc(0.31, 0.5, 0.30, 0.5, 0, 360, 20)],
    "P": [[(0.05, 1), (0.05, 0), (0.40, 0), (0.57, 0.16), (0.57, 0.38),
           (0.40, 0.52), (0.05, 0.52)]],
    "R": [[(0.05, 1), (0.05, 0), (0.40, 0), (0.57, 0.16), (0.57, 0.38),
           (0.40, 0.52), (0.05, 0.52)], [(0.30, 0.52), (0.58, 1)]],
    "S": [[(0.55, 0.14), (0.38, 0.0), (0.16, 0.03), (0.06, 0.20),
           (0.14, 0.40), (0.46, 0.55), (0.56, 0.74), (0.44, 0.97),
           (0.18, 1.0), (0.04, 0.86)]],
    "T": [[(0, 0), (0.62, 0)], [(0.31, 0), (0.31, 1)]],
    "U": [[(0.04, 0), (0.04, 0.72)] + _arc(0.31, 0.72, 0.27, 0.28, 180, 0)
          + [(0.58, 0)]],
    "Y": [[(0, 0), (0.31, 0.45), (0.62, 0)], [(0.31, 0.45), (0.31, 1)]],
    "2": [[(0.08, 0.18), (0.24, 0.02), (0.46, 0.05), (0.55, 0.24),
           (0.42, 0.48), (0.06, 0.98), (0.58, 0.98)]],
    "3": [[(0.08, 0.10), (0.34, 0.0), (0.52, 0.16), (0.40, 0.42),
           (0.20, 0.48)], [(0.20, 0.48), (0.42, 0.52), (0.55, 0.74),
           (0.42, 0.97), (0.14, 1.0), (0.05, 0.88)]],
    "4": [[(0.42, 1), (0.42, 0), (0.02, 0.68), (0.60, 0.68)]],
    "5": [[(0.54, 0), (0.10, 0), (0.08, 0.42), (0.38, 0.38),
           (0.56, 0.56), (0.52, 0.84), (0.30, 1.0), (0.06, 0.90)]],
    "6": [_arc(0.32, 0.68, 0.27, 0.32, 0, 360, 18),
          [(0.52, 0.10), (0.30, 0.02), (0.10, 0.30), (0.06, 0.62)]],
    "8": [_arc(0.31, 0.26, 0.22, 0.26, 0, 360, 16),
          _arc(0.31, 0.72, 0.27, 0.28, 0, 360, 18)],
    "$": [[(0.54, 0.14), (0.38, 0.02), (0.16, 0.06), (0.07, 0.22),
           (0.15, 0.40), (0.46, 0.55), (0.55, 0.74), (0.43, 0.96),
           (0.18, 0.98), (0.05, 0.86)], [(0.31, -0.06), (0.31, 1.06)]],
    ".": [[(0.28, 0.97), (0.34, 0.97)]],
    "-": [[(0.08, 0.5), (0.54, 0.5)]],
    "!": [[(0.31, 0), (0.31, 0.72)], [(0.28, 0.97), (0.34, 0.97)]],
    " ": [],
}


def text(cv, s, cx, y, size, color, weight=None, align="center"):
    """Draw s with its top at y; size is cap height in design pixels."""
    adv = size * 0.78
    width = adv * len(s) - size * 0.16
    x = cx - width / 2 if align == "center" else cx
    w = weight or max(2.0, size * 0.13)
    for ch in s.upper():
        for stroke in GLYPHS.get(ch, []):
            pts = [(x + gx * size, y + gy * size) for gx, gy in stroke]
            if len(pts) == 1:
                cv.circle(pts[0][0], pts[0][1], w / 2, color)
            else:
                cv.polyline(pts, w, color)
        x += adv
    return width


# --- palette -----------------------------------------------------------------
NAVY = (16, 22, 52)
DUSK = (74, 44, 86)
CREAM = (250, 231, 190)
WALL = (244, 214, 158)
WALL_SHADE = (224, 182, 120)
TEAL = (14, 74, 70)
TEAL_DARK = (9, 52, 50)
GOLD = (238, 172, 66)
CRUST = (196, 116, 40)
CRUST_DARK = (122, 64, 24)
CRUMB = (252, 222, 160)
RED = (196, 58, 48)
BROWN = (84, 48, 26)
INK = (38, 26, 20)


def loaf(cv, cx, cy, rx, ry, tone=CRUST):
    cv.ellipse(cx, cy + 2, rx, ry, CRUST_DARK)
    cv.ellipse(cx, cy, rx, ry, tone)
    cv.ellipse(cx - rx * 0.25, cy - ry * 0.35, rx * 0.55, ry * 0.45,
               mix(tone, CRUMB, 0.45))
    for dx in (-0.45, 0.0, 0.45):
        cv.line(cx + dx * rx - 6, cy - ry * 0.45, cx + dx * rx + 6,
                cy - ry * 0.05, 4, CRUMB)


def croissant(cv, cx, cy, scale, flip=1):
    """A little crescent of overlapping segments."""
    for i in range(9):
        t = i / 8
        ang = math.radians(200 - 220 * t) if flip > 0 else \
            math.radians(-20 + 220 * t)
        r = scale * (0.34 - 0.20 * abs(t - 0.5) * 2)
        x = cx + math.cos(ang) * scale * 0.85
        y = cy + math.sin(ang) * scale * 0.55
        cv.circle(x, y, r + 2, CRUST_DARK)
        cv.circle(x, y, r, mix(CRUST, GOLD, 0.35 + 0.4 * (1 - abs(t - .5) * 2)))


def baguette(cv, x, y, length, lean):
    x2, y2 = x + lean, y - length
    cv.line(x, y, x2, y2, 17, CRUST_DARK)
    cv.line(x, y, x2, y2, 13, mix(CRUST, GOLD, 0.45))
    for t in (0.25, 0.5, 0.75):
        bx, by = x + lean * t, y - length * t
        cv.line(bx - 5, by - 3, bx + 5, by + 3, 3.5, CRUMB)


def draw():
    cv = Canvas(W, H)

    # night sky, stars, moon
    cv.vgrad(0, 0, W, 700, NAVY, DUSK)
    seed = 486
    for i in range(90):
        seed = (seed * 1103515245 + 12345) % (2 ** 31)
        sx, sy = seed % W, (seed // 7) % 330
        cv.circle(sx, sy, 1.6 if i % 5 else 2.6, (255, 244, 200))
    cv.circle(78, 72, 30, (252, 238, 190))
    cv.circle(94, 62, 26, mix(NAVY, DUSK, 0.18))

    # chimney behind the roof, with steam curls
    cv.rect(452, 86, 42, 130, (150, 76, 58))
    cv.rect(446, 76, 54, 16, (110, 52, 40))
    for i, (sx, sy, sr) in enumerate(((473, 56, 13), (492, 34, 17),
                                      (518, 16, 20))):
        cv.blend_ellipse(sx, sy, sr, sr * 0.72, (240, 240, 250), 0.5)

    # pavement
    cv.vgrad(0, 688, W, 112, (92, 88, 112), (58, 54, 78))
    cv.rect(0, 688, W, 6, (130, 122, 140))
    for i in range(-2, 8):
        cv.line(300 + i * 52, 694, 300 + i * 118, 800, 3, (44, 42, 62))
    cv.line(0, 732, W, 732, 3, (44, 42, 62))
    cv.line(0, 768, W, 768, 3, (44, 42, 62))
    cv.blend_ellipse(300, 722, 250, 42, (255, 176, 84), 0.30)

    # building body
    cv.rect(88, 252, 424, 440, WALL)
    cv.rect(88, 252, 26, 440, WALL_SHADE)
    cv.rect(486, 252, 26, 440, WALL_SHADE)
    cv.rect(88, 664, 424, 28, (196, 140, 92))
    for yy in range(300, 660, 34):  # faint brick courses
        cv.line(96, yy, 504, yy, 2, mix(WALL, WALL_SHADE, 0.55))

    # THE CROISSANT ROOF: a giant crescent of baked segments
    segs = 15
    for layer, grow, tone in ((0, 7, CRUST_DARK), (1, 0, None)):
        for i in range(segs):
            t = i / (segs - 1)
            ang = math.radians(188 + 164 * t)  # tips curl down at both ends
            cx = 300 + math.cos(ang) * 218
            cy = 262 + math.sin(ang) * 118
            r = 20 + 46 * math.sin(math.pi * t) ** 0.8
            if tone:
                cv.circle(cx, cy, r + grow, tone)
            else:
                base = mix(CRUST, GOLD, 0.25 + 0.55 * math.sin(math.pi * t))
                if i % 2:
                    base = mix(base, CRUST_DARK, 0.22)
                cv.circle(cx, cy, r, base)
                cv.ellipse(cx - r * 0.28, cy - r * 0.38, r * 0.5, r * 0.3,
                           mix(base, CRUMB, 0.55))
    for i in range(1, segs - 1):  # segment grooves
        t = i / (segs - 1)
        ang = math.radians(188 + 164 * t)
        cx = 300 + math.cos(ang) * 218
        cy = 262 + math.sin(ang) * 118
        r = 20 + 46 * math.sin(math.pi * t) ** 0.8
        dx, dy = math.cos(ang), math.sin(ang)
        cv.line(cx + dx * r * 0.15, cy + dy * r * 0.15,
                cx + dx * r * 0.78, cy + dy * r * 0.78, 4, CRUST_DARK)

    # sign board, flanked by little croissants
    cv.rounded(102, 272, 396, 108, 16, TEAL_DARK)
    cv.rounded(110, 280, 380, 92, 12, TEAL)
    croissant(cv, 152, 322, 27)
    croissant(cv, 448, 322, 27, flip=-1)
    text(cv, "THE 3AM", 300, 286, 35, CREAM)
    text(cv, "BAKERY", 300, 328, 35, GOLD)

    # string lights under the sign
    for i in range(13):
        t = i / 12
        x = 108 + 384 * t
        y = 392 + 16 * math.sin(math.pi * t)
        cv.line(x - 16, y - 6, x + 16, y - 6, 2, INK)
        cv.blend_ellipse(x, y + 6, 13, 13, (255, 190, 90), 0.45)
        cv.circle(x, y + 6, 5.5, (255, 214, 120))

    # striped awning over the oven window
    for i in range(8):
        x = 112 + i * 32
        cv.polygon([(x, 416), (x + 32, 416), (x + 38, 452), (x - 6, 452)],
                   RED if i % 2 else CREAM)
        cv.ellipse(x + 16, 452, 16, 9, RED if i % 2 else CREAM)
    cv.rect(106, 408, 268, 10, BROWN)

    # the oven shopfront: arched glowing mouth full of bread
    cv.arch(118, 452, 244, 216, BROWN)
    cv.arch(130, 464, 220, 204, (66, 30, 16))
    # fire glow at the back of the oven, over a dark oven floor
    for r, tone in ((96, (150, 62, 20)), (74, (214, 104, 28)),
                    (52, (248, 156, 48)), (32, (255, 204, 96))):
        cv.ellipse(240, 588, r, r * 0.8, tone)
    cv.rect(140, 640, 200, 28, (52, 26, 14))
    # shelves of loaves
    for shelf_y in (548, 606):
        cv.rect(146, shelf_y, 188, 8, (96, 58, 30))
    loaf(cv, 182, 532, 34, 17)
    loaf(cv, 248, 530, 38, 19, mix(CRUST, GOLD, 0.3))
    loaf(cv, 312, 533, 30, 15)
    croissant(cv, 186, 592, 30)
    loaf(cv, 252, 590, 36, 18)
    croissant(cv, 314, 592, 28, flip=-1)
    # hanging lamps in the arch
    for lx in (178, 302):
        cv.line(lx, 478, lx, 500, 3, INK)
        cv.blend_ellipse(lx, 510, 20, 20, (255, 196, 96), 0.5)
        cv.circle(lx, 508, 8, (255, 224, 140))
    # neon strip at the foot of the window
    cv.rounded(150, 620, 180, 34, 10, TEAL_DARK)
    text(cv, "OPEN ALL NIGHT", 240, 627, 19, (255, 214, 120))

    # door with the number plaque above it
    cv.rounded(392, 404, 92, 46, 12, GOLD)
    cv.rounded(398, 410, 80, 34, 9, CREAM)
    text(cv, "486", 438, 413, 30, TEAL_DARK)
    cv.arch(386, 456, 104, 236, TEAL_DARK)
    cv.arch(394, 464, 88, 228, TEAL)
    cv.arch(406, 480, 64, 104, (255, 196, 110))       # lit glass
    cv.arch(412, 486, 52, 92, (255, 222, 150))
    croissant(cv, 438, 528, 24)
    cv.rect(406, 598, 64, 76, TEAL_DARK)              # lower panel
    cv.rect(414, 606, 48, 60, TEAL)
    cv.circle(476, 592, 6, GOLD)                      # knob
    cv.rect(380, 688, 116, 10, (150, 140, 150))       # step

    # A-frame price board on the pavement
    cv.polygon([(52, 656), (196, 656), (210, 786), (38, 786)], BROWN)
    cv.polygon([(62, 666), (186, 666), (198, 776), (50, 776)], TEAL_DARK)
    text(cv, "CROISSANT", 124, 672, 19, CREAM)
    text(cv, "$2", 124, 694, 28, GOLD)
    text(cv, "SOURDOUGH", 124, 726, 19, CREAM)
    text(cv, "$5", 124, 748, 22, GOLD)

    # crate of baguettes + flour sack on the right
    baguette(cv, 516, 712, 86, -16)
    baguette(cv, 538, 714, 96, 2)
    baguette(cv, 556, 712, 82, 18)
    cv.polygon([(486, 706), (574, 706), (564, 766), (496, 766)],
               (150, 100, 58))
    for yy in (724, 744):
        cv.line(492, yy, 568, yy, 4, (110, 70, 38))
    cv.ellipse(452, 742, 30, 26, (238, 226, 198))
    cv.ellipse(452, 718, 20, 10, (222, 206, 172))
    text(cv, "FLOUR", 452, 736, 13, BROWN)

    # wheat bundles tied to the facade pillars, clear of board and crate
    for px in (100, 500):
        for k in range(-1, 2):
            top_x, top_y = px + k * 10, 566 - abs(k) * 6
            cv.line(px, 640, top_x, top_y + 26, 3, (176, 140, 62))
            for j in range(4):
                gy = top_y + j * 10
                cv.ellipse(top_x - 6, gy, 7, 4, GOLD)
                cv.ellipse(top_x + 6, gy, 7, 4, mix(GOLD, CRUST, 0.4))
        cv.rect(px - 11, 632, 22, 9, RED)

    return cv


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    data = draw().downscale_png()
    with open(os.path.join(out_dir, "entry.png"), "wb") as f:
        f.write(data)


if __name__ == "__main__":
    main()
