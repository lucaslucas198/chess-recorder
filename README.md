# Chess Recorder

Watches a chess board on your screen, records the game, draws an arrow for the
best move after a few seconds, and can play that move for you.

![The arrow on a board, with the control window](docs/screenshot.png)

## Start

You need Python 3.9 or newer. In this folder, run:

```bash
python3 run.py
```

On Windows use `py run.py`. The first start installs the Python packages (into
`.venv`) and Stockfish (into `engine`), so it takes a few minutes.

**Mac permissions** (System Settings > Privacy & Security). Turn them on for the
app you start this from, usually Terminal, then start it again:

- Screen Recording, to see the board
- Accessibility, only for "Play the move for me"

## Use

1. Open a **new game**, so the starting position is on screen.
2. Press **Find board and start**. The app learns what your pieces look like
   and remembers them. Do this again after you change the piece set.
3. Play. The arrow appears after the delay you set (3 seconds at first).
4. Tick **Play the move for me** to have moves made with your mouse. Move the
   mouse while it plays to take over; auto-move then switches itself off. It is
   always off when the app starts.

Every game is saved as a PGN file in `games`.

Engine help in games against other people breaks the rules of
[Chess.com](https://www.chess.com/legal/fair-play) and
[Lichess](https://lichess.org/terms-of-service). Use this on your own boards,
for analysis, or where the rules allow it.

## If something is off

| Problem | What to do |
| --- | --- |
| Board not found | Keep the whole board visible and uncovered, or press **Select board by hand**. |
| "Open a new game once…" | The app has not seen your piece set yet. Show the starting position once. |
| Started mid-game, wrong side to move | Press **Switch turn**. A picture can't show whose turn it is. |
| Arrow missing in a full-screen app | Use a normal or maximised window. |
| Moves don't register | Set **Move pieces by** to **Drag**. |

Works with flat, 2D piece sets. 3D boards are not supported. On Linux it needs
an X11 session, not Wayland.
