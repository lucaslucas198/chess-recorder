import random

import chess
import numpy as np
import pytest

from chess_recorder.vision import PieceReader, find_board, last_mover, side_lean, to_placement

from conftest import THEMES, draw


def played(seed, plies):
    rng, board = random.Random(seed), chess.Board()
    for _ in range(plies):
        if board.is_game_over():
            break
        board.push(rng.choice(list(board.legal_moves)))
    return board


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("side", [240, 467, 720, 1003])
def test_finds_board_on_a_busy_screen(theme, side):
    screen = draw(played(side, 30), side=side, theme=theme, canvas=(1600, 1100), at=(211, 57))
    noise = np.random.default_rng(1).integers(0, 255, (300, 300, 3), np.uint8)
    screen[750:1050, 1250:1550] = noise
    found = find_board(screen)
    assert found is not None
    assert abs(found.x - 211) < 2 and abs(found.y - 57) < 2 and abs(found.size - side) < 3


def test_no_board_no_answer():
    assert find_board(np.random.default_rng(2).integers(0, 255, (700, 900, 3), np.uint8)) is None
    assert find_board(np.full((700, 900, 3), 200, np.uint8)) is None


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("side", [280, 555, 900])
def test_learns_then_reads_every_square(theme, side, bottom):
    start = draw(chess.Board(), bottom, side, theme)
    assert PieceReader.starting_side(start) == bottom
    reader = PieceReader()
    reader.learn(start, bottom)
    assert reader.ready
    for seed in range(12):
        board = played(seed, 12 + 7 * seed)
        symbols = reader.read_symbols(draw(board, bottom, side, theme))
        assert to_placement(symbols, bottom) == board.piece_map(), board.fen()


def test_other_positions_are_not_taken_for_the_start():
    board = chess.Board()
    board.push_san("Nf3")
    assert PieceReader.starting_side(draw(board)) is None


@pytest.mark.parametrize("bottom", [chess.WHITE, chess.BLACK])
def test_side_and_last_mover(bottom):
    reader = PieceReader()
    reader.learn(draw(chess.Board(), bottom), bottom)
    seen = set()
    for seed in range(14):
        board = played(seed, 6 + seed)
        image = draw(board, bottom)
        symbols = reader.read_symbols(image)
        assert (side_lean(symbols) > 1) == (bottom == chess.WHITE)
        mover = last_mover(image, symbols)
        assert mover in (None, not board.turn)
        seen.add(mover)
        assert last_mover(draw(board, bottom, highlight=False), symbols) is None
    assert {chess.WHITE, chess.BLACK} <= seen


def test_templates_survive_a_restart(tmp_path):
    reader, again = PieceReader(), PieceReader()
    reader.learn(draw(chess.Board()), chess.WHITE)
    reader.save(tmp_path / "p.npz")
    assert again.load(tmp_path / "p.npz")
    board = played(5, 25)
    assert to_placement(again.read_symbols(draw(board)), chess.WHITE) == board.piece_map()
    assert not PieceReader().load(tmp_path / "missing.npz")


def test_picks_the_big_board_over_a_thumbnail():
    screen = draw(played(1, 20), side=560, canvas=(1400, 800), at=(700, 100))
    screen[50:370, 20:340] = draw(chess.Board(), side=320)
    found = find_board(screen)
    assert abs(found.x - 700) < 2 and abs(found.size - 560) < 3
