"""binds_data.py
Static data + pure logic for the BINDS tab. Nothing in here touches Qt - binds_tab.py (UI) and binds_keyboard.py (keyboard hook) both import from this module instead of each rolling their own copy."""

import re
import struct

from core import session_changes
from tabs.toggleables_data import (
    ONBOARD_TOGGLES, OFFBOARD_TOGGLES, ENVIRONMENT_TOGGLES, MISC_TOGGLES,
    VISUALS_TOGGLES, DEBUG_CAM_WRITES, ANIMATION_DEBUG_TOGGLE,
)
from tabs.adjustables_data import ON_BOARD_FIELDS, OFF_BOARD_FIELDS
from tabs.visuals_data import (
    ADJUSTABLES_FIELDS, ENVIRONMENT_FIELDS, SCREEN_FIELDS,
    SCORE_X1_ADDRESS, SCORE_X2_ADDRESS, SCORE_X3_ADDRESS, SCORE_MULTIPLIER_DEFAULT,
    SCORE_MULTIPLIER_FACTORS, SCORE_ADDRESSES, read_score_multiplier,
)
from tabs import online_data
from tabs.challenge.challenge_data import PARTY_PLAY_TOGGLES, TIMER_FIELDS


def slug(label: str) -> str:
    """'Ollie Height' -> 'ollie_height' - used as this action's stable id within its group (see BIND_GROUPS), so a renamed display label doesn't silently orphan a saved bind as long as the underlying field/toggle itself doesn't move groups."""
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")


# ---------------------------------------------------------------------------
# "toggle" kind - fire() factories
# ---------------------------------------------------------------------------

def _flip_fire(label, writes, toggles_obj=None):
    """Same flip mechanic as toggleables_tab.py's build_toggle_group and online_tab.py's Freeskate button: read writes[0]'s current bytes, if they already match "on" write "off" instead, otherwise write "on"."""
    def fire(state):
        """Fire."""
        if not state.is_ready():
            return False, "Connect and attach first."
        try:
            pid = state.pid
            first = writes[0]
            current = bytes(state.ps3.Process.Memory.Get(pid, first["address"], len(first["on"])))
            turning_on = current != first["on"]
            for w in writes:
                state.ps3.Process.Memory.Set(pid, w["address"], w["on"] if turning_on else w["off"])
            if toggles_obj is not None:
                session_changes.mark_toggle(toggles_obj, label, turning_on)
            return True, f"{label} {'ON' if turning_on else 'OFF'}."
        except Exception as e:
            return False, str(e)
    return fire


def _oneway_fire(label, writes):
    """One-way SET, no off state - same as Debug Cam's own button."""
    def fire(state):
        """Fire."""
        if not state.is_ready():
            return False, "Connect and attach first."
        try:
            pid = state.pid
            for w in writes:
                state.ps3.Process.Memory.Set(pid, w["address"], w["value"])
            return True, f"{label} SET."
        except Exception as e:
            return False, str(e)
    return fire


def _toggles_to_items(toggles: dict) -> dict:
    """{name: {"writes": [...]}} (toggleables_data.py's shape) -> BIND_GROUPS
    "toggle"-kind items. `toggles` itself is threaded into _flip_fire so a
    hotkey reports back to session_changes the same as its tab button."""
    return {
        slug(name): {"label": name, "fire": _flip_fire(name, cfg["writes"], toggles_obj=toggles)}
        for name, cfg in toggles.items()
    }


def _fields_to_items(fields: list) -> dict:
    """field_widgets.py-style field specs -> BIND_GROUPS "value"-kind items -
    the field spec dict (label/kind/default/get/set) is exactly what's
    needed already, this just keys them by slug for the registry."""
    return {slug(f["label"]): f for f in fields}


# ---------------------------------------------------------------------------
# Misc > Debug (not a toggleables_data.py dict - see misc_tab.py)
# ---------------------------------------------------------------------------

_DEBUG_ITEMS = {
    "debug_cam": {"label": "Debug Cam", "fire": _oneway_fire("Debug Cam", DEBUG_CAM_WRITES)},
    "animation_debug": {
        "label": "Animation Debug",
        "fire": _flip_fire("Animation Debug", [ANIMATION_DEBUG_TOGGLE]),
    },
}

# ---------------------------------------------------------------------------
# Online > Freeskate (the one online_tab.py action BINDS reaches into)
# ---------------------------------------------------------------------------

