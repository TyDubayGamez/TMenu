"""asset_core.py
Pure-Python (no Qt, no tkinter) byte-level logic behind TMenu's ASSETS subtab."""

import random
import re
import struct
from dataclasses import dataclass, field

from tabs.edit_skater.recipe_type import RecipeType, read_recipe_type
from tabs.edit_skater.texture_decals import (
    DECAL_CHANNEL, DECAL_MODEL_NAME, HIGH_RES_ARENAS, LOW_RES_ARENAS,
)

SAVED_FORMAT = "TMenuAsset"
SAVED_VERSION = 1
MAX_RECIPE_LENGTH = 8048   # same as edit_skater_data.RECIPE_LENGTH
TAIL_SIGNATURE = b"\x01\x00\x00\x00\x06"   # opens the gender/colors/graphics tail


class AssetEditError(Exception):
    """Raised when an edit is refused or would produce an unreadable recipe."""


# =============================================================================
# Small helpers
# =============================================================================

def hex_id(raw: bytes) -> str:
    return "0x" + bytes(raw).hex().upper()


def psg_name(raw: bytes) -> str:
    """Same 8 bytes as the on-disk file name the game resolves them to."""
    return "0x" + bytes(raw).hex().upper() + ".psg"


def _u32(v: int) -> bytes:
    return struct.pack(">I", v)


def looks_like_recipe(raw: bytes) -> bool:
    """Cheap sanity check before touching a memory buffer: every recipe starts
    00 00 00 07 <4B name length> and has a plausible name length."""
    return len(raw) > 0x20 and raw[:4] == b"\x00\x00\x00\x07" and raw[4:7] == b"\x00\x00\x00" and 0 < raw[7] < 0x40


# =============================================================================
# Offset walker
# =============================================================================

def _force_flag(raw: bytes) -> bytes:
    """Scratch copy with the texture-unlock flag forced to 0x02, so the tail is
    read whenever it is really there (the flag is an in-game toggle, not a
    promise about the file). Real bytes are never touched."""
    scratch = bytearray(raw)
    if len(raw) > 7:
        off = 0x13 + raw[7]
        if off < len(raw):
            scratch[off] = 2
    return bytes(scratch)


def compute_offsets(raw: bytes) -> dict:
    """Walk `raw` and record (start, end) spans for everything we might edit.
    Mirrors recipe_core.compute_offsets, plus whole-asset / whole-model spans."""
    data = _force_flag(raw)
    name_length = data[7]
    offsets = {
        "flag": (0x13 + name_length, 0x13 + name_length + 1),
        "recipe_name": data[8:8 + name_length].decode("ascii", errors="replace"),
    }

    index = 0x18 + name_length
    offsets["asset_list_count_pos"] = index - 1

    asset_lists = []
    for _ in range(data[index - 1]):
        al_start = index
        name_len = data[index + 3]
        index += 8 + name_len
        al = {
            "header": (al_start, index),
            "count_pos": index - 1,
            "folder_name": data[al_start + 4:al_start + 4 + name_len].decode("ascii", errors="replace"),
            "assets": [],
        }
        for _ in range(data[index - 1]):
            a_start = index
            index += 0x0C
            asset = {
                "asset_id": (a_start, a_start + 8),
                "model_count": (a_start + 8, a_start + 0x0C),
                "models": [],
            }
            for _ in range(data[index - 1]):
                m_start = index
                index += 0x25
                model = {
                    "lod": (m_start, m_start + 1),
                    "arena_id": (m_start + 1, m_start + 9),
                    "model_name": (m_start + 9, m_start + 17),
                    "material_id": (m_start + 0x19, m_start + 0x21),
                    "textures": [],
                    "extra_textures": [],     # the \"female Rostral\" extra loops (see below)
                }
                texture_loops = data[index - 0x11]   # "female Rostral" oddity
                for _ in range(data[index - 1]):
                    t_start = index
                    chan_len = data[index + 3]
                    name_start = index + 4 + chan_len
                    index += 12 + chan_len
                    model["textures"].append({
                        "channel": (t_start + 4, name_start),
                        "name": (name_start, name_start + 8),
                    })
                for _ in range(texture_loops - 1):
                    index += 0x10
                    for _ in range(data[index - 1]):
                        t_start = index
                        chan_len = data[index + 3]
                        name_start = index + 4 + chan_len
                        index += 12 + chan_len
                        model["extra_textures"].append({
                            "channel": (t_start + 4, name_start),
                            "name": (name_start, name_start + 8),
                        })
                model["span"] = (m_start, index)
                asset["models"].append(model)
            asset["span"] = (a_start, index)
            al["assets"].append(asset)
        al["span"] = (al_start, index)
        asset_lists.append(al)

    offsets["asset_lists"] = asset_lists
    offsets["asset_lists_end"] = index
    offsets["has_tail"] = False
    offsets["rgb_blocks"] = []
    offsets["rgb_count_spans"] = None
    offsets["rgb_blocks_end"] = None
    offsets["graphic_count_span"] = None
    offsets["graphic_blocks"] = []
    offsets["graphic_end"] = None
    offsets["tail_parse_error"] = None

    tail_index = index
    try:
        # A real tail always opens with 01 00 00 00 06. Without it, whatever
        # follows the asset lists is just the footer / zero padding of a live
        # memory buffer - reading that as a tail is what put new colors in the
        if data[index:index + 5] != TAIL_SIGNATURE:
            raise ValueError("no color/graphics tail")
        tail_index += 5
        gender_idx = tail_index
        _ = data[gender_idx]
        rgb_count_spans = ((gender_idx + 1, gender_idx + 5), (gender_idx + 5, gender_idx + 9))
        tail_index += 9
        rgb_blocks = []
        for _ in range(data[tail_index - 1]):
            s = tail_index
            tail_index += 0x2C
            if tail_index > len(data):
                raise IndexError("index out of range")
            rgb_blocks.append({
                "block": (s, tail_index),
                "index": (s, s + 4),
                "r": (s + 4, s + 8), "g": (s + 8, s + 12), "b": (s + 12, s + 16),
                "r2": (s + 16, s + 20), "g2": (s + 20, s + 24), "b2": (s + 24, s + 28),
                "asset_id": (s + 0x1C, s + 0x24),
                "material_id": (s + 0x24, s + 0x2C),
            })
        rgb_blocks_end = tail_index
        tail_index += 8
        graphic_count_span = (rgb_blocks_end + 4, rgb_blocks_end + 8)
        graphic_blocks = []
        for _ in range(data[tail_index - 1]):
            g = tail_index
            url_len = data[tail_index + 3]
            tail_index += 5 + 24 + url_len + 1
            if tail_index > len(data):
                raise IndexError("index out of range")
            # 4B url length + url + 8B AssetID + 8B MaterialID + 8B zero + 1B http flag + 1B index
            graphic_blocks.append({
                "span": (g, tail_index),
                "url": (g + 4, g + 4 + url_len),
                "asset_id": (g + 4 + url_len, g + 12 + url_len),
                "material_id": (g + 12 + url_len, g + 20 + url_len),
            })
        graphic_end = tail_index
        bm_start = tail_index + 4
        gv_start = bm_start + 76 + 20
        if gv_start + 80 <= len(data):
            tail_index = gv_start + 80
    except Exception as e:
        offsets["tail_parse_error"] = f"{type(e).__name__}: {e}"
    else:
        index = tail_index
        offsets["has_tail"] = True
        offsets["rgb_count_spans"] = rgb_count_spans
        offsets["rgb_blocks_end"] = rgb_blocks_end
        offsets["rgb_blocks"] = rgb_blocks
        offsets["graphic_count_span"] = graphic_count_span
        offsets["graphic_blocks"] = graphic_blocks
        offsets["graphic_end"] = graphic_end

    offsets["end_index"] = index
    return offsets


