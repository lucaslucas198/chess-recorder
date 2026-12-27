# Chess Recorder

Desktop app (Python, PySide6) that reads a chess board off the screen, records
the game as PGN, overlays a suggested move and can play it with the mouse.

## Commands

- Run: `python3 run.py` (installs on first start through `init/setup.py`)
- Tests: `.venv/bin/pip install pytest && .venv/bin/python -m pytest -q`

## Layout

- `init/setup.py`: creates `.venv`, downloads Stockfish 19 into `engine/`
- `chess_recorder/vision.py`: finds the board, learns and reads the pieces
- `chess_recorder/ai.py`, `pieces.onnx`: network that reads unseen piece sets
- `chess_recorder/openings.py`, `openings.json`: opening names, gambits, the user's plan
- `chess_recorder/gambits.py`: the window for picking gambits; `widgets.py`: switch, segments
- `chess_recorder/rating.py`, `ratings.onnx`: reads the opponent's rating next to the board
- `chess_recorder/focus.py`: keeps the browser in front on a Mac
- `training/`: how the `.onnx` files and `openings.json` were made (not used by the app)
- `chess_recorder/tracker.py`: placements to legal moves, takebacks, PGN files
- `chess_recorder/controller.py`: the main loop; no Qt windows, time is passed in
- `chess_recorder/overlay.py`: the click-through arrow, the win bar and the area picker
- `chess_recorder/screen.py`: capture, mouse, native/logical coordinates
- `chess_recorder/permissions.py`: macOS Screen Recording and Accessibility checks
- `chess_recorder/app.py`: the window; searches for a board on its own

## Things to know

- The arrow shows up in screenshots. While it is visible, frames are compared
  with the last clean one, ignoring the pixels it covers. It stays until a piece
  has left its square (`piece_left`) and is hidden before the board is read.
- Never show, raise or activate a window while the user plays: on a Mac that
  takes the front from the browser. The overlays stay open and paint nothing.
- If the network can't read the starting position, exact templates are learned from it.
- Keep the window simple: the move, auto-play, strength, three quiet buttons.
- Below full strength the engine's lines show the best move, not the one it picks;
  only the final answer counts for the arrow.
- The user's men are always at the bottom. The side is worked out on every
  reading (`side_lean`), never remembered from an earlier game.
- Speed matters: the engine streams its answer, so the arrow shows after 0.1 s of
  thinking and is refined until 0.8 s.
- `data/`, `games/`, `engine/` and `.venv/` are created locally and not committed.
- Auto-move starts off every time and stops when the user moves the mouse.
