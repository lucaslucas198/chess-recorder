"""Build chess_recorder/openings.json from Lichess's opening names (CC0).

Usage: openings.py CHECKOUT_OF_lichess-org/chess-openings STOCKFISH
With "-" for the checkout, the names already in openings.json are used.
Scores that are in there are kept; delete the file's "gambits" to redo them.
The gambits below must exist in that data; Stockfish supplies their scores.
"""
import csv, json, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import chess
import chess.engine

# name, who plays it, against, moves, idea
GAMBITS = [
    ("Alien Gambit", "w", "Caro-Kann", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nf6 Ng5 h6 Nxf7", "Give up a knight on f7 to drag the king out, then develop with Nf3 and look for Ne5+."),
    ("Evans Gambit", "w", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 Bc5 b4", "Offer the b-pawn to win time with c3 and d4 and take over the center."),
    ("King's Gambit", "w", "1...e5", "e4 e5 f4", "Offer the f-pawn to open the f-file and build a big center with d4."),
    ("Danish Gambit", "w", "1...e5", "e4 e5 d4 exd4 c3", "Give up pawns so both bishops get open lines toward the king."),
    ("Vienna Gambit", "w", "1...e5", "e4 e5 Nc3 Nf6 f4", "Like the King's Gambit, but with the knight already helping on c3."),
    ("Scotch Gambit", "w", "1...e5", "e4 e5 Nf3 Nc6 d4 exd4 Bc4", "Leave the d4-pawn for now and aim the bishop at f7."),
    ("Fried Liver Attack", "w", "Two Knights", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7", "Give up a knight on f7 so the king has to walk into the center."),
    ("Halloween Gambit", "w", "Four Knights", "e4 e5 Nf3 Nc6 Nc3 Nf6 Nxe5", "Give a knight for a pawn, then chase the knights away with d4 and e5."),
    ("Cochrane Gambit", "w", "Petrov", "e4 e5 Nf3 Nf6 Nxe5 d6 Nxf7", "Give a knight for two pawns and a king that can no longer castle."),
    ("Smith-Morra Gambit", "w", "Sicilian", "e4 c5 d4 cxd4 c3", "Give up a pawn for fast development and open c- and d-files."),
    ("Wing Gambit", "w", "Sicilian", "e4 c5 b4", "Pull the c-pawn away from the center, then play d4."),
    ("Milner-Barry Gambit", "w", "French", "e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3 Qb6 Bd3", "Let the d4-pawn go in return for quick development and an attack."),
    ("Blackmar-Diemer Gambit", "w", "1...d5", "d4 d5 e4 dxe4 Nc3 Nf6 f3", "Give up a pawn to open the e- and f-files for a direct attack."),
    ("Tennison Gambit", "w", "Scandinavian", "e4 d5 Nf3 dxe4 Ng5", "Leave the e-pawn and jump at f7 with the knight."),
    ("Queen's Gambit", "w", "1...d5", "d4 d5 c4", "Offer the c-pawn to pull Black's d-pawn off the center."),
    ("Göring Gambit", "w", "Scotch", "e4 e5 Nf3 Nc6 d4 exd4 c3", "Offer the c-pawn too. If Black takes, the knight comes to c3 and every piece gets out fast."),
    ("Urusov Gambit", "w", "Bishop's Opening", "e4 e5 Bc4 Nf6 d4 exd4 Nf3", "Leave the pawn on d4 and develop. If Black takes on e4, Qxd4 hits the knight and g7."),
    ("Italian b4 Gambit", "w", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4 exd4 b4", "Chase the bishop from c5 first and keep the center moving. Also called the Dubov Italian."),
    ("Deutz Gambit", "w", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 Bc5 O-O Nf6 d4", "Castle, then give the d-pawn to open the center while Black's king is still in it."),
    ("Nakhmanson Gambit", "w", "Two Knights", "e4 e5 Nf3 Nc6 Bc4 Nf6 d4 exd4 O-O Nxe4 Nc3", "Offer a knight on c3. If Black takes it, Bxf7+ and Qd5+ win one back and the king is out."),
    ("Jerome Gambit", "w", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 Bc5 Bxf7+", "Give the bishop on f7 at once, then Nxe5+ and Qh5+. Pure fun, and very risky."),
    ("Belgrade Gambit", "w", "Four Knights", "e4 e5 Nf3 Nc6 Nc3 Nf6 d4 exd4 Nd5", "Jump to d5 with the knight instead of taking back on d4."),
    ("Boden-Kieseritzky Gambit", "w", "Petrov", "e4 e5 Nf3 Nf6 Bc4 Nxe4 Nc3", "Let the e-pawn go. After Nxc3 dxc3 the lines are open and you are ahead in development."),
    ("Bishop's Gambit", "w", "1...e5", "e4 e5 f4 exf4 Bc4", "Aim at f7 first and don't mind Qh4+: the king is fine on f1."),
    ("Muzio Gambit", "w", "King's Gambit", "e4 e5 f4 exf4 Nf3 g5 Bc4 g4 O-O", "Castle and let the knight on f3 go. The f-file opens against Black's king."),
    ("Kieseritzky Gambit", "w", "King's Gambit", "e4 e5 f4 exf4 Nf3 g5 h4 g4 Ne5", "Break up Black's pawns with h4, then put the knight on e5."),
    ("Allgaier Gambit", "w", "King's Gambit", "e4 e5 f4 exf4 Nf3 g5 h4 g4 Ng5", "Go to g5 with the knight. After h6 it takes on f7 and drags the king out."),
    ("Hamppe-Muzio Gambit", "w", "Vienna", "e4 e5 Nc3 Nc6 f4 exf4 Nf3 g5 Bc4 g4 O-O", "The Muzio with a knight already on c3: castle and let the other knight go."),
    ("Steinitz Gambit", "w", "Vienna", "e4 e5 Nc3 Nc6 f4 exf4 d4", "Take the center and let Black check on h4. The king simply goes to e2."),
    ("Shirov Gambit", "w", "Philidor", "e4 e5 Nf3 d6 d4 Nd7 Nc3 Ngf6 g4", "Throw the g-pawn at the knight. If it takes, the g-file is yours."),
    ("Morphy Gambit", "w", "Sicilian", "e4 c5 d4 cxd4 Nf3", "Develop the knight instead of taking back on d4, and play c3 next."),
    ("Portsmouth Gambit", "w", "Sicilian 2...Nc6", "e4 c5 Nf3 Nc6 b4", "Offer the b-pawn, then win time with c3 and d4."),
    ("French Wing Gambit", "w", "French", "e4 e6 Nf3 d5 e5 c5 b4", "Pull the c-pawn away so that your pawn on e5 stays strong."),
    ("Diemer-Duhm Gambit", "w", "French", "e4 e6 d4 d5 c4", "Hit d5 and let the e-pawn go for quick development."),
    ("Alapin Gambit", "w", "French", "e4 e6 d4 d5 Be3", "Let the e-pawn go, then open the f-file with Nd2 and f3."),
    ("Nimzowitsch Gambit", "w", "French Advance", "e4 e6 d4 d5 e5 c5 Qg4 cxd4 Nf3", "Bring the queen to g4 early and leave d4 for play on the kingside."),
    ("Winckelmann-Reimer Gambit", "w", "French Winawer", "e4 e6 d4 d5 Nc3 Bb4 a3 Bxc3+ bxc3 dxe4 f3", "Black gave up the dark-squared bishop. Open the f-file and attack."),
    ("Von Hennig Gambit", "w", "Caro-Kann", "e4 c6 d4 d5 Nc3 dxe4 Bc4", "Leave the e-pawn, point the bishop at f7, then open lines with f3."),
    ("Rasa-Studier Gambit", "w", "Caro-Kann", "e4 c6 d4 d5 Nc3 dxe4 f3", "Offer a second pawn on f3 to open the f-file, as in the Blackmar-Diemer."),
    ("Ulysses Gambit", "w", "Caro-Kann", "e4 c6 d4 d5 Nf3 dxe4 Ng5", "Let the e-pawn go and jump to g5, looking at both e4 and f7."),
    ("Hector Gambit", "w", "Caro-Kann", "e4 c6 Nc3 d5 Nf3 dxe4 Ng5", "Both knights go for the pawn on e4, and one of them also looks at f7."),
    ("Martian Gambit", "w", "Caro-Kann 4...Bf5", "e4 c6 d4 d5 Nd2 dxe4 Nxe4 Bf5 Ng5 Bg6 N1f3 h6 Ne6", "Answer h6 with a knight on e6. If Black takes it, Ne5 hits the bishop on g6."),
    ("Leonhardt Gambit", "w", "Scandinavian 3...Qa5", "e4 d5 exd5 Qxd5 Nc3 Qa5 b4", "Offer the b-pawn to win time against the queen."),
    ("Krejcik Gambit", "w", "Alekhine", "e4 Nf6 Bc4 Nxe4 Bxf7+", "Give the bishop on f7. Qh5+ and Qd5+ then pick up the knight on e4."),
    ("Staunton Gambit", "w", "Dutch", "d4 f5 e4", "Offer the e-pawn and use the time to attack a loosened king."),
    ("Lisitsyn Gambit", "w", "Dutch, after 1.Nf3", "Nf3 f5 e4", "Offer the e-pawn, then jump to g5 with the knight."),
    ("Hübsch Gambit", "w", "1...Nf6", "d4 Nf6 Nc3 d5 e4", "Offer the e-pawn. After two trades on e4 you develop quickly."),
    ("Gibbins-Weidenhagen Gambit", "w", "1...Nf6", "d4 Nf6 g4", "Throw the g-pawn at the knight, then take the center while it is away."),
    ("Geller Gambit", "w", "Slav", "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4 e4", "Take the whole center and let Black hold on to the c-pawn."),
    ("Marshall Gambit", "w", "Semi-Slav", "d4 d5 c4 e6 Nc3 c6 e4", "Strike with e4 at once. After Bb4+ you can leave the d-pawn for quick play."),
    ("Stafford Gambit", "b", "Petrov", "e4 e5 Nf3 Nf6 Nxe5 Nc6", "Give up a pawn for quick development and many traps around f2."),
    ("Englund Gambit", "b", "1.d4", "d4 e5", "Give up a pawn on move one and set traps with Nc6 and Qe7."),
    ("Budapest Gambit", "b", "1.d4 and 2.c4", "d4 Nf6 c4 e5", "Offer the e-pawn, then win it back with Ng4."),
    ("Albin Countergambit", "b", "Queen's Gambit", "d4 d5 c4 e5 dxe5 d4", "Give up a pawn for a strong, annoying pawn on d4."),
    ("Benko Gambit", "b", "1.d4 and 2.c4", "d4 Nf6 c4 c5 d5 b5", "Give up a pawn for long pressure on the a- and b-files."),
    ("Traxler Counterattack", "b", "Italian with Ng5", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 Bc5", "Ignore the threat to f7 and attack f2 instead."),
    ("Schliemann Defense", "b", "Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5 f5", "Hit the center with the f-pawn right away."),
    ("Marshall Attack", "b", "Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 O-O c3 d5", "Give up the e-pawn for a lasting attack on White's king."),
    ("Icelandic Gambit", "b", "Scandinavian 2.exd5", "e4 d5 exd5 Nf6 c4 e6", "Give up a pawn to open lines and develop quickly."),
    ("Elephant Gambit", "b", "2.Nf3", "e4 e5 Nf3 d5", "Strike in the center at once instead of defending e5."),
    ("Latvian Gambit", "b", "2.Nf3", "e4 e5 Nf3 f5", "A King's Gambit with the colors swapped, and very risky."),
    ("Falkbeer Countergambit", "b", "King's Gambit", "e4 e5 f4 d5", "Counter in the center instead of taking on f4, then push on to e4."),
    ("Rousseau Gambit", "b", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 f5", "Hit e4 with the f-pawn before White has castled."),
    ("Blackburne Shilling Gambit", "b", "Italian Game", "e4 e5 Nf3 Nc6 Bc4 Nd4", "Leave e5 as bait. If White takes it, Qg5 hits the knight and g2."),
    ("Ulvestad Variation", "b", "Two Knights with Ng5", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 b5", "Hit the bishop with the b-pawn instead of taking back on d5."),
    ("Philidor Countergambit", "b", "2.Nf3", "e4 e5 Nf3 d6 d4 f5", "Hit e4 with the f-pawn instead of holding on to e5."),
    ("Ponziani Countergambit", "b", "Ponziani", "e4 e5 Nf3 Nc6 c3 f5", "Hit e4 at once: White's own pawn on c3 keeps the knight from helping."),
    ("Calabrese Countergambit", "b", "Bishop's Opening", "e4 e5 Bc4 f5", "Hit e4 with the f-pawn on move two."),
    ("Spanish Countergambit", "b", "Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5 d5", "Open the center on move three and develop quickly."),
    ("Portuguese Gambit", "b", "Scandinavian 2.exd5", "e4 d5 exd5 Nf6 d4 Bg4", "Let the pawn on d5 live and get the pieces out fast."),
    ("Blackburne Gambit", "b", "Scandinavian 2.exd5", "e4 d5 exd5 c6", "Offer the c-pawn. If White takes, the knight comes to c6 with free play."),
    ("Tal Gambit", "b", "Sicilian 2.f4", "e4 c5 f4 d5 exd5 Nf6", "Leave d5 for now and develop. White's f-pawn has loosened the king."),
    ("From's Gambit", "b", "1.f4", "f4 e5", "Give a pawn or two. After d6 and Bxd6 you already threaten Qh4+."),
    ("Hartlaub-Charlick Gambit", "b", "1.d4", "d4 e5 dxe5 d6", "The Englund with d6: offer the pawn again to free both bishops."),
    ("Lazard Gambit", "b", "1.d4 and 2.Nd2", "d4 Nf6 Nd2 e5", "Offer the e-pawn while the knight on d2 blocks White's queen and bishop."),
    ("Steinitz Countergambit", "b", "London System", "d4 d5 Bf4 c5", "Hit d4 at once. With the bishop gone from c1, the b2-pawn is loose."),
    ("Fajarowicz Gambit", "b", "1.d4 and 2.c4", "d4 Nf6 c4 e5 dxe5 Ne4", "The Budapest with the knight on e4, and tricks with Bb4+."),
    ("Blumenfeld Gambit", "b", "1.d4 and 2.c4", "d4 Nf6 c4 e6 Nf3 c5 d5 b5", "Offer the b-pawn to build a strong center with pawns on d5 and e6."),
    ("Adorjan Gambit", "b", "1.d4 and 2.c4", "d4 Nf6 c4 g6 d5 b5", "A Benko without c5: the b-pawn for open lines."),
    ("Schara Gambit", "b", "Queen's Gambit", "d4 d5 c4 e6 Nc3 c5 cxd5 cxd4", "Give up a pawn and develop while White's queen keeps moving."),
    ("Winawer Countergambit", "b", "Queen's Gambit", "d4 d5 c4 c6 Nc3 e5", "Strike in the center before White has developed."),
    ("Tartakower Gambit", "b", "Queen's Gambit", "d4 d5 c4 Nc6 Nc3 e5", "The Chigorin with e5: hit d4 a second time and open the center."),
    ("Lemberger Countergambit", "b", "Blackmar-Diemer", "d4 d5 e4 dxe4 Nc3 e5", "Turn the tables on a Blackmar-Diemer player and hit d4."),
    ("Ross Gambit", "b", "1.Nf3", "Nf3 e5", "Offer the e-pawn on move one to open the center."),
    ("Jaenisch Gambit", "b", "1.c4", "c4 b5", "Offer the b-pawn on move one to pull White's c-pawn away."),
]


def play(sans):
    board, ucis = chess.Board(), []
    for san in sans:
        move = board.parse_san(san)
        ucis.append(move.uci())
        board.push(move)
    return board, " ".join(ucis)


def main():
    source, stockfish = Path(sys.argv[1]), sys.argv[2]
    names, known = [], {}
    target = Path(__file__).resolve().parent.parent / "chess_recorder" / "openings.json"
    old = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    scores = {g["moves"]: g["score"] for g in old.get("gambits", [])}
    if sys.argv[1] == "-":
        names = old["names"]
        known = {epd: name for name, _moves, epd in names}
    for path in sorted(source.glob("?.tsv") if sys.argv[1] != "-" else ()):
        for row in csv.DictReader(path.open(encoding="utf-8"), delimiter="\t"):
            board, ucis = play(t for t in row["pgn"].split() if not t[0].isdigit())
            names.append([row["name"], ucis, board.epd()])
            known[board.epd()] = row["name"]

    def named(ucis):
        """The opening with these moves, or the shortest one that starts with them."""
        lines = [(len(moves), name) for name, moves, _ in names
                 if (moves + " ").startswith(ucis + " ")]
        return min(lines)[1] if lines else None

    # Check every line before spending time on scores.
    for name, side, _against, moves, _idea in GAMBITS:
        board, ucis = play(moves.split())
        assert board.epd() in known or named(ucis), f"{name} is not in the opening data"
        assert (len(board.move_stack) % 2 == 1) == (side == "w"), name

    def score(entry):
        name, side, against, moves, idea = entry
        board, ucis = play(moves.split())
        if ucis in scores:
            return dict(name=name, white=side == "w", against=against, moves=ucis, idea=idea,
                        score=scores[ucis])
        with chess.engine.SimpleEngine.popen_uci(stockfish) as engine:
            info = engine.analyse(board, chess.engine.Limit(time=6))
        color = chess.WHITE if side == "w" else chess.BLACK
        points = info["score"].pov(color).score(mate_score=10000)
        print(f"{name:24} {points/100:+.2f}  = {known.get(board.epd()) or named(ucis)}", flush=True)
        return dict(name=name, white=side == "w", against=against, moves=ucis, idea=idea,
                    score=round(points / 100, 1))

    with ThreadPoolExecutor(4) as pool:
        gambits = list(pool.map(score, GAMBITS))
    target.write_text(json.dumps({"gambits": gambits, "names": names}, separators=(",", ":")),
                      encoding="utf-8")
    print(len(names), "openings,", target.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
