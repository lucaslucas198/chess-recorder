"""The mouse plays the move, and lets go as soon as the user wants it."""
import math
from collections import deque

import pytest

from chess_recorder import screen
from chess_recorder.screen import Mouse, MouseClicked, MouseTaken

START, END, HOME = (300, 400), (300, 250), (700, 90)


class Pointer:
    """A mouse with a hand on it that pulls it `hand` pixels between our moves."""

    def __init__(self):
        self.at, self.hand, self.after = HOME, (0, 0), 0
        self.log, self.down, self.late = [], False, deque([HOME], maxlen=1)

    @property
    def position(self):
        if self.after <= 0:
            self.at = (self.at[0] + self.hand[0], self.at[1] + self.hand[1])
            self.late.append(self.at)
        return self.late[0]

    @position.setter
    def position(self, place):
        self.after -= 1
        self.at = place
        self.late.append(place)

    def press(self, _button):
        self.down = True
        self.log.append(("press", self.at))

    def release(self, _button):
        self.down = False
        self.log.append(("release", self.at))


@pytest.fixture
def mouse(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(screen.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(screen.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + max(s, 1e-4)))
    monkeypatch.setattr(screen, "button_down", lambda: False)
    hands = Mouse.__new__(Mouse)
    hands._button, hands._mouse, hands.clock = "left", Pointer(), clock
    hands._trail = deque(maxlen=8)
    hands.set_time(0.9)
    return hands


@pytest.mark.parametrize("drag", (False, True))
def test_plays_the_move_and_puts_the_pointer_back(mouse, drag):
    mouse.play(START, END, None, drag)
    clicks = [at for _what, at in mouse._mouse.log]
    assert clicks == ([START, END] if drag else [START, START, END, END])
    assert mouse._mouse.at == HOME and not mouse._mouse.down
    assert mouse.clock[0] < 0.9 + Mouse.HOME + 0.1


@pytest.mark.parametrize("seconds", (0.2, 0.7, 1.8))
def test_a_system_that_reports_late_is_not_taken_for_a_hand(mouse, seconds):
    mouse._mouse.late = deque([HOME], maxlen=4)
    mouse.set_time(seconds)
    mouse.play(START, END, None, False)
    assert len(mouse._mouse.log) == 4


@pytest.mark.parametrize("hand", ((5, 0), (-4, 4), (0, -6), (12, 9)))
@pytest.mark.parametrize("after", (0, 8, 30))
def test_lets_go_when_a_hand_pulls(mouse, hand, after):
    mouse._mouse.hand, mouse._mouse.after = hand, after
    with pytest.raises(MouseTaken):
        mouse.play(START, END, None, False)
    assert not mouse._mouse.down
    assert ("press", END) not in mouse._mouse.log


def test_a_piece_in_the_air_goes_back_to_its_square(mouse):
    mouse._mouse.hand, mouse._mouse.after = (7, 2), 30
    with pytest.raises(MouseTaken):
        mouse.play(START, END, None, True)
    (_, taken), (what, dropped) = mouse._mouse.log
    assert taken == START and what == "release" and math.dist(dropped, START) < 30


def test_stops_at_once_when_switched_off(mouse):
    with pytest.raises(MouseTaken):
        mouse.play(START, END, None, False, lambda: mouse.clock[0] > 0.1)
    assert mouse.clock[0] < 0.15 and not mouse._mouse.log


def test_a_click_in_the_middle_of_a_move_stops_it(mouse, monkeypatch):
    monkeypatch.setattr(screen, "button_down", lambda: 0.1 < mouse.clock[0] < 0.17)
    with pytest.raises(MouseClicked):
        mouse.play(START, END, None, False)
    assert not mouse._mouse.log


def test_its_own_clicks_do_not_stop_it(mouse, monkeypatch):
    monkeypatch.setattr(screen, "button_down", lambda: mouse._mouse.down)
    for drag in (False, True):
        mouse.play(START, END, None, drag)
    assert mouse._mouse.at == HOME


def test_a_click_on_the_way_back_counts_too(mouse, monkeypatch):
    monkeypatch.setattr(screen, "button_down",
                        lambda: mouse._mouse.down or len(mouse._mouse.log) == 4)
    with pytest.raises(MouseClicked):
        mouse.play(START, END, None, False)


@pytest.mark.parametrize("seconds", (0.1, 0.14, 0.45, 1.35))
def test_the_move_is_done_in_the_time_it_is_given(mouse, seconds):
    mouse.set_time(seconds)
    release, ends = mouse._mouse.release, []
    mouse._mouse.release = lambda b: (release(b), ends.append(mouse.clock[0]))
    mouse.play(START, END, None, False)
    assert abs(ends[-1] - seconds) < 0.035


def test_a_computer_that_sleeps_too_long_does_not_make_it_slow(mouse, monkeypatch):
    clock = mouse.clock
    monkeypatch.setattr(screen.time, "sleep",
                        lambda s: clock.__setitem__(0, clock[0] + (s + 0.025 if s else 1e-4)))
    for seconds in (0.13, 0.45, 1.35):
        mouse.set_time(seconds)
        ends, release = [], Pointer.release
        mouse._mouse.release = lambda b: (release(mouse._mouse, b), ends.append(clock[0]))
        begin = clock[0]
        mouse.play(START, END, None, False)
        assert abs(ends[1] - begin - seconds) < 0.08
