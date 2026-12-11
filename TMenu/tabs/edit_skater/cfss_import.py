"""cfss_import.py
The no-Qt half of the EDIT SKATER > CFSS subtab.

A .cfss file is a renamed zip holding a finished outfit:
    ALIAS_SKATER/SKATER.P           a skater.p save; its skater 1 is the outfit's recipe
    CHARACTER_TEXTURES/0x<id>.psg   the custom textures that outfit uses (not uploaded anywhere)
    config.json / skater.png        title, description, date and a preview picture

The recipe points at those textures by id. This module reads the pack, finds which of its
textures the skater 1 recipe really uses (and where), uploads each one once, files it in
MY TEXTURES under the "cfss" category and rebuilds the recipe so every place that used a
texture now loads it from its link. A texture used on several parts (or in several channels)
gets ONE link and one custom-texture slot, shared by all of them.

How the pieces fit together (top to bottom of this file):
    read_cfss()          zip  -> CfssPack   (skater.p bytes, texture files, title, preview)
    analyze()            pack -> CfssPlan   (skater 1's recipe + which textures it uses and where)
    upload_textures()    plan -> [UseResult] (each texture resized if needed, uploaded once, saved in My Textures)
    rebuild_recipe()     plan + results -> CfssResult (the recipe with links instead of the pack's texture ids)
    run()                upload_textures() + rebuild_recipe() in one call (what the CFSS tab uses)

Nothing in here needs Qt or the console, so it can be tested on its own; the window is cfss_tab.py.

The 5 custom texture limit: a recipe holds at most core.MAX_CUSTOM (5) DIFFERENT links. A link can
be used on any number of parts, so a texture used twice still costs one slot. Textures that don't
fit are still uploaded (they stay in My Textures) but are left out of the recipe and reported."""

import json
import os
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field

from tabs.edit_skater import asset_core as core
from tabs.edit_skater import skaterp_extractor
from tabs.edit_skater import texture_upload as tu
from tabs.edit_skater.texture_decals import DECAL_MODEL_NAME

CATEGORY = "cfss"                        # My Textures category every cfss texture goes into
MAX_SKATERP_BYTES = 64 * 1024 * 1024
MAX_TOTAL_BYTES = 512 * 1024 * 1024      # everything read out of the zip together
MAX_PREVIEW_BYTES = 16 * 1024 * 1024
_ID_RE = re.compile(r"^(?:0x)?([0-9a-f]{16})$", re.IGNORECASE)


class CfssError(Exception):
    """The pack can't be used; the message is fit to show the user."""


# ---------------------------------------------------------------------------
# reading the pack
# ---------------------------------------------------------------------------
@dataclass
class CfssPack:
    """What was read out of a .cfss file (everything is held in memory, nothing is unzipped to disk)."""
    path: str
    title: str = ""
    desc: str = ""
    date: str = ""
    skater_p: bytes = b""
    preview: bytes = None                       # skater.png, if there is one
    textures: dict = field(default_factory=dict)   # 8-byte id -> (file name, PSG bytes)
    notes: list = field(default_factory=list)      # things in the zip that were skipped


def _member_name(info):
    """A zip entry's path with forward slashes and no leading/trailing slash (zips made on Windows use backslashes)."""
    return info.filename.replace("\\", "/").strip("/")


