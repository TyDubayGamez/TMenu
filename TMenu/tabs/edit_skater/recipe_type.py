"""recipe_type.py
Works out what KIND of recipe a blob of recipe bytes is - Marquee (a pro / AI skater), Living World (peds and props), Vehicle, or Create-a-Character (the player's own `cas_db` skater) - straight from the recipe's header."""

from enum import IntEnum
from typing import Optional


class RecipeType(IntEnum):
    """Recipetype."""
    MARQUEE = 0
    LIVINGWORLD = 1
    VEHICLE = 2
    CREATEACHARACTER = 3
    UNDEFINED = 4
    TEST = 5


RECIPE_TYPE_LABELS = {
    RecipeType.MARQUEE: "Marquee",
    RecipeType.LIVINGWORLD: "Living World",
    RecipeType.VEHICLE: "Vehicle",
    RecipeType.CREATEACHARACTER: "Create-a-Character",
    RecipeType.UNDEFINED: "Undefined",
    RecipeType.TEST: "Test",
}

_MAGIC = b"\x00\x00\x00\x07"   # every recipe starts with this
_NAME_LEN_POS = 7              # last byte of the 4-byte name length
_NAME_POS = 8                  # the name starts right after those 8 bytes
_TYPE_POS_BASE = 0x0B          # type byte = this + name length


def read_recipe_name(raw: bytes) -> Optional[str]:
    """The recipe's name (e.g. "cas_db"), or None if `raw` isn't a recipe header."""
    if len(raw) < _NAME_POS or bytes(raw[:4]) != _MAGIC:
        return None
    end = _NAME_POS + raw[_NAME_LEN_POS]
    if raw[_NAME_LEN_POS] == 0 or len(raw) <= end:
        return None
    return bytes(raw[_NAME_POS:end]).decode("ascii", errors="replace")


def read_recipe_type(raw: bytes) -> Optional[RecipeType]:
    """The recipe's type, or None if `raw` doesn't look like a recipe or its
    type byte isn't one of the known values. Only reads the header, so it
    works on a partial buffer as long as it covers the name + 4 bytes."""
    if len(raw) < _NAME_POS or bytes(raw[:4]) != _MAGIC:
        return None
    pos = _TYPE_POS_BASE + raw[_NAME_LEN_POS]
    if raw[_NAME_LEN_POS] == 0 or pos >= len(raw):
        return None
    try:
        return RecipeType(raw[pos])
    except ValueError:
        return None


def recipe_type_label(raw: bytes) -> str:
    """Display name for the recipe's type ("Vehicle", ...), or "Unknown"."""
    kind = read_recipe_type(raw)
    return RECIPE_TYPE_LABELS[kind] if kind is not None else "Unknown"
