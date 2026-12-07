"""texture_preview.py
No-Qt logic for the TEXTURE PREVIEW window of the TEXTURE UPLOADING subtab: show what a part's textures look like, using pictures fetched from a texture source YOU choose."""

import hashlib
import json
import os
import re
import shutil
import tempfile

import requests

from tabs.edit_skater import asset_core as core
from tabs.edit_skater import texture_upload as tu
from tabs.edit_skater.recipe_type import RecipeType, read_recipe_type

SETTINGS_FILE = "texture_preview.json"
CACHE_DIRNAME = "texture_cache"
DEFAULT_SOURCE = "https://github.com/TyDubayGamez/Skate-3-Textures/tree/main/tx"     # placeholder - replace it
SUPPORTED_TYPES = (RecipeType.MARQUEE, RecipeType.LIVINGWORLD, RecipeType.VEHICLE,
                   RecipeType.CREATEACHARACTER)
EXTENSIONS = (".png", ".psg")
MAX_BYTES = 40 * 1024 * 1024


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------
def settings_path():
    from core.app_paths import data_dir
    return os.path.join(data_dir(), SETTINGS_FILE)


def load_settings():
    """{"source": str, "all_channels": bool}; defaults if the file is missing."""
    out = {"source": DEFAULT_SOURCE, "all_channels": False}
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            out["source"] = str(data.get("source") or DEFAULT_SOURCE)
            out["all_channels"] = bool(data.get("all_channels", False))
    except (OSError, ValueError):
        pass
    return out


def save_settings(source, all_channels=False):
    """Save settings."""
    try:
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump({"source": source.strip(), "all_channels": bool(all_channels)}, f, indent=4)
    except OSError:
        pass


def cache_dir():
    """Cache dir."""
    from core.app_paths import data_dir
    path = os.path.join(data_dir(), CACHE_DIRNAME)
    os.makedirs(path, exist_ok=True)
    return path


def clear_cache():
    shutil.rmtree(cache_dir(), ignore_errors=True)
    cache_dir()


# ---------------------------------------------------------------------------
# source handling
# ---------------------------------------------------------------------------
_GITHUB_TREE = re.compile(r"^https?://github\.com/([^/]+)/([^/]+)/(?:tree|blob)/([^/]+)/?(.*)$", re.I)


def is_placeholder(source):
    return not source.strip() or "YOUR-USER" in source or "YOUR-REPO" in source


def is_web(source):
    return source.strip().lower().startswith(("http://", "https://"))


def base_for(source):
    """The folder to read files from: a local path, or a web folder URL (ending in /).
    A github.com .../tree/<branch>/<folder> link becomes its raw.githubusercontent.com link."""
    source = source.strip()
    m = _GITHUB_TREE.match(source)
    if m:
        user, repo, branch, folder = m.groups()
        source = f"https://raw.githubusercontent.com/{user}/{repo}/{branch}/{folder}"
    return source if not is_web(source) else source.rstrip("/") + "/"


def file_candidates(tex_id: bytes):
    """File names tried for a texture id, in order."""
    h = bytes(tex_id).hex().upper()
    names = []
    for ext in EXTENSIONS:
        names += [f"0x{h}{ext}", f"{h}{ext}", f"0x{h.lower()}{ext}", f"{h.lower()}{ext}"]
    return names


def _cache_path(key, ext):
    return os.path.join(cache_dir(), hashlib.sha1(key.encode("utf-8")).hexdigest() + ext)


def _download(url):
    """Download."""
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "TMenu"})
    except requests.RequestException:
        return None
    if r.status_code != 200 or not r.content or len(r.content) > MAX_BYTES:
        return None
    return r.content


def _as_png(data, ext, dest):
    """Save downloaded/read bytes as a PNG at dest. True if it worked."""
    try:
        if ext == ".psg":
            return tu.psg_to_png(data, dest) is not None
        with open(dest, "wb") as f:
            f.write(data)
        from PIL import Image
        Image.open(dest).verify()
        return True
    except Exception:
        if os.path.isfile(dest):
            os.remove(dest)
        return False


