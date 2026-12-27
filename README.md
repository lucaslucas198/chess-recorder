# Chess Recorder

Open it next to a chess board. It finds the board by itself, asks Stockfish 19
for the best move and draws an arrow on the board.

![The arrow on a board, with the control window](docs/screenshot.png)

## Start

You need Python 3.9 or newer. In this folder, run:

```bash
python3 run.py
```

On Windows use `py run.py`. The first start installs everything, Stockfish
included, so it takes a few minutes.

**On a Mac**, allow Screen Recording for Terminal when asked, then quit Terminal
and start again. "Play the move for me" also needs Accessibility.

## Use

1. Open a chess board. The arrow appears about a second after it is your turn.
2. Start whenever you like, also in the middle of a game. A small built-in AI
   recognises the pieces, on your computer and without internet. If it isn't
   sure about an unusual piece style, it says so. Open a new game once and it
   learns that style exactly.
3. If the board isn't found, press **Select board** and drag a square around it.

**Play the move for me** makes the moves with your mouse. Move the mouse while
it plays to take over. **More** has the recorded game and the settings. Every
game is saved as a PGN file in `games`.

Engine help in games against other people breaks the rules of
[Chess.com](https://www.chess.com/legal/fair-play) and
[Lichess](https://lichess.org/terms-of-service).

## If something is off

| Problem | What to do |
| --- | --- |
| Arrow for the wrong side | Press **More**, then **Wrong turn**. The next move also corrects it. |
| No arrow in a full-screen app | Use a normal or maximised window. |
| Moves don't register | Under **More**, set **Moves pieces by** to **Dragging**. |

Works with boards seen straight from above, not tilted 3D boards or photos.
It can't read piece styles that look the same for both colours. On Linux it needs X11, not Wayland.
