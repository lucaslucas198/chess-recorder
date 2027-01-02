"""Train the piece classifier.

Usage: train.py PIECES.npz BOARDS OUT.onnx STEPS [--hold SET,SET] [--plain] [--seed N]
BOARDS is a folder with pictures of empty boards, such as wood and marble.
--hold keeps sets out, to test on pieces the network has never seen.
--plain leaves out the odd looks and the effects, to see what they are worth.
"""
import argparse
import glob
import math
import os
import queue
import subprocess
import sys
import threading
import time

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SIZE = 48
# Nobody can tell these apart by looking: every man is the same disc.
HOPELESS = {"li/disguised"}
COLOURS = """f0d9b5 b58863 ebecd0 739552 dee3e6 8ca2ad ececd7 4d6d92 e8e9b7 7d945d ffffdd 86a666 d9e4e8 7b9db2
f0f1f0 8476ba ccb7ae 706677 e6e6e6 aaaaaa ead9b5 a97a65 b8b8b8 757575 f3f3f4 6a9b41 d18b47 ffce9e c3a082 efe7d3
2b2b2b 4a4a4a 648b4b eeeed2 769656""".split()
LIGHTS = [[.2, 1, 1], [.4, .9, .6], [.9, .7, .3], [.3, .3, .95], [.3, .8, .4]]

ap = argparse.ArgumentParser()
ap.add_argument("pieces"), ap.add_argument("boards"), ap.add_argument("out"), ap.add_argument("steps", type=int)
ap.add_argument("--hold", default=""), ap.add_argument("--plain", action="store_true")
ap.add_argument("--only", default="", help="train on these sets and no others")
ap.add_argument("--more", default="", help="sets to show more often: SET=4,SET=2")
ap.add_argument("--start", default="", help="go on from these weights (OUT.pt of an earlier run)")
ap.add_argument("--skip", type=int, default=0, help="with --start: the steps those weights have already had")
ap.add_argument("--helpers", type=int, default=0, help="processor cores that make squares; the graphics chip only learns")
ap.add_argument("--feed", action="store_true", help=argparse.SUPPRESS)  # this is such a helper
ap.add_argument("--device", default="mps" if torch.backends.mps.is_available() else "cpu")
ap.add_argument("--seed", type=int, default=1), ap.add_argument("--batch", type=int, default=256)
args = ap.parse_args()
torch.manual_seed(args.seed)
dev = args.device
if dev == "cpu":
    torch.set_num_threads(1 if args.feed else 3)


def squares(path):
    """All 64, and again a little off, as when a board isn't found to the pixel."""
    i = cv2.resize(cv2.imread(path), (480, 480), interpolation=cv2.INTER_AREA)
    i = cv2.copyMakeBorder(i, 4, 4, 4, 4, cv2.BORDER_REPLICATE)
    return [cv2.resize(i[4 + 60 * r + dy:64 + 60 * r + dy, 4 + 60 * c + dx:64 + 60 * c + dx], (SIZE, SIZE),
                       interpolation=cv2.INTER_AREA)
            for dx, dy in ((0, 0), (3, -2), (-3, 3)) for r in range(8) for c in range(8)]


z = np.load(args.pieces)
names = [str(n) for n in z["names"]]
held = set(filter(None, args.hold.split(",")))
only = set(filter(None, args.only.split(",")))
assert held <= set(names), held - set(names)
MEN = torch.from_numpy(z["d"]).permute(0, 1, 4, 2, 3).float().to(dev) / 255
MEN = torch.cat([MEN[:, :, :3] * MEN[:, :, 3:], MEN[:, :, 3:]], 2)  # colours times opacity
train = [i for i, n in enumerate(names) if n not in HOPELESS | held and (not only or n in only)]
test = [i for i, n in enumerate(names) if n in held]
for pair in filter(None, args.more.split(",")):
    train += [names.index(pair.split("=")[0])] * (int(pair.split("=")[1]) - 1)