def fetch_texture(source, tex_id: bytes):
    """Path of a PNG for texture id `tex_id` from `source`, or None if it isn't there.
    Looks in the cache first. Never raises."""
    if not source or is_placeholder(source):
        return None
    base = base_for(source)
    cached = _cache_path(base + bytes(tex_id).hex(), ".png")
    if os.path.isfile(cached):
        return cached
    for name in file_candidates(tex_id):
        ext = os.path.splitext(name)[1]
        if is_web(base):
            data = _download(base + name)
        else:
            path = os.path.join(base, name)
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                data = None
        if data and _as_png(data, ext, cached):
            return cached
    return None


def fetch_custom(url):
    """Path of a PNG for a custom texture link: the MY TEXTURES copy if there is one,
    otherwise downloaded (png / jpg / psg / rx2). None if it can't be had."""
    for e in tu.load_uploads():
        if e.get("link") == url:
            _psg, preview = tu.entry_files(e)
            if preview:
                return preview
    cached = _cache_path("custom:" + url, ".png")
    if os.path.isfile(cached):
        return cached
    try:
        if tu.is_rx2_url(url):
            tmp = tempfile.mkdtemp()
            try:
                shutil.copy(tu.rx2_to_png(url, tmp), cached)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            return cached
        data = _download(url)
    except Exception:
        return None
    if not data:
        return None
    ext = ".psg" if data[:4] in (b"psg\x00", b"\x00psg") or url.lower().endswith(".psg") else ".png"
    if _as_png(data, ext, cached):
        return cached
    # not a png: let PIL try other picture formats
    try:
        from PIL import Image
        import io
        Image.open(io.BytesIO(data)).convert("RGBA").save(cached, "PNG")
        return cached
    except Exception:
        return None


# ---------------------------------------------------------------------------
# what a recipe's parts use
# ---------------------------------------------------------------------------
def supported(raw):
    return read_recipe_type(raw) in SUPPORTED_TYPES


def _custom_urls(raw):
    """{arena texture id: custom link} for every custom texture (decal) in the recipe."""
    offs = core.compute_offsets(raw)
    out = {}
    for al in offs["asset_lists"]:
        for a in al["assets"]:
            if not core._is_decal_asset(raw, a):
                continue
            for m in a["models"]:
                if not m["textures"]:
                    continue
                blk = next((g for g in offs.get("graphic_blocks", [])
                            if core._span(raw, g["asset_id"]) == core._span(raw, a["asset_id"])
                            and core._span(raw, g["material_id"]) == core._span(raw, m["material_id"])), None)
                if blk is not None:
                    out[core._span(raw, m["textures"][0]["name"])] = \
                        core._span(raw, blk["url"]).decode("ascii", errors="replace")
    return out


def part_textures(raw, all_channels=False):
    """[{"part", "channel", "id" (bytes), "custom_url" (str | None)}] for every gear part.
    Diffuse only, unless all_channels. A swapped texture has its link in custom_url."""
    customs = _custom_urls(raw)
    offs = core.compute_offsets(raw)
    out = []
    for info in core.list_assets(raw):
        if info.folder == core.MISC:
            continue
        a = offs["asset_lists"][info.list_index]["assets"][info.asset_index]
        if core._is_decal_asset(raw, a) or not info.models:
            continue
        seen = set()
        for chan, tid in info.models[0].textures:
            if (not all_channels and chan != core.DEFAULT_CHANNEL) or (chan, tid) in seen:
                continue
            seen.add((chan, tid))
            out.append({"part": info.label, "channel": chan, "id": tid, "custom_url": customs.get(tid)})
    return out


def resolve(source, item):
    """(png path or None, "custom" | "original") for one part_textures() item.
    A swapped texture is the custom picture; if that can't be loaded, None."""
    if item["custom_url"]:
        return fetch_custom(item["custom_url"]), "custom"
    return fetch_texture(source, item["id"]), "original"


def texture_for_part(raw, label, channel=None):
    """The part_textures() item for one part (diffuse unless `channel` is given), or None."""
    channel = channel or core.DEFAULT_CHANNEL
    return next((i for i in part_textures(raw, True)
                 if i["part"] == label and i["channel"] == channel), None)
