"""app.py
Entry point. Builds the window and tab strip (TsUI_qt), then hands each tab frame off to its own module to fill in - the UI framework and the PS3MAPI logic never live in the same file."""

from PySide6.QtWidgets import QVBoxLayout

import os

from ui import TsUI_qt
from ui.TsUI_qt import MetroForm, MetroTabControl
from core.app_paths import resource_path

from core.state import AppState
from core.settings import AppSettings
from core import session_changes
from tabs import connection_tab
from tabs.edit_skater import edit_skater_tab
from tabs import toggleables_tab
from tabs import visuals_tab
from tabs import adjustables_tab
from tabs import misc_tab
from tabs import animations_tab
from tabs import settings_tab
from tabs import online_tab
from tabs.challenge import challenge_tab
from tabs import park_tab
from tabs import save_tab
from tabs.binds import binds_tab
from tabs.binds.binds_runtime import BindsRuntime

TAB_NAMES = ["CONNECTION", "ONLINE", "CHALLENGE", "ADJUSTABLES", "TOGGLEABLES", "VISUALS", "MISC", "ANIMATIONS", "EDIT SKATER", "PARK", "SAVE", "BINDS", "SETTINGS"]


DEFAULT_SIZE = (750, 467)

# icon.ico (in build/, see this repo's layout) is bundled into the exe as
# PyInstaller data (see build.bat's --add-data) specifically so it's
# available here at runtime to set as the window icon - --icon alone (also
WINDOW_ICON_PATH = resource_path("build", "icon.ico")


def _refit_on_switch(tab_control, win):
    """Make a MetroTabControl resize the window to fit whatever tab it just switched to. Wraps .set() instead of editing TsUI_qt.py, since tab switching is generic UI behavior but "resize the app window" is specific to this tool."""
    original_set = tab_control.set

    def wrapped(name):
        original_set(name)
        win.fit_to_content()

    tab_control.set = wrapped


def build_window(state, settings, binds_runtime, rebuild_tabs):
    """Builds one complete window (tabs, subtabs, everything) against the given (already-created, persistent) `state`/`settings`/`binds_runtime`, and returns (win, connection)."""
    win = MetroForm("TMenu Skate 3 RTM", heading="TMenu Skate 3 RTM", size=DEFAULT_SIZE,
                     style=TsUI_qt.ACTIVE_STYLE, theme=TsUI_qt.ACTIVE_THEME,
                     resizable=False, maximizable=False,
                     icon=WINDOW_ICON_PATH if os.path.isfile(WINDOW_ICON_PATH) else None)

    def fit_to_content():
        # DEFAULT_SIZE is the floor - the window never shrinks below it, it
        # only grows past it when the active tab/subtab needs more room.
        """Fit to content."""
        win.layout().activate()
        win.body.layout().activate()
        hint = win.sizeHint()
        width = max(DEFAULT_SIZE[0], hint.width())
        height = max(DEFAULT_SIZE[1], hint.height())
        win.resize(width, height)

    win.fit_to_content = fit_to_content

    body_layout = QVBoxLayout(win.body)
    body_layout.setContentsMargins(0, 0, 0, 0)

    tabs = MetroTabControl(win.body, width=750, height=380)
    body_layout.addWidget(tabs)

    for name in TAB_NAMES:
        tabs.add(name)

    connection = connection_tab.build(tabs.tab("CONNECTION"), win, state, settings)
    online_subtabs = online_tab.build(tabs.tab("ONLINE"), win, state)
    challenge_subtabs = challenge_tab.build(tabs.tab("CHALLENGE"), win, state)
    edit_skater_subtabs = edit_skater_tab.build(tabs.tab("EDIT SKATER"), win, state)
    toggleables_subtabs = toggleables_tab.build(tabs.tab("TOGGLEABLES"), win, state)
    visuals_subtabs = visuals_tab.build(tabs.tab("VISUALS"), win, state)
    misc_subtabs = misc_tab.build(tabs.tab("MISC"), win, state)
    animations_subtabs = animations_tab.build(tabs.tab("ANIMATIONS"), win, state)
    park_subtabs = park_tab.build(tabs.tab("PARK"), win, state)
    save_subtabs = save_tab.build(tabs.tab("SAVE"), win, state)
    binds_tab.build(tabs.tab("BINDS"), win, state, binds_runtime)
    settings_tab.build(tabs.tab("SETTINGS"), win, state, settings, rebuild_tabs=rebuild_tabs)
    adjustables_subtabs = adjustables_tab.build(tabs.tab("ADJUSTABLES"), win, state)

    _refit_on_switch(tabs, win)
    _refit_on_switch(online_subtabs, win)
    _refit_on_switch(challenge_subtabs, win)
    _refit_on_switch(edit_skater_subtabs, win)
    _refit_on_switch(toggleables_subtabs, win)
    _refit_on_switch(visuals_subtabs, win)
    _refit_on_switch(misc_subtabs, win)
    _refit_on_switch(animations_subtabs, win)
    _refit_on_switch(park_subtabs, win)
    _refit_on_switch(save_subtabs, win)
    _refit_on_switch(adjustables_subtabs, win)

    return win, connection


def main():
    """Main."""
    app = MetroForm.app()

    # Fresh SAVE CONFIG change-log every launch - see session_changes.py's
    # docstring for why SAVE only ever persists what's actually been SET
    # this session, never a blind re-read of everything.
    session_changes.clear()

    # Load the tool's own settings first - a theme_path here overrides the
    # theme.json sitting next to TsUI_qt.py before any widget is built (QSS is
    # baked in at construction time, so the theme must be picked before then).
    settings = AppSettings()
    if settings.theme_path:
        TsUI_qt.load_theme(settings.theme_path)

    # Created once, outside build_window, so a rebuild never touches the
    # live PS3MAPI connection or asks the user to reconnect.
    state = AppState()

    # Same idea for BINDS: its keyboard hotkeys are a process-wide OS hook
    # that must not be recreated on every rebuild - see binds_runtime.py's
    # docstring for why.
    binds_runtime = BindsRuntime(state)

    # Holds the current window so rebuild_tabs (below) can close the old one
    # only after the new one is already up. A plain mutable dict instead of
    # a bare variable so the nested functions can update it via closure.
    current = {}

    def rebuild_tabs():
        """Rebuild tabs."""
        old_win = current.get("win")
        new_win, _connection = build_window(state, settings, binds_runtime, rebuild_tabs)
        current["win"] = new_win
        new_win.show()
        new_win.fit_to_content()
        if old_win is not None:
            # Closing (then deleting) the old window takes everything
            # parented to it down with it - including any QTimers it owns
            # (e.g. the Clothing Lock timer) - so nothing from the old
            old_win.close()
            old_win.deleteLater()
        # Deliberately not re-firing auto-connect here - a rebuild only
        # happens from a setting change, by which point the user is either
        # already connected (state carries over, nothing to redo) or chose

    win, connection = build_window(state, settings, binds_runtime, rebuild_tabs)
    current["win"] = win
    win.fit_to_content()  # size correctly for the CONNECTION tab shown on launch
    win.show()
    connection["auto_connect"]()  # no-op unless settings.auto_connect + last_ip are set
    app.exec()


if __name__ == "__main__":
    main()