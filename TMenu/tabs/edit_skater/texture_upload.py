"""texture_upload.py
The no-Qt half of the TEXTURE UPLOADING subtab: picture -> game texture (PSG) -> upload -> link."""

import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from urllib.parse import urlsplit

import requests
from PIL import Image

from tabs.edit_skater import rx2_parser, upload_creds
from tabs.edit_skater.ea_signin import (
    SERVICE_IDS, ToolError, blaze_login, parse_hostport, rpcn_get_ticket,
)

RES_LOW, RES_HIGH = "low", "high"
RES_SIZES = {RES_LOW: (256, 128), RES_HIGH: (512, 512)}
RES_LABELS = {RES_LOW: "Low res (256x128)", RES_HIGH: "High res (512x512)"}

HASH_OFFSET = 0x1AC
FNV1A_64_BASIS = 0xCBF29CE484222325
FNV1A_64_PRIME = 0x100000001B3
UNAUTHORIZED_MARKER = "Unauthorized"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".webp"}
RX2_EXT = ".rx2"            # Xbox 360 texture file (or link) - decoded to a picture first

BUSY_RETRIES = 6          # sign-in attempts while the shared account is in use
BUSY_WAIT = 4.0           # seconds between those attempts


class UploadError(Exception):
    """Anything that stops an upload, with a message fit to show the user."""


# ---------------------------------------------------------------------------
# helper programs
# ---------------------------------------------------------------------------
def _paths():
    """Paths."""
    from core.app_paths import tools_dir
    tools = tools_dir()
    psg_dir = os.path.join(tools, "PsgCliTool")
    return tools, os.path.join(tools, "nvcompress.exe"), psg_dir, os.path.join(psg_dir, "PsgCliTool.exe")


def missing_tools():
    """Names of helper programs that aren't where they should be."""
    _tools, nv, _psg_dir, psg = _paths()
    return [os.path.relpath(p, os.path.dirname(_tools)) for p in (nv, psg) if not os.path.exists(p)]