def read_cfss(path: str) -> CfssPack:
    """Open a .cfss (a zip with another name) and pull out what's needed. Nothing is
    extracted to disk, so nothing in the zip can write outside anywhere."""
    if not os.path.isfile(path):
        raise CfssError("That file doesn't exist.")
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise CfssError(f"That isn't a .cfss (a zip file): {e}")
    with zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        pack = CfssPack(path=path, title=os.path.splitext(os.path.basename(path))[0])
        total = 0

        def read(info, limit, what):
            nonlocal total
            if info.file_size > limit:
                raise CfssError(f"{what} is too big ({info.file_size // (1024 * 1024)} MB).")
            total += info.file_size
            if total > MAX_TOTAL_BYTES:
                raise CfssError("This pack is too big to be a skater outfit.")
            try:
                return zf.read(info)
            except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as e:
                raise CfssError(f"Couldn't read {what} from the pack: {e}")

        # --- skater.p: prefer the one in ALIAS_SKATER/, otherwise the shortest path that ends in skater.p
        skaterps = [i for i in infos if _member_name(i).split("/")[-1].lower() == "skater.p"]
        if not skaterps:
            raise CfssError("There's no skater.p inside this .cfss.")
        skaterps.sort(key=lambda i: ("alias_skater" not in _member_name(i).lower(), len(_member_name(i))))
        pack.skater_p = read(skaterps[0], MAX_SKATERP_BYTES, "skater.p")

        # --- everything else: textures (*.psg named after their id), config.json and skater.png
        for info in infos:
            name = _member_name(info)
            base = name.split("/")[-1]
            low = base.lower()
            if low.endswith(".psg"):
                m = _ID_RE.match(base[:-4])
                if not m:
                    pack.notes.append(f"{base}: not named like a texture id, skipped")
                    continue
                tid = bytes.fromhex(m.group(1))
                if tid in pack.textures:
                    pack.notes.append(f"{base}: listed twice, kept the first")
                    continue
                pack.textures[tid] = (base, read(info, tu.MAX_PSG_BYTES, base))
            elif low == "config.json" and "/" not in name:
                try:
                    cfg = json.loads(read(info, 1024 * 1024, "config.json").decode("utf-8-sig"))
                    if isinstance(cfg, dict):
                        pack.title = str(cfg.get("title") or pack.title).strip() or pack.title
                        pack.desc = str(cfg.get("desc") or "").strip()
                        pack.date = str(cfg.get("date") or "")
                except (ValueError, UnicodeDecodeError):
                    pack.notes.append("config.json couldn't be read, using the file name as the title")
            elif low == "skater.png" and "/" not in name:
                pack.preview = read(info, MAX_PREVIEW_BYTES, "skater.png")
    return pack


# ---------------------------------------------------------------------------
# which textures does skater 1 use, and where
# ---------------------------------------------------------------------------
@dataclass
class TextureUse:
    """One texture of the pack and every place the recipe uses it.

    `spots` is every (part, channel, model) that points at it; `groups` is the same thing
    narrowed to the model that is kept (model 0) and grouped by channel, which is what
    rebuild_recipe() switches - one call per channel, so all parts on a channel share one decal."""
    tid: bytes
    filename: str
    psg: bytes
    width: int = 0
    height: int = 0
    res: str = core.RES_HIGH                              # size it is uploaded at: 512x512, or 256x128 for a 2:1 texture
    exact_res: str = None                                 # RES_LOW / RES_HIGH only when the file is already that size
    convert: bool = False                                 # the file isn't that size, so it is resized before upload
    spots: list = field(default_factory=list)             # [(part label, channel, model index)]
    groups: dict = field(default_factory=dict)            # channel -> [part labels] that can be switched

    @property
    def hex_name(self):
        return core.psg_name(self.tid)

    @property
    def parts(self):
        out = []
        for label, _c, _m in self.spots:
            if label not in out:
                out.append(label)
        return out

    @property
    def size_text(self):
        if not self.width:
            return "unknown size"
        text = f"{self.width}x{self.height}"
        if self.convert:
            text += " -> " + "x".join(map(str, tu.RES_SIZES[self.res]))
        return text


@dataclass
class CfssPlan:
    """A loaded pack plus what skater 1's recipe does with it. Nothing has been uploaded yet."""
    pack: CfssPack
    raw: bytes                                        # skater 1's recipe, as found
    recipe_name: str = ""
    skater_count: int = 0                             # skaters found in the pack's skater.p
    uses: list = field(default_factory=list)          # [TextureUse] used by the recipe, in recipe order
    unused: list = field(default_factory=list)        # file names in the pack the recipe doesn't use
    warnings: list = field(default_factory=list)

    @property
    def title(self):
        return self.pack.title or "cfss"


