"""texture_swap.py
Data + logic behind the TEXTURE SWAPPER group on EDIT SKATER > ASSETS."""

import json
import os

from core.app_paths import data_dir
from tabs.edit_skater.recipe_type import RecipeType, read_recipe_type

CAT_MARQUEE = "Marquee"
CAT_WORLD = "Vehicles and Living World"
CAT_CAS = "Create-a-Character"

DIFFUSE = "diffuse"
CHANNEL_ORDER = ["diffuse", "normal", "specular", "decal", "decal2", "alpha", "environment", "blurmask"]

# category -> JSON files that feed it (in the order they're listed)
_SOURCES = {
    CAT_MARQUEE: ("marquee_textures.json",),
    CAT_WORLD: ("livingworld_textures.json", "vehicles_textures.json"),
}
# older diffuse-only files, used for skaters the files above don't have
_LEGACY = {
    CAT_MARQUEE: ("marquee_diffuse.json",),
    CAT_WORLD: ("livingworld_diffuse.json", "vehicles_diffuse.json"),
}
CAS_DB_FILE = "cas_db.json"

_cache = {}


def category_for_recipe(raw):
    """Category offered for the recipe bytes, or None (unknown type)."""
    kind = read_recipe_type(raw) if raw else None
    if kind == RecipeType.MARQUEE:
        return CAT_MARQUEE
    if kind in (RecipeType.LIVINGWORLD, RecipeType.VEHICLE):
        return CAT_WORLD
    if kind == RecipeType.CREATEACHARACTER:
        return CAT_CAS
    return None


def _load_json(name):
    """Load json."""
    try:
        with open(os.path.join(data_dir(), name), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _tid(value):
    """16 uppercase hex digits, no 0x - or None if it isn't a texture id."""
    v = str(value or "").strip()
    if v[:2].lower() == "0x":
        v = v[2:]
    try:
        return v.upper() if len(bytes.fromhex(v)) == 8 else None
    except ValueError:
        return None


def sort_channels(channels):
    return sorted(channels, key=lambda c: (CHANNEL_ORDER.index(c) if c in CHANNEL_ORDER else 99, c))


def _load_cas():
    """{part category: {"part / material": {channel: id}}} from cas_db.json."""
    db = _load_json(CAS_DB_FILE)
    out = {}
    for cat, parts in (db.get("categories") or {}).items():
        entries = {}
        for part in parts if isinstance(parts, list) else []:
            seen = set()
            for lod in ("high_poly", "low_poly"):
                for mat in ((part.get(lod) or {}).get("materials") or []):
                    if mat.get("id") in seen:
                        continue
                    seen.add(mat.get("id"))
                    chans = {}
                    for t in mat.get("textures") or []:
                        tid = _tid(t.get("id"))
                        if tid and t.get("channel"):
                            chans.setdefault(t["channel"], tid)
                    if not chans:
                        continue
                    label = f"{part.get('name', '?')} / {mat.get('name', '?')}"
                    while label in entries and entries[label] != chans:
                        label += "'"
                    entries[label] = chans
        if entries:
            out[cat] = entries
    return out


def load_category(category, reload=False):
    """{skater: {part: {channel: textureId}}} for a category (merged, cached)."""
    if reload or category not in _cache:
        if category == CAT_CAS:
            _cache[category] = _load_cas()
        else:
            merged = {}
            for name in _SOURCES.get(category, ()):
                for skater, parts in _load_json(name).items():
                    if not isinstance(parts, dict):
                        continue
                    for part, chans in parts.items():
                        if isinstance(chans, dict):
                            clean = {c: _tid(v) for c, v in chans.items() if _tid(v)}
                            if clean:
                                merged.setdefault(skater, {})[part] = clean
            for name in _LEGACY.get(category, ()):
                for skater, parts in _load_json(name).items():
                    if skater in merged or not isinstance(parts, dict):
                        continue
                    for part, tid in parts.items():
                        if _tid(tid):
                            merged.setdefault(skater, {})[part] = {DIFFUSE: _tid(tid)}
            _cache[category] = merged
    return _cache[category]


def skaters(category):
    return list(load_category(category).keys())


def parts(category, skater):
    """[(part label, {channel: textureId})] for one skater (or CAS part category)."""
    return list(load_category(category).get(skater, {}).items())


def channels(category, skater, part):
    """The channels one preset texture set has, in a sensible order."""
    return sort_channels(load_category(category).get(skater, {}).get(part, {}))


def texture_id(category, skater, part, channel=DIFFUSE):
    """16-hex id of one channel of a preset set, or None."""
    return load_category(category).get(skater, {}).get(part, {}).get(channel)


def skater_for_asset(category, label):
    """For Create-a-Character: the DB part category matching an asset label (Arm, Hair...), or None."""
    if category != CAT_CAS:
        return None
    return next((c for c in load_category(category) if c.lower() == str(label).lower()), None)
