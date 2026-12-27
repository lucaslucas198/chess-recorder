"""Train chess_recorder/ratings.onnx, which reads player ratings off the screen.

Usage: ratings.py FOLDER_WITH_TTF_FONTS [MINUTES]
It learns from made-up lines of text, drawn small like on chess sites. Letters
and signs all count as "other": only digits, brackets and gaps are told apart.
"""
import random, string, sys, time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont
from torch import nn

HEIGHT, WIDTH = 24, 256
CLASSES = "0123456789()?~ "  # ~ is any other character; class 0 is CTC's blank
OTHER = string.ascii_letters + ":.,-+_/#@!%&'|*=" + "ñéüçøßЖд"


def text():
    def word():
        letters = "".join(random.choices(string.ascii_letters, k=random.randint(2, 11)))
        kind = random.random()
        if kind < 0.35:
            letters += str(random.randint(0, 9999))
        elif kind < 0.45:
            letters = str(random.randint(0, 99)) + random.choice(["_", "-", ""]) + letters
        return letters

    rating = str(random.choice([random.randint(100, 3300), random.randint(400, 2400)]))
    shown = random.choice(["({})", "({})", "{}", "{}", "{}?", "({}?)"]).format(rating)
    kind = random.random()
    if kind < 0.5:
        parts = [word(), shown]
        if random.random() < 0.2:
            parts.insert(0, random.choice(["GM", "IM", "FM", "WGM", "NM", "BOT"]))
        if random.random() < 0.15:
            parts.append(random.choice(["+", "-"]) + str(random.randint(1, 20)))
        return " ".join(parts)
    if kind < 0.7:
        return shown
    if kind < 0.82:
        return f"{random.randint(0, 59)}:{random.randint(0, 59):02}" + random.choice(["", "", f".{random.randint(0, 9)}"])
    if kind < 0.92:
        return " ".join(word() for _ in range(random.randint(1, 3)))
    return "".join(random.choices(string.digits + OTHER + " ", k=random.randint(1, 16))).strip() or "-"


def labels(line):
    return [CLASSES.index(c if c in CLASSES else "~") + 1 for c in " ".join(line.split())]


def sample(fonts):
    line = " ".join(text().split())
    size = random.uniform(11, 30)
    font = ImageFont.truetype(random.choice(fonts), size)
    dark = random.random() < 0.6
    back = np.array([random.randint(15, 75) if dark else random.randint(195, 255)] * 3) + np.random.randint(-9, 9, 3)
    left, top, right, bottom = font.getbbox(line)
    image = Image.new("RGB", (right + 40, bottom + 40), tuple(int(v) for v in back.clip(0, 255)))
    pen, x = ImageDraw.Draw(image), 20.0
    shift = random.random()
    for part in line.split(" "):  # the rating is often fainter than the name
        level = random.randint(130, 255) if dark else random.randint(0, 130)
        ink = tuple(int(v) for v in (level + np.random.randint(-12, 12, 3)).clip(0, 255))
        pen.text((x + shift, 20 + shift), part, font=font, fill=ink)
        x += font.getlength(part + " ")
    x -= font.getlength(" ")
    pixels = np.asarray(image.convert("L"), np.float32)
    ink = np.abs(pixels - pixels[0, 0]) > 25
    rows, cols = np.flatnonzero(ink.any(1)), np.flatnonzero(ink.any(0))
    if len(rows) == 0:
        return sample(fonts)
    pad = [random.randint(1, 4) for _ in range(4)]
    crop = pixels[max(0, rows[0] - pad[0]):rows[-1] + 1 + pad[1], max(0, cols[0] - pad[2]):cols[-1] + 1 + pad[3]]
    scale = HEIGHT / crop.shape[0]
    width = max(4, round(crop.shape[1] * scale))
    if width > WIDTH:
        return sample(fonts)
    crop = np.asarray(Image.fromarray(crop).resize((width, HEIGHT), Image.BILINEAR))
    return normalised(crop), labels(line)


def normalised(crop):
    """Same as in chess_recorder/rating.py: ink is positive, paper is zero."""
    paper = np.median(np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]]))
    ink = np.abs(crop - paper)
    ink = ink / max(30.0, ink.max())
    out = np.zeros((HEIGHT, WIDTH), np.float32)
    out[:, :crop.shape[1]] = ink
    return out