WORN = torch.from_numpy(z["stickers"]).permute(0, 3, 1, 2).float().to(dev) / 255
WORN = torch.cat([WORN[:, :3] * WORN[:, 3:], WORN[:, 3:]], 1)
# where each belongs: across and down (-1 to 1, from and to), and its size
SPOTS = dict(top=(-.2, .2, -.8, -.3, .4, .7), mid=(-.1, .1, -.3, .3, .7, 1), low=(-.15, .15, .1, .6, .45, .75),
             side=(.45, .95, -.4, .6, .18, .36), any=(-.7, .7, -.6, .7, .1, .26))
PLACES = torch.tensor([SPOTS[str(w)] for w in z["where"]], device=dev).reshape(-1, 6)
PAL = torch.tensor([[int(h[i:i + 2], 16) / 255 for i in (4, 2, 0)] for h in COLOURS], device=dev)
WOOD = torch.stack([torch.from_numpy(np.array(squares(f))).permute(0, 3, 1, 2)
                    for f in sorted(glob.glob(args.boards + "/*"))]).float().to(dev) / 255
print(len(train), "sets,", len(test), "held out,", len(WOOD), "boards, on", dev, flush=True,
      file=sys.stderr if args.feed else sys.stdout)

yy, xx = torch.meshgrid(torch.linspace(-1, 1, SIZE), torch.linspace(-1, 1, SIZE), indexing="ij")
yy, xx = yy.to(dev), xx.to(dev)
rr = (xx ** 2 + yy ** 2).sqrt()


def R(n, a, b):
    return torch.rand(n, 1, 1, 1, device=dev) * (b - a) + a


def sometimes(n, chance):
    return (torch.rand(n, 1, 1, 1, device=dev) < chance).float()


def background(n):
    c = PAL[torch.randint(0, len(PAL), (n,), device=dev)]
    c = torch.where(torch.rand(n, 1, device=dev) < .25, torch.rand(n, 3, device=dev) * .8 + .2, c)
    c = torch.where(torch.rand(n, 1, device=dev) < (0 if args.plain else .2), torch.rand(n, 3, device=dev) * .35, c)
    bg = c[:, :, None, None].expand(n, 3, SIZE, SIZE)
    pic = torch.rand(n, 1, 1, 1, device=dev) < .45
    wood = WOOD[torch.randint(0, len(WOOD), (n,), device=dev), torch.randint(0, WOOD.shape[1], (n,), device=dev)]
    bg = torch.where(pic, wood, bg)
    # sometimes another colour or contrast, so that it learns wood and not these woods
    other = ((bg - .5) * R(n, .7, 1.4) + .5 + (torch.rand(n, 3, 1, 1, device=dev) - .5) * .3).clamp(0, 1)
    bg = torch.where(pic & (torch.rand(n, 1, 1, 1, device=dev) < .5), other, bg)
    bg = bg + (xx * R(n, -1, 1) + yy * R(n, -1, 1)) * R(n, 0, .05)
    bg = bg + F.interpolate(torch.randn(n, 1, 6, SIZE, device=dev), size=(SIZE, SIZE)) * R(n, 0, .03) * sometimes(n, .3)
    light = torch.tensor(LIGHTS, device=dev)[torch.randint(0, len(LIGHTS), (n,), device=dev)][:, :, None, None]
    a = R(n, .2, .6) * sometimes(n, .25)
    bg = bg * (1 - a) + light * a
    # move dots, capture rings, corner labels
    bg = bg * (1 - (rr < R(n, .2, .4)).float() * R(n, .1, .35) * sometimes(n, .12))
    bg = bg * (1 - ((rr > R(n, .72, .9)) & (rr < R(n, .95, 1.45))).float() * R(n, .1, .35) * sometimes(n, .07))
    text = F.interpolate((torch.rand(n, 1, 4, 3, device=dev) < .55).float(), size=(8, 6))
    label = torch.zeros(n, 1, SIZE, SIZE, device=dev)
    label[:, :, 2:10, 1:7] = text * sometimes(n, .2)
    label[:, :, 38:46, 40:46] += text * sometimes(n, .2)
    return bg * (1 - label) + PAL[torch.randint(0, len(PAL), (n,), device=dev)][:, :, None, None] * label


