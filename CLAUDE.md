# Chess Recorder

Desktop app (Python, PySide6) that reads a chess board off the screen, records
the game as PGN, overlays a suggested move and can play it with the mouse.

## Working rules (from the user)

- Learn from mistakes. After a major one (a bug that reached the user, work that had to be undone,
  a wrong measurement), add it to `MISTAKES.md` in the same commit as the fix: what went wrong and
  the rule that prevents it. Read that file before starting work. Keep private details out of it.
- When something the user wants is unclear, ask them instead of guessing. Say what is unclear in
  plain words and offer choices. Look up facts yourself; only ask what the user alone can decide.
- Test your own work and fix what fails before calling it done. Save steps that come back as a
  skill in `.claude/skills/` (there is one for releases). Use helpers side by side only where that
  really saves time.

@MISTAKES.md

## Commands

- Run: `python3 run.py` (installs on first start through `init/setup.py`)
- Tests: `.venv/bin/pip install pytest && .venv/bin/python -m pytest -q`

## Layout

- `init/setup.py`: creates `.venv`, downloads Stockfish 19 into `engine/`
- `chess_recorder/vision.py`: finds the board, learns and reads the pieces
- `chess_recorder/ai.py`, `pieces.onnx`: network that reads unseen piece sets
- `chess_recorder/openings.py`, `openings.json`: opening names, gambits, the user's plan;
  `replies.json`: what opponents reply to each gambit and the answer (`training/gambits/`)
- `chess_recorder/gambits.py`: the window for picking gambits; `widgets.py`: switch, segments
- `chess_recorder/rating.py`, `ratings.onnx`: reads the opponent's rating next to the board
- `chess_recorder/glass.py`: `Pane`, the see-through base of every window but the menu
- `chess_recorder/focus.py`: keeps the browser in front on a Mac
- `chess_recorder/history.py`: learns from the recorded games (`games/*.pgn` with scores)
- `chess_recorder/store.py`: where files are kept, settings; `selftest.py`: `--self-test`
- `chess_recorder/menu.py`: the animated menu with Start, which shrinks into the main window
- `chess_recorder/logo.py`: the logo, and the icons in the Dock, taskbar and menu bar (they show the piece
  to move, without letters: the user didn't like the square written on it)
- `chess_recorder/welcome.py`: the first window on a Mac, asks for the permissions
- `packaging/`, `install.sh`, `install.ps1`, `.github/workflows/build.yml`: the downloads
- `chess_recorder/windows.py`: the mouse, the keys and the clock on Windows
- `training/`: how the `.onnx` and `.json` files were made (not used by the app)
- `chess_recorder/tracker.py`: placements to legal moves, takebacks, PGN files
- `chess_recorder/controller.py`: the main loop; no Qt windows, time is passed in
- `chess_recorder/overlay.py`: the click-through arrow, the win bar and the area picker
- `chess_recorder/effects.py`: confetti or a falling king when a game ends on the board
- `chess_recorder/screen.py`: capture, mouse, native/logical coordinates
- `chess_recorder/permissions.py`: macOS Screen Recording and Accessibility checks
- `chess_recorder/app.py`: the window; searches for a board on its own

## Things to know

- A gambit that is on goes before what was learned for another one (`Plan.next`): `Step.total` is 0 for a
  learned answer. A changed or new gambit in `openings.json` needs `study.py` again, or it has no answers.
  Learned answers are played at every strength, like the gambit itself.
- The arrow shows up in screenshots. While it is visible, frames are compared
  with the last clean one, ignoring the pixels it covers. It stays until a piece
  has left its square (`piece_left`) and is hidden before the board is read.
- Never show, raise or activate a window while the user plays: on a Mac that
  takes the front from the browser. The overlays stay open and paint nothing.
  When a board is found, and before an automatic move, `focus.give_back` brings the program
  under the board to the front: a Mac loses the first click on a window behind another.
- Sites cover the board when a game ends. `vision.overlaid` spots a window over the board (its
  squares have one colour), and `_ended_unseen` works out the last move from what is still visible.
- The arrow never covers the piece that moves, and stops short of the one it takes (`takes`);
  onto an empty square it goes to the middle. A knight's goes two squares straight on and then
  turns 90 degrees. Keep it to a frame and an arrow in one flat colour: no glow, no outline, no
  marks on the target, no animation (the user found it slow). The frame is exactly the square,
  with sharp corners. Whatever `paint_arrow` paints must lie inside `arrow_mask`.
- `Options.second` adds a purple arrow for the next best move, under the main one. Only then does
  the engine look for two lines, because that costs it a little strength.
- Some boards never rest (glow, sparks, lightning). After `RESTLESS` seconds of movement they are read while
  they move, and a change is believed once readings agree for `AGREE_FOR` (`_believe`). Our own arrow is
  painted out first (`_read_through_arrow`). A board at rest takes the old, quick way.
- A few unclear squares don't spoil a reading: `GameTracker.complete` fills them in from the game, and waits
  if it isn't clear. Men that look the same for both sides (a gold knight) are learned as "one of two" and
  settled the same way.
- If the network can't read the starting position, exact templates are learned from it.
- Keep the window simple: the move, auto-play, strength, three quiet buttons.
  The move time row only shows while auto-play is on.
  Panes and buttons are flat: one shade, no outlines, no gradients, no explaining lines.
- `Controller.pace` is the time from their move landing (`_turn_since`) to the end of our click, all
  included. It is drawn for each position between `Options.pace` and `pace_max` (equal: steady). The mouse needs `MOUSE_TIME` of it, the engine gets what is left, and the click starts so
  that it ends on time; `_behind` makes up for a computer that is slower at it. Whatever is added in
  between must fit in, not come on top. Below `QUICK` the app looks more often.
- Three strengths: Full is everything Stockfish has (`BEST_THINK_TIME`), Match them is `A_LITTLE`
  above the opponent's rating, Set Elo is the number itself. The numbers are Chess.com ratings (the user
  chose that site); `strength_of` turns them into the engine's own scale. It matches how much players
  of that rating give away, measured with `training/strength/`. It does not copy which moves they make.