class Net(nn.Module):
    def __init__(self):
        super().__init__()

        def block(a, b, pool):
            return [nn.Conv2d(a, b, 3, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(), nn.MaxPool2d(pool)]

        self.see = nn.Sequential(*block(1, 24, 2), *block(24, 48, (2, 1)), *block(48, 72, (2, 1)))
        self.read = nn.Sequential(nn.Conv2d(72, 96, (3, 5), padding=(0, 2), bias=False), nn.BatchNorm2d(96),
                                  nn.ReLU(), nn.Conv2d(96, 96, (1, 5), padding=(0, 2)), nn.ReLU(),
                                  nn.Conv2d(96, len(CLASSES) + 1, 1))

    def forward(self, x):  # N x 1 x 24 x 256 -> N x classes x 1 x 128
        return self.read(self.see(x))


def decode(scores):
    best, out, last = scores.argmax(0), "", 0
    for c in best:
        if c and c != last:
            out += CLASSES[c - 1]
        last = c
    return out


class Lines(torch.utils.data.IterableDataset):
    def __init__(self, fonts):
        self.fonts = fonts

    def __iter__(self):
        seed = torch.initial_seed() % 2**32
        random.seed(seed), np.random.seed(seed)
        while True:
            batch = [sample(self.fonts) for _ in range(64)]
            yield (torch.from_numpy(np.stack([b[0] for b in batch]))[:, None],
                   torch.tensor(sum((b[1] for b in batch), [])), torch.tensor([len(b[1]) for b in batch]))


def main():
    fonts = sorted(str(p) for p in Path(sys.argv[1]).glob("*.ttf"))
    minutes = float(sys.argv[2]) if len(sys.argv) > 2 else 8
    families = sorted({Path(f).name.rsplit("-", 1)[0] for f in fonts})
    held = set(families[::5])  # never trained on, only tested on
    train = [f for f in fonts if Path(f).name.rsplit("-", 1)[0] not in held]
    test = [f for f in fonts if f not in train]
    print("tested on", sorted(held), flush=True)
    torch.set_num_threads(2)
    net = Net()
    print(sum(p.numel() for p in net.parameters()), "parameters", flush=True)
    best = torch.optim.AdamW(net.parameters(), 3e-3, weight_decay=1e-3)
    loader = iter(torch.utils.data.DataLoader(Lines(train), batch_size=None, num_workers=2, prefetch_factor=8))
    loss_of, start, step = nn.CTCLoss(zero_infinity=True), time.time(), 0
    while (part := (time.time() - start) / 60 / minutes) < 1:
        for group in best.param_groups:
            group["lr"] = 3e-3 * min(1, step / 100 + 0.05) * (0.5 + 0.5 * np.cos(np.pi * part)) + 1e-5
        x, y, sizes = next(loader)
        out = net(x)[:, :, 0].permute(2, 0, 1).log_softmax(2)
        loss = loss_of(out, y, torch.full((len(x),), out.shape[0]), sizes)
        best.zero_grad(), loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 5)
        best.step()
        step += 1
        if step % 200 == 0:
            print(step, f"{(time.time() - start) / 60:.1f} min  loss {loss.item():.3f}", flush=True)
    net.eval()
    random.seed(1), np.random.seed(1)
    right = total = 0
    with torch.no_grad():
        for _ in range(1500):
            x, y = sample(test)
            said = decode(net(torch.from_numpy(x)[None, None])[0, :, 0].numpy())
            total += 1
            right += said == "".join(CLASSES[c - 1] for c in y)
    print(f"whole lines right in unseen fonts: {right}/{total}", flush=True)
    target = Path(__file__).resolve().parent.parent / "chess_recorder" / "ratings.onnx"
    torch.onnx.export(net, torch.zeros(1, 1, HEIGHT, WIDTH), str(target), input_names=["lines"],
                      output_names=["scores"], dynamic_axes={"lines": {0: "n"}, "scores": {0: "n"}},
                      opset_version=12, dynamo=False)
    print(target.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