def analyze(pack: CfssPack) -> CfssPlan:
    """Read skater 1 out of the pack's skater.p and match the recipe's texture ids with the
    texture files of the pack."""
    try:
        sp = skaterp_extractor.parse_skater_p(pack.skater_p, os.path.join(pack.path, "skater.p"))
    except skaterp_extractor.SkaterPError as e:
        raise CfssError(f"Couldn't read the skater in this pack: {e}")
    raw = sp.skaters[0].data      # skaters are in file order, so [0] is skater 1
    plan = CfssPlan(pack=pack, raw=raw, recipe_name=core.recipe_name(raw),
                    skater_count=len(sp.skaters), warnings=list(pack.notes))

    match_uses(plan)
    return plan


def match_uses(plan: CfssPlan) -> CfssPlan:
    """Fill plan.uses / plan.unused: which pack textures the recipe uses, and where."""
    pack, raw = plan.pack, plan.raw
    plan.uses, plan.unused = [], []
    by_tid = {}                                       # texture id -> its TextureUse (one per texture, however often it is used)
    for asset in core.list_assets(raw):
        if asset.folder == core.MISC or not asset.models:
            continue
        if all(m.model_name == DECAL_MODEL_NAME for m in asset.models):
            continue                                  # already a custom-texture decal, not gear
        for mi, model in enumerate(asset.models):
            for channel, tid in model.textures:
                if tid not in pack.textures:
                    continue
                use = by_tid.get(tid)
                if use is None:
                    name, psg = pack.textures[tid]
                    use = by_tid[tid] = TextureUse(tid, name, psg)
                    plan.uses.append(use)
                use.spots.append((asset.label, channel, mi))
                if mi == 0:                           # the model that stays (low-poly ones are dropped)
                    labels = use.groups.setdefault(channel, [])
                    if asset.label not in labels:
                        labels.append(asset.label)

    # Work out each texture's size and what it will be uploaded as.
    for use in plan.uses:
        layout = tu._psg_layout(use.psg)       # (width, height, ...) read from the PSG header, or None
        if layout is None:
            plan.warnings.append(f"{use.filename}: doesn't look like a normal PSG texture; treated as high res")
        else:
            use.width, use.height = layout[0], layout[1]
            # Everything is forced to 512x512 (almost every texture is a square), except a
            # 256x128 texture or one of that 2:1 shape, which stays low res (256x128).
            use.res = tu.RES_LOW if use.width == 2 * use.height else tu.RES_HIGH
            use.exact_res = tu.res_for_size(use.width, use.height)
            use.convert = (use.width, use.height) != tu.RES_SIZES[use.res]
        if not use.groups:
            plan.warnings.append(f"{use.filename}: only used on low-poly models, so it can't be switched")
    used = {u.tid for u in plan.uses}
    plan.unused = [name for tid, (name, _p) in pack.textures.items() if tid not in used]
    return plan


def describe_use(use: TextureUse) -> str:
    """One line: 'Hat, Pants (diffuse) - 512x512'."""
    chans = []
    for _l, c, _m in use.spots:
        if c not in chans:
            chans.append(c)
    return f"{', '.join(use.parts)} ({', '.join(chans)}) - {use.size_text}"


# ---------------------------------------------------------------------------
# upload + rebuild
# ---------------------------------------------------------------------------
@dataclass
class UseResult:
    """What happened to one texture when uploading."""
    use: TextureUse
    link: str = ""
    status: str = ""          # "uploaded" / "reused" / "failed"
    error: str = ""
    entry_name: str = ""
    warning: str = ""         # uploaded, but not the way it should have been
    psg: bytes = b""          # what was (or would be) uploaded: the resized PSG when it was resized


@dataclass
class CfssResult:
    """The finished job: the new recipe plus everything worth telling the user."""
    new_raw: bytes
    results: list = field(default_factory=list)       # [UseResult]
    applied: list = field(default_factory=list)       # lines, one per texture switched
    problems: list = field(default_factory=list)      # lines for anything that couldn't be done
    warnings: list = field(default_factory=list)      # things the user should know about, shown first
    links: int = 0                                    # distinct links now in the recipe


def _display_name(plan: CfssPlan, use: TextureUse) -> str:
    """Name shown in My Textures: '<pack title> - <first part>', '+N' for more parts, channel if not diffuse."""
    parts = use.parts
    name = f"{plan.title} - {parts[0] if parts else use.filename}"
    if len(parts) > 1:
        name += f" +{len(parts) - 1}"
    chans = list(dict.fromkeys(c for _l, c, _m in use.spots))
    if chans and chans != [core.DEFAULT_CHANNEL]:
        name += f" ({', '.join(chans)})"
    return name


