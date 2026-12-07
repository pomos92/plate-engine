"""Draw the app icon (shield: steering wheel / person / road / plus) as clean
vector shapes at any size, and write the Android launcher icons and the PC .ico.

The design follows the small reference image Dustin provided
(assets/icon/app_icon_reference.png, 63x80 px). It is redrawn here so the icon
stays sharp at 512 px and above instead of upscaling a blurry bitmap.

    python tools/make_app_icon.py          # from the repository root
"""
import os
from PIL import Image, ImageDraw

RED = (197, 52, 40, 255)
BLACK = (0, 0, 0, 255)
WHITE = (255, 255, 255, 255)

# Design space (units). Shield spans x 35..580, y 115..780.
X0, X1, Y0 = 35, 580, 115
XS0, XS1 = 293, 307          # vertical white gap
YS0, YS1 = 383, 397          # horizontal white gap
YB, YTIP = 670, 780          # shoulder of the point / tip
BOX = (X0, Y0, X1, YTIP)


def draw_shield(size, height_frac, bg=None, shape="square"):
    """Return an RGBA image `size` px square with the shield centered."""
    ss = 4
    S = size * ss
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if bg is not None:
        if shape == "circle":
            d.ellipse((0, 0, S - 1, S - 1), fill=bg)
        elif shape == "rounded":
            d.rounded_rectangle((0, 0, S - 1, S - 1), radius=S * 0.18, fill=bg)
        else:
            d.rectangle((0, 0, S, S), fill=bg)
    h = BOX[3] - BOX[1]
    w = BOX[2] - BOX[0]
    k = S * height_frac / h
    ox = (S - w * k) / 2 - BOX[0] * k
    oy = (S - h * k) / 2 - BOX[1] * k

    def P(x, y):
        return (ox + x * k, oy + y * k)

    def poly(pts, fill):
        d.polygon([P(*p) for p in pts], fill=fill)

    def line(a, b, width, fill=WHITE):
        d.line([P(*a), P(*b)], fill=fill, width=max(1, round(width * k)))
        r = width * k / 2
        for (x, y) in (P(*a), P(*b)):
            d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def circle(cx, cy, r, fill):
        x, y = P(cx, cy)
        d.ellipse((x - r * k, y - r * k, x + r * k, y + r * k), fill=fill)

    # Quadrants
    poly([(X0, Y0), (XS0, Y0), (XS0, YS0), (X0, YS0)], BLACK)
    poly([(XS1, Y0), (X1, Y0), (X1, YS0), (XS1, YS0)], RED)
    tip_l = YB + (YTIP - YB) * (XS0 - X0) / ((X1 - X0) / 2)
    tip_l = min(tip_l, YTIP)
    poly([(X0, YS1), (XS0, YS1), (XS0, YTIP), (X0, YB)], RED)
    poly([(XS1, YS1), (X1, YS1), (X1, YB), (XS1, YTIP)], BLACK)

    # Steering wheel (top-left)
    cx, cy = 164, 249
    circle(cx, cy, 92, WHITE)
    circle(cx, cy, 70, BLACK)
    # cross bar + lower spoke + hub
    poly([(cx - 72, cy - 14), (cx + 72, cy - 14), (cx + 72, cy + 6),
          (cx + 30, cy + 14), (cx - 30, cy + 14), (cx - 72, cy + 6)], WHITE)
    poly([(cx - 16, cy + 10), (cx + 16, cy + 10), (cx + 20, cy + 74),
          (cx - 20, cy + 74)], WHITE)
    circle(cx, cy + 4, 26, WHITE)
    circle(cx, cy + 4, 11, BLACK)

    # Person outline (top-right)
    px = 443
    circle(px, 205, 46, WHITE)
    circle(px, 205, 28, RED)
    rx, ry, by = 78, 82, 352
    bb = (px - rx, by - ry, px + rx, by + ry)
    sw = round(18 * k)
    d.arc([P(bb[0], bb[1]), P(bb[2], bb[3])], 180, 360, fill=WHITE, width=sw)
    for ex in (px - rx + 9, px + rx - 9):
        line((ex, by), (ex, by + 6), 18)

    # Road (bottom-left)
    line((100, 628), (132, 446), 18)
    line((228, 628), (196, 446), 18)
    for y in (452, 500, 548, 596):
        line((164, y), (164, y + 22), 13)

    # Plus (bottom-right)
    qx, qy, a, t = 443, 530, 66, 18
    poly([(qx - t, qy - a), (qx + t, qy - a), (qx + t, qy + a), (qx - t, qy + a)], WHITE)
    poly([(qx - a, qy - t), (qx + a, qy - t), (qx + a, qy + t), (qx - a, qy + t)], WHITE)

    return img.resize((size, size), Image.LANCZOS)


def main(root="."):
    res = os.path.join(root, "android/sample/src/main/res")
    dens = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}
    for name, f in dens.items():
        out = os.path.join(res, f"mipmap-{name}")
        os.makedirs(out, exist_ok=True)
        # Adaptive foreground: 108dp canvas, launchers show a 72dp circle, so the shield corners must stay inside it.
        draw_shield(round(108 * f), 0.49).save(os.path.join(out, "ic_launcher_foreground.png"))
        # Legacy icons (Android 7 and older)
        draw_shield(round(48 * f), 0.80, WHITE, "rounded").save(os.path.join(out, "ic_launcher.png"))
        draw_shield(round(48 * f), 0.70, WHITE, "circle").save(os.path.join(out, "ic_launcher_round.png"))

    icon_dir = os.path.join(root, "assets/icon")
    os.makedirs(icon_dir, exist_ok=True)
    big = draw_shield(1024, 0.94)
    big.save(os.path.join(icon_dir, "app_icon_1024.png"))
    draw_shield(512, 0.80, WHITE, "rounded").save(os.path.join(icon_dir, "app_icon_store_512.png"))
    # PC: transparent background, multi-size .ico and a png for the Tk window
    big.save(os.path.join(root, "pc/app_icon.ico"),
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    draw_shield(256, 0.94).save(os.path.join(root, "pc/app_icon.png"))


if __name__ == "__main__":
    main(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
