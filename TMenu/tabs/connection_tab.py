"""connection_tab.py
Builds the CONNECTION tab: an IP box, CONNECT, and DISCONNECT."""

import threading

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QWidget

from ui.TsUI_qt import MetroButton, MetroLabel, MetroTextBox, MetroGroupBox, MetroSwitch
from core.connection_core import do_connect_and_attach
from core.gui_refresh import on_scan_change


class _Signals(QObject):
    connect_result = Signal(bool, str)
    disconnect_result = Signal(bool, str)


def build(parent_tab, win, state, settings=None):
    """Build."""
    signals = _Signals(win)  # parented to the window so it lives on the GUI thread
    win._connection = None  # populated below with the connect/disconnect/auto helpers

    layout = QVBoxLayout(parent_tab)
    layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    layout.setContentsMargins(0, 30, 0, 0)

    group = MetroGroupBox(parent_tab, title="Connection")
    group.setFixedWidth(290)
    layout.addWidget(group, alignment=Qt.AlignHCenter)

    ip_box = MetroTextBox(group, width=256, height=28)
    ip_box.setPlaceholderText("PS3 IP address")
    if settings is not None and settings.last_ip:
        ip_box.setText(settings.last_ip)

    # CONNECT / DISCONNECT side by side instead of two full-width buttons.
    btn_row = QWidget(group)
    btn_row.setStyleSheet("background: transparent;")
    btn_row_layout = QHBoxLayout(btn_row)
    btn_row_layout.setContentsMargins(0, 0, 0, 0)
    btn_row_layout.setSpacing(10)
    connect_btn = MetroButton(btn_row, text="CONNECT", width=123, height=32)
    disconnect_btn = MetroButton(btn_row, text="DISCONNECT", width=123, height=32)
    btn_row_layout.addWidget(connect_btn)
    btn_row_layout.addWidget(disconnect_btn)

    if state.is_ready():
        initial_status = f"Attached to {state.attached_name}" if state.attached_name else "Connected"
    elif state.connected:
        initial_status = f"Connected to {state.ip}"
    else:
        initial_status = "Disconnected"
    status_lbl = MetroLabel(group, text=initial_status)
    status_lbl.setAlignment(Qt.AlignCenter)
    status_lbl.setWordWrap(True)

    for w in (ip_box, btn_row):
        group.add(w)

    # -- Auto-connect switch --------------------------------------------
    auto_switch = None
    if settings is not None:
        switch_row = QWidget(group)
        switch_row.setStyleSheet("background: transparent;")
        switch_row_layout = QHBoxLayout(switch_row)
        switch_row_layout.setContentsMargins(0, 4, 0, 0)
        switch_row_layout.setSpacing(10)
        switch_label = MetroLabel(switch_row, text="Auto-connect on startup")
        auto_switch = MetroSwitch(switch_row)
        auto_switch.setChecked(settings.auto_connect)
        switch_row_layout.addWidget(switch_label)
        switch_row_layout.addStretch(1)
        switch_row_layout.addWidget(auto_switch)
        group.add(switch_row)

        def on_auto_toggled(checked):
            settings.auto_connect = checked
            settings.save()

        auto_switch.toggled.connect(on_auto_toggled)

    group.add(status_lbl)

    # The status shows the last connect/disconnect message, plus the live
    # state of the background offset scan (state.scanning etc.) underneath
    # it - so the user sees "Scanning for offsets..." instead of a stuck
    base_msg = [status_lbl.text()]

    def render_status():
        """Render status."""
        text = base_msg[0]
        if state.scanning:
            text += "\nScanning for offsets... (you can keep using the tool)"
        elif state.scan_error:
            text += f"\n{state.scan_error}"
        elif state.scan_completed:
            text += "\nOffsets ready."
        status_lbl.setText(text)

    on_scan_change(state, group, render_status)

    # -- background work (runs off the GUI thread) ------------------------

    def do_connect():
        """Do connect."""
        ip = ip_box.text().strip()
        if not ip:
            signals.connect_result.emit(False, "Enter an IP address first.")
            return
        ok, msg = do_connect_and_attach(state, ip, settings=settings)
        signals.connect_result.emit(ok, msg)

    def do_disconnect():
        """Do disconnect."""
        try:
            state.ps3.DisconnectTarget()
        except Exception:
            pass
        state.connected = False
        state.attached = False
        state.attached_name = ""
        state.set_scan_status(False)
        signals.disconnect_result.emit(True, "Disconnected.")

    # -- UI callbacks -------------------------------------------------------

    def on_connect_clicked():
        """On connect clicked."""
        base_msg[0] = "Connecting..."
        if not state.scanning:
            state.scan_completed = False
            state.scan_error = ""
        render_status()
        connect_btn.setEnabled(False)
        threading.Thread(target=do_connect, daemon=True).start()

    def on_disconnect_clicked():
        """On disconnect clicked."""
        base_msg[0] = "Disconnecting..."
        status_lbl.setText(base_msg[0])
        disconnect_btn.setEnabled(False)
        threading.Thread(target=do_disconnect, daemon=True).start()

    def on_connect_result(ok, msg):
        base_msg[0] = msg
        render_status()
        connect_btn.setEnabled(True)

    def on_disconnect_result(ok, msg):
        """On disconnect result."""
        base_msg[0] = msg
        render_status()
        disconnect_btn.setEnabled(True)
        connect_btn.setEnabled(True)

    connect_btn.clicked.connect(on_connect_clicked)
    disconnect_btn.clicked.connect(on_disconnect_clicked)
    signals.connect_result.connect(on_connect_result)
    signals.disconnect_result.connect(on_disconnect_result)

    def auto_connect():
        """Fire the startup auto-connect: only runs if the setting is on and a
        last_ip exists. Connects, then attaches, same as a manual CONNECT click."""
        if settings is None or not settings.auto_connect:
            return
        if not ip_box.text().strip():
            return
        on_connect_clicked()

    return {
        "group": group,
        "connect": on_connect_clicked,
        "disconnect": on_disconnect_clicked,
        "auto_connect": auto_connect,
    }
