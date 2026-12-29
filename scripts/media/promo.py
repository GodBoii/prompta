"""Render the silent 27-second Prompta spot on macOS with Pillow, NumPy and FFmpeg.
Run python scripts/media/promo.py [output.mp4] or --preview for a contact sheet.
"""

from functools import lru_cache
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

BASE = Path(__file__).resolve().parent
W, H = 1920, 1080
GOLD = '#ffcb28'
WHITE = '#fffaf0'
BLACK = '#191813'
ICON = Image.open(BASE.parents[1] / 'apps/desktop/assets/images/icon.png').convert('RGBA')


def smooth(t):
    t = min(1, max(0, t))
    return t * t * t * (10 + t * (-15 + 6 * t))


def mix(x, y, r):
    return x + (y - x) * r


@lru_cache(120)
def font(size, weight):
    return ImageFont.truetype('/System/Library/Fonts/HelveticaNeue.ttc', size, index=weight)


def text(im, x, y, s, size, col=WHITE, weight=1):
    f = font(size, weight)
    a, b, c, d = f.getbbox(s)
    ImageDraw.Draw(im).text((round(x - (c + a) / 2), round(y - (d + b) / 2)), s, col, font=f)


def center(im, item, x, y, scale=1, angle=0):
    if scale < 0.005:
        return
    if scale != 1:
        item = item.resize(
            (max(1, round(item.width * scale)), max(1, round(item.height * scale))), Image.Resampling.BICUBIC
        )
    if angle:
        item = item.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    im.paste(item, (round(x - item.width / 2), round(y - item.height / 2)), item)


def fade(layer, amt):
    if amt >= 1:
        return layer
    layer = layer.copy()
    layer.putalpha(layer.getchannel('A').point(lambda i: int(i * max(0, amt))))
    return layer


def gradient(w, h, cols):
    stops = np.linspace(0, h - 1, len(cols))
    arr = np.array([np.interp(np.arange(h), stops, chan) for chan in zip(*cols)]).T.astype('uint8')
    return Image.fromarray(arr[:, None, :]).resize((w, h))


def panel(w, h, r, cols, edge=None, line=2):
    shape = Image.new('L', (w, h))
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w - 1, h - 1), r, 255)
    p = gradient(w, h, cols)
    p.putalpha(shape)
    if edge:
        ImageDraw.Draw(p).rounded_rectangle((0, 0, w - 1, h - 1), r, outline=edge, width=line)
    return p


def shadow(item, rad=24, strength=0.65, dy=25):
    pad = rad * 3 + dy
    a = Image.new('L', (item.width + 2 * pad, item.height + 2 * pad))
    a.paste(item.getchannel('A'), (pad, pad + dy))
    layer = Image.new('RGBA', a.size)
    layer.putalpha(a.filter(ImageFilter.GaussianBlur(rad)).point(lambda i: i * strength))
    layer.alpha_composite(item, (pad, pad))
    return layer


@lru_cache(3)
def backdrop():
    yy, xx = np.mgrid[-1:1:1080j, -1:1:1920j].astype(np.float32)
    halo = np.exp(-2.2 * (xx * xx + (0.75 * yy - 0.20) ** 2))
    floor = np.exp(-2 * xx**2 - 16 * (yy - 0.72) ** 2)
    a = [9, 9, 10] + halo[..., None] * [25, 23, 20] + floor[..., None] * [22, 14, 2]
    noise = np.random.default_rng(42).normal(0, 1.35, xx.shape)
    return Image.fromarray(np.clip(a + noise[..., None], 0, 255).astype('uint8'))


FPS = 60
MODEL_DURATION = 5
CTA_DURATION = 4
SECONDS = 18 + MODEL_DURATION + CTA_DURATION
REQUEST = ('ugh all these reviews and people keep leaving', 'why though? what do we fix first')
METHODS = ('Step-back', 'System', 'Role', 'Contextual', 'Rephrase')
HEADLINES = (
    ('Not sure how to phrase', 'your AI prompt?', 126),
    ('Just tell Prompta', 'what’s on your mind', 122),
    ('One rough idea', 'Up to 5 ready-to-use prompts', 100),
    ('Prompta automatically chooses', 'from 90 research-based techniques', 92),
)


