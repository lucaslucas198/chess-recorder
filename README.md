# Chess Recorder

Open it next to a chess board. It finds the board by itself, asks Stockfish 19
for your best move and draws an arrow on the board. A bar beside the board shows
who is winning.

![The arrow on a board, with the control window](docs/screenshot.png)

## Start

You need Python 3.9 or newer. In this folder, run:

```bash
python3 run.py
```

On Windows use `py run.py`. The first start installs everything, Stockfish
included, so it takes a few minutes.

**On a Mac**, allow Screen Recording for Terminal when asked, then quit Terminal
and start again. Auto-play also needs Accessibility.

## Use

1. Open a chess board, at the start or in the middle of a game. The arrow shows
   up well under a second after it is your turn.
2. Arrows are only for your pieces, the ones at the bottom, White or Black.
3. The arrow stays while you pick up the piece and goes once you have moved.
4. If the board isn't found, press **More**, then **Select board by hand**.

A small built-in AI recognises the pieces, on your computer and without
internet. If it isn't sure about an unusual piece style, it says so. Open a new
game once and it learns that style exactly.

**Auto-play** clicks the piece, then the square, at a pace you can follow. Move
the mouse while it plays to take over.

**Gambits** has 26 to pick from, each played through on a small board, plus a
search through 3,865 opening lines. Switch one on and the arrow turns orange and
follows it for as long as your opponent goes along; after that Stockfish takes
over. When a gambit fits what your opponent just played, a button offers it.
"Sound", "Tricky" and "Risky" come from Stockfish's score once it is played.

![Picking a gambit](docs/gambits.png)

**Strength** is how well the engine plays: full, a rating you set, or matched to
your opponent's rating, which it reads next to the board. Stockfish can't play
below 1320, and its ratings are not the same scale as those of chess sites.

**More** has your recorded game, which is also saved in `games`.

Engine help in games against other people breaks the rules of
[Chess.com](https://www.chess.com/legal/fair-play) and
[Lichess](https://lichess.org/terms-of-service).

## If something is off

| Problem | What to do |
| --- | --- |
| Arrow for the wrong color | Can happen if you start in an endgame. Press **More**, then **Wrong color**. |
| It thinks it's the wrong turn | Press **More**, then **Wrong turn**. The next move also corrects it. |
| Their rating isn't found | It has to be visible above the board or beside its top half. You can always set the Elo yourself. |
| No arrow in a full-screen app | Use a normal or maximised window. |

Works with boards seen straight from above, not tilted 3D boards or photos.
It can't read piece styles that look the same for both colours. On Linux it needs X11, not Wayland.

Opening names and moves come from
[lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (public domain, CC0).
