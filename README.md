<p align="center"><img src="packaging/icon.png" width="120" alt=""></p>
<h1 align="center">Chess Recorder</h1>
<p align="center">Finds the chess board on your screen and shows your best move as an arrow, right on the board.</p>

<p align="center"><a href="#install-on-a-mac"><b>Mac</b></a> · <a href="#install-on-windows"><b>Windows</b></a> · <a href="#use-it"><b>Use it</b></a> · <a href="#if-something-is-off"><b>Help</b></a> · <a href="https://github.com/lucaslucas198/chess-recorder/releases/latest"><b>Downloads</b></a></p>

![The arrow on a board, with the control window](docs/screenshot.png)

- **Finds the board by itself**, at the start or in the middle of a game, White or Black
- **Reads wild boards**: coloured, glowing or sparkling, with icons, hats or crowns on the pieces
- **Stockfish 19** picks the move, at full strength or at an Elo you choose
- **85 gambits** with pictures, offered when they fit the position
- **Learns from your games**: how each gambit goes for you, and the moves that cost you before
- **Auto-play** that clicks the piece, then the square, as fast as you like
- **Confetti** when you win, and a king that falls over when you lose
- **An icon that plays along**: in the Dock or taskbar it shows the piece to move
- **Win bar** beside the board, and every game saved as PGN

## Install on a Mac

Open **Terminal** (press ⌘ Space, type *Terminal*, press Return), paste this line and press Return:

```bash
curl -fsSL https://raw.githubusercontent.com/lucaslucas198/chess-recorder/main/install.sh | bash
```

The app lands in Applications and opens. Everything it needs is inside, Stockfish
included. It removes any other copy of the app and keeps your saved games. Needs macOS 14
or newer and a Mac with Apple silicon (M1 or newer; Apple menu > About This Mac shows the chip).

**Updates come by themselves.** The app looks for a new version on GitHub, downloads it while you
play and puts it in place when you close the app. To have it at once, press **More > Restart to
update**.

On the first start the app asks for two permissions, one after the other. Your
Mac only lets **you** switch them on:

| Permission | What it is for |
| --- | --- |
| Screen Recording | Seeing the board. The app restarts once after this. |
| Accessibility | Only for Auto-play. You can skip it. |

They stay on after an update.

### Download it yourself

