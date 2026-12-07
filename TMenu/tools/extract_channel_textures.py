"""extract_channel_textures.py
Rebuilds the texture presets used by the TEXTURE SWAPPER (EDIT SKATER > ASSETS) from a "Default Recipes" folder."""
import glob
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from tabs.edit_skater import asset_core as core       # noqa: E402

GROUPS = {
    "marquee_textures.json": ("Marquee", "MarqueeDLC"),
    "livingworld_textures.json": ("LivingWorld",),
    "vehicles_textures.json": ("Vehicle",),
}


def recipe_textures(raw):
    """{part label: {channel: 16-hex id}} for the gear parts of a recipe (first model of each)."""
    out = {}
    for info in core.list_assets(raw):
        if info.folder == core.MISC or not info.models:
            continue
        chans = {}
        for chan, tid in info.models[0].textures:
            chans.setdefault(chan, bytes(tid).hex().upper())
        if chans:
            out[info.label] = chans
    return out


def main(root, out_dir):
    """Main."""
    for filename, folders in GROUPS.items():
        data = {}
        for folder in folders:
            for path in sorted(glob.glob(os.path.join(root, folder, "*.recipe"))):
                try:
                    with open(path, "rb") as f:
                        parts = recipe_textures(f.read())
                except Exception as e:
                    print("skipped", os.path.basename(path), "-", e)
                    continue
                if parts:
                    data[os.path.splitext(os.path.basename(path))[0]] = parts
        with open(os.path.join(out_dir, filename), "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        print(f"{filename}: {len(data)} skaters")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data"))
