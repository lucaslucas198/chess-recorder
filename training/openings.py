"""Build chess_recorder/openings.json from Lichess's opening names (CC0).

Usage: openings.py CHECKOUT_OF_lichess-org/chess-openings STOCKFISH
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
    for path in sorted(source.glob("?.tsv")):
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
        with chess.engine.SimpleEngine.popen_uci(stockfish) as engine:
            info = engine.analyse(board, chess.engine.Limit(time=6))
        color = chess.WHITE if side == "w" else chess.BLACK
        points = info["score"].pov(color).score(mate_score=10000)
        print(f"{name:24} {points/100:+.2f}  = {known.get(board.epd()) or named(ucis)}", flush=True)
        return dict(name=name, white=side == "w", against=against, moves=ucis, idea=idea,
                    score=round(points / 100, 1))

    with ThreadPoolExecutor(4) as pool:
        gambits = list(pool.map(score, GAMBITS))
    target = Path(__file__).resolve().parent.parent / "chess_recorder" / "openings.json"
    target.write_text(json.dumps({"gambits": gambits, "names": names}, separators=(",", ":")),
                      encoding="utf-8")
    print(len(names), "openings,", target.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
