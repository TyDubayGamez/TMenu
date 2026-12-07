"""gui_refresh.py
One small helper: run a callback on the GUI thread every time `state` attaches (state.py's on_attach list) - immediately if already attached, and again for every future attach."""

import threading

from PySide6.QtCore import QObject, Signal


class _RefreshBridge(QObject):
    fire = Signal()
    done = Signal(object)   # carries read()'s result to the GUI thread


def on_attach_refresh(state, anchor, refresh, read=None):
    """Wires `refresh` up to run on the GUI thread every time `state` attaches, and once immediately if already attached."""
    bridge = _RefreshBridge(anchor)

    if read is not None:
        def _apply(result):
            """Apply."""
            try:
                refresh(result)
            except Exception:
                pass

        def _work():
            """Work."""
            try:
                result = read()
            except Exception:
                return
            try:
                bridge.done.emit(result)
            except RuntimeError:
                pass   # anchor/window already torn down

        def _kick():
            threading.Thread(target=_work, daemon=True).start()

        bridge.done.connect(_apply)
        state.on_attach.append(_kick)
        if not hasattr(anchor, "_gui_refresh_bridges"):
            anchor._gui_refresh_bridges = []
        anchor._gui_refresh_bridges.append(bridge)
        if state.is_ready():
            _kick()
        return

    def _safe_refresh():
        """Safe refresh."""
        try:
            refresh()
        except Exception:
            pass

    bridge.fire.connect(_safe_refresh)
    state.on_attach.append(bridge.fire.emit)

    # Keep the bridge alive for as long as `anchor` is (a plain Python
    # attribute reference is enough - anchor being a QObject with children
    # doesn't matter here, this is just GC bookkeeping).
    if not hasattr(anchor, "_gui_refresh_bridges"):
        anchor._gui_refresh_bridges = []
    anchor._gui_refresh_bridges.append(bridge)

    if state.is_ready():
        _safe_refresh()


class _ScanBridge(QObject):
    fire = Signal()


def on_scan_change(state, anchor, callback):
    """Runs `callback` (no-arg) on the GUI thread whenever the background offset scan starts, finishes or fails (state.set_scan_status)."""
    bridge = _ScanBridge(anchor)

    def _safe():
        """Safe."""
        try:
            callback()
        except Exception:
            pass

    bridge.fire.connect(_safe)
    state.scan_listeners.append(bridge.fire.emit)
    if not hasattr(anchor, "_gui_scan_bridges"):
        anchor._gui_scan_bridges = []
    anchor._gui_scan_bridges.append(bridge)