_freeskate_on = online_data.pack_ascii(online_data.FREESKATE_TYPE_ON, online_data.CHALLENGE_TYPE_FIELD_WIDTH)
_freeskate_off = online_data.pack_ascii(online_data.FREESKATE_TYPE_OFF, online_data.CHALLENGE_TYPE_FIELD_WIDTH)
_FREESKATE_ITEMS = {
    "freeskate": {
        "label": "Freeskate",
        "fire": _flip_fire(
            "Freeskate",
            [{"address": online_data.ADDR_CHALLENGE_TYPE, "on": _freeskate_on, "off": _freeskate_off}],
        ),
    },
}

# ---------------------------------------------------------------------------
# Visuals > HUD (Score Multiplier - one input driving three addresses, same
# as visuals_tab.py's _build_hud - not a plain field_widgets grid field)
# ---------------------------------------------------------------------------

def _score_get(state):
    return read_score_multiplier(state)


def _score_set(state, value):
    for addr, factor in zip(SCORE_ADDRESSES, SCORE_MULTIPLIER_FACTORS):
        state.ps3.Process.Memory.Set(state.pid, addr, struct.pack(">f", float(value) * factor))
    session_changes.mark_hud_score_multiplier(float(value), SCORE_MULTIPLIER_DEFAULT)


_HUD_ITEMS = {
    "score_multiplier": {
        "label": "Score Multiplier (Base)",
        "kind": "float",
        "default": SCORE_MULTIPLIER_DEFAULT,
        "get": _score_get,
        "set": _score_set,
    },
}

# ---------------------------------------------------------------------------
# The registry - order here is display order in the BINDS tab's category
# dropdown.
# ---------------------------------------------------------------------------

BIND_GROUPS = [
    {"key": "onboard_toggle", "label": "Toggleables - On Board", "kind": "toggle",
     "items": _toggles_to_items(ONBOARD_TOGGLES)},
    {"key": "offboard_toggle", "label": "Toggleables - Off Board", "kind": "toggle",
     "items": _toggles_to_items(OFFBOARD_TOGGLES)},
    {"key": "environment_toggle", "label": "Toggleables - Environment", "kind": "toggle",
     "items": _toggles_to_items(ENVIRONMENT_TOGGLES)},
    {"key": "misc_toggle", "label": "Toggleables - Misc", "kind": "toggle",
     "items": _toggles_to_items(MISC_TOGGLES)},
    {"key": "party_play_toggle", "label": "Challenge - Party Play", "kind": "toggle",
     "items": _toggles_to_items(PARTY_PLAY_TOGGLES)},
    {"key": "debug", "label": "Misc - Debug", "kind": "toggle", "items": _DEBUG_ITEMS},
    {"key": "freeskate", "label": "Online - Freeskate", "kind": "toggle", "items": _FREESKATE_ITEMS},
    {"key": "visuals_toggle", "label": "Visuals - Toggleables", "kind": "toggle",
     "items": _toggles_to_items(VISUALS_TOGGLES)},
    {"key": "visuals_adjustables", "label": "Visuals - Adjustables", "kind": "value",
     "items": _fields_to_items(ADJUSTABLES_FIELDS)},
    {"key": "visuals_environment", "label": "Visuals - Environment", "kind": "value",
     "items": _fields_to_items(ENVIRONMENT_FIELDS)},
    {"key": "visuals_hud", "label": "Visuals - HUD", "kind": "value", "items": _HUD_ITEMS},
    {"key": "visuals_screen", "label": "Visuals - Screen", "kind": "value",
     "items": _fields_to_items(SCREEN_FIELDS)},
    {"key": "challenge_timers", "label": "Challenge - Timers", "kind": "value",
     "items": _fields_to_items(TIMER_FIELDS)},
    {"key": "adjustables_onboard", "label": "Adjustables - On Board", "kind": "value",
     "items": _fields_to_items(ON_BOARD_FIELDS)},
    {"key": "adjustables_offboard", "label": "Adjustables - Off Board", "kind": "value",
     "items": _fields_to_items(OFF_BOARD_FIELDS)},
]

# group_key -> group, and (group_key, item_key) -> item, for fast lookups
# elsewhere (binds_config.py's validation, binds_tab.py's UI) instead of
# every caller looping BIND_GROUPS by hand.
GROUPS_BY_KEY = {g["key"]: g for g in BIND_GROUPS}


def get_item(group_key: str, item_key: str):
    """Get item."""
    group = GROUPS_BY_KEY.get(group_key)
    if group is None:
        return None, None
    item = group["items"].get(item_key)
    return group, item
