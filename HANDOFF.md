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
- **Simple first:** one switch, one Speed bar, one row for strength. Anything new has to earn its place.
- **The mouse belongs to the user.** Auto-play lets go at once, and Esc switches it off.
- **A number in the window is a promise.** Speed 0.3 means 0.3 seconds from their move to ours.
- **Not built, on purpose:** random move times, "human-like" moves, or anything else that hides
  engine help from other players. The app is for bots, practice and studying your own games.
- Ask when something is unclear. Use plain words. Say what was tested and what was not.
- Try it for real (a browser, a real Mac through a `try-` branch), not only in unit tests.
- Push finished work without asking; no pull requests. A new `__version__` on `main` is a release:
  follow `.claude/skills/release/SKILL.md`.

## What was tried and did not work

- A green, "less AI-looking" redesign, and glass with rims and shading: both felt messier. Undone.
- Switching Auto-play off when the user touches the mouse: their click then switched it on again.
- A speed setting that covered only the mouse: 0.3 took 0.8 seconds in real life.
- Highlights on the target square and thick frames: they hid the pieces.
- Glass code sent out without running it on a Mac: it crashed the tests and stopped a release.
- Two sessions working on `main` at once: one session finishes, the other hands over.

## Where it stands, and what is next

See the top of the [releases](https://github.com/lucaslucas198/chess-recorder/releases) for what is out.

1.5.1 is out (1.5.0 never was). It brought: a mouse that lets go, Esc, a Speed that is kept, "Match
them" playing 100 points above the opponent, and updates that come by themselves. A test Mac with
macOS 15 updated itself and kept the signature. Only for Apple silicon: the user dropped Intel Macs.

Still open:

- Nobody has confirmed yet how it does on the user's own Mac: speed at 0.3, the feel of the mouse,
  and that the permissions stay on after the first update that comes by itself.
- Chess.com and Lichess themselves were never tested, only a practice page that behaves like them.
- Not tried: Windows, several screens.
- The highest Elo levels need longer than Speed 0.3 gives them, so they play below their number there.
- The piece reader could be trained again with all the board styles collected so far.