- Below full strength the engine's lines show the best move, not the one it picks;
  only the final answer counts for the arrow.
- The user's men are always at the bottom. The side is worked out on every
  reading (`side_lean`), never remembered from an earlier game.
- On a Mac the system draws the glass behind a `Pane`; `glass.TINT` darkens it. Text must
  stay readable over a white page (grey text at least 4.5 to 1).
- Below 1320 Stockfish has no levels: `_easy_move` picks from a one-move look with random noise.
- At rest nothing may be worked out again: `Controller._look` hands back the same picture while the
  screen has not changed, and `differs` is free for the same picture. Keep it that way.
- Speed matters: the engine streams its answer, so the arrow shows after 0.1 s of
  thinking and is refined until 0.8 s.
- `data/`, `games/`, `engine/` and `.venv/` are created locally and not committed.
- To publish a new download, raise `__version__` in `chess_recorder/__init__.py` and push to
  `main`. GitHub tests on a Mac and on Windows, builds the `.dmg` and the `.exe` and makes one release
  with both. On the Mac only for Apple silicon: the user dropped Intel Macs.
- The Mac app has no paid Apple signature, and macOS ties its permissions to the signature.
  `install.sh` therefore signs the app with a key it makes on that Mac (`sign_here`), so that they
  last. Someone who drags the app out of the `.dmg` has no such key until the first update;
  `forget_old_version` then clears the dead entries so that macOS asks again.
- `updates.py` asks GitHub for a newer release, checks the download's sha256 and starts a
  helper that waits until the app is gone, however it was closed, and then runs the `install.sh`
  inside the app. There is only this one way to install. `packaging/check_update.sh` tries the whole thing on a Mac before every release: a broken
  updater can't repair itself, so never publish when it fails.
- On Windows Inno Setup (`packaging/windows.iss`) installs for one user, so that nothing ever asks
  for an administrator. Its AppId must never change, or an update becomes a second app. The updater
  works as on the Mac, with `packaging/update.ps1` as the helper; keep the two alike. Scripts run in
  PowerShell 5.1, which every Windows has: ASCII only, `-LiteralPath`. OpenCV can't open a path with
  letters like ó there, so networks are loaded from bytes.
- An installed app keeps files in `~/Library/Application Support/Chess Recorder`
  (`%APPDATA%\Chess Recorder` on Windows); from source
  they stay in this folder (`data/`, `games/`).
- Auto-move starts off every time. The user goes on using the mouse while it plays, so moving the
  mouse must never stop, delay or spoil a move. `Mouse` jumps to the piece and its square, clicks,
  and is back within a tenth of a second at the place where the hand has moved the pointer by then
  (`_follow`). On a Mac and on Windows every click event carries its own position. Only a button the user holds
  down makes it wait. The switch and Esc (`Escape`) turn it off.
