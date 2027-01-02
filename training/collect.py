"""Turn folders of piece images into one training file.

Usage: collect.py FOLDER [FONTS], where FOLDER holds any of these:
  lila/    a checkout of lichess-org/lila (only public/piece is needed)
  py/      a checkout of gbtami/pychess-variants (only static/images/pieces)
  cc/<set>/wp.png ...    other sets
  own/<set>/wP.png ...   sets cut out by hand. Where both sides look the same, use the picture twice:
                         the network then says "one of these two", and the app knows which from the game
  stickers/top_hat.png ...   things worn by men, put on every set. The first word says where:
                         top, mid, low, side or any
FONTS is a folder with .ttf and .ttc files: their chess symbols and letters become sets too.
Writes FOLDER/pieces_all.npz and an overview, FOLDER/sheet.png. Look at the overview: a set that
is drawn wrong teaches the network something wrong.

SVG files are drawn with resvg. Qt leaves out some fills, which made the black men of "caliente" white.
"""
import glob
import os
import sys
from concurrent.futures import ProcessPoolExecutor

import cv2
import numpy as np

N = 96
P = "PNBRQKpnbrqk"
WORDS = dict(P="pawn", N="knight", B="bishop", R="rook", Q="queen", K="king")
PYCHESS = ["alfaerie", "atopdown", "forest", "green", "kaneo", "luffy", "santa", "makruk/ada"]
LETTERS = ["Arial Bold", "Georgia Bold", "Courier New Bold", "Comic Sans MS Bold", "Impact", "Chalkduster",
           "Trebuchet MS Bold", "Times New Roman Bold", "Verdana Bold", "Brush Script", "Papyrus", "Rockwell"]