def placed(men, odd):
    """The men at their size on the square. `odd` ones are also turned, squeezed, bent or mirrored."""
    n = len(men)
    size, turn = R(n, .94, 1.26), R(n, -.22, .22) * odd
    wide, tall = size * (1 + R(n, -.12, .3) * odd), size * (1 + R(n, -.12, .3) * odd)
    mirror = 1 - 2 * sometimes(n, .3) * odd
    lean = R(n, -.15, .15) * odd
    th = torch.zeros(n, 2, 3, device=dev)
    cos, sin = torch.cos(turn), torch.sin(turn)
    th[:, 0, 0], th[:, 0, 1] = (wide * mirror * cos).flatten(), (-sin + lean).flatten()
    th[:, 1, 0], th[:, 1, 1] = (sin * mirror).flatten(), (tall * cos).flatten()
    th[:, :, 2] = (torch.rand(n, 2, device=dev) - .5) * .14
    grid = F.affine_grid(th, (n, 4, SIZE, SIZE), align_corners=False)
    bend = F.interpolate(torch.randn(n, 2, 5, 5, device=dev), size=(SIZE, SIZE), mode="bilinear", align_corners=True)
    grid = grid + (bend * R(n, 0, .07) * odd).permute(0, 2, 3, 1)
    return F.grid_sample(men, grid, align_corners=False)


def painted(men, white, odd):
    """Other colours, flat shapes, patterns, outlines and glows. White stays the lighter side."""
    n = len(men)
    rgb, a = men[:, :3], men[:, 3:]
    plain = rgb / a.clamp(min=.02)
    tint = torch.rand(n, 3, 1, 1, device=dev)
    lighter = plain * (1 - tint * R(n, 0, .55))  # cream, gold, pink, pale blue ...
    darker = plain + (1 - plain) * tint * R(n, 0, .5)  # red, brown, navy, grey ...
    new = torch.where(sometimes(n, .6).bool(), torch.where(white, lighter, darker), plain)
    flat = torch.where(white, 1 - tint * .4, tint * .45).expand_as(new)
    new = torch.where(sometimes(n, .12).bool(), flat, new)
    rough = F.interpolate(torch.randn(n, 3, 12, 12, device=dev), size=(SIZE, SIZE), mode="bilinear", align_corners=False)
    new = (new + rough * R(n, 0, .12) * sometimes(n, .3) + (xx * R(n, -1, 1) + yy * R(n, -1, 1)) * R(n, 0, .15)).clamp(0, 1)
    new = new * odd + plain * (1 - odd)
    rgb = new * a
    # an outline or a soft glow behind the piece, dark or light
    wide = torch.where(sometimes(n, .5).bool(), F.max_pool2d(a, 3, 1, 1), F.max_pool2d(a, 5, 1, 2))
    soft = F.avg_pool2d(F.avg_pool2d(F.max_pool2d(a, 5, 1, 2), 5, 1, 2), 5, 1, 2)
    kind = sometimes(n, .5)
    under = (wide * kind + soft * (1 - kind) * R(n, .3, .9)) * sometimes(n, .35) * odd
    edge = torch.where(sometimes(n, .5).bool(), torch.rand(n, 3, 1, 1, device=dev) * .3,
                       1 - torch.rand(n, 3, 1, 1, device=dev) * .3)
    rest = under * (1 - a)
    return torch.cat([rgb + edge * rest, a + rest], 1)


def colour(n):
    """Mostly strong colours, as effects have."""
    c = torch.rand(n, 3, 1, 1, device=dev)
    c = (c - c.amin(1, keepdim=True)) / (c.amax(1, keepdim=True) - c.amin(1, keepdim=True) + .01)
    return torch.where(sometimes(n, .3).bool(), torch.rand(n, 3, 1, 1, device=dev), c * R(n, .5, 1))