def _footer(end_index: int):
    pad = 4 - (end_index % 4) if end_index % 4 != 0 else 4
    field_start = end_index + pad
    return field_start, struct.pack(">I", field_start)   # length - 4 == field_start


def fix_footer(raw: bytes, end_index: int) -> bytes:
    """Rebuild the trailing zero-pad + length footer after `end_index`."""
    field_start, field_bytes = _footer(end_index)
    return raw[:end_index] + b"\x00" * (field_start - end_index) + field_bytes


def recipe_length(raw: bytes) -> int:
    """Real length of the recipe inside a (possibly zero-padded) buffer."""
    field_start, _ = _footer(compute_offsets(raw)["end_index"])
    return field_start + 4


# =============================================================================
# Reading: a friendly view over the offsets
# =============================================================================

@dataclass
class ModelInfo:
    """Modelinfo."""
    lod: int
    arena_id: bytes
    model_name: bytes
    material_id: bytes
    textures: list = field(default_factory=list)   # [(channel, name_bytes)]


@dataclass
class AssetInfo:
    """Assetinfo."""
    label: str              # "Hat", "Hat 2", ... (what the dropdown shows)
    folder: str
    number: int             # 1-based position inside its folder
    asset_id: bytes
    models: list            # [ModelInfo]
    list_index: int
    asset_index: int


def _label(folder: str, number: int) -> str:
    return folder if number == 1 else f"{folder} {number}"


def list_assets(raw: bytes) -> list:
    """List assets."""
    offs = compute_offsets(raw)
    out = []
    for li, al in enumerate(offs["asset_lists"]):
        for ai, a in enumerate(al["assets"]):
            models = []
            for m in a["models"]:
                models.append(ModelInfo(
                    lod=raw[m["lod"][0]],
                    arena_id=bytes(raw[slice(*m["arena_id"])]),
                    model_name=bytes(raw[slice(*m["model_name"])]),
                    material_id=bytes(raw[slice(*m["material_id"])]),
                    textures=[(bytes(raw[slice(*t["channel"])]).decode("ascii", errors="replace"),
                               bytes(raw[slice(*t["name"])])) for t in m["textures"]],
                ))
            out.append(AssetInfo(_label(al["folder_name"], ai + 1), al["folder_name"], ai + 1,
                                 bytes(raw[slice(*a["asset_id"])]), models, li, ai))
    return out


def recipe_name(raw: bytes) -> str:
    """The recipe's own name - for a skater that is its ID (big_black, cas_db, ...)."""
    return compute_offsets(raw)["recipe_name"]


def find_asset(raw: bytes, label: str):
    return next((a for a in list_assets(raw) if a.label == label), None)


def describe(info: AssetInfo) -> str:
    """Describe."""
    tex = sum(len(m.textures) for m in info.models)
    text = (f"AssetID {hex_id(info.asset_id)}  |  {len(info.models)} model(s)  |  "
            f"{tex} texture(s)")
    if info.models and all(m.model_name == DECAL_MODEL_NAME for m in info.models):
        text += "  |  custom textures"
    return text


# =============================================================================
# Writing: patch, validate, re-footer
# =============================================================================

def _apply(raw: bytes, patches: list, original_offsets: dict = None) -> bytes:
    """patches: [(start, end, new_bytes)] against `raw`. Applied right-to-left so a length change never shifts an offset a later patch still needs."""
    if not patches:
        return raw
    ordered = sorted(patches, key=lambda p: (p[0], p[1]), reverse=True)
    for (s1, e1, _), (s2, e2, _) in zip(ordered, ordered[1:]):
        if s1 < e2:      # ordered[1] starts before ordered[0]; overlap if it ends after ordered[0] starts
            raise AssetEditError("Internal error: overlapping edits.")
    buf = bytearray(raw)
    for s, e, new in ordered:
        buf[s:e] = bytes(new)
    try:
        offs = compute_offsets(bytes(buf))
        new_raw = fix_footer(bytes(buf), offs["end_index"])
        compute_offsets(new_raw)
    except Exception as e:
        raise AssetEditError(f"That change produced a recipe that can't be read back ({e}). Nothing was changed.")
    if len(new_raw) > MAX_RECIPE_LENGTH:
        raise AssetEditError(
            f"Recipe would be {len(new_raw)} bytes, over the {MAX_RECIPE_LENGTH}-byte limit. Nothing was changed.")
    return new_raw