def _run(args, cwd):
    """Run."""
    return subprocess.run(
        args, cwd=cwd, shell=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


# ---------------------------------------------------------------------------
# .rx2 link -> picture
# ---------------------------------------------------------------------------
MAX_RX2_BYTES = 64 * 1024 * 1024
RX2_PLACEHOLDER_HOST = "skate3_web"                 # Xbox recipes point at this placeholder host,
RX2_REAL_HOST = "downloads.skate.online.ea.com"     # the files really live here


def is_rx2_url(text):
    """True for an http(s) link whose path ends in .rx2 (a ?query string is ignored)."""
    u = (text or "").strip()
    return u.lower().startswith(("http://", "https://")) and \
        u.split("#")[0].split("?")[0].lower().endswith(".rx2")


def rx2_name(url):
    """File name (no extension) of an .rx2 link."""
    return os.path.splitext(os.path.basename(urlsplit(url.strip()).path))[0] or "rx2_texture"


def rx2_to_png(url, temp_dir, progress=None):
    """Download an .rx2 link, decode its texture and save it as a PNG in temp_dir.
    Returns the PNG path. If the RX2 holds several textures, an exact 256x128 / 512x512
    one is preferred, then the biggest."""
    say = progress or (lambda _m: None)
    real = re.sub(re.escape(RX2_PLACEHOLDER_HOST), RX2_REAL_HOST, url.strip(), flags=re.IGNORECASE)
    say("Downloading RX2...")
    data = bytearray()
    try:
        with requests.get(real, stream=True, timeout=60, headers={"User-Agent": "TMenu"}) as r:
            if r.status_code >= 400:
                raise UploadError(f"Couldn't download the RX2: HTTP {r.status_code}")
            for chunk in r.iter_content(65536):
                data += chunk
                if len(data) > MAX_RX2_BYTES:
                    raise UploadError("That file is too big to be a texture RX2.")
    except requests.RequestException as e:
        raise UploadError(f"Couldn't download the RX2: {e}")
    if not data:
        raise UploadError("The RX2 link returned an empty file.")
    return rx2_data_to_png(bytes(data), temp_dir, say)


def rx2_file_to_png(path, temp_dir, progress=None):
    """Decode a local .rx2 file to a PNG in temp_dir. Returns the PNG path."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_RX2_BYTES + 1)
    except OSError as e:
        raise UploadError(f"Couldn't read the RX2 file: {e}")
    if not data:
        raise UploadError("That RX2 file is empty.")
    if len(data) > MAX_RX2_BYTES:
        raise UploadError("That file is too big to be a texture RX2.")
    return rx2_data_to_png(data, temp_dir, progress)


def rx2_data_to_png(data, temp_dir, progress=None):
    """Decode RX2 bytes and save the best texture as a PNG in temp_dir."""
    say = progress or (lambda _m: None)
    say("Decoding RX2...")
    try:
        rx2 = rx2_parser.parse_rx2(bytes(data))
    except rx2_parser.RX2ParseError as e:
        raise UploadError(f"That isn't a usable Xbox 360 RX2: {e}")
    if not rx2.textures:
        why = f" ({rx2.warnings[0]})" if getattr(rx2, "warnings", None) else ""
        raise UploadError("No texture found inside that RX2" + why)
    exact = [t for t in rx2.textures if (t.width, t.height) in RES_SIZES.values()]
    tex = max(exact or rx2.textures, key=lambda t: t.width * t.height)
    png = os.path.join(temp_dir, "rx2_texture.png")
    tex.save_png(png)
    return png


# ---------------------------------------------------------------------------
# picture -> PSG
# ---------------------------------------------------------------------------
def rw_hash64_string(s, hash_value=FNV1A_64_BASIS):
    for b in s.encode("utf-8"):
        hash_value = ((hash_value * FNV1A_64_PRIME) ^ b) & 0xFFFFFFFFFFFFFFFF
    return hash_value.to_bytes(8, "big")


FIT_FIT, FIT_FILL, FIT_NORMAL = "fit", "fill", "normal"
FIT_LABELS = {FIT_FIT: "Fit (whole picture)",
              FIT_FILL: "Fill (crop to cover)",
              FIT_NORMAL: "Normal (stretch)"}


def normalize_to_size(img, size, mode=FIT_FIT):
    """Put `img` on a canvas of exactly `size`. A picture that already has that size is left alone; otherwise `mode` decides."""
    img = img.convert("RGBA")
    cw, ch = size
    if img.size == (cw, ch):
        return img
    if mode == FIT_NORMAL:
        return img.resize((cw, ch), Image.LANCZOS)
    if mode == FIT_FILL:
        scale = max(cw / img.width, ch / img.height)
        new_size = (max(cw, round(img.width * scale)), max(ch, round(img.height * scale)))
        img = img.resize(new_size, Image.LANCZOS)
        left, top = (new_size[0] - cw) // 2, (new_size[1] - ch) // 2
        return img.crop((left, top, left + cw, top + ch))
    scale = min(cw / img.width, ch / img.height)
    new_size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
    img = img.resize(new_size, Image.LANCZOS)
    canvas = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    canvas.paste(img, ((cw - new_size[0]) // 2, (ch - new_size[1]) // 2))
    return canvas


def apply_opacity(img, opacity):
    """Scale the alpha channel of an RGBA image. opacity is 0.0 - 1.0."""
    if opacity >= 1.0:
        return img
    r, g, b, a = img.convert("RGBA").split()
    lut = [round(v * opacity) for v in range(256)]
    return Image.merge("RGBA", (r, g, b, a.point(lut)))


def image_to_psg(image_path, temp_dir, res=RES_HIGH, opacity=1.0, fit=FIT_FIT):
    """Returns (PSG bytes, path of the PNG that was converted) for a picture (resized to
    `res` the way `fit` says, alpha scaled by `opacity`). The PNG is what ends up in the game, so it doubles
    as the preview; it lives in temp_dir."""
    if sys.platform != "win32":
        raise UploadError("Turning a picture into a game texture needs Windows "
                          "(it uses nvcompress.exe and PsgCliTool.exe).")
    gone = missing_tools()
    if gone:
        raise UploadError("Missing helper program(s): " + ", ".join(gone) +
                          ". The 'tools' folder has to sit next to TMenu.")
    tools, nvcompress, psg_dir, psgclitool = _paths()
    alias = str(random.randint(0, 9999999999))
    png_path = os.path.join(temp_dir, f"{alias}.png")
    dds_path = os.path.join(temp_dir, f"{alias}.dds")

    with Image.open(image_path) as img:
        tex = normalize_to_size(img, RES_SIZES[res], fit)
    apply_opacity(tex, opacity).save(png_path)

    try:
        out = _run([nvcompress, "-bc3", png_path, dds_path], tools)
        failed = out.returncode != 0 or not os.path.exists(dds_path)
        reason = out.stdout.decode(errors="ignore")[-200:] or f"exit code {out.returncode:#x}"
    except OSError as e:
        failed, reason = True, str(e)
    if failed:
        # nvcompress.exe needs a CPU with AVX and crashes (0xC000001D) on older ones, so
        # fall back to the built-in encoder, which gives the same DXT5 texture.
        try:
            from tabs.edit_skater.dds_builder import png_to_bc3_dds
            png_to_bc3_dds(png_path, dds_path)
        except Exception as e:
            raise UploadError(f"nvcompress failed: {reason} (built-in encoder failed too: {e})")
    out = _run([psgclitool, dds_path, f"{alias}.psg"], psg_dir)
    if out.returncode != 0:
        raise UploadError("PsgCliTool failed: " + out.stdout.decode(errors="ignore")[-200:])

    final = os.path.join(temp_dir, f"{alias}.psg")
    shutil.move(os.path.join(psg_dir, f"{alias}.psg"), final)
    with open(final, "r+b") as f:
        f.seek(HASH_OFFSET)
        f.write(rw_hash64_string(f"{alias}.Texture"))
    with open(final, "rb") as f:
        return f.read(), png_path


# ---------------------------------------------------------------------------
# PSG -> picture (so an uploaded .psg gets a preview like everything else)
# ---------------------------------------------------------------------------
PSG_MAGIC = b"\x89RW4ps3"
PSG_FMT_OFFSET, PSG_MIPS_OFFSET = 0x15C, 0x15D       # raster header of the PSGs the converter makes
PSG_W_OFFSET, PSG_H_OFFSET = 0x164, 0x166
PSG_BLOCK_BYTES = {0x86: 8, 0x87: 16, 0x88: 16}      # RSX DXT1 / DXT3 / DXT5 (the LN/UN flags are masked off)


def _chain_bytes(w, h, mips, block):
    return sum(max(1, (max(1, w >> i) + 3) // 4) * max(1, (max(1, h >> i) + 3) // 4) * block
               for i in range(max(1, mips)))


def _psg_layout(psg):
    """(width, height, format byte, data offset) of a PSG's texture, or None if it isn't a DXT texture PSG we understand."""
    if not psg.startswith(PSG_MAGIC) or len(psg) < 0x200:
        return None
    try:
        fmt = psg[PSG_FMT_OFFSET] & 0x9F
        mips = psg[PSG_MIPS_OFFSET]
        w = int.from_bytes(psg[PSG_W_OFFSET:PSG_W_OFFSET + 2], "big")
        h = int.from_bytes(psg[PSG_H_OFFSET:PSG_H_OFFSET + 2], "big")
        if fmt in PSG_BLOCK_BYTES and 4 <= w <= 4096 and 4 <= h <= 4096 and 1 <= mips <= 13:
            start = len(psg) - _chain_bytes(w, h, mips, PSG_BLOCK_BYTES[fmt])
            if 0x100 <= start <= 0x1000:
                return w, h, fmt, start
    except IndexError:
        pass
    for w, h in RES_SIZES.values():
        mips = max(w, h).bit_length()
        start = len(psg) - _chain_bytes(w, h, mips, 16)
        if 0x100 <= start <= 0x1000:
            return w, h, 0x88, start
    return None


def psg_to_png(psg_bytes, dest_png):
    """Decode the texture inside a PSG (the top mip level) and save it as a PNG.
    Returns (width, height), or None if it couldn't be read - a preview is optional,
    so this never raises."""
    try:
        if rx2_parser._np is None:
            return None
        layout = _psg_layout(psg_bytes)
        if layout is None:
            return None
        w, h, fmt, start = layout
        block = PSG_BLOCK_BYTES[fmt]
        blocks = psg_bytes[start:start + ((w + 3) // 4) * ((h + 3) // 4) * block]
        # PS3 DXT data is plain little-endian and linear (unlike the Xbox RX2s), so the
        # decoders are used without the RX2 byte swap / untiling.
        decode = {0x86: rx2_parser._np_decode_dxt1, 0x87: rx2_parser._np_decode_dxt3,
                  0x88: rx2_parser._np_decode_dxt5}[fmt]
        Image.frombytes("RGBA", (w, h), bytes(decode(blocks, w, h))).save(dest_png, "PNG")
        return w, h
    except Exception:
        return None


def avg_alpha_of(png_path):
    """Average alpha (0-255) across a whole picture, or None."""
    try:
        from PIL import ImageStat
        with Image.open(png_path) as img:
            return round(ImageStat.Stat(img.convert("RGBA").getchannel("A")).mean[0], 1)
    except (OSError, ValueError):
        return None


def res_for_size(w, h):
    """Res for size."""
    for res, wh in RES_SIZES.items():
        if (w, h) == wh:
            return res
    return None


# ---------------------------------------------------------------------------
# sign in + upload
# ---------------------------------------------------------------------------
def _is_busy(err: ToolError) -> bool:
    return "already logged in" in str(err) or "request too soon" in str(err)


def sign_in(creds, progress=None):
    """Signs in with the built-in account. Returns (blaze socket, session token).
    The caller closes the socket when done - that ends the session."""
    say = progress or (lambda _m: None)
    rhost, rport = parse_hostport(creds["rpcn"], 31313)
    bhost, bport = parse_hostport(creds["blaze"], 42100)
    last = None
    for attempt in range(1, BUSY_RETRIES + 1):
        try:
            ticket = rpcn_get_ticket(rhost, rport, creds["npid"], creds["password"], creds["token"],
                                     SERVICE_IDS.get(creds.get("region", "us"), SERVICE_IDS["us"]),
                                     ignore_version=True)   # a newer RPCN version number alone shouldn't block uploads
            break
        except ToolError as e:
            if not _is_busy(e):
                raise UploadError(f"Couldn't sign in: {e}")
            last = e
            if attempt == BUSY_RETRIES:
                raise UploadError("The upload account is busy (someone else is uploading right now). "
                                  "Try again in a moment.")
            say(f"Upload account is busy - retrying ({attempt}/{BUSY_RETRIES - 1})...")
            time.sleep(BUSY_WAIT)
    try:
        sock, session, _interval = blaze_login(bhost, bport, ticket)
    except ToolError as e:
        raise UploadError(f"Couldn't sign in to the server: {e}")
    return sock, session["token"]


def upload_psg(psg_bytes, token, upload_url, filename="texture.psg"):
    """POST the PSG; returns the link the server hands back."""
    files = {"texture": (filename, psg_bytes, "application/octet-stream")}
    try:
        resp = requests.post(upload_url, files=files, headers={"BLAZE-SESSION": token}, timeout=90)
    except requests.RequestException as e:
        raise UploadError(f"Couldn't reach the upload server: {e}")
    text = resp.text.strip()
    if text == UNAUTHORIZED_MARKER:
        raise UploadError("The server rejected the upload account's session.")
    if resp.status_code >= 400:
        raise UploadError(f"Server error {resp.status_code}: {text[:200]}")
    if not text:
        raise UploadError("The server returned an empty response.")
    if text.startswith("http"):
        return text
    parts = urlsplit(upload_url)
    return f"{parts.scheme}://{parts.netloc}" + (text if text.startswith("/") else "/" + text)


def upload_psg_bytes(psg_bytes, progress=None):
    """Sign in, upload a finished PSG, sign out. Returns the link."""
    say = progress or (lambda _m: None)
    try:
        creds = upload_creds.load()
    except upload_creds.CredentialsError as e:
        raise UploadError(str(e))
    say("Signing in...")
    sock, token = sign_in(creds, say)
    try:
        say("Uploading...")
        return upload_psg(psg_bytes, token, creds["upload"])
    finally:
        try:
            sock.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# MY TEXTURES library: uploaded_textures.json + a folder of the PSGs and previews
# ---------------------------------------------------------------------------
CAT_EXTRACTED, CAT_CFSS, CAT_UPLOADED = "Extracted", "cfss", "Uploaded"
CATEGORIES = [CAT_EXTRACTED, CAT_CFSS, CAT_UPLOADED]     # the My Textures categories
UPLOADS_FILE = "uploaded_textures.json"
LIBRARY_DIRNAME = "uploaded textures"       # next to the app, like the other export folders
LEGACY_LIBRARY_DIR = "my_textures"           # where earlier builds kept them (inside data/)
THUMB_SIZE = 512       # previews are kept up to the full texture size
STATUS_UPLOADED, STATUS_PENDING = "uploaded", "pending"


def uploads_path():
    from core.app_paths import data_dir
    return os.path.join(data_dir(), UPLOADS_FILE)


def library_dir():
    """<app folder>/uploaded textures/ - a .psg (and a .png preview) for every texture."""
    from core.app_paths import export_dir
    return export_dir(LIBRARY_DIRNAME)


def _legacy_dir():
    from core.app_paths import data_dir
    return os.path.join(data_dir(), LEGACY_LIBRARY_DIR)


def load_uploads():
    """The saved list of textures (oldest first); [] if none / unreadable."""
    try:
        with open(uploads_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        items = data.get("textures") if isinstance(data, dict) else None
        return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _save_uploads(items):
    """Save uploads."""
    path = uploads_path()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"textures": items}, f, indent=4)
    os.replace(tmp, path)


def _same(a, b):
    return a.get("id") == b.get("id") if a.get("id") and b.get("id") else a == b


def entry_category(entry):
    """The My Textures category of a saved texture: its own (e.g. "cfss"), else "Extracted"
    for one pulled from a link and "Uploaded" for everything else (older entries too)."""
    return entry.get("category") or (CAT_EXTRACTED if entry.get("extracted") else CAT_UPLOADED)


def entry_res(entry):
    """RES_LOW / RES_HIGH / None for a saved texture (older entries only have the label)."""
    if entry.get("res") in RES_SIZES:
        return entry["res"]
    label = str(entry.get("resolution", "")).lower()
    return RES_LOW if label.startswith("low") else RES_HIGH if label.startswith("high") else None


def entry_avg_alpha(entry):
    """Average alpha (0-255) across the texture's image: saved with it, or measured from
    its preview for older entries. None if unknown."""
    if isinstance(entry.get("avg_alpha"), (int, float)):
        return float(entry["avg_alpha"])
    _psg, preview = entry_files(entry)
    return avg_alpha_of(preview) if preview else None


def entry_files(entry):
    """(psg path or None, preview path or None) for a saved texture; only files that exist."""
    out = []
    for key in ("psg_file", "preview_file"):
        name = os.path.basename(entry.get(key) or "")
        found = None
        for folder in ((library_dir(), _legacy_dir()) if name else ()):
            if os.path.isfile(os.path.join(folder, name)):
                found = os.path.join(folder, name)
                break
        out.append(found)
    return tuple(out)


def _unique_name(base, taken):
    """Unique name."""
    name, n = base, 2
    while name in taken:
        name, n = f"{base} ({n})", n + 1
    return name


def _write_preview(png_path, dest):
    """Write preview."""
    try:
        with Image.open(png_path) as img:
            img = img.convert("RGBA")
            img.thumbnail((THUMB_SIZE, THUMB_SIZE), Image.LANCZOS)
            img.save(dest, "PNG")
        return True
    except (OSError, ValueError):
        return False


def save_texture(source, psg_bytes, preview_png=None, res=None, opacity=None, size=None, fit=None,
                 content_hash=None, extracted=False, name=None, category=None, extra=None):
    """Keep a texture before it is uploaded: its PSG and a preview go into uploaded textures/ and an entry (status "pending", no link yet) into uploaded_textures.json.
    `name` overrides the name taken from the file name, `category` files it under a My Textures category (e.g. "cfss"), `extra` adds more fields to the entry."""
    is_link = is_rx2_url(source)
    stem = name or (rx2_name(source) if is_link else os.path.splitext(os.path.basename(source))[0])
    try:
        items = load_uploads()
        tex_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + f"{random.randint(0, 0xFFFF):04x}"
        folder = library_dir()
        with open(os.path.join(folder, tex_id + ".psg"), "wb") as f:
            f.write(psg_bytes)
        entry = {
            "id": tex_id,
            "name": _unique_name(stem or "texture", {i.get("name") for i in items}),
            "status": STATUS_PENDING,
            "link": "",
            "file": os.path.basename(urlsplit(source).path) if is_link else os.path.basename(source),
            "res": res,
            "resolution": RES_LABELS[res] if res in RES_LABELS else (f"{size[0]}x{size[1]}" if size else "as is (psg)"),
            "fit": fit,                # fit / fill / normal; None for a ready-made PSG
            "opacity": opacity,        # what the user chose; None for a ready-made PSG
            "avg_alpha": avg_alpha_of(preview_png) if preview_png else None,   # 0-255 across the image
            "created": datetime.now().isoformat(timespec="seconds"),
            "uploaded": None,
            "psg_file": tex_id + ".psg",
            "preview_file": None,
            "hash": content_hash,      # identifies the picture, so an identical one isn't uploaded twice
            "extracted": bool(extracted),
        }
        entry["category"] = category or (CAT_EXTRACTED if extracted else CAT_UPLOADED)
        if extra:
            entry.update(extra)
        if preview_png and _write_preview(preview_png, os.path.join(folder, tex_id + ".png")):
            entry["preview_file"] = tex_id + ".png"
        if is_link:
            entry["rx2_link"] = source.strip()
        items.append(entry)
        _save_uploads(items)
        return entry
    except OSError:
        return None


def mark_uploaded(entry, link):
    """Record that a saved texture now has its link. Returns the updated entry."""
    if entry is None:
        return None
    entry = dict(entry, link=link, status=STATUS_UPLOADED,
                 uploaded=datetime.now().isoformat(timespec="seconds"))
    try:
        items = load_uploads()
        _save_uploads([entry if _same(i, entry) else i for i in items])
    except OSError:
        pass
    return entry


def delete_texture(entry):
    """Remove a saved texture from the list and delete its PSG / preview files."""
    for path in entry_files(entry):
        if path:
            try:
                os.remove(path)
            except OSError:
                pass
    try:
        _save_uploads([i for i in load_uploads() if not _same(i, entry)])
        return True
    except OSError:
        return False


def _pixel_hash(png_path, res):
    """Fingerprint of the final picture (pixels + size kind) that is about to become a PSG."""
    with Image.open(png_path) as img:
        img = img.convert("RGBA")
        return hashlib.sha1(f"{res}{img.size}".encode() + img.tobytes()).hexdigest()


def _psg_hash(psg):
    """Fingerprint of a PSG file, ignoring the 8-byte name hash that differs per upload."""
    b = bytearray(psg)
    b[HASH_OFFSET:HASH_OFFSET + 8] = bytes(8)
    return hashlib.sha1(bytes(b)).hexdigest()


def find_duplicate(content_hash):
    """The saved, already uploaded texture with this fingerprint, or None."""
    if content_hash:
        for e in load_uploads():
            if e.get("hash") == content_hash and e.get("link"):
                return e
    return None


def find_by_link(url):
    """The saved texture whose link is the same as `url` (see asset_core.link_key), or None."""
    from tabs.edit_skater.asset_core import link_key
    key = link_key(url)
    if key:
        for e in load_uploads():
            if e.get("link") and link_key(e["link"]) == key:
                return e
    return None


def set_category_if_empty(entry, category):
    """File an already saved texture under `category` unless it is already in one.
    Returns the updated entry."""
    if entry.get("category") or entry.get("extracted"):
        return entry
    entry = dict(entry, category=category)
    try:
        _save_uploads([entry if _same(i, entry) else i for i in load_uploads()])
    except OSError:
        pass
    return entry


def res_for_dims(w, h):
    """RES_LOW / RES_HIGH for a texture of this size. The two real sizes map to themselves;
    anything else gets the smallest kind of texture id that is big enough for it."""
    exact = res_for_size(w, h)
    if exact:
        return exact
    low_w, low_h = RES_SIZES[RES_LOW]
    return RES_LOW if w <= low_w and h <= low_h else RES_HIGH


def upload_psgs_session(psgs, progress=None):
    """Sign in ONCE, upload every PSG in `psgs` (a list of bytes), sign out. Returns a list
    the same length: (link, None) for an upload that worked, (None, message) for one that
    didn't - one bad texture doesn't stop the others. A sign-in problem raises UploadError."""
    say = progress or (lambda _m: None)
    try:
        creds = upload_creds.load()
    except upload_creds.CredentialsError as e:
        raise UploadError(str(e))
    say("Signing in...")
    sock, token = sign_in(creds, say)
    results = []
    try:
        for i, psg in enumerate(psgs, 1):
            say(f"Uploading {i}/{len(psgs)}...")
            try:
                results.append((upload_psg(psg, token, creds["upload"]), None))
            except UploadError as e:
                results.append((None, str(e)))
            except Exception as e:
                results.append((None, f"{type(e).__name__}: {e}"))
    finally:
        try:
            sock.close()
        except Exception:
            pass
    return results


def upload_image(image_path, temp_dir, res=RES_HIGH, opacity=1.0, progress=None, fit=FIT_FIT):
    """Link of the uploaded texture (see upload_image_ex)."""
    return upload_image_ex(image_path, temp_dir, res, opacity, progress, fit)[0]


def upload_image_ex(image_path, temp_dir, res=RES_HIGH, opacity=1.0, progress=None, fit=FIT_FIT):
    """Whole job: convert the picture (or .rx2 link/file, or .psg file), then sign in and
    upload it. Returns (link, name of the existing texture it duplicated or None).
    An identical texture that is already in My Textures isn't uploaded again: its link is used.
    A copy is kept in My Textures; if the upload fails it is removed again."""
    say = progress or (lambda _m: None)
    source = image_path.strip()
    if is_rx2_url(source):
        picture = rx2_to_png(source, temp_dir, say)
    elif os.path.splitext(source)[1].lower() == RX2_EXT:
        picture = rx2_file_to_png(source, temp_dir, say)
    else:
        picture = source
    if os.path.splitext(picture)[1].lower() == ".psg" and opacity < 1.0:
        # A PSG can't be faded directly: decode it to a picture, then let the normal picture
        # path change the opacity and encode it back to a PSG.
        with open(picture, "rb") as f:
            raw_psg = f.read()
        say("Converting PSG to change its opacity...")
        decoded = os.path.join(temp_dir, "psg_decoded.png")
        size = psg_to_png(raw_psg, decoded)
        if not size:
            raise UploadError("Couldn't read that PSG to change its opacity - use 100% opacity to upload it as is.")
        picture, res = decoded, res_for_size(*size) or res
    if os.path.splitext(picture)[1].lower() == ".psg":
        with open(picture, "rb") as f:
            psg = f.read()
        say("Reading PSG...")
        png = os.path.join(temp_dir, "psg_preview.png")
        size = psg_to_png(psg, png)         # the PSG turned back into a picture for My Textures
        chash, saver = _psg_hash(psg), (lambda: save_texture(
            source, psg, png if size else None, res_for_size(*size) if size else None, None, size,
            content_hash=chash))
    else:
        say("Converting picture...")
        psg, preview_png = image_to_psg(picture, temp_dir, res, opacity, fit)
        chash, saver = _pixel_hash(preview_png, res), (lambda: save_texture(
            source, psg, preview_png, res, opacity, fit=fit, content_hash=chash))
    dup = find_duplicate(chash)
    if dup:
        say(f"Duplicate of '{dup.get('name', 'a saved texture')}' - using its link, nothing uploaded.")
        return dup["link"], dup.get("name", "texture")
    entry = saver()
    try:
        link = upload_psg_bytes(psg, say)
    except UploadError:
        if entry:
            delete_texture(entry)       # My Textures only holds textures that were uploaded
        raise
    mark_uploaded(entry, link)
    return link, None


MAX_PSG_BYTES = 16 * 1024 * 1024


def extract_psg_link(url, temp_dir, progress=None):
    """Download the PSG behind a texture link and add it to My Textures (marked "extracted").
    Returns (entry, added); added is False if that link is already in My Textures."""
    say = progress or (lambda _m: None)
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise UploadError("A texture link has to start with http:// or https://")
    have = find_by_link(url)
    if have is not None:
        return have, False
    say(f"Downloading {os.path.basename(urlsplit(url).path) or url}...")
    try:
        with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "TMenu"}) as r:
            if r.status_code != 200:
                raise UploadError(f"Couldn't download it (HTTP {r.status_code}).")
            data = bytearray()
            for chunk in r.iter_content(65536):
                data += chunk
                if len(data) > MAX_PSG_BYTES:
                    raise UploadError("That file is too big to be a texture.")
    except requests.RequestException as e:
        raise UploadError(f"Couldn't download it: {e}")
    psg = bytes(data)
    if not psg.startswith(PSG_MAGIC):
        raise UploadError("That link isn't a PSG texture.")
    png = os.path.join(temp_dir, "extract.png")
    size = psg_to_png(psg, png)
    entry = save_texture(urlsplit(url).path or "extracted", psg, png if size else None,
                         res_for_size(*size) if size else None, None, size,
                         content_hash=_psg_hash(psg), extracted=True)
    if entry is None:
        raise UploadError("Couldn't save the texture to My Textures.")
    return mark_uploaded(entry, url), True
