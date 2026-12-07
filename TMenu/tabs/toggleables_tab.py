"""toggleables_tab.py
Builds the TOGGLEABLES tab as four subtabs (ON BOARD / OFF BOARD / ENVIRONMENT / MISC), same MetroTabControl-as-subtabs pattern edit_skater_tab.py uses."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QWidget, QGridLayout

from ui.TsUI_qt import MetroButton, MetroLabel, MetroGroupBox, MetroTabControl, set_widget_bold
from core.gui_refresh import on_attach_refresh
from ui.layout_helpers import BTN_WIDTH, BTN_HEIGHT, BTN_GAP, card_width
from core import session_changes

from tabs.toggleables_data import (
    ONBOARD_TOGGLES, OFFBOARD_TOGGLES,
    ENVIRONMENT_TOGGLES, MISC_TOGGLES,
)

SUBTAB_FONT = ("Segoe UI", 9)

# ---------------------------------------------------------------------------
# Cross-tab bold sync - lets a toggle that's shown by more than one button
# in different tabs (e.g. VISUALS>TOGGLEABLES' "No Black Screen" and
# PARK>EDITOR BORDER's own "No Black Screen" button - see park_tab.py) stay
# ---------------------------------------------------------------------------
_SYNCED_BUTTONS = {}  # toggle name -> list of every button showing that toggle


def register_synced_button(name, btn):
    """Lets a button built outside build_toggle_group track the same on/off
    bold state as a TOGGLEABLES entry of the same name. Call once, right
    after creating the button."""
    _SYNCED_BUTTONS.setdefault(name, []).append(btn)


def set_bold_everywhere(name, bold):
    """Bolds/un-bolds every button registered under `name`, wherever it
    lives - the button build_toggle_group made for it plus any extra ones
    from register_synced_button."""
    for btn in _SYNCED_BUTTONS.get(name, []):
        set_widget_bold(btn, bold)


# (tab label, group box title, data dict) - the order here is the order the
# subtabs appear in.
_SUBTABS = [
    ("ON BOARD", "On Board", ONBOARD_TOGGLES),
    ("OFF BOARD", "Off Board", OFFBOARD_TOGGLES),
    ("ENVIRONMENT", "Environment", ENVIRONMENT_TOGGLES),
    ("MISC", "Misc", MISC_TOGGLES),
]


def _populate_subtabs(subtabs, state):
    """Registers and builds every TOGGLEABLES subtab into `subtabs` - shared
    by the normal inline tab control and the VIEW ALL gallery popup."""
    for label, _, _ in _SUBTABS:
        subtabs.add(label)
    for label, title, toggles in _SUBTABS:
        build_toggle_group(subtabs.tab(label), state, title, toggles)


def build(parent_tab, win, state):
    """Build."""
    layout = QVBoxLayout(parent_tab)
    layout.setContentsMargins(0, 0, 0, 0)

    subtabs = MetroTabControl(
        parent_tab, width=750, height=350,
        bar_height=26, font=SUBTAB_FONT, spacing=14, left_margin=12,
    )
    layout.addWidget(subtabs)

    _populate_subtabs(subtabs, state)

    return subtabs


def build_toggle_group(tab, state, title, toggles, parent_layout=None, columns=None):
    """Builds one toggle-button group box into `tab`. Public (no leading underscore) so visuals_tab.py can reuse it for the VISUALS>TOGGLEABLES subtab (and its HUD subtab's Glitchy Text toggle) instead of duplicating this whole function."""
    if columns is None:
        columns = 2 if len(toggles) > 3 else 1
    if parent_layout is None:
        layout = QVBoxLayout(tab)
        layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        layout.setContentsMargins(0, 20, 0, 0)
    else:
        layout = parent_layout

    group = MetroGroupBox(tab, title=title)
    group.setFixedWidth(card_width(columns))
    layout.addWidget(group, alignment=Qt.AlignHCenter)

    status_lbl = MetroLabel(group, text="")
    status_lbl.setAlignment(Qt.AlignCenter)
    status_lbl.setWordWrap(True)

    if not toggles:
        empty_lbl = MetroLabel(group, text="Nothing here yet.")
        empty_lbl.setAlignment(Qt.AlignCenter)
        group.add(empty_lbl)
        group.add(status_lbl)
        return

    bold_buttons = []  # (name, writes) pairs, so the on-attach refresh below
                        # can re-check every one of this group's toggles

    def _is_on(writes):
        """Reads writes[0] straight from memory and reports whether this
        toggle currently reads as on. Lets a bad/disconnected read bubble
        up - callers decide how to handle that."""
        first = writes[0]
        current = bytes(state.ps3.Process.Memory.Get(state.pid, first["address"], len(first["on"])))
        return current == first["on"]

    def make_toggle_handler(name, cfg, btn):
        """Make toggle handler."""
        writes = cfg["writes"]

        def on_clicked():
            """On clicked."""
            if not state.is_ready():
                status_lbl.setText("Connect and attach first.")
                return
            pid = state.pid
            try:
                # The first address decides whether this toggle currently
                # reads as on or off - the rest just follow along with it.
                first = writes[0]
                current = bytes(state.ps3.Process.Memory.Get(pid, first["address"], len(first["on"])))
                turning_on = current != first["on"]

                for w in writes:
                    data = w["on"] if turning_on else w["off"]
                    state.ps3.Process.Memory.Set(pid, w["address"], data)

                session_changes.mark_toggle(toggles, name, turning_on)
                set_bold_everywhere(name, turning_on)
                status_lbl.setText(f"{name} {'ON' if turning_on else 'OFF'}.")
            except Exception as e:
                status_lbl.setText(str(e))

        return on_clicked

    grid_holder = QWidget(group)
    grid_holder.setStyleSheet("background: transparent;")
    grid = QGridLayout(grid_holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(BTN_GAP)
    grid.setVerticalSpacing(BTN_GAP)
    group.add(grid_holder)

    for i, (name, cfg) in enumerate(toggles.items()):
        btn = MetroButton(grid_holder, text=name, width=BTN_WIDTH, height=BTN_HEIGHT)
        btn.clicked.connect(make_toggle_handler(name, cfg, btn))
        grid.addWidget(btn, i // columns, i % columns)
        bold_buttons.append((name, cfg["writes"]))
        register_synced_button(name, btn)

    group.add(status_lbl)

    def _read_bold_states():
        # Background thread: memory reads only, no widgets. A toggle whose
        # read fails is simply left out (and so left as-is on screen).
        """Read bold states."""
        states = []
        for name, writes in bold_buttons:
            try:
                states.append((name, _is_on(writes)))
            except Exception:
                pass
        return states

    def _apply_bold_states(states):
        # Silent - never touches status_lbl. Uses set_bold_everywhere (not
        # set_widget_bold) so an attach anywhere also catches up any extra
        # synced button living outside this group - see park_tab.py.
        """Apply bold states."""
        for name, is_on in states:
            set_bold_everywhere(name, is_on)

    on_attach_refresh(state, group, _apply_bold_states, read=_read_bold_states)