def _total_assets(offs: dict) -> int:
    return sum(len(al["assets"]) for al in offs["asset_lists"])


def _locate(offs: dict, label: str):
    """Locate."""
    for al in offs["asset_lists"]:
        for ai, a in enumerate(al["assets"]):
            if _label(al["folder_name"], ai + 1) == label:
                return al, a, ai
    raise AssetEditError(f"'{label}' isn't in this recipe (try REFRESH).")


def remove_asset(raw: bytes, label: str) -> bytes:
    """Remove asset."""
    offs = compute_offsets(raw)
    if _total_assets(offs) <= 1:
        raise AssetEditError("Your skater must have at least 1 asset!")
    al, a, _ = _locate(offs, label)
    if _is_decal_asset(raw, a):
        raise AssetEditError(f"{label} holds your custom textures. Use UNDO to take a custom "
                             "texture back - removing it here would leave its link behind.")
    if len(al["assets"]) > 1:
        cp = al["count_pos"]
        patches = [(cp, cp + 1, bytes([raw[cp] - 1])), (*a["span"], b"")]
    else:      # last asset in its folder -> drop the whole folder entry
        cp = offs["asset_list_count_pos"]
        patches = [(cp, cp + 1, bytes([raw[cp] - 1])), (*al["span"], b"")]
    return _apply(raw, patches)


def fix_crash(raw: bytes):
    """Remove the low-LOD model (Models[1]) from every asset that has one."""
    offs = compute_offsets(raw)
    patches, changed = [], 0
    for al in offs["asset_lists"]:
        for a in al["assets"]:
            if len(a["models"]) > 1 and not _is_decal_asset(raw, a):
                patches.append((*a["model_count"], _u32(len(a["models"]) - 1)))
                patches.append((*a["models"][1]["span"], b""))
                changed += 1
    return _apply(raw, patches), changed


def apply_low_poly(raw: bytes, label: str = None):
    """Copy ArenaID + ModelName of Models[1] onto Models[0] (label=None -> every
    asset). MaterialID / textures on Models[0] are left alone."""
    offs = compute_offsets(raw)
    if label is None:
        targets = [a for al in offs["asset_lists"] for a in al["assets"]]
    else:
        targets = [_locate(offs, label)[1]]
    patches, changed = [], 0
    for a in targets:
        if len(a["models"]) > 1 and not _is_decal_asset(raw, a):
            m0, m1 = a["models"][0], a["models"][1]
            patches.append((m0["arena_id"][0], m0["model_name"][1],
                            bytes(raw[m1["arena_id"][0]:m1["model_name"][1]])))
            changed += 1
    return _apply(raw, patches), changed


# ---- saved assets (JSON) ----------------------------------------------------

def export_saved_asset(raw: bytes, label: str) -> dict:
    """JSON-ready dict for one asset. Stores the asset's exact bytes (so nothing
    is lost) plus human-readable fields for people who open the file."""
    offs = compute_offsets(raw)
    al, a, _ = _locate(offs, label)
    info = find_asset(raw, label)
    return {
        "format": SAVED_FORMAT,
        "version": SAVED_VERSION,
        "folder": al["folder_name"],
        "asset_id": info.asset_id.hex().upper(),
        "models": [{
            "lod": m.lod,
            "arena_id": m.arena_id.hex().upper(),
            "model_file": psg_name(m.model_name),
            "material_id": m.material_id.hex().upper(),
            "textures": [{"channel": c, "file": psg_name(n)} for c, n in m.textures],
        } for m in info.models],
        "data": bytes(raw[slice(*a["span"])]).hex().upper(),
    }


def _validate_saved(saved: dict) -> tuple:
    """Validate saved."""
    try:
        if saved.get("format") != SAVED_FORMAT:
            raise ValueError("not a TMenu saved-asset file")
        folder = str(saved["folder"])
        data = bytes.fromhex(saved["data"])
        folder.encode("ascii")
        # the blob must be exactly one well-formed asset: walk it as a mini recipe
        probe = _wrap_asset_as_recipe(folder, data)
        offs = compute_offsets(probe)
        al = offs["asset_lists"][0]
        if len(offs["asset_lists"]) != 1 or len(al["assets"]) != 1 or al["assets"][0]["span"][1] - al["assets"][0]["span"][0] != len(data):
            raise ValueError("asset data is the wrong size")
    except AssetEditError:
        raise
    except Exception as e:
        raise AssetEditError(f"Can't use that saved asset: {e}")
    return folder, data


def _wrap_asset_as_recipe(folder: str, asset_bytes: bytes) -> bytes:
    """Minimal throwaway recipe (name 'x', flag 0) holding one asset, used only
    to validate a saved blob with the same walker that reads real recipes."""
    name = b"x"
    head = b"\x00\x00\x00\x07" + _u32(len(name)) + name + _u32(0) + b"\x00\x00\x00\x0f\x00\x00\x00\x00"
    head += b"\x00\x00\x00\x01"                       # one asset list
    fb = folder.encode("ascii")
    return head + _u32(len(fb)) + fb + b"\x00\x00\x00\x01" + asset_bytes + b"\x00" * 8


