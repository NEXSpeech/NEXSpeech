"""keys.watch: which of the presenter's own key presses count as slide moves."""
import sys
import types

from nex import keys


class FakeKey:
    def __init__(self, name=None, char=None):
        self.name, self.char = name, char


def start_watch(monkeypatch):
    """Run keys.watch against a fake pynput listener; return (moves, press)."""
    holder = {}

    class Listener:
        def __init__(self, on_press):
            holder["press"] = on_press

        def start(self):
            pass

        def stop(self):
            pass

    fake = types.ModuleType("pynput")
    fake.keyboard = types.SimpleNamespace(Listener=Listener)
    monkeypatch.setitem(sys.modules, "pynput", fake)
    monkeypatch.setattr(keys, "DRY_RUN", False)
    moves = []
    assert keys.watch(moves.append) is not None
    return moves, holder["press"]


def test_navigation_keys(monkeypatch):
    moves, press = start_watch(monkeypatch)
    for name in ["right", "page_down", "down", "left", "page_up", "up", "home", "end"]:
        press(FakeKey(name=name))
    assert moves == [("next", None)] * 3 + [("prev", None)] * 3 + [("first", None), ("last", None)]


def test_number_then_enter_is_a_jump(monkeypatch):
    moves, press = start_watch(monkeypatch)
    for k in [FakeKey(char="1"), FakeKey(char="2"), FakeKey(name="enter")]:
        press(k)
    assert moves == [("goto", 12)]


def test_typing_does_not_move(monkeypatch):
    moves, press = start_watch(monkeypatch)
    for k in [FakeKey(char="a"), FakeKey(name="space"), FakeKey(name="enter"), FakeKey(name="backspace"),
              FakeKey(char="3"), FakeKey(char="x"), FakeKey(name="enter")]:  # "3x⏎" is typing, not a jump
        press(k)
    assert moves == []


def test_keys_nex_pressed_itself_are_ignored(monkeypatch):
    moves, press = start_watch(monkeypatch)
    press(FakeKey(name="right"), True)
    press(FakeKey(char="4"), True)
    press(FakeKey(name="enter"), True)
    assert moves == []


def test_no_listener_in_dry_run(monkeypatch):
    monkeypatch.setattr(keys, "DRY_RUN", True)
    assert keys.watch(lambda m: None) is None
