# Handoff

For whoever goes on with this in a new session. Read this first, then `CLAUDE.md` (how it is
built) and `MISTAKES.md` (what went wrong and the rule from it). Keep it short and true: change it
at the end of every session.

## The goal

A very simple, good-looking helper for chess on the screen. It finds the board, shows Stockfish's
best move as an arrow, only for the pieces at the bottom, and can play the move with the mouse. It
should feel fast, calm and finished.

## The rules

- **Look:** the clean, flat, dark window. No outlines, shading, glow or extra lines of text. The
  arrow and frame never cover a piece. A knight's arrow turns a corner. The icon shows the piece to
  move, without letters.
- **Simple first:** one switch, one Move time bar (two knobs), one row for strength. Anything new has to earn its place.
- **The mouse belongs to the user.** They go on using it while Auto-play plays, and moving it never
  stops a move. Esc switches Auto-play off.
- **A number in the window is a promise.** Move time 4 to 5 means 4 to 5 seconds from their move to ours.
- **Move time is a range** and each move picks a random time in it: the user asked for this in 1.6.1.
  The app is for bots, practice and studying your own games.
- **Not built, on purpose:** "human-like" mouse movement or anything else made to fool a site's checks.
- Ask when something is unclear. Use plain words. Say what was tested and what was not.
- Try it for real (a browser, a real Mac through a `try-` branch), not only in unit tests.
- Push finished work without asking; no pull requests. A new `__version__` on `main` is a release:
  follow `.claude/skills/release/SKILL.md`.

## What was tried and did not work

- A green, "less AI-looking" redesign, and glass with rims and shading: both felt messier. Undone.
- Switching Auto-play off when the user touches the mouse: their click then switched it on again.
- Auto-play that waits until the hand is still: it hardly played any more.
- An arrow that grows out of its frame: too slow.
- A speed setting that covered only the mouse: 0.3 took 0.8 seconds in real life.
- Highlights on the target square and thick frames: they hid the pieces.
- Glass code sent out without running it on a Mac: it crashed the tests and stopped a release.
- Two sessions working on `main` at once: one session finishes, the other hands over.

## Where it stands, and what is next

See the top of the [releases](https://github.com/lucaslucas198/chess-recorder/releases) for what is out.

1.10.0 reads boards with effects on them (tints, gradients, glow, icons, hats, crowns), boards that never rest, and
many more piece sets. 1.9.0 is the first Windows version: installer, updates by themselves, and the same app. 1.8.0 teaches the app what to answer after each gambit. 1.7.0 makes the Elo numbers Chess.com ratings, fitted to real games. 1.6.2 lets Move time go down to 0.1 seconds (measured in a browser here: 0.12). 1.6.1 brought: a Move time range with a random time for each move, Auto-play beside a moving mouse,
an arrow without animation, a frame that is exactly the square, and a second arrow (More >
Second-best move). There is no 1.6.0 release: 1.6.1 replaced it before it came out. 1.5.1 brought Esc, a Speed that is kept,
"Match them" playing 100 points above the opponent, and updates that come by themselves. Only for
Apple silicon: the user dropped Intel Macs.

Still open:

- Nobody has confirmed yet how it does on the user's own Mac: move time at 0.3, the feel of the mouse,
  and that the permissions stay on after the first update that comes by itself.
- Chess.com and Lichess themselves were never tested, only a practice page that behaves like them.
- At Speed 0.3 a slow, busy test Mac took 0.37 seconds in the middle (0.22 to 0.44, the first move 0.70).
- Releases are now built and tried on macOS 26 only: for an hour GitHub had no free Mac with macOS 15.
  The programs inside ask for the same macOS versions as before.
- Windows was tried on GitHub's machines (Server 2025, which looks like Windows 11, and Server 2022, close to 10):
  whole games against a practice page at 100 % and 150 % size, install, update, removal. Not tried:
  somebody's own PC, Smart App Control, antivirus programs, Windows on ARM.
- To try Windows again: the branch `try-windows` has a workflow and the live test in `try/`.
- Not tried: several screens.
- Set Elo was fitted to Chess.com games in 1.7.0. Above 2700 it may be 200 points off. No games against
  people were played to confirm it.
- The piece reader: White and Black can still be mixed up in a set it has never seen (`mixed_up` in `ai.py` catches
  most of it). Test a new network on sets it was not trained on, not only on the user's pictures.
- The user's own screenshots and piece pictures are private: they are not in this repository.
