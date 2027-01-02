# How `chess_recorder/pieces.onnx` was made

A small network (about 490,000 numbers) that looks at one square and says which
piece stands on it. The app only needs the finished file, not this folder.

It learned from 112 piece sets, drawn on many board colours and on
pictures of 55 boards (wood, marble, leather, patterns): 42 from
[Lichess](https://github.com/lichess-org/lila/tree/master/public/piece), 38
from Chess.com, 8 from [PyChess](https://github.com/gbtami/pychess-variants), chess symbols and
letters from fonts, and 2 cut out by hand. `train.py` also makes them odd on purpose (`painted`, `placed`:
other colours, bent, mirrored, outlined) and puts things over them (`effects`, `dressed`: tints,
gradients, sparks, glows, badges, arrows, belts, hats, crowns, wings). The images belong to their authors and are not included here;
some of the Lichess sets are licensed for non-commercial use only.

1. `collect.py FOLDER [FONTS]` gathers the images into `pieces_all.npz`. Look at the `sheet.png` it makes.
2. `train.py pieces_all.npz BOARDS pieces.onnx 14000` trains for 14,000 steps, about an hour on the graphics
   chip of an M4. `BOARDS` is a folder with pictures of empty boards.
   `--hold SET,SET` keeps sets out, to test on unseen pieces; `--more SET=4` shows a set more often.

   `--helpers 6` lets six processor cores make the squares, which is about twice as fast. `--start OUT.onnx.pt
   --skip 10000` goes on from an earlier run: the shipped file had 14,000 steps, then 5,000 more with five fonts added.

Quiz every new network against the old one on sets neither has seen (Apple Symbols, STIX Two Math, Quivira and Unifont,
also in other colours) and count wrong answers apart from unsure ones.

Needs `torch onnx numpy opencv-python-headless resvg_py pillow`.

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

## Replies to gambits

`gambits/` made `replies.json`: what opponents usually play against each gambit, and what to answer.

1. `games.py 2026-10 1300 GAMES` streams a month of the [Lichess database](https://database.lichess.org)
   (CC0) and keeps the moves after each gambit, without names. Bullet games and bots are left out.
2. `study.py STOCKFISH TREE GAMES...` takes the replies real opponents choose. Of the moves Stockfish
   finds as good as the best (within 2% of winning chance) it answers with the one that wins most.
   Where there are too few games, Stockfish finds the replies too.
3. `unseen.py TREE GAMES_OF_ANOTHER_MONTH` tests it. On 120,000 gambits played in November 2026 it knew an answer
   to 90% of the first replies, 89% of the second and 77% of the third. Players who chose the learned
   answer scored 3.3 points per 100 games more (give or take 0.3) than those who played something else
   in the same position. Part of that can be that stronger players find these moves more often.

Needs `requests zstandard chess`.
