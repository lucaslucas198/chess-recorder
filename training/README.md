# How `chess_recorder/pieces.onnx` was made

A small network (about 180,000 numbers) that looks at one square and says which
piece stands on it. The app only needs the finished file, not this folder.

It learned from 77 on-screen piece sets, drawn on many board colours with
highlights, move dots, labels, blur and noise: 39 from
[Lichess](https://github.com/lichess-org/lila/tree/master/public/piece) and 38
from Chess.com. The images belong to their authors and are not included here;
some of the Lichess sets are licensed for non-commercial use only.

1. `collect.py FOLDER` gathers the images into `pieces_all.npz`.
2. `train.py pieces_all.npz pieces.onnx 8` trains for 8 minutes on 4 CPU cores.
   A list of sets as a fourth argument keeps those out, to test on unseen pieces.

Needs `torch onnx numpy opencv-python-headless PySide6`.

## Ratings and openings

- `ratings.py FONTS 9` makes `ratings.onnx`, which reads the opponent's rating.
  It learns from made-up lines of text in the `.ttf` fonts of that folder; 20
  open font families from [Fontsource](https://fontsource.org) were used. Needs
  `torch onnx numpy pillow`.
- `openings.py CHESS_OPENINGS STOCKFISH` makes `openings.json` from Lichess's
  opening data. It checks every gambit against that data and scores it.