def spot(n, reach=1.1):
    """How far every pixel is from a random place."""
    return ((xx - R(n, -reach, reach)) ** 2 + (yy - R(n, -reach, reach)) ** 2).sqrt()


def over(im, paint, a):
    return im * (1 - a) + paint * a


def clouds(n, detail):
    return F.interpolate(torch.rand(n, 1, detail, detail, device=dev), size=(SIZE, SIZE), mode="bicubic",
                         align_corners=False).clamp(0, 1)


def tiles(bg):
    """Bevelled tiles with rivets, glowing mist and lightning under the men."""
    n = len(bg)
    edge = torch.maximum(xx.abs(), yy.abs())
    rim = ((edge > R(n, .88, .97)) & (edge < R(n, .96, 1.1))).float() * R(n, .2, .8) * sometimes(n, .25)
    bg = over(bg, colour(n), rim * torch.where(sometimes(n, .5).bool(), (clouds(n, 5) > .5).float(), torch.ones_like(rim)))
    at = R(n, .7, .85)
    rivets = (((xx.abs() - at) ** 2 + (yy.abs() - at) ** 2).sqrt() < R(n, .04, .09)).float()
    bg = over(bg, torch.rand(n, 1, 1, 1, device=dev), rivets * R(n, .2, .7) * sometimes(n, .2))
    mist = clouds(n, 6) * (1.2 - rr * R(n, 0, .7)).clamp(0, 1)
    bg = over(bg, colour(n), mist * R(n, .3, 1) * sometimes(n, .3))
    veins = (1 - (clouds(n, 5) - .5).abs() * R(n, 12, 40)).clamp(0, 1)
    return over(bg, colour(n), veins * R(n, .1, .7) * sometimes(n, .15))


def dressed(im):
    """Hats, crowns, wings, belts and the like, sometimes in other colours."""
    n = len(im)
    for chance in (.16, .1, .06) if len(WORN) else ():
        i = torch.randint(0, len(WORN), (n,), device=dev)
        x0, x1, y0, y1, s0, s1 = PLACES[i].T
        r = torch.rand(4, n, device=dev)
        side = torch.where(r[3] < .5, -1., 1.)
        size, turn = s0 + (s1 - s0) * r[2], R(n, -.35, .35).flatten()
        th = torch.zeros(n, 2, 3, device=dev)
        th[:, 0, 0], th[:, 0, 1] = side * torch.cos(turn) / size, -torch.sin(turn) / size
        th[:, 1, 0], th[:, 1, 1] = side * torch.sin(turn) / size, torch.cos(turn) / size
        at = torch.stack([(x0 + (x1 - x0) * r[0]) * side, y0 + (y1 - y0) * r[1]], 1)
        th[:, :, 2] = -(th[:, :, :2] @ at[:, :, None])[:, :, 0]
        thing = F.grid_sample(WORN[i], F.affine_grid(th, (n, 4, SIZE, SIZE), align_corners=False), align_corners=False)
        rgb = thing[:, :3]
        other = rgb[:, torch.randperm(3, device=dev)] * R(n, .6, 1)
        rgb = torch.where(sometimes(n, .4).bool(), other, rgb)
        have = sometimes(n, chance)
        im = im * (1 - thing[:, 3:] * have) + rgb * have
    return im


