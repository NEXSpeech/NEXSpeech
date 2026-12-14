"""keys.watch: which of the presenter's own key presses count as slide moves."""
import sys
import types

import pytest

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


# --- macOS: keyboard layout read on the main thread -----------------------------------------

@pytest.mark.skipif(sys.platform != "darwin", reason="pynput's macOS backend")
def test_keyboard_layout_is_read_once_on_the_main_thread(monkeypatch):
    # macOS 26 kills the app (SIGTRAP in TSMGetInputSourceProperty) when pynput reads the keyboard
    # layout on its own threads while NEX's window is open: Listener._run and Controller() both do.
    import contextlib
    import threading

    from pynput._util import darwin as util
    from pynput.keyboard import _darwin as kb

    reads = []

    @contextlib.contextmanager
    def tis_read():  # stands in for the real TIS* calls
        reads.append(threading.current_thread())
        yield ("kbd-type", b"layout")

    monkeypatch.setattr(util, "keycode_context", tis_read)
    monkeypatch.setattr(kb, "keycode_context", tis_read)
    monkeypatch.setattr(keys, "DRY_RUN", False)

    keys.prepare_main_thread()

    got = []

    def pynput_thread():  # what Listener._run and Controller() (via get_unicode_to_keycode_map) do
        with kb.keycode_context() as ctx:
            got.append(ctx)
        with util.keycode_context() as ctx:
            got.append(ctx)

    t = threading.Thread(target=pynput_thread)
    t.start()
    t.join()
    assert got == [("kbd-type", b"layout")] * 2
    assert reads == [threading.main_thread()]  # read once, before any pynput thread


def test_prepare_main_thread_does_nothing_in_dry_run(monkeypatch):
    monkeypatch.setattr(keys, "DRY_RUN", True)
    keys.prepare_main_thread()  # must not import pynput or touch the OS