def add_saved_asset(raw: bytes, saved: dict):
    """Add a saved asset: joins the existing folder if the recipe already has
    one, otherwise adds a new folder entry. Returns (new_raw, message)."""
    folder, blob = _validate_saved(saved)
    offs = compute_offsets(raw)
    new_id = blob[:8]
    for info in list_assets(raw):
        if info.asset_id == new_id:
            raise AssetEditError(f"This recipe already contains that asset ({info.label}).")
    existing = next((al for al in offs["asset_lists"] if al["folder_name"] == folder), None)
    if existing is not None:
        if raw[existing["count_pos"]] >= 255:
            raise AssetEditError(f"The {folder} folder can't hold any more assets.")
        cp = existing["count_pos"]
        patches = [(cp, cp + 1, bytes([raw[cp] + 1])), (existing["span"][1], existing["span"][1], blob)]
        msg = f"Added to existing {folder} folder."
    else:
        cp = offs["asset_list_count_pos"]
        if raw[cp] >= 255:
            raise AssetEditError("This recipe can't hold any more asset folders.")
        fb = folder.encode("ascii")
        header = _u32(len(fb)) + fb + b"\x00\x00\x00\x01"
        at = offs["asset_lists_end"]
        patches = [(cp, cp + 1, bytes([raw[cp] + 1])), (at, at, header + blob)]
        msg = f"Added new {folder} folder."
    return _apply(raw, patches), msg


# ---- per-asset RGB ------------------------------------------------------------

def _rgb_block_for(raw: bytes, offs: dict, asset_id: bytes):
    """Rgb block for."""
    for i, b in enumerate(offs["rgb_blocks"]):
        if bytes(raw[slice(*b["asset_id"])]) == asset_id:
            return i, b
    return None, None


def get_asset_rgb(raw: bytes, label: str):
    """Get asset rgb."""
    offs = compute_offsets(raw)
    _, a, _ = _locate(offs, label)
    if not offs["has_tail"]:
        return None
    _, blk = _rgb_block_for(raw, offs, bytes(raw[slice(*a["asset_id"])]))
    if blk is None:
        return None
    return tuple(struct.unpack(">f", raw[slice(*blk[c])])[0] for c in ("r", "g", "b"))


def set_asset_rgb(raw: bytes, labels: list, rgb: tuple) -> bytes:
    """Recolor (or add a color block for) each labelled asset."""
    offs = compute_offsets(raw)
    targets = []
    for lab in labels:
        _, a, _ = _locate(offs, lab)
        aid = bytes(raw[slice(*a["asset_id"])])
        mid = bytes(raw[slice(*a["models"][0]["material_id"])]) if a["models"] else bytes(8)
        if (aid, mid) not in targets:
            targets.append((aid, mid))
    if not targets:
        raise AssetEditError("Nothing to color.")

    has_tail = offs["has_tail"]
    patches, fresh = [], []
    for aid, mid in targets:
        i, blk = _rgb_block_for(raw, offs, aid) if has_tail else (None, None)
        if blk is not None:
            for chan, pair, val in zip("rgb", ("r2", "g2", "b2"), rgb):
                packed = struct.pack(">f", val)
                patches += [(*blk[chan], packed), (*blk[pair], packed)]
        else:
            fresh.append((aid, mid))

    if fresh:
        count = len(offs["rgb_blocks"]) if has_tail else 0
        if count + len(fresh) > 255:
            raise AssetEditError("A recipe can't hold more than 255 colors.")
        floats = b"".join(struct.pack(">f", v) for v in rgb)
        blocks = b"".join(bytes([0, 0, 0, count + k]) + floats + floats + a + m
                          for k, (a, m) in enumerate(fresh))
        total = _u32(count + len(fresh))
        if has_tail:
            end = offs["rgb_blocks_end"]
            patches.append((end, end, blocks))
            for s0, e0 in offs["rgb_count_spans"]:
                patches.append((s0, e0, total))
        else:
            # No tail yet: build one, exactly as the recipe editor does. It
            # replaces everything after the asset lists, so cut the buffer
            # there first - otherwise the zero padding of a live memory
            tail = (TAIL_SIGNATURE + b"\x00" + total + total + blocks
                    + b"\x00\x00\x00\x05" + b"\x00\x00\x00\x00")
            raw = raw[:offs["asset_lists_end"]]
            patches = [(offs["asset_lists_end"], offs["asset_lists_end"], tail)]
            flag_pos = offs["flag"][0]
            if raw[flag_pos] != 2:
                patches.append((flag_pos, flag_pos + 1, b"\x02"))
            return _apply(raw, patches)

    # Colors only take effect when the texture folder is unlocked (flag 0x02).
    flag_pos = offs["flag"][0]
    if patches and raw[flag_pos] != 2:
        patches.append((flag_pos, flag_pos + 1, b"\x02"))
    return _apply(raw, patches)


# ---- texture swap -------------------------------------------------------------

def set_asset_texture(raw: bytes, label: str, texture_id: str, channel: str = "diffuse"):
    """Point every `channel` texture of one asset (all its models / LODs) at `texture_id` (16 hex digits, with or without a leading 0x). The id is the same 8 bytes in the same place, so the recipe never changes size."""
    tid = str(texture_id).strip()
    if tid[:2].lower() == "0x":
        tid = tid[2:]
    try:
        new_bytes = bytes.fromhex(tid)
    except ValueError:
        new_bytes = b""
    if len(new_bytes) != 8:
        raise AssetEditError(f"'{texture_id}' isn't a valid texture id (need 16 hex digits).")
    offs = compute_offsets(raw)
    _, a, _ = _locate(offs, label)
    patches = []
    for m in a["models"]:
        for t in m["textures"]:
            chan = bytes(raw[slice(*t["channel"])]).decode("ascii", errors="replace")
            if chan == channel and bytes(raw[slice(*t["name"])]) != new_bytes:
                patches.append((*t["name"], new_bytes))
    if not patches and not any(
            bytes(raw[slice(*t["channel"])]).decode("ascii", errors="replace") == channel
            for m in a["models"] for t in m["textures"]):
        raise AssetEditError(f"{label} has no {channel} texture to swap.")
    # Swapped textures only show when the texture folder is unlocked (flag
    # 0x02, 12 bytes after the name) - same as when colors are written.
    swapped = len(patches)
    flag_pos = offs["flag"][0]
    if raw[flag_pos] != 2:
        patches.append((flag_pos, flag_pos + 1, b"\x02"))
    if not patches:
        return raw, 0     # already that texture, flag already set
    return _apply(raw, patches), swapped