def effects(im):
    """Whatever a site or this app puts over a square, piece or not."""
    n = len(im)
    # a wash of colour over everything, stronger on one side
    side = (.5 + .5 * (xx * R(n, -1, 1) + yy * R(n, -1, 1))).clamp(0, 1)
    im = over(im, colour(n), side * R(n, .1, .55) * sometimes(n, .3))
    im = over(im, colour(n), clouds(n, 5) * R(n, .1, .5) * sometimes(n, .15))
    # sparks, and the flare of a light
    for _ in range(3):
        d = spot(n)
        im = over(im, 1 - colour(n) * .4, torch.exp(-(d / R(n, .03, .12)) ** 2) * R(n, .4, 1) * sometimes(n, .25))
    x, y = R(n, -.6, .6), R(n, -.8, .6)
    d = ((xx - x) ** 2 + (yy - y) ** 2).sqrt()
    ray = torch.exp(-torch.minimum((xx - x).abs(), (yy - y).abs()) * 30) * torch.exp(-d * 5)
    im = over(im, 1 - colour(n) * .5, (torch.exp(-(d / R(n, .1, .35)) ** 2) * .8 + ray).clamp(0, 1) * sometimes(n, .12))
    # a belt or banner across the piece
    y, h, w = R(n, -.5, .8), R(n, .08, .2), R(n, .5, 1)
    belt = (((yy - y + xx ** 2 * R(n, -.15, .15)).abs() < h) & (xx.abs() < w)).float()
    have = sometimes(n, .05)
    im = over(im, colour(n) * R(n, .1, 1), belt * have)
    im = over(im, colour(n), (((xx ** 2 + (yy - y) ** 2).sqrt()) < h * R(n, .9, 1.5)).float() * have)
    # badges: a disc, often with something in it, and rings around it
    for chance in (.16, .05):
        x, y, r = R(n, -1.05, 1.05), R(n, -1.05, 1.05), R(n, .14, .36)
        d = ((xx - x) ** 2 + (yy - y) ** 2).sqrt()
        have = sometimes(n, chance)
        im = over(im, colour(n), (d < r).float() * have)
        turn = torch.atan2(yy - y, xx - x) * torch.randint(2, 6, (n, 1, 1, 1), device=dev) + R(n, 0, 6)
        im = over(im, torch.ones_like(im), (d < r * (.5 + .25 * torch.cos(turn))).float() * have * sometimes(n, .8))
        ring = (1 - (d - r * R(n, 1.2, 2.6)).abs() * 18).clamp(0, 1)
        im = over(im, colour(n), ring * have * sometimes(n, .5))
    # a small picture stuck on: another man, much smaller
    small = MEN[torch.randint(0, len(MEN), (n,), device=dev), torch.randint(0, 12, (n,), device=dev)]
    scale = R(n, 2.4, 4.5).flatten()
    th = torch.zeros(n, 2, 3, device=dev)
    th[:, 0, 0] = th[:, 1, 1] = scale
    th[:, :, 2] = (torch.rand(n, 2, device=dev) * 2 - 1) * (scale * .9)[:, None]
    small = F.grid_sample(small, F.affine_grid(th, (n, 4, SIZE, SIZE), align_corners=False), align_corners=False)
    have = sometimes(n, .08)
    im = im * (1 - small[:, 3:] * have) + small[:, :3].flip(1) * have
    # a crown on top, and gems
    x, y, w, h = R(n, -.2, .2), R(n, -.75, -.1), R(n, .25, .5), R(n, .2, .45)
    u, v = (xx - x) / w, (yy - y) / h
    crown = ((v < .5) & (v > -1 + (u * R(n, 1, 2.5) * math.pi).cos().abs() * -.9 + .9) & (u.abs() < 1)).float()
    have = sometimes(n, .07)
    im = over(im, colour(n) * (.6 + .6 * clouds(n, 6)), crown * have)
    # a hat: a brim, a dome and a band
    x, y, w, tilt = R(n, -.2, .2), R(n, -.75, -.25), R(n, .3, .6), R(n, -.4, .4)
    u, v = (xx - x) / w, (yy - y - (xx - x) * tilt) / w
    brim = ((u ** 2 + (v / R(n, .25, .5)) ** 2) < 1).float()
    dome = (((u / R(n, .45, .75)) ** 2 + ((v + .2) / R(n, .5, .9)) ** 2) < 1).float() * (v < .1)
    have, cloth = sometimes(n, .07), colour(n) * R(n, .1, 1)
    im = over(im, cloth * .3, F.max_pool2d(torch.maximum(brim, dome), 3, 1, 1) * have)
    im = over(im, cloth * (.7 + .5 * clouds(n, 6)), torch.maximum(brim, dome) * have)
    im = over(im, colour(n), dome * ((v + .05).abs() < .12) * have)
    for _ in range(3):
        gem = (xx - R(n, -.85, .85)).abs() * R(n, 1, 1.6) + (yy - R(n, -.8, .8)).abs()
        size = R(n, .1, .32)
        have = sometimes(n, .07)
        im = over(im, colour(n) * .4, (gem < size * 1.25).float() * have)
        im = over(im, 1 - (1 - colour(n)) * clouds(n, 8), (gem < size).float() * have)
    # arrows: a thick line, sometimes with its head, and the frame around a square
    a, away = R(n, 0, math.pi), R(n, -1, 1)
    across, along = xx * torch.cos(a) + yy * torch.sin(a) - away, yy * torch.cos(a) - xx * torch.sin(a) - R(n, -1.5, 1)
    thick = R(n, .08, .2)
    line = (across.abs() < thick) & (along > 0)
    head = (across.abs() < (along + thick * 4) * .8) & (along < 0) & (sometimes(n, .6) > 0)
    paint, solid = colour(n), torch.where(sometimes(n, .6).bool(), torch.ones(n, 1, 1, 1, device=dev), R(n, .4, .9))
    im = over(im, paint, (line | head).float() * solid * sometimes(n, .14))
    frame = (torch.maximum(xx.abs(), yy.abs()) > R(n, .84, .96)).float()
    im = over(im, colour(n), frame * R(n, .5, 1) * sometimes(n, .1))
    # something solid over one side
    a, away = R(n, 0, 2 * math.pi), R(n, .35, 1.1)
    im = over(im, torch.rand(n, 3, 1, 1, device=dev),
              ((xx * torch.cos(a) + yy * torch.sin(a)) > away).float() * sometimes(n, .08))
    return im