@lru_cache(None)
def headline(i):
    first, second, sz = HEADLINES[i]
    p = Image.new('RGBA', (W, 340))
    text(p, 960, 93, first, sz)
    text(p, 960, sz + 117, second, sz, GOLD)
    return p


def line_header(im, i, t, start, end):
    k = smooth((t - start) / 0.40)
    v = smooth((t - end + 0.4) / 0.40)
    if k > 0 and v < 1:
        center(im, fade(headline(i), k * (1 - v)), 960, (300 if i < 2 else 215) + 28 * (1 - k - v))


@lru_cache(1)
def field():
    return shadow(panel(1580, 334, 62, [(52, 51, 49), (28, 28, 28)], '#827453', 3))


@lru_cache(1)
def typed():
    layer = Image.new('RGBA', (1580, 334))
    d = ImageDraw.Draw(layer)
    f = font(62, 0)
    stops = []
    for row, line in enumerate(REQUEST):
        y = 117 + row * 97
        d.text((76, y), line, WHITE, font=f, anchor='lm')
        stops.append([76 + round(f.getlength(line[:n])) for n in range(len(line) + 1)])
    return layer, stops


def idea(im, t):
    # The same input field stays on screen as the question becomes a real request.
    x, y = 960, 703
    layer = field()
    center(im, layer, x, y)
    # A quiet highlight outlines the field before it becomes the first card.
    strength = smooth((t - 7.15) / 1.05)
    if strength:
        rim = Image.new('RGBA', (1580, 334))
        ImageDraw.Draw(rim).rounded_rectangle((0, 0, 1579, 333), 62, outline=GOLD, width=3)
        center(im, fade(rim, strength), x, y)
    ink, stops = typed()
    cursor = Image.new('RGBA', ink.size)
    row = int(t >= 5.34)
    if row:
        progress = np.interp(t, [5.34, 5.73, 5.92, 6.52], [0, 0.32, 0.32, 1])
    else:
        progress = np.interp(t, [3.46, 3.65, 3.8, 4.44, 4.53, 5.18], [0, 0.09, 0.09, 0.46, 0.46, 1])
    count = round(len(REQUEST[row]) * min(1, max(0, progress)))
    pos = stops[row][count]
    if row:
        cursor.paste(ink.crop((0, 0, 1580, 167)), (0, 0))
    cursor.paste(ink.crop((0, 167 * row, pos, 167 * (row + 1))), (0, 167 * row))
    power = 0.5 + 0.5 * np.cos(2 * np.pi * t / 1.05) if t < 3.46 or t >= 6.52 else 1
    cy = 117 + 97 * row
    ImageDraw.Draw(cursor).rounded_rectangle(
        (pos + 3, cy - 36, pos + 10, cy + 35), 4, (*[255, 203, 40], int(50 + 205 * power))
    )
    center(im, fade(cursor, 1 - smooth((t - 7.94) / 0.40)), x, y)


@lru_cache(None)
def prompt(i):
    primary = i == 2
    colors = (
        [(255, 232, 133), (255, 202, 36), (245, 171, 4)]
        if primary
        else [(255, 254, 248), (229, 225, 212)]
        if i in (0, 4)
        else [(255, 237, 182), (238, 198, 98)]
    )
    w = 506 if primary else 378
    h = 544 if primary else 462
    p = panel(w, h, 37, colors, '#fff1c0', 3)
    d = ImageDraw.Draw(p)
    text(p, w / 2 + (29 if i == 3 else -26 if i == 1 else 0), 80, METHODS[i], 56 if primary else 44, BLACK)
    d.line((38, 144, w - 38, 144), fill='#a17c2d' if primary else '#bfad82', width=2)
    if primary:
        for j, s in enumerate(
            [
                'As a retention analyst,',
                'use these reviews to',
                'explain why customers',
                'leave and recommend',
                'what to fix first',
            ]
        ):
            text(p, w / 2, 205 + 60 * j, s, 40, BLACK, 10)
    else:
        for j, fraction in enumerate((0.94, 0.76, 0.88, 0.57, 0.97, 0.72)):
            yy = 205 + j * 34
            d.rounded_rectangle(
                (45, yy, 45 + (w - 90) * fraction, yy + 12), 6, fill='#c0bba9' if i in (0, 4) else '#b49041'
            )
    return shadow(p, 19, 0.49, 20)


