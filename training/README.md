# How `chess_recorder/pieces.onnx` was made

A small network (about 180,000 numbers) that looks at one square and says which
piece stands on it. The app only needs the finished file, not this folder.

It learned from 77 on-screen piece sets, drawn on many board colours and on
pictures of 43 boards (wood, marble, leather, patterns) with highlights, move dots, labels, blur and noise: 39 from
[Lichess](https://github.com/lichess-org/lila/tree/master/public/piece) and 38
from Chess.com. The images belong to their authors and are not included here;
some of the Lichess sets are licensed for non-commercial use only.

1. `collect.py FOLDER` gathers the images into `pieces_all.npz`.
2. `train.py pieces_all.npz BOARDS pieces.onnx 26` trains for 26 minutes on 3 CPU cores.
   `BOARDS` is a folder with pictures of empty boards.
   A list of sets as the last argument keeps those out, to test on unseen pieces.

Needs `torch onnx numpy opencv-python-headless PySide6`.

## Strength

`strength/` found out how strong the engine has to be for a rating on Chess.com (`PLAYERS` in
`engine.py`). Games are not included; no player names are stored.

1. `collect.py 150 2400` gathers rated games from Chess.com's public data service.
2. `measure.py GAMES PART PARTS SECONDS PER_GAME OUT` takes positions from them and notes how much
   winning chance the player's move gave away, and how much each level of the app gives away there.
3. `fit.py` finds the level that gives away as much as the players, rating by rating.

Needs `requests chess numpy`.

## Ratings and openings

- `ratings.py FONTS ratings.onnx 20` makes `ratings.onnx`, which reads the opponent's rating.
  It learns from made-up lines of text in the `.ttf` fonts of that folder; 63
  open font families from [Fontsource](https://fontsource.org) were used. Needs
  `torch onnx numpy pillow`.
- `openings.py CHESS_OPENINGS STOCKFISH` makes `openings.json` from Lichess's
  opening data. It checks every gambit against that data and scores it.
