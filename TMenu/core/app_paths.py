"""app_paths.py
One shared helper for "the folder the app lives in"."""

import os
import shutil
import sys

from PySide6.QtWidgets import QFileDialog


def base_dir() -> str:
    """Folder the running app should treat as 'next to me'."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return _source_root()


def _source_root() -> str:
    """Folder holding app.py when running from source. This file lives one
    level down (core/app_paths.py), so that's the parent of its own folder."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_path(*parts) -> str:
    """Path to a resource bundled *inside* the exe (e.g. icon.ico), not one sitting next to it on disk - use base_dir() for the latter."""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    else:
        base = _source_root()
    return os.path.join(base, *parts)


def data_dir() -> str:
    """Folder holding the app's own shipped/persisted JSON data - settings, theme, binds, the CHALLENGES presets - as opposed to base_dir() (the exe's own folder) or export_dir() (a per-kind folder for things the user explicitly exports/imports via a Save/Open dialog)."""
    path = os.path.join(base_dir(), "data")
    os.makedirs(path, exist_ok=True)
    _seed_data_dir(path)
    return path


_seeded = False


def _seed_data_dir(path: str) -> None:
    """Built exe only: copy any shipped data file (cas_db.json, ...) missing from data/ out of the copy bundled in the exe. Never overwrites existing files."""
    global _seeded
    if _seeded or not getattr(sys, "frozen", False):
        return
    _seeded = True
    src = resource_path("data_defaults")
    if not os.path.isdir(src):
        return
    for name in os.listdir(src):
        dst = os.path.join(path, name)
        if not os.path.exists(dst):
            try:
                shutil.copy2(os.path.join(src, name), dst)
            except OSError:
                pass


def tools_dir() -> str:
    """Folder of helper programs shipped next to the app (<base_dir>/tools/)."""
    return os.path.join(base_dir(), "tools")


DEFAULT_RECIPES_DIRNAME = "Default Recipes"


def default_recipes_dir() -> str:
    """Folder of shipped default recipes (<base_dir>/Default Recipes/), made of one subfolder per category (Vehicle, LivingWorld, Marquee, MarqueeDLC) holding .recipe files."""
    return os.path.join(base_dir(), DEFAULT_RECIPES_DIRNAME)


def export_dir(kind: str) -> str:
    """Folder a given kind of export (theme/challenge/config/binds/recipes/ etc.) should land in - a subfolder of base_dir() named after `kind`, created on demand if it doesn't exist yet."""
    path = os.path.join(base_dir(), kind)
    os.makedirs(path, exist_ok=True)
    return path


def export_save_path(parent, kind: str, default_filename: str, title: str, file_filter: str) -> str:
    """Shared "Save As" prompt for every export button in the app."""
    folder = export_dir(kind)
    default_path = os.path.join(folder, default_filename)
    path, _ = QFileDialog.getSaveFileName(parent, title, default_path, file_filter)
    return path