def results(im, t):
    # The request contracts into the first sheet before all five spread out.
    k = smooth((t - 8.20) / 0.90)
    if k < 1:
        w = round(mix(1580, 506, k))
        h = round(mix(334, 544, k))
        a = np.array([[52, 51, 49], [40, 39, 39], [28, 28, 28]])
        b = np.array([[255, 232, 133], [255, 202, 36], [245, 171, 4]])
        colors = mix(a, b, k).astype('uint8')
        edge = tuple(int(c) for c in mix(np.array([255, 203, 40]), np.array([255, 241, 192]), k))
        center(im, shadow(panel(w, h, round(mix(62, 37, k)), colors, edge, 3)), 960, mix(703, 674, k))
    spread = smooth((t - 8.93) / 1.25)
    for i in [0, 4, 1, 3, 2]:
        a = i - 2
        k = smooth((t - 8.80) / 0.37) if i == 2 else smooth((t - 9.01) / 0.31)
        if k <= 0:
            continue
        x = 960 + a * (370 if abs(a) == 1 else 347) * spread
        y = 674 + spread * (18 * a * a)
        center(im, fade(prompt(i), k), x, y, 1, -a * 6 * spread)


MODEL_START = 15.55
TARGETS = ('ChatGPT', 'Claude', 'Gemini', 'Grok')


@lru_cache(1)
def model_track():
    track = panel(1664, 212, 106, [(59, 57, 51), (32, 31, 29)], '#756d59', 3)
    for i, name in enumerate(TARGETS):
        text(track, 220 + 408 * i, 106, name, 70, WHITE, 10)
    return shadow(track, 26, 0.6, 24)


@lru_cache(1)
def model_slider():
    return panel(408, 180, 90, [(255, 231, 127), (255, 198, 30), (250, 180, 4)], '#ffe492', 3)


@lru_cache(2)
def guidance(provider):
    layer = Image.new('RGBA', (W, 150))
    text(layer, 960, 75, provider + ' official guidelines', 83, GOLD)
    return layer


def model_choice(t):
    # The highlighted target and the credited provider change together.
    im = backdrop().copy()
    text(im, 960, 222, 'Choose your model', 132)
    center(im, model_track(), 960, 510)
    k = smooth((t - 1.82) / 1.02)
    x = 348 + round(408 * k)
    # Clip the dark lettering to the moving highlight so the labels stay legible.
    slider = model_slider().copy()
    mask = slider.getchannel('A')
    for i, name in enumerate(TARGETS[:2]):
        text(slider, 204 + 348 + 408 * i - x, 90, name, 70, BLACK, 10)
    slider.putalpha(mask)
    center(im, slider, x, 510)
    text(im, 960, 771, 'Prompta writes your prompt using', 73, WHITE, 10)
    if t < 2.33:
        center(im, fade(guidance('OpenAI’s'), 1 - smooth((t - 1.93) / 0.4)), 960, 874)
    else:
        center(im, fade(guidance('Anthropic’s'), smooth((t - 2.33) / 0.4)), 960, 874)
    strength = smooth(t / 0.46) * (1 - smooth((t - MODEL_DURATION + 0.46) / 0.46))
    return Image.blend(backdrop(), im, strength) if strength < 1 else im


@lru_cache(1)
def checkmark():
    p = Image.new('RGBA', (360, 360))
    d = ImageDraw.Draw(p)
    d.ellipse((6, 6, 354, 354), BLACK, outline=GOLD, width=14)
    d.line([(96, 180), (154, 239), (267, 116)], GOLD, 30, joint='curve')
    return shadow(p.resize((112, 112), Image.Resampling.LANCZOS), 8, 0.35, 6)


