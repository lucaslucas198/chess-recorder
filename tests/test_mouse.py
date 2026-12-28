"""The mouse plays the move while the user goes on using it."""
import math
from collections import deque

import pytest

from chess_recorder import screen
from chess_recorder.screen import Mouse

START, END, HOME = (300, 400), (300, 250), (700, 90)


class Pointer:
    """A mouse with a hand on it that moves it `speed` pixels a second."""

    def __init__(self, clock):
        self.clock, self.speed, self.seen = clock, (0, 0), 0.0
        self.at, self.path = HOME, HOME  # and where it would be without us
        self.log, self.down, self.late = [], False, deque([HOME], maxlen=1)

    def live(self):
        passed, self.seen = self.clock[0] - self.seen, self.clock[0]
        dx, dy = self.speed[0] * passed, self.speed[1] * passed
        self.at = (self.at[0] + dx, self.at[1] + dy)
        self.path = (self.path[0] + dx, self.path[1] + dy)

    @property
    def position(self):
        self.live()
        self.late.append(self.at)
        return self.late[0]

    @position.setter
    def position(self, place):
        self.live()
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
    hands = Mouse.__new__(Mouse)
    hands._button, hands._mouse, hands.clock = "left", Pointer(clock), clock
    hands._act = hands._act_anywhere
    return hands


HANDS = [(0, 0), (900, 0), (-600, 600), (0, -1500), (40, -25)]


@pytest.mark.parametrize("speed", HANDS)
def test_the_clicks_land_whatever_the_hand_does(mouse, speed):
    mouse._mouse.speed = speed
    mouse.play(START, END, None, False)
    assert mouse._mouse.log == [("press", START), ("release", START), ("press", END), ("release", END)]


@pytest.mark.parametrize("speed", HANDS)
@pytest.mark.parametrize("drag", (False, True))
def test_the_pointer_is_back_where_the_hand_has_it_by_then(mouse, speed, drag):
    pointer = mouse._mouse
    pointer.speed = speed
    if drag:  # it takes longer, and a hand doesn't go one way for so long
        pointer.speed = (speed[0] / 5, speed[1] / 5)
    mouse.play(START, END, None, drag)
    assert math.dist(pointer.position, pointer.path) < 3 and not pointer.down


def test_it_is_away_for_less_than_a_tenth_of_a_second(mouse):
    mouse.play(START, END, None, False)
    assert mouse.clock[0] < 0.1


def test_a_drag_goes_from_square_to_square(mouse):
    mouse._mouse.speed = (300, 200)
    mouse.play(START, END, None, True)
    assert mouse._mouse.log == [("press", START), ("release", END)]
    assert mouse.clock[0] < 0.6


def test_the_hand_has_the_mouse_while_the_menu_of_pieces_opens(mouse):
    places, act = [], mouse._act
    mouse._act = lambda what, place: (places.append((what, place)), act(what, place))
    mouse.play(START, END, (300, 310), False)
    assert mouse._mouse.log[-1] == ("release", (300, 310))
    assert [place for what, place in places if what == "move"] == [START, END, HOME, (300, 310), HOME]


def test_a_system_that_reports_late_does_not_send_the_pointer_away(mouse):
    mouse._mouse.late = deque([HOME], maxlen=2)
    mouse.play(START, END, None, False)
    assert mouse._mouse.at == HOME


def test_the_button_never_stays_down(mouse, monkeypatch):
    def broken(_seconds):
        if mouse._mouse.down:
            raise RuntimeError("something odd")

    monkeypatch.setattr(mouse, "_nap", broken)
    for drag in (False, True):
        with pytest.raises(RuntimeError):
            mouse.play(START, END, None, drag)
        assert not mouse._mouse.down


def test_a_jump_no_hand_could_make_is_ignored(mouse, monkeypatch):
    # The system says for a while that the pointer is somewhere it was two jumps ago.
    answers = iter([HOME, HOME, HOME, HOME, HOME, HOME, HOME, HOME])
    monkeypatch.setattr(Pointer, "position", property(lambda self: next(answers), Pointer.position.fset))
    mouse.play(START, END, None, False)
    assert mouse._mouse.at == HOME


def test_a_move_in_a_hurry_takes_half_as_long(mouse):
    mouse.hurry = True
    mouse._mouse.speed = (900, 0)
    mouse.play(START, END, None, False)
    assert mouse.clock[0] < 0.05
    assert mouse._mouse.log == [("press", START), ("release", START), ("press", END), ("release", END)]