# ---- misc ---------------------------------------------------------------------

def write_span(old_raw: bytes, new_raw: bytes) -> bytes:
    """Bytes to write to memory for `new_raw`: the new recipe, zero-extended over
    whatever the old recipe occupied so no stale tail bytes are left behind."""
    old_len = recipe_length(old_raw)
    return new_raw + b"\x00" * max(0, old_len - len(new_raw))


# =============================================================================
# Decal assets (where custom textures live)
# =============================================================================
#
# A custom texture is a "decal": a small model (DECAL_MODEL_NAME) with a single
# "decal" texture whose id - the arena - the part's diffuse is pointed at. The

MISC = "Misc"
MAX_CUSTOM = 5          # custom textures one recipe can hold
MAX_URL = 255           # the recipe stores the URL length in one byte
RES_LOW, RES_HIGH = "low", "high"
DEFAULT_CHANNEL = "diffuse"
MARQUEE_GENDER_BYTE = 136   # marquee skaters have no male/female; their gender byte is 136


def _span(raw: bytes, span) -> bytes:
    return bytes(raw[span[0]:span[1]])


def _chan_name(raw: bytes, t: dict) -> str:
    return _span(raw, t["channel"]).decode("ascii", errors="replace")


def _model_textures(m: dict) -> list:
    """Every texture entry of a model: the normal ones plus the extra loops."""
    return m["textures"] + m["extra_textures"]


def _is_decal_asset(raw: bytes, a: dict) -> bool:
    return bool(a["models"]) and all(_span(raw, m["model_name"]) == DECAL_MODEL_NAME for m in a["models"])


def _channel_slots(raw: bytes, a: dict, channel: str) -> list:
    """[((model index, n-th texture of that channel), (start, end))] for every
    `channel` texture id of one asset, across all its models."""
    out = []
    for mi, m in enumerate(a["models"]):
        k = 0
        for t in _model_textures(m):
            if _chan_name(raw, t) == channel:
                out.append(((mi, k), t["name"]))
                k += 1
    return out


def _gear_assets(raw: bytes, offs: dict, labels):
    """[(label, asset)] for the labelled assets (None = every one), leaving out
    the Misc folder and decal assets - they aren't gear."""
    wanted = None if labels is None else set(labels)
    out = []
    for al in offs["asset_lists"]:
        if al["folder_name"] == MISC:
            continue
        for ai, a in enumerate(al["assets"]):
            lab = _label(al["folder_name"], ai + 1)
            if (wanted is None or lab in wanted) and not _is_decal_asset(raw, a):
                out.append((lab, a))
    return out


def _unlock_flag_patch(raw: bytes, offs: dict) -> list:
    """Custom / swapped textures only show when the texture folder is unlocked
    (flag 0x02, 12 bytes after the recipe name)."""
    pos = offs["flag"][0]
    return [(pos, pos + 1, b"\x02")] if raw[pos] != 2 else []


# =============================================================================
# Layers: glossy + dirt
# =============================================================================
#   Glossy : the part's "normal" texture is pointed at a shared, flat normal
#            texture, so the surface has no bumps and reads smooth/shiny.
#   Dirt   : the part's "decal2" texture (the dirt layer) is pointed at a tiny

GLOSS_CHANNEL = "normal"
DIRT_CHANNEL = "decal2"
# Create-a-Character parts use their own gloss texture; Marquee, Living World
# (peds + props) and Vehicle recipes all share one (they read the same folder).
GLOSS_TEXTURE_CAS = bytes([0x00, 0x00, 0x1E, 0x63, 0x03, 0xE3, 0x88, 0x18])
GLOSS_TEXTURE_WORLD = bytes([0x00, 0x00, 0x08, 0xCA, 0x03, 0xE3, 0x88, 0x18])
INVISIBLE_TEXTURE = bytes([0x00, 0x00, 0x0B, 0xC0, 0x03, 0xE3, 0x88, 0x18])


def gloss_texture_for(raw: bytes):
    """The gloss normal texture id for this recipe's type, or None when the
    type isn't known."""
    kind = read_recipe_type(raw)
    if kind == RecipeType.CREATEACHARACTER:
        return GLOSS_TEXTURE_CAS
    if kind in (RecipeType.MARQUEE, RecipeType.LIVINGWORLD, RecipeType.VEHICLE):
        return GLOSS_TEXTURE_WORLD
    return None


# The blank texture each recipe type's dirt (decal2) layer is pointed at to remove the dirt.
DIRT_REMOVERS = {
    RecipeType.CREATEACHARACTER: INVISIBLE_TEXTURE,
    RecipeType.MARQUEE: bytes([0x00, 0x00, 0x1F, 0xE7, 0x03, 0xE3, 0x88, 0x18]),
}


def dirt_texture_for(raw: bytes):
    """The dirt-remover texture id for this recipe's type, or None when the type has none."""
    return DIRT_REMOVERS.get(read_recipe_type(raw))


def dirt_supported(raw: bytes) -> bool:
    return dirt_texture_for(raw) is not None


def layer_state(raw: bytes, labels, channel: str, target: bytes):
    """(total, at_target) `channel` textures on the labelled assets (None = all)."""
    offs = compute_offsets(raw)
    total = at = 0
    for _lab, a in _gear_assets(raw, offs, labels):
        for _key, sp in _channel_slots(raw, a, channel):
            total += 1
            at += _span(raw, sp) == target
    return total, at


