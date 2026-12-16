#!/data/data/com.termux/files/usr/bin/python
"""Generate the Gemini Live app icons with Pillow (no external assets)."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent
S = 2048

# Base canvas
img = Image.new("RGBA", (S, S), (8, 12, 18, 255))

# Soft teal atmosphere
glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
for i in range(36):
    r = S * (0.62 - i * 0.014)
    alpha = 3 + i
    gd.ellipse(
        [S / 2 - r, S * 0.36 - r, S / 2 + r, S * 0.36 + r],
        fill=(20, 70, 92, alpha),
    )
glow = glow.filter(ImageFilter.GaussianBlur(70))
img = Image.alpha_composite(img, glow)

# Speech bubble geometry
left, top, right, bottom = S * 0.16, S * 0.19, S * 0.84, S * 0.69
radius = S * 0.14
bubble_box = [left, top, right, bottom]

# Shadow / outer glow
shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
sd = ImageDraw.Draw(shadow)
sd.rounded_rectangle(
    [left - 16, top - 10, right + 16, bottom + 22],
    radius=radius + 12,
    fill=(0, 0, 0, 110),
)
shadow = shadow.filter(ImageFilter.GaussianBlur(40))
img = Image.alpha_composite(img, shadow)

d = ImageDraw.Draw(img)
# Tail
d.polygon(
    [
        (S * 0.36, bottom - S * 0.015),
        (S * 0.48, bottom - S * 0.015),
        (S * 0.40, bottom + S * 0.095),
    ],
    fill=(17, 29, 42, 255),
)

# Bubble body
d.rounded_rectangle(
    bubble_box,
    radius=radius,
    fill=(17, 29, 42, 255),
    outline=(38, 66, 90, 255),
    width=max(2, S // 340),
)

# Inner top highlight
d.rounded_rectangle(
    [left + S * 0.018, top + S * 0.018, right - S * 0.018, bottom - S * 0.018],
    radius=radius * 0.86,
    outline=(28, 48, 66, 180),
    width=max(1, S // 680),
)

# Waveform bars
heights = [0.075, 0.135, 0.215, 0.305, 0.375, 0.305, 0.215, 0.135, 0.075]
bar_w = S * 0.047
gap = S * 0.024
total = len(heights) * bar_w + (len(heights) - 1) * gap
x = S / 2 - total / 2
cy = (top + bottom) / 2 + S * 0.012

bars = []
for h in heights:
    hh = S * h
    box = [x, cy - hh / 2, x + bar_w, cy + hh / 2]
    bars.append(box)
    x += bar_w + gap

# Green glow behind bars
bar_glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
bd = ImageDraw.Draw(bar_glow)
for box in bars:
    bd.rounded_rectangle(box, radius=bar_w / 2, fill=(47, 191, 113, 200))
bar_glow = bar_glow.filter(ImageFilter.GaussianBlur(36))
img = Image.alpha_composite(img, bar_glow)

d = ImageDraw.Draw(img)
for index, box in enumerate(bars):
    t = index / (len(bars) - 1)
    # emerald at the edges, brighter mint in the middle
    color = (
        int(47 + 34 * (1 - abs(t - 0.5) * 2)),
        int(191 + 40 * (1 - abs(t - 0.5) * 2)),
        int(113 + 30 * (1 - abs(t - 0.5) * 2)),
        255,
    )
    d.rounded_rectangle(box, radius=bar_w / 2, fill=color)

# Blue sparkle (four-point star)
def star(cx, cy, outer, inner, fill):
    points = []
    for i in range(8):
        angle = (i * 3.141592653589793) / 4
        radius = outer if i % 2 == 0 else inner
        points.append((cx + radius * __import__("math").cos(angle), cy + radius * __import__("math").sin(angle)))
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.polygon(points, fill=fill)
    blur = layer.filter(ImageFilter.GaussianBlur(18))
    return layer, blur


sparkle, sparkle_glow = star(S * 0.735, S * 0.255, S * 0.072, S * 0.018, (90, 169, 255, 255))
img = Image.alpha_composite(img, sparkle_glow)
img = Image.alpha_composite(img, sparkle)

small, small_glow = star(S * 0.655, S * 0.205, S * 0.028, S * 0.008, (160, 210, 255, 230))
img = Image.alpha_composite(img, small_glow)
img = Image.alpha_composite(img, small)

# Export
master = img.resize((1024, 1024), Image.LANCZOS)
master.save(OUT / "icon-1024.png", optimize=True)
for size in (512, 192, 180):
    master.resize((size, size), Image.LANCZOS).save(OUT / f"icon-{size}.png", optimize=True)
master.resize((512, 512), Image.LANCZOS).save(OUT / "icon-maskable-512.png", optimize=True)
master.save(
    OUT / "icon.ico",
    format="ICO",
    sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
print("icons written to", OUT)
