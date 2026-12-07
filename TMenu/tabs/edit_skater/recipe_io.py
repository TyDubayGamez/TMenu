"""recipe_io.py
Reading and writing a skater's recipe in PS3 memory, shared by the ASSETS and TEXTURE UPLOADING subtabs, plus the UNDO stack both of them use."""

from tabs.edit_skater import asset_core as core
from tabs.edit_skater.edit_skater_data import RECIPE_ADDRESSES, RECIPE_LENGTH

UNDO_LIMIT = 30


class UndoEntry:
    """Undoentry."""
    __slots__ = ("skater", "before", "after", "label")

    def __init__(self, skater, before, after, label):
        self.skater = skater
        self.before = before      # the recipe as it was (full memory buffer)
        self.after = after        # the recipe bytes that were written
        self.label = label        # short description, e.g. "made Hat glossy"


class UndoStack:
    """Undostack."""
    def __init__(self, limit=UNDO_LIMIT):
        self._items = []
        self._limit = limit
        self.listeners = []       # no-arg callables, run after every change to the stack

    def push(self, entry):
        self._items.append(entry)
        del self._items[:-self._limit]
        self._notify()

    def pop(self):
        entry = self._items.pop() if self._items else None
        self._notify()
        return entry

    def peek(self):
        return self._items[-1] if self._items else None

    def clear(self):
        self._items.clear()
        self._notify()

    def __len__(self):
        return len(self._items)

    def _notify(self):
        """Notify."""
        for cb in list(self.listeners):
            try:
                cb()
            except Exception:
                pass


def undo_stack(state) -> UndoStack:
    """The shared undo stack, created on first use."""
    stack = getattr(state, "recipe_undo", None)
    if stack is None:
        stack = UndoStack()
        state.recipe_undo = stack
    return stack


def read_recipe(state, skater: int) -> bytes:
    """Read recipe."""
    raw = bytes(state.ps3.Process.Memory.Get(state.pid, RECIPE_ADDRESSES[skater], RECIPE_LENGTH))
    if not core.looks_like_recipe(raw):
        raise core.AssetEditError(f"Skater {skater} doesn't have a readable recipe loaded yet.")
    core.compute_offsets(raw)   # raises if it can't be walked
    return raw


def _poke(state, skater, payload):
    """Poke."""
    addr = RECIPE_ADDRESSES[skater]
    state.ps3.Process.Memory.Set(state.pid, addr, payload)
    back = bytes(state.ps3.Process.Memory.Get(state.pid, addr, len(payload)))
    if back != payload:
        raise core.AssetEditError("The game didn't take the write (memory read back different). "
                                  "Try REFRESH and apply again.")


def write_recipe(state, skater: int, old_raw: bytes, new_raw: bytes, label: str = "edit"):
    """Write `new_raw` over `old_raw`, verify it, and record it for UNDO."""
    payload = core.write_span(old_raw, new_raw)
    _poke(state, skater, payload)
    undo_stack(state).push(UndoEntry(skater, bytes(old_raw), bytes(payload), label))


def write_full(state, skater: int, payload: bytes, label: str, before: bytes = None):
    """Write an already-padded full recipe (used by INJECT) and record it for UNDO
    when the previous recipe is known."""
    _poke(state, skater, payload)
    if before is not None:
        undo_stack(state).push(UndoEntry(skater, bytes(before), bytes(payload), label))


def undo_last(state):
    """Undo the most recent recorded edit. Returns (skater, status message)."""
    stack = undo_stack(state)
    entry = stack.peek()
    if entry is None:
        raise core.AssetEditError("Nothing to undo.")
    current = read_recipe(state, entry.skater)
    payload = core.write_span(current, entry.before)
    _poke(state, entry.skater, payload)
    stack.pop()
    n = len(entry.after)
    unchanged = bytes(current[:n]) == entry.after and not any(current[n:])
    note = "" if unchanged else " (the recipe had been changed since - that change was undone too)"
    return entry.skater, f"Skater {entry.skater}: undid '{entry.label}'{note}."


def undo_label(state) -> str:
    """Text for an UNDO button: what the next press would undo."""
    entry = undo_stack(state).peek()
    return "UNDO" if entry is None else f"UNDO ({len(undo_stack(state))})"
