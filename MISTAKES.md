# Mistakes, and how not to make them again

Read this before changing anything. Newest first. One entry: what went wrong, and the rule.

- **A new network looked perfect and wasn't.** It read all the user's pictures right, but was sure and wrong
  about White and Black in sets it had never seen, more often than the old one. Rule: before a network goes
  out, quiz the old and the new one on sets neither was trained on, and count wrong answers apart from unsure ones.
- **On boards that glow and spark the app stopped seeing anything.** It waited for a still picture that
  never came, and one unclear square threw the whole reading away. It was only ever tried on boards at
  rest. Rule: try it on a board that never stops moving, with things lying over the pieces.
- **Two piece sets were drawn wrong for the training.** Qt left out some fills, so black men looked
  white, and the sets were left out as "bad" instead of being looked at. Rule: look at the overview
  picture of the training data; if the network can't learn a set, first check the set.
- **Windows hid mistakes that only a real Windows shows.** White title bars, networks that would not
  load from a folder with special letters, and a check that looked before the update was there. Rule:
  a new system is tried on that system, with the installed app and a look at the pictures, before
  anybody is told it works.
- **Auto-play gave up whenever the user moved the mouse.** Letting go was meant as a courtesy, but
  they wanted to go on using the mouse while it plays. Rule: "don't lock my mouse" means both work at
  once. Test it with a mouse that never keeps still, for whole games.
- **A check stopped at an answer instead of looking at the result.** Asked to quit, a Qt app tells the
  Mac "canceled" and closes a moment later; the script took that for a failure. Rule: a check looks at
  what happened (is it closed, is the new version there), not at what a command says about it.
- **"Restart to update" was cut off when More was already open.** Rule: whatever appears inside a
  `Fold` calls its `fit()`, and every state of the window is looked at in a picture before a release.
- **The update was downloaded but never put in place.** That step ran inside the app while it closed,
  and on a real Mac it never came to it. Rule: work that must happen after the app is gone belongs in
  a helper beside it, which also covers a crash or a forced quit.
- **The switch moved away from under the pointer.** The name of the opening appeared above it and
  pushed it down, just when someone wanted to click it. Rule: during a game nothing above a control
  may change its height; lines that come and go get a fixed place.
- **Speed 0.3 took 0.8 seconds.** The setting covered only the arrow and the mouse; noticing the
  move, waiting, fading and thinking came on top, and the test measured only our own part. Rule: a
  number the user sets is measured from outside, in the real app, the way the user would time it.
- **Auto-play could hardly be switched off.** It overwrote the user's hand 80 times a second, looked
  for it only between two glides, left the pointer on the board, and switched itself off when it did
  notice, so the user's click switched it on again. Rule: whatever takes over the mouse or keyboard
  must be tried with someone fighting it, in the middle of the action, not only watched at work.
- **A release stopped because the tests crashed on a Mac.** The glass code had gone to `main` with
  `[skip ci]`, and the tests had only run on Linux. Offscreen Qt has no real Mac window, and asking
  for one crashed. Rule: run a change that calls into macOS on a Mac (a `try-` branch) before it
  goes to `main`.
- **Two sessions worked on the same files at once.** One nearly released the other's half-finished
  look. Rule: before pushing, fetch and look at what is new; if another session is at work, ask the
  user which one finishes.
- **Glass made the window busier.** Outlines and shading on every button, and extra lines of text,
  took away the clean look the user liked. Rule: a new look may not add outlines, shading or words;
  put a picture of the released window beside the new one, and show the user before a release.
- **The first glass was almost black.** It looked right in a mock-up here, but Apple's glass darkens
  on its own. Rule: judge looks that the system draws on pictures from a real Mac.
- **The gambit window skipped the glass.** It had its own `showEvent` and never called the one it
  inherits. Rule: when a window overrides a Qt event, call `super()` first, and look at every
  window after changing what they share.
- **Glass was invisible on see-through windows.** Qt does not paint a styled background on a
  translucent top-level window. Rule: look at a picture of the result; a style that is accepted
  without an error can still paint nothing.
- **Strength was measured with the wrong engine.** An old Stockfish on the system was picked up
  instead of version 19. Rule: print which engine runs before measuring anything.
- **A redesign was made that nobody wanted.** It had to be taken back. Rule: when a request about
  the look can mean several things, ask, or show a picture first.
- **Highlights covered the pieces.** Rule: nothing may cover the piece that moves or the piece it
  takes; `arrow_mask` and its test guard this.
- **The first click was lost and Auto-play missed.** On a Mac the first click on a window behind
  another only brings it to the front. Rule: hand the front back to the browser (`focus.give_back`)
  and never raise our windows during play.
- **It showed moves for the wrong side.** Rule: the user's men are always at the bottom; work this
  out on every reading.
- **The install steps failed for the user.** They relied on Homebrew, on a login and on being in
  the right folder. Rule: one line to paste that works from any folder with nothing installed.
