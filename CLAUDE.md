# Chess Recorder

Desktop app (Python, PySide6) that reads a chess board off the screen, records
the game as PGN, overlays a suggested move and can play it with the mouse.

## Commands

- Run: `python3 run.py` (installs on first start through `init/setup.py`)
- Tests: `.venv/bin/pip install pytest && .venv/bin/python -m pytest -q`

## Layout

- `init/setup.py`: creates `.venv`, downloads Stockfish into `engine/`
- `chess_recorder/vision.py`: finds the board, learns and reads the pieces
- `chess_recorder/tracker.py`: placements to legal moves, takebacks, PGN files
- `chess_recorder/controller.py`: the main loop; no Qt windows, time is passed in
- `chess_recorder/overlay.py`: the click-through arrow and the area picker
- `chess_recorder/screen.py`: capture, mouse, native/logical coordinates
- `chess_recorder/app.py`: the control window

## Things to know

- The arrow shows up in screenshots. While it is visible, frames are compared
  with the last clean one, ignoring the pixels it covers. It is hidden before
  the board is read or clicked.
- Piece templates are learned from the starting position, never shipped.
- `data/`, `games/`, `engine/` and `.venv/` are created locally and not committed.
- Auto-move starts off every time and stops when the user moves the mouse.