def _extra(plan: CfssPlan, use: TextureUse) -> dict:
    """Extra fields stored with the My Textures entry so a texture can be traced back to its pack."""
    return {"cfss": plan.title, "texture_id": use.hex_name,
            "used_on": [f"{l} {c}" for l, c, _m in use.spots]}


def upload_textures(plan: CfssPlan, progress=None, uploader=None) -> list:
    """Upload every texture the recipe uses and file it under MY TEXTURES > cfss. Each texture
    is uploaded ONCE - a texture that is already in My Textures (same picture) isn't uploaded
    again, its link is used. Returns a [UseResult] in plan order.

    `uploader(list of PSG bytes, progress)` -> [(link, error)] defaults to a single sign-in
    that uploads them all."""
    say = progress or (lambda _m: None)
    uploader = uploader or tu.upload_psgs_session
    results = [UseResult(u) for u in plan.uses]
    # Pass 1 (below) prepares every texture: resize, check for duplicates, save to My Textures.
    # Pass 2 uploads everything that is still missing in ONE sign-in. Pass 3 sorts out the results.
    pending = []                                     # (result, saved entry)
    first_of = {}                                    # picture fingerprint -> the result that uploads it
    same_as = []                                     # (result, the earlier result with the same picture)
    temp_dir = tempfile.mkdtemp(prefix="tmenu_cfss_")
    try:
        for i, res in enumerate(results, 1):
            use = res.use
            say(f"Checking {i}/{len(results)}: {use.filename}")
            psg, preview, exact = use.psg, None, use.exact_res
            # Resize to 512x512 (or 256x128 for a 2:1 texture) when the file isn't that size.
            # The PSG is decoded to a picture and encoded again, stretched to the exact size.
            if use.convert:
                say(f"Resizing {use.filename} to {'x'.join(map(str, tu.RES_SIZES[use.res]))}...")
                try:
                    src = os.path.join(temp_dir, f"src{i}.png")
                    if not tu.psg_to_png(use.psg, src):
                        raise tu.UploadError("couldn't read the texture")
                    psg, preview = tu.image_to_psg(src, temp_dir, use.res, 1.0, tu.FIT_NORMAL)
                    exact = use.res
                except Exception as e:      # tools missing / not Windows: upload it as it is
                    psg, preview = use.psg, None
                    res.warning = (f"{use.filename} couldn't be resized to "
                                   f"{'x'.join(map(str, tu.RES_SIZES[use.res]))} ({e}) - uploaded as it is, "
                                   f"{use.width}x{use.height}")
            res.psg = psg
            chash = tu._psg_hash(psg)             # fingerprint of the texture, used to spot duplicates
            dup = tu.find_duplicate(chash)
            if dup:                                  # already uploaded before: just use its link
                dup = tu.set_category_if_empty(dup, CATEGORY)
                res.link, res.status, res.entry_name = dup["link"], "reused", dup.get("name", "")
                continue
            if chash in first_of:                    # two files of the pack are the same picture
                same_as.append((res, first_of[chash]))
                continue
            first_of[chash] = res
            # Save to My Textures (category cfss) BEFORE uploading, like normal uploads; the entry
            # is deleted again below if the upload fails.
            png = os.path.join(temp_dir, f"{i}.png")
            size = None if preview else tu.psg_to_png(psg, png)
            if preview:
                png, size = preview, tu.RES_SIZES[use.res]
            entry = tu.save_texture(use.filename, psg, png if size else None,
                                    exact, None, size or ((use.width, use.height) if use.width else None),
                                    content_hash=chash, name=_display_name(plan, use),
                                    category=CATEGORY, extra=_extra(plan, use))
            if entry is None:
                res.status, res.error = "failed", "couldn't save it to My Textures"
                continue
            res.entry_name = entry["name"]
            pending.append((res, entry))
        if pending:                                  # pass 2: one sign-in, every texture uploaded
            try:
                outcome = uploader([res.psg for res, _e in pending], say)
            except tu.UploadError as e:
                outcome = [(None, str(e))] * len(pending)
            for (res, entry), (link, err) in zip(pending, outcome):    # pass 3: record the results
                if link:
                    tu.mark_uploaded(entry, link)
                    res.link, res.status = link, "uploaded"
                else:
                    tu.delete_texture(entry)          # My Textures only keeps textures that uploaded
                    res.status, res.error = "failed", err or "upload failed"
        for res, first in same_as:                   # one upload serves every identical file
            res.link, res.entry_name = first.link, first.entry_name
            res.status, res.error = ("reused", "") if first.link else ("failed", first.error)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    return results