def batch(sets, n, odd_share):
    y = torch.where(torch.rand(n) < .27, 12, torch.randint(0, 12, (n,))).to(dev)
    s = torch.tensor(sets, device=dev)[torch.randint(0, len(sets), (n,), device=dev)]
    odd = sometimes(n, odd_share)
    white = (y < 6)[:, None, None, None]
    men = painted(placed(MEN[s, y.clamp(max=11)], odd), white, odd) * (y < 12).float()[:, None, None, None]
    bg = background(n)
    if odd_share:
        bg = tiles(bg)
        shadow = torch.exp(-((xx / R(n, .4, .8)) ** 2 + ((yy - R(n, .6, .85)) / R(n, .1, .25)) ** 2))
        bg = bg * (1 - shadow * R(n, .1, .5) * sometimes(n, .3) * (y < 12).float()[:, None, None, None])
    im = bg * (1 - men[:, 3:]) + men[:, :3]
    if odd_share:
        busy = sometimes(n, .7)
        im = effects(dressed(im)) * busy + im * (1 - busy)
        im = im * torch.where(sometimes(n, .15).bool(), R(n, .5, 1), torch.ones(n, 1, 1, 1, device=dev))
    k, r = n // 3, int(torch.randint(24, 46, (1,)))  # a third comes from a small board
    small = F.interpolate(F.interpolate(im[:k], size=(r, r), mode="bilinear", align_corners=False),
                          size=(SIZE, SIZE), mode="bilinear", align_corners=False)
    im = torch.cat([small, im[k:]])
    im = (im - .5) * R(n, .85, 1.12) + .5 + R(n, -.06, .06)
    im = im + torch.randn(n, 3, 1, 1, device=dev) * .015 + torch.randn_like(im) * R(n, 0, .025)
    return im.clamp(0, 1).contiguous(), y


if args.feed:  # squares and answers as bytes, until nobody reads them any more
    os.nice(10)
    try:
        while True:
            x, y = batch(train, args.batch, 0 if args.plain else .55)
            sys.stdout.buffer.write((x * 255).round().byte().numpy().tobytes() + y.byte().numpy().tobytes())
            sys.stdout.buffer.flush()
    except BrokenPipeError:
        os._exit(0)