def call_to_action(t):
    im = backdrop().copy()
    selected = smooth((t - 0.65) / 1.08)
    confirmed = smooth((t - 1.42) / 0.46)
    text(im, 960, 145, 'Pick the prompt that fits your task', 98)
    payoff = Image.new('RGBA', (W, 175))
    text(payoff, 960, 87, 'Get better results', 122, GOLD)
    center(im, fade(payoff, smooth((t - 1.12) / 0.65)), 960, 290 + 16 * (1 - selected))
    behind = im.copy()
    for i in [0, 4, 1, 3]:
        a = i - 2
        x = 960 + a * (370 if abs(a) == 1 else 347)
        y = 694 + 18 * a * a + 24 * selected
        center(behind, prompt(i), x, y, 1, -a * 6)
    im = Image.blend(behind, im, 0.76 * selected)
    center(im, prompt(2), 960, 694 - 8 * selected, 1 + 0.10 * selected)
    if confirmed:
        center(im, checkmark(), 1218, 421, confirmed)
    alpha = smooth(t / 0.42) * (1 - smooth((t - CTA_DURATION + 0.48) / 0.48))
    return Image.blend(backdrop(), im, alpha) if alpha < 1 else im


@lru_cache(1)
def closing():
    layer = Image.new('RGBA', (W, H))
    size = 195
    left, _, right, _ = font(size, 1).getbbox('Prompta')
    word_width = right - left
    icon_width, gap = 215, 54
    start = (W - icon_width - gap - word_width) / 2
    icon = ICON.crop(ICON.getchannel('A').getbbox())
    center(layer, icon, start + icon_width / 2, 464, icon_width / icon.width)
    text(layer, start + icon_width + gap + word_width / 2, 472, 'Prompta', size)
    text(layer, 960, 681, 'You think it — we put it into words', 72, GOLD, 10)
    return layer


def frame(t):
    if MODEL_START <= t < MODEL_START + MODEL_DURATION:
        return model_choice(t - MODEL_START)
    if t >= MODEL_START + MODEL_DURATION:
        elapsed = t - MODEL_START - MODEL_DURATION
        if elapsed < CTA_DURATION:
            return call_to_action(elapsed)
        t -= MODEL_DURATION + CTA_DURATION
    im = backdrop().copy()
    if t < 8.20:
        idea(im, t)
    elif t < 15.58:
        results(im, t)
    line_header(im, 0, t, -1, 3.02)
    line_header(im, 1, t, 3.02, 8.34)
    line_header(im, 2, t, 8.34, 11.74)
    line_header(im, 3, t, 11.74, 15.55)
    if 15.02 < t < 15.58:
        im = Image.blend(im, backdrop(), smooth((t - 15.02) / 0.56))
    if t >= 15.55:
        k = smooth((t - 15.55) / 0.50)
        center(im, fade(closing(), k), 960, 540 + 20 * (1 - k))
    return im


if __name__ == '__main__':
    if '--preview' in sys.argv:
        sheet = Image.new('RGB', (1440, 1080))
        for i, t in enumerate([0.33, 5.1, 7.7, 9.3, 10.2, 14.9, 16.3, 18.6, 21.1, 22.1, 23.8, 26.9]):
            sheet.paste(frame(t).resize((480, 270)), (i % 3 * 480, i // 3 * 270))
        sheet.save('/tmp/promopreview.png')
    else:
        out = sys.argv[1] if len(sys.argv) > 1 else BASE.parents[1] / 'docs/assets/demo.mp4'
        cmd = [
            'ffmpeg',
            '-loglevel',
            'error',
            '-y',
            '-f',
            'rawvideo',
            '-pix_fmt',
            'rgb24',
            '-s',
            f'{W}x{H}',
            '-r',
            str(FPS),
            '-i',
            '-',
            '-an',
            '-t',
            str(SECONDS),
            '-c:v',
            'libx264',
            '-preset',
            'fast',
            '-crf',
            '15',
            '-pix_fmt',
            'yuv420p',
            '-movflags',
            '+faststart',
            str(out),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as p:
            for j in range(SECONDS * FPS):
                p.stdin.write(frame(j / FPS).tobytes())
            p.stdin.close()
            if p.wait():
                raise SystemExit(p.returncode)