def set_layer(raw: bytes, labels, channel: str, target: bytes, memory: dict, scope, tag: str):
    """Point every `channel` texture of the labelled assets (None = all) at
    `target`, remembering the ids that were there in `memory` (keyed by
    scope/tag/asset/model/slot). Returns (new_raw, changed, total)."""
    offs = compute_offsets(raw)
    patches, remember, total = [], {}, 0
    for _lab, a in _gear_assets(raw, offs, labels):
        aid = _span(raw, a["asset_id"])
        for (mi, k), sp in _channel_slots(raw, a, channel):
            total += 1
            cur = _span(raw, sp)
            if cur != target:
                remember[(scope, tag, aid, mi, k)] = cur
                patches.append((*sp, target))
    if total == 0:
        raise AssetEditError(f"No {channel} textures found on that part.")
    if not patches:
        return raw, 0, total
    patches += _unlock_flag_patch(raw, offs)
    new_raw = _apply(raw, patches)
    for key, cur in remember.items():
        memory.setdefault(key, cur)
    return new_raw, len(remember), total


def restore_layer(raw: bytes, labels, channel: str, target: bytes, memory: dict, scope, tag: str):
    """Put back the ids remembered by set_layer. Returns (new_raw, restored,
    unknown) - unknown counts textures at `target` whose original isn't known."""
    offs = compute_offsets(raw)
    patches, unknown = [], 0
    for _lab, a in _gear_assets(raw, offs, labels):
        aid = _span(raw, a["asset_id"])
        for (mi, k), sp in _channel_slots(raw, a, channel):
            if _span(raw, sp) != target:
                continue
            orig = memory.get((scope, tag, aid, mi, k))
            if orig is None or orig == target:
                unknown += 1
            else:
                patches.append((*sp, orig))
    return (_apply(raw, patches) if patches else raw), len(patches), unknown


# =============================================================================
# Custom textures (uploaded pictures)
# =============================================================================

def check_texture_url(url: str) -> str:
    """Check texture url."""
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        raise AssetEditError("The texture link has to start with http:// or https://")
    try:
        url.encode("ascii")
    except UnicodeEncodeError:
        raise AssetEditError("The texture link can only use plain ASCII characters.")
    if any(c.isspace() for c in url):
        raise AssetEditError("The texture link can't contain spaces.")
    if len(url) > MAX_URL:
        raise AssetEditError(f"The texture link is too long ({len(url)} of {MAX_URL} characters).")
    return url


def arena_res(arena: bytes) -> str:
    """RES_LOW if this texture id is one of the 256x128 placeholders, else RES_HIGH."""
    return RES_LOW if bytes(arena) in set(LOW_RES_ARENAS) else RES_HIGH


def custom_texture_count(raw: bytes) -> int:
    offs = compute_offsets(raw)
    return sum(len(a["models"]) for al in offs["asset_lists"] for a in al["assets"]
               if _is_decal_asset(raw, a))


def _decal_model_bytes(lod: int, arena: bytes, material: bytes, rng) -> bytes:
    return (bytes([lod]) + rng.randbytes(8) + DECAL_MODEL_NAME + b"\x00\x00\x00\x01\x00\x00\x00\x01"
            + material + _u32(1) + _u32(len(DECAL_CHANNEL)) + DECAL_CHANNEL.encode("ascii") + arena)


def _graphic_entry(url: str, asset_id: bytes, material_id: bytes, index: int) -> bytes:
    return (_u32(len(url)) + url.encode("ascii") + asset_id + material_id + bytes(8)
            + bytes([1 if "http" in url else 0]) + bytes([index]))


def _pick_arena(res: str, used: set, rng) -> bytes:
    """Pick arena."""
    pool = LOW_RES_ARENAS if res == RES_LOW else HIGH_RES_ARENAS
    free = [x for x in pool if x not in used]
    if not free:
        raise AssetEditError("Out of free texture slots for that resolution.")
    return rng.choice(free)


def apply_custom_texture(raw: bytes, label: str, url: str, res: str = RES_HIGH,
                         channel: str = DEFAULT_CHANNEL, rng=None):
    """Make the `channel` texture of one part download from `url`. `res` is RES_LOW (256x128) or RES_HIGH (512x512): it decides which kind of texture id the part is pointed at, so it has to match the picture's size."""
    return _apply_custom(raw, [label], url, res, channel, rng)


def apply_custom_texture_parts(raw: bytes, labels, url: str, res: str = RES_HIGH,
                               channel: str = DEFAULT_CHANNEL, rng=None):
    """apply_custom_texture for a chosen group of parts at once. They share ONE decal (one
    custom-texture slot), and a link the recipe already has is reused, never added twice."""
    return _apply_custom(raw, list(labels), url, res, channel, rng)


def apply_custom_texture_all(raw: bytes, url: str, res: str = RES_HIGH,
                             channel: str = DEFAULT_CHANNEL, rng=None):
    """apply_custom_texture for every gear part at once. All the parts that have the `channel` texture share ONE decal (so it costs a single custom-texture slot); parts that don't have that channel are left alone."""
    return _apply_custom(raw, None, url, res, channel, rng)


def _decal_for_url(raw: bytes, offs: dict, decals: list, url: str, res: str):
    """(decal asset, decal model, graphic block, arena) of the decal this recipe already has
    for `url` at this resolution, or None. A recipe's limit (MAX_CUSTOM) is on different
    download links, so the same picture can be reused on as many parts as you like."""
    for blk in offs["graphic_blocks"]:
        if _span(raw, blk["url"]).decode("ascii", errors="replace") != url:
            continue
        for _dal, da in decals:
            if _span(raw, da["asset_id"]) != _span(raw, blk["asset_id"]):
                continue
            for m in da["models"]:
                if m["textures"] and _span(raw, m["material_id"]) == _span(raw, blk["material_id"]):
                    arena = _span(raw, m["textures"][0]["name"])
                    if arena_res(arena) == res:
                        return da, m, blk, arena
    return None