1. Get the `.dmg` file from [Downloads](https://github.com/lucaslucas198/chess-recorder/releases/latest).
2. Open it and drag Chess Recorder onto Applications.
3. Open the app. Your Mac says it can't check it, because the app doesn't have
   Apple's paid developer signature. Go to **System Settings > Privacy & Security**,
   scroll down and press **Open Anyway**
   ([Apple's guide](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unidentified-developer-mh40616/mac)).

The Terminal line is the better way: it skips step 3, and your Mac keeps the permissions when the
app updates. It skips step 3 because macOS only makes that check on files from
a browser. You can read [what it does](install.sh) first; it is short.

## Install on Windows

Open **PowerShell** (press the Windows key, type *PowerShell*, press Enter), paste this line and
press Enter:

```powershell
irm https://raw.githubusercontent.com/lucaslucas198/chess-recorder/main/install.ps1 | iex
```

The app opens, and you find it in the Start menu and on the desktop. It needs no administrator and
asks for no permissions. Needs 64-bit Windows 10 (version 1809) or newer. Updates come by
themselves, as on a Mac. You can read [what the line does](install.ps1) first; it is short.

Or get `Chess-Recorder-Windows.exe` from
[Downloads](https://github.com/lucaslucas198/chess-recorder/releases/latest) and open it. Windows may
say it protected your PC, because the app has no paid signature: press **More info > Run anyway**.
If **Smart App Control** is on, Windows may block the app altogether, whichever way you install it
([how it decides](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions)).

## Linux, or from the code

Install [Python](https://www.python.org/downloads/) 3.9 or newer, then
[download the code](https://github.com/lucaslucas198/chess-recorder/archive/refs/heads/main.zip),
unzip it and run this in the folder. The first start installs the rest.

```bash
python3 run.py
```

On Linux it needs X11, not Wayland. On Windows type `py run.py`.

## Use it

<p align="center"><img src="docs/menu.png" width="330" alt="The menu with its Start button"></p>

1. Press **Start**, or any key. Esc closes the app.
2. Open a chess board. When it is your turn, a frame shows the piece to move, and
   an arrow leads to its square. A knight's arrow turns a corner. Your pieces are the ones
   at the bottom.
3. Play the move. The arrow stays until you have.

**Auto-play** makes the moves with a quick click. You can go on using your mouse meanwhile: the
pointer is away for about a tenth of a second and comes back to your hand. It only waits while you
hold the button down. To switch it off, press **Esc** or click the switch.

**Move time** is the time from your opponent's move to yours, as a range between 0.1 and 10
seconds. Every move takes a random time inside it, such as somewhere from 4 to 5 seconds. Drag
the two knobs, or type the numbers and press Return. Put both on the same number for a steady
speed. Stockfish thinks inside that time, so very fast settings leave it less.

**Strength** has three settings:

- **Full**: the best Stockfish can do.
- **Match them**: a little better than your opponent. The app reads their rating on the screen and
  plays 100 points above it, which should win about six points out of ten.
- **Set Elo**: any number from 400 to 3190, with the slider or by typing it.

The numbers mean **Chess.com** ratings. They come from about 25,000 positions out of 4,000 real rated
games there, blitz and rapid: at 1200 the app gives away as much as 1200 players do in the same
positions. On games that were not used for this it is 9% off on average (it was 26% before). It is
least certain above 2700. On other sites the same number can mean something else; Lichess ratings
usually run higher.

**Gambits** has 85 to pick from, 50 for White and 35 for Black, each played through
on a small board, plus a search through 3,865 opening lines. The arrow turns orange and follows the gambit
for as long as your opponent goes along. After that it knows what people usually reply and the best
answer to it: 3,396 answers, learned from the 362,000 times these gambits came up in
real games and checked by Stockfish. The buttons under
a gambit show those replies and how often they come; press one to see it played. "Sound", "Tricky" and "Risky" come from
Stockfish's score.

![Picking a gambit](docs/gambits.png)

**More** has a switch for a second arrow, your recorded game, your results so far, and buttons to
correct the app when it has your color or the turn wrong.

**Second-best move** adds a purple arrow for the next best move. Below full strength the blue arrow
is the move that fits the level you chose, so the purple one can be the stronger of the two.

The app learns only from games it recorded itself. It shows your record with a
gambit, offers the ones that go well for you first, and tells you when you are
back in a position where a move cost you before. A game that stops early counts
as won or lost when one side was clearly winning.

The effects at the end play when the game is decided on the board, by checkmate or
a draw. The app can't see that someone resigned or ran out of time.

![The end of a won game](docs/victory.png)

Engine help in games against other people breaks the rules of
[Chess.com](https://www.chess.com/legal/fair-play) and
[Lichess](https://lichess.org/terms-of-service). Use it against bots, to
practice, or to look at your own games.

The app's icon plays along in the Dock or taskbar: the piece to move
(orange for a gambit), a gold king when you win, a fallen one when you lose. The knight
in the Mac's menu bar, or beside the clock on Windows, has Auto-play, Pause and Quit close at hand.

<img src="docs/icons.png" width="520" alt="The icon showing the piece to move, a gambit, a win and a loss">

## If something is off

| Problem | What to do |
| --- | --- |
| No board found | Press **Select it by hand** and drag a square around the board. |
| It asks for a permission that is already on | Quit the app and open it again. If that doesn't help, run the install line again. |
| "Can't read the board" | Very unusual pieces. Open a new game once and it learns them. |
| Arrow for the wrong color | Can happen if you start in an endgame. **More > I play White** (or Black). |
| It thinks it's the wrong turn | **More > It's my turn** (or their turn). The next move also corrects it. |
| Their rating isn't found | It has to be visible above the board or beside its top half. Or set the Elo yourself. |
| No arrow in a full-screen app | Use a normal window. |

Something else? [Open an issue](https://github.com/lucaslucas198/chess-recorder/issues/new) with a screenshot.

It works with boards seen straight from above, not tilted 3D boards or photos,
and not with pieces that look the same for both colors.

**Privacy:** everything happens on your computer. The app goes online only to ask GitHub for a
new version, and sends nothing about you or your games. Your games are in
`~/Library/Application Support/Chess Recorder` on a Mac and in `%APPDATA%\Chess Recorder` on Windows.

**Uninstall:** on a Mac move Chess Recorder from Applications to the Trash; on Windows use
**Settings > Apps > Installed apps**. Your games stay until you delete that folder too.

## For developers

See [CLAUDE.md](CLAUDE.md) for the layout and [training](training/README.md) for
how the networks were made. GitHub tests every change on a Mac and on Windows and builds the
downloads; a new number in `chess_recorder/__init__.py` publishes a new version, which every
installed app then fetches.

Free software under the [GNU GPL 3](LICENSE), like Stockfish and python-chess,
which it contains ([full list](packaging/THIRD-PARTY.md)). Opening names come from
[lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (public domain).