def limit_warning(plan: CfssPlan, results=None) -> str:
    """A warning when the pack has more different textures than the recipe can hold (5 custom
    textures in all, counting ones it already has), else ''. With `results`, textures that
    failed to upload aren't counted."""
    uses = plan.uses if results is None else [r.use for r in results if r.status != "failed"]
    room = max(0, core.MAX_CUSTOM - core.custom_texture_count(plan.raw))
    if len(uses) <= room:
        return ""
    return (f"WARNING: a recipe can only hold {core.MAX_CUSTOM} custom textures, so not all of this "
            f"pack's {len(uses)} textures can be used. They are all uploaded and saved in MY TEXTURES "
            f"(cfss), but only {room} were put in the recipe.")


def rebuild_recipe(plan: CfssPlan, results: list, rng=None) -> CfssResult:
    """Point every place that used a pack texture at its link. One link per texture, however
    many parts / channels use it: the recipe reuses a link it already has instead of adding
    it again. Textures whose upload failed, or that don't fit the recipe's custom-texture
    limit, are left as they were and listed in `problems`."""
    raw = plan.raw
    out = CfssResult(new_raw=raw, results=results)
    for res in results:                              # recipe order, so if the 5 limit cuts anything it is the last ones
        use = res.use
        if res.status == "failed":
            out.problems.append(f"{use.filename}: not uploaded ({res.error}) - left as it was")
            continue
        if not use.groups:
            out.problems.append(f"{use.filename}: nothing to switch")
            continue
        switched = []
        # One call per channel. The parts in `labels` all end up on ONE decal; if this link is
        # already in the recipe (same texture on another channel) it is reused, not added again.
        for channel, labels in use.groups.items():
            try:
                raw, how, _info = core.apply_custom_texture_parts(raw, labels, res.link, use.res, channel, rng)
            except core.AssetEditError as e:         # most likely the 5 texture limit
                out.problems.append(f"{use.filename} ({', '.join(labels)} {channel}): {e}")
                continue
            switched.append(f"{', '.join(labels)} {channel}" + (" (same link reused)" if how == "reused" else ""))
        if switched:
            out.applied.append(f"{use.filename} -> " + "; ".join(switched))
    out.new_raw = raw
    out.links = len(core.all_texture_links(raw))
    out.warnings = [r.warning for r in results if r.warning]
    limit_msg = limit_warning(plan, results)
    if limit_msg:
        out.warnings.insert(0, limit_msg)
    return out


def run(plan: CfssPlan, progress=None, uploader=None, rng=None) -> CfssResult:
    """Upload, file in My Textures, rebuild the recipe. See the module doc."""
    return rebuild_recipe(plan, upload_textures(plan, progress, uploader), rng)


# ---------------------------------------------------------------------------
# saving the finished recipe
# ---------------------------------------------------------------------------
_BAD = '<>:"/\\|?*'


def save_recipe_file(plan: CfssPlan, new_raw: bytes, folder: str) -> str:
    """Write the rebuilt recipe to <folder>/<title>.recipe (numbered if that name is taken)
    and return its path. It can be loaded again with RECIPES > IMPORT."""
    stem = "".join("_" if c in _BAD or ord(c) < 32 else c for c in plan.title).strip(" .") or "cfss"
    os.makedirs(folder, exist_ok=True)
    path, n = os.path.join(folder, stem + ".recipe"), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{stem} ({n}).recipe"), n + 1
    with open(path, "wb") as f:
        f.write(new_raw)
    return path