def _drop_low_poly_patches(offs: dict):
    """Patches that remove the low-poly models of the gear parts (Misc folders are left
    alone) so a custom texture shows at every distance. Returns (patches, how many)."""
    patches, dropped = [], 0
    for al2 in offs["asset_lists"]:
        if al2["folder_name"] == MISC:
            continue
        for a2 in al2["assets"]:
            if len(a2["models"]) > 1:
                patches.append((*a2["model_count"], _u32(len(a2["models"]) - 1)))
                patches.append((*a2["models"][1]["span"], b""))
                dropped += 1
    return patches, dropped


def _apply_custom(raw: bytes, labels, url: str, res: str, channel: str, rng):
    """Shared body of apply_custom_texture (labels = [one label]) and
    apply_custom_texture_all (labels = None -> every gear part)."""
    rng = rng or random.SystemRandom()
    url = check_texture_url(url)
    offs = compute_offsets(raw)
    if labels is None:
        parts = _gear_assets(raw, offs, None)
    else:
        parts = []
        for label in labels:
            al, a, _ = _locate(offs, label)
            if al["folder_name"] == MISC or _is_decal_asset(raw, a):
                raise AssetEditError("Pick a gear part (hat, shirt, board, ...) for a custom texture.")
            parts.append((label, a))
    tgt_parts, skipped = [], []
    for lab, a in parts:
        slots = [sp for (mi, _k), sp in _channel_slots(raw, a, channel) if mi == 0]
        if slots:
            tgt_parts.append((lab, a, slots))
        else:
            skipped.append(lab)
    if not tgt_parts:
        raise AssetEditError(f"{labels[0]} has no {channel} texture to replace." if labels
                             else f"None of the parts has a {channel} texture.")
    targets = [sp for _lab, _a, slots in tgt_parts for sp in slots]
    target_assets = [a for _lab, a, _slots in tgt_parts]
    curs = {_span(raw, sp) for sp in targets}
    if len(tgt_parts) == 1:
        cur = _span(raw, targets[0])
    else:
        cur = next(iter(curs)) if len(curs) == 1 else None      # shared id, or mixed

    used = set()
    for al2 in offs["asset_lists"]:
        for a2 in al2["assets"]:
            for m in a2["models"]:
                used.update(_span(raw, t["name"]) for t in _model_textures(m))

    decals = [(al2, a2) for al2 in offs["asset_lists"] for a2 in al2["assets"] if _is_decal_asset(raw, a2)]

    # do these parts already own a decal on that channel?
    own = None
    for _dal, da in (decals if cur is not None else []):
        for m in da["models"]:
            if m["textures"] and _span(raw, m["textures"][0]["name"]) == cur:
                blk = next((g for g in offs["graphic_blocks"]
                            if _span(raw, g["asset_id"]) == _span(raw, da["asset_id"])
                            and _span(raw, g["material_id"]) == _span(raw, m["material_id"])), None)
                if blk is not None:
                    own = (da, m, blk)
    if own is not None:      # ...unless another part uses the same decal: don't change theirs
        for al2 in offs["asset_lists"]:
            for a2 in al2["assets"]:
                if any(a2 is t for t in target_assets) or _is_decal_asset(raw, a2):
                    continue
                for m in a2["models"]:
                    if any(_span(raw, t["name"]) == cur for t in _model_textures(m)):
                        own = None

    flag = _unlock_flag_patch(raw, offs)

    # this picture (same link, same size) is already in the recipe: point the parts at that
    # decal instead of adding another one, so it costs no extra custom-texture slot
    same = _decal_for_url(raw, offs, decals, url, res)
    if same is not None and (own is None or own[2]["span"] != same[2]["span"]):
        arena = same[3]
        low, dropped = _drop_low_poly_patches(offs)
        patches = [(*sp, arena) for sp in targets if _span(raw, sp) != arena] + low
        if patches:
            patches += flag
        return (_apply(raw, patches) if patches else raw, "reused",
                {"arena": arena, "dropped_low": dropped, "parts": len(tgt_parts), "skipped": skipped})

    arena = _pick_arena(res, used, rng)

    if own is not None:
        da, dm, blk = own
        index = raw[blk["span"][1] - 1]
        patches = [
            (*blk["span"], _graphic_entry(url, _span(raw, da["asset_id"]), _span(raw, dm["material_id"]), index)),
            (*dm["textures"][0]["name"], arena),
        ] + [(*sp, arena) for sp in targets] + flag
        return (_apply(raw, patches), "updated",
                {"arena": arena, "dropped_low": 0, "parts": len(tgt_parts), "skipped": skipped})

    # ---- add a new decal ----------------------------------------------------
    if custom_texture_count(raw) >= MAX_CUSTOM:
        raise AssetEditError(f"Limit reached: a recipe can hold at most {MAX_CUSTOM} custom textures.")
    if not offs["has_tail"] and raw[offs["asset_lists_end"]:offs["asset_lists_end"] + 5] == TAIL_SIGNATURE:
        raise AssetEditError("This recipe's color/graphics section couldn't be read safely, "
                             "so no custom texture was added.")
    material = rng.randbytes(8)
    patches, end_insert = [], b""

    home = next(((dal, da) for dal, da in decals if len(da["models"]) < MAX_CUSTOM), None)
    if home is not None:
        dal, da = home
        asset_id = _span(raw, da["asset_id"])
        lod = 0 if not da["models"] else 2
        patches.append((*da["model_count"], _u32(len(da["models"]) + 1)))
        patches.append((da["span"][1], da["span"][1], _decal_model_bytes(lod, arena, material, rng)))
    else:
        asset_id = rng.randbytes(8)
        asset_bytes = asset_id + _u32(1) + _decal_model_bytes(0, arena, material, rng)
        misc = next((x for x in offs["asset_lists"] if x["folder_name"] == MISC), None)
        if misc is not None:
            if raw[misc["count_pos"]] >= 255:
                raise AssetEditError("The Misc folder can't hold any more assets.")
            patches.append((misc["count_pos"], misc["count_pos"] + 1, bytes([raw[misc["count_pos"]] + 1])))
            patches.append((misc["span"][1], misc["span"][1], asset_bytes))
        else:
            cp = offs["asset_list_count_pos"]
            if raw[cp] >= 255:
                raise AssetEditError("This recipe can't hold any more asset folders.")
            patches.append((cp, cp + 1, bytes([raw[cp] + 1])))
            end_insert += _u32(len(MISC)) + MISC.encode("ascii") + b"\x00\x00\x00\x01" + asset_bytes

    # the part's texture now points at the decal
    patches += [(*sp, arena) for sp in targets]

    # low-poly models of the gear parts go (Misc folders are left alone)
    low, dropped = _drop_low_poly_patches(offs)
    patches += low

    if end_insert:
        patches.append((offs["asset_lists_end"], offs["asset_lists_end"], end_insert))
    patches += flag
    info = {"arena": arena, "dropped_low": dropped, "parts": len(tgt_parts), "skipped": skipped}

    # the graphic list entry that says where to download the decal from
    if offs["has_tail"]:
        index = len(offs["graphic_blocks"])
        g_end = offs["graphic_end"]
        patches.append((g_end, g_end, _graphic_entry(url, asset_id, material, index)))
        patches.append((*offs["graphic_count_span"], _u32(index + 1)))
        return _apply(raw, patches), "added", info

    # No color/graphics section yet: build one, as set_asset_rgb does. The buffer is
    # cut at the end of the asset lists first (so zero padding isn't read as one), the
    # asset-list edits are made, and the new section goes on after that - two steps,
    mid = _apply(raw[:offs["asset_lists_end"]], patches)
    gender = MARQUEE_GENDER_BYTE if read_recipe_type(raw) == RecipeType.MARQUEE else 0
    tail = (TAIL_SIGNATURE + bytes([gender]) + _u32(0) + _u32(0) + b"\x00\x00\x00\x05" + _u32(1)
            + _graphic_entry(url, asset_id, material, 0))
    end = compute_offsets(mid)["asset_lists_end"]
    return _apply(mid, [(end, end, tail)]), "added", info