def listen(helper):
    size = args.batch * 3 * SIZE * SIZE
    while len(data := helper.stdout.read(size + args.batch)) == size + args.batch:
        data = np.frombuffer(data, np.uint8)
        made.put((data[:size].reshape(-1, 3, SIZE, SIZE), data[size:]))


def fetch(wait):
    """A batch from the helpers, or None if none is ready."""
    try:
        x, y = made.get(timeout=120 if wait else .001)
    except queue.Empty:
        assert not wait, "the helpers make nothing"
        return None
    return torch.tensor(x).to(dev).float() / 255, torch.tensor(y).long().to(dev)


made = queue.Queue(8)
helpers = [subprocess.Popen([sys.executable, "-W", "ignore", *sys.argv, "--feed", "--device", "cpu",
                             "--seed", str(args.seed * 1000 + args.skip + k)], stdout=subprocess.PIPE)
           for k in range(args.helpers)]
for h in helpers:
    threading.Thread(target=listen, args=(h,), daemon=True).start()


def cb(i, o, s):
    return nn.Sequential(nn.Conv2d(i, o, 3, s, 1, bias=False), nn.BatchNorm2d(o), nn.ReLU())


class Flat(nn.Module):  # nn.Flatten fails while learning on a Mac's graphics chip
    def forward(self, x):
        return x.contiguous().reshape(-1, 160 * 9)


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.f = nn.Sequential(cb(3, 32, 2), cb(32, 72, 2), cb(72, 112, 1), nn.MaxPool2d(2), cb(112, 160, 1),
                               nn.MaxPool2d(2), Flat(), nn.Dropout(.25), nn.Linear(160 * 9, 160), nn.ReLU(),
                               nn.Linear(160, 13))

    def forward(self, x):
        return self.f((x - .5) * 4)


net = Net().to(dev)
if args.start:
    net.load_state_dict(torch.load(args.start, map_location=dev))
print(sum(p.numel() for p in net.parameters()), "numbers", flush=True)
opt = torch.optim.AdamW(net.parameters(), 1e-3, weight_decay=1e-2)
start, pool, count = time.time(), {}, 0
for step in range(args.skip, args.steps):
    lr = 3e-3 * min(1, (step - args.skip) / 100 + .05) * (.5 * (1 + math.cos(math.pi * step / args.steps)) + .01)
    for g in opt.param_groups:
        g["lr"] = lr
    # Making squares takes longer than learning from them, so each is used a few times.
    fresh = fetch(len(pool) < 16) if helpers else batch(train, args.batch, 0 if args.plain else .55)
    if fresh:
        pool[count % 64] = fresh
        count += 1
    used = [fresh] if fresh else []
    used += [pool[int(i)] for i in torch.randint(0, len(pool), (3 - len(used),))]
    x, y = (torch.cat(parts) for parts in zip(*used))
    loss = F.cross_entropy(net(x), y, label_smoothing=.005)
    opt.zero_grad(), loss.backward(), opt.step()
    if step % 500 == 499:
        torch.save(net.state_dict(), args.out + ".pt")
        print(step + 1, f"{time.time() - start:.0f} s", round(loss.item(), 3), count, "batches", flush=True)
for h in helpers:
    h.kill()

net.eval()
with torch.no_grad():
    for label, sets in (("train", train), ("held", test)):
        scores = []
        for i in sets:
            x, y = batch([i], 600, 0)
            scores.append((net(x).argmax(1) == y).float().mean().item())
            if label == "held" or scores[-1] < .97:
                print(label, names[i], round(scores[-1], 4))
        if scores:
            print(label, "mean", round(sum(scores) / len(scores), 4), flush=True)
net = net.to("cpu")
torch.onnx.export(net, torch.zeros(1, 3, SIZE, SIZE), args.out, opset_version=13, dynamo=False,
                  input_names=["cells"], output_names=["scores"],
                  dynamic_axes={"cells": {0: "n"}, "scores": {0: "n"}})
print("saved", args.out)
