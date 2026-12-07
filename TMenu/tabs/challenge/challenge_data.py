"""challenge_data.py
Address/value data for the top-level CHALLENGE tab (PARTY PLAY and TIMERS subtabs - see challenge_tab.py)."""

from ui.field_widgets import simple_float_field


def _op(hex_str: str) -> bytes:
    """Raw 4-byte opcode/int from a hex string."""
    return bytes.fromhex(hex_str)


# ---------------------------------------------------------------------------
# Party Play
# ---------------------------------------------------------------------------
PARTY_PLAY_TOGGLES = {
    "Better Party Play": {
        "writes": [
            {"address": 0x0108C4A0, "off": _op("91630014"), "on": _op("60000000")},
            {"address": 0x00590604, "off": _op("F8A30030"), "on": _op("38000001")},
            {"address": 0x001D4838, "off": _op("99460068"), "on": _op("38000000")},
        ],
    },
}

ONE_PLAYER_PARTY_PLAY = {
    "address": 0x3004A487,
    "value": bytes([0x01]),
}

# ---------------------------------------------------------------------------
# Timers - (label, address, vanilla default seconds)
# ---------------------------------------------------------------------------
TIMER_FIELDS = [
    simple_float_field("Ragdoll Settled Timer", 0x40E5F398, default=3.5),
    simple_float_field("Hall Of Meat Timer", 0x40E5F3A4, default=20.0),
    simple_float_field("Ragdoll Settle Time", 0x40E5F2D0, default=0.5),
    simple_float_field("S.K.A.T.E. Timer", 0x309626A8, default=15.0),
    simple_float_field("1up Timer", 0x3098B858, default=20.0),
    simple_float_field("Hall Of Meat Challenge Timer", 0x309848F8, default=15.0),
    simple_float_field("15 Second Spot Battle Timer", 0x30A134B8, default=15.0),
]