def link_key(url: str) -> str:
    """What two texture links are compared by: scheme and host ignore case, a trailing
    slash and surrounding spaces are ignored, the rest of the link must match exactly."""
    url = (url or "").strip()
    scheme, sep, rest = url.partition("://")
    if not sep:
        return url
    host, slash, path = rest.partition("/")
    return f"{scheme.lower()}://{host.lower()}{slash}{path}".rstrip("/")


def all_texture_links(raw: bytes) -> list:
    """Every download link stored anywhere in a recipe (no repeats, in recipe order).

    The whole buffer is searched, not just the graphics section the walker found, so a
    link is still found when the section after the asset lists can't be read. A link is
    stored as a 4-byte length followed by the link itself, so every "http(s)://" is only
    taken when the 4 bytes in front of it really give the length of a clean ASCII link
    (the 8-byte ids that follow a link can look like text, so the length is what ends it)."""
    raw = bytes(raw)
    found = []           # (position in the recipe, link) for every link seen
    pos_end = 0          # where the last accepted link ended, so a match inside it is skipped
    for m in re.finditer(rb"https?://", raw, re.IGNORECASE):
        pos = m.start()
        if pos < pos_end or pos < 4:
            continue
        length = int.from_bytes(raw[pos - 4:pos], "big")
        if not 11 <= length <= MAX_URL or pos + length > len(raw):
            continue
        chunk = raw[pos:pos + length]
        if all(0x21 <= b <= 0x7E for b in chunk):
            found.append((pos, chunk.decode("ascii")))
            pos_end = pos + length
    try:    # whatever the walker read as graphic entries counts too (same links, so no repeats)
        offs = compute_offsets(raw)
        for blk in offs["graphic_blocks"]:
            url = _span(raw, blk["url"]).decode("ascii", errors="replace")
            if url.lower().startswith(("http://", "https://")):
                found.append((blk["url"][0], url))
    except Exception:
        pass
    found.sort(key=lambda x: x[0])
    out, seen = [], set()
    for _pos, url in found:
        key = link_key(url)
        if key not in seen:
            seen.add(key)
            out.append(url)
    return out


def custom_texture_links(raw: bytes) -> list:
    """Download links of the custom textures in a recipe (no repeats, in recipe order).
    Reads the entire recipe - see all_texture_links."""
    return all_texture_links(raw)


def reroll_arenas(raw: bytes, rng=None):
    """Give every custom texture of a recipe a fresh texture ID (same resolution kind) and
    repoint every part at it. This makes the game fetch the textures again. Returns (new raw, count)."""
    rng = rng or random.SystemRandom()
    offs = compute_offsets(raw)
    used, old = set(), []
    for al in offs["asset_lists"]:
        for a in al["assets"]:
            decal = _is_decal_asset(raw, a)
            for m in a["models"]:
                for t in _model_textures(m):
                    name = _span(raw, t["name"])
                    used.add(name)
                    if decal and name not in old:
                        old.append(name)
    mapping = {}
    for name in old:
        mapping[name] = _pick_arena(arena_res(name), used, rng)
        used.add(mapping[name])
    patches = [(*t["name"], mapping[_span(raw, t["name"])])
               for al in offs["asset_lists"] for a in al["assets"] for m in a["models"]
               for t in _model_textures(m) if _span(raw, t["name"]) in mapping]
    return (_apply(raw, patches) if patches else raw), len(mapping)