def fit(image):
    """A picture with transparency, made square and N pixels wide."""
    if image is None or image.ndim < 3:
        return None
    if image.shape[2] == 3:
        image = np.dstack([image, np.full(image.shape[:2], 255, np.uint8)])
    h, w = image.shape[:2]
    if h != w:
        m = max(h, w)
        square = np.zeros((m, m, 4), np.uint8)
        square[m - h:, (m - w) // 2:(m - w) // 2 + w] = image
        image = square
    return cv2.resize(image, (N, N), interpolation=cv2.INTER_AREA)


def load(path):
    if path.endswith(".svg"):
        import resvg_py
        try:
            png = bytes(resvg_py.svg_to_bytes(svg_path=path, width=2 * N, dpi=96))
        except Exception as error:  # a damaged file: leave the set out
            print("can't draw", path, error)
            return None
        return fit(cv2.imdecode(np.frombuffer(png, np.uint8), -1))
    return fit(cv2.imread(path, -1))


def one_set(job):
    name, files = job
    out = []
    for choices in files:
        path = next((c for c in choices if os.path.exists(c)), None)
        image = load(path) if path else None
        if image is None:
            return name, None
        out.append(image)
    return name, out


def folders(folder):
    for d in sorted(glob.glob(folder + "/lila/public/piece/*")):
        yield "li/" + os.path.basename(d), [
            [f"{d}/{'w' if s.isupper() else 'b'}{s.upper()}.{end}" for end in ("svg", "webp", "png")] for s in P]
    for short in PYCHESS:
        d = f"{folder}/py/static/images/pieces/{short}"
        if os.path.isdir(d):
            yield "py/" + short.split("/")[-1], [
                [f"{d}/{side}{piece}.{end}" for piece in (s.upper(), s.lower(), WORDS[s.upper()])
                 for end in ("svg", "png")] for s in P for side in ["w" if s.isupper() else "b"]]
    for d in sorted(glob.glob(folder + "/cc/*/")):
        yield "cc/" + d.split("/")[-2], [[f"{d}{'w' if s.isupper() else 'b'}{s.lower()}.png"] for s in P]
    for d in sorted(glob.glob(folder + "/own/*/")):
        yield "own/" + d.split("/")[-2], [[f"{d}{'w' if s.isupper() else 'b'}{s.upper()}.png"] for s in P]


def stickers(folder):
    """Pictures of things that go over men, and where each belongs."""
    files = sorted(glob.glob(folder + "/stickers/*.png"))
    where = [os.path.basename(f).split("_")[0] for f in files]
    return np.array([load(f) for f in files], np.uint8).reshape(-1, N, N, 4), np.array(where, dtype="U8")


def painted(ink, inside, colour, edge):
    """A man from two masks: what is drawn, and everything within its outline."""
    a = np.maximum(ink, inside)[..., None].astype(float) / 255
    mix = ink[..., None].astype(float) / 255
    bgr = np.array(edge, float) * mix + np.array(colour, float) * (1 - mix)
    return cv2.resize(np.dstack([bgr, a * 255]).clip(0, 255).astype(np.uint8), (N, N), interpolation=cv2.INTER_AREA)


def filled(mask):
    out = np.zeros_like(mask)
    lines, _ = cv2.findContours((mask > 90).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    return cv2.drawContours(out, lines, -1, 255, cv2.FILLED)


def from_fonts(folder):
    """Chess symbols, letters, and letters on a disc."""
    from PIL import Image, ImageDraw, ImageFont
    size = 4 * N
    files = {os.path.splitext(os.path.basename(f))[0]: f
             for f in glob.glob(folder + "/**/*.tt[fc]", recursive=True)}

    def glyph(font, text, height):
        picture = Image.new("L", (size, size))
        pen = ImageDraw.Draw(picture)
        x0, y0, x1, y1 = pen.textbbox((0, 0), text, font=font)
        scale = height * size / max(x1 - x0, y1 - y0, 1)
        font = font.font_variant(size=max(8, int(font.size * scale)))
        x0, y0, x1, y1 = pen.textbbox((0, 0), text, font=font)
        pen.text(((size - x0 - x1) / 2, (size - y0 - y1) / 2), text, font=font, fill=255)
        return np.array(picture)

    for name in ("Arial Unicode", "FreeSerif", "NotoSansSymbols2", "JuliaMono", "DejaVuSans", "DejaVuSans-Bold"):
        if name in files:
            font = ImageFont.truetype(files[name], size // 2)
            men = []
            for i, s in enumerate(P):
                hollow = glyph(font, chr(0x2654 + "KQRBNP".index(s.upper())), 0.82 if s.upper() != "P" else 0.68)
                solid = glyph(font, chr(0x265A + "KQRBNP".index(s.upper())), 0.82 if s.upper() != "P" else 0.68)
                men.append(painted(hollow, filled(hollow), (255, 255, 255), (20, 20, 20)) if i < 6
                           else painted(solid, solid, (20, 20, 20), (20, 20, 20)))
            yield "font/" + name.replace(" ", ""), men
    round_edge = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
    yy, xx = np.mgrid[:size, :size] - size / 2
    for j, name in enumerate(n for n in LETTERS if n in files):
        font = ImageFont.truetype(files[name], size // 2)
        men, discs = [], []
        for i, s in enumerate(P):
            letter = glyph(font, s.upper(), 0.66)
            light, dark = (250, 250, 250), (25, 25, 25)
            face, edge = (light, dark) if i < 6 else (dark, light)
            around = cv2.dilate(letter, round_edge)
            men.append(painted(cv2.subtract(around, letter), letter, face, edge))
            small = glyph(font, s.upper(), 0.44)
            disc = ((np.hypot(xx, yy) < 0.42 * size) * 255).astype(np.uint8)
            rim = ((np.abs(np.hypot(xx, yy) - 0.41 * size) < 0.014 * size) * 255).astype(np.uint8)
            discs.append(painted(np.maximum(small, rim), disc, face, edge))
        yield "letter/" + name.replace(" ", ""), men
        if j % 3 == 0:
            yield "disc/" + name.replace(" ", ""), discs


def overview(names, data, path):
    t, rows = 48, []
    for name, men in zip(names, data):
        row = np.zeros((t, t * 12 + 110, 3), np.uint8) + 30
        cv2.putText(row, name[:16], (2, 28), 0, .38, (255, 255, 255), 1)
        for k in range(12):
            c = cv2.resize(men[k], (t, t), interpolation=cv2.INTER_AREA).astype(float)
            a = c[:, :, 3:] / 255
            paper = np.array([82, 149, 115.] if k % 2 else [208, 236, 235.])
            row[:, 110 + k * t:110 + k * t + t] = c[:, :, :3] * a + paper * (1 - a)
        rows.append(row)
    while len(rows) % 3:
        rows.append(rows[0] * 0)
    h = len(rows) // 3
    cv2.imwrite(path, np.hstack([np.vstack(rows[i * h:i * h + h]) for i in range(3)]))


if __name__ == "__main__":
    folder = sys.argv[1]
    names, data = [], []
    with ProcessPoolExecutor(4) as pool:
        for name, men in pool.map(one_set, folders(folder)):
            if men is None:
                print("skip", name)
            else:
                names.append(name), data.append(men)
    for name, men in from_fonts(sys.argv[2]) if len(sys.argv) > 2 else ():
        names.append(name), data.append(men)
    data = np.array(data, np.uint8)
    print(data.shape)
    things, where = stickers(folder)
    np.savez_compressed(folder + "/pieces_all.npz", names=np.array(names), d=data, stickers=things, where=where)
    overview(names, data, folder + "/sheet.png")
