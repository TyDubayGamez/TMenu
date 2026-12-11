"""texture_upload_tab.py
The EDIT SKATER > TEXTURE UPLOADING subtab: put your own picture on a part of a skater's recipe in PS3 memory."""

import os
import shutil
import tempfile

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ui.TsUI_qt import MetroButton, MetroLabel, MetroTextBox, MetroGroupBox, MetroDropdown
from tabs.edit_skater import asset_core as core
from tabs.edit_skater import recipe_io
from tabs.edit_skater import texture_upload as tu
from tabs.edit_skater.texture_decals import DECAL_MODEL_NAME
from tabs.edit_skater.texture_library_dialog import TextureLibraryDialog
from tabs.edit_skater.texture_preview_dialog import TexturePreviewDialog

COL_W = 250
FIELD_W = COL_W - 34
BTN_H = 30

RES_CHOICES = [(tu.RES_LABELS[tu.RES_LOW], tu.RES_LOW),
               (tu.RES_LABELS[tu.RES_HIGH], tu.RES_HIGH)]
DEFAULT_RES_INDEX = 1       # high res
OPACITY_CHOICES = [("100% opacity", 1.0), ("10% opacity", 0.1)]
FIT_CHOICES = [(tu.FIT_LABELS[m], m) for m in (tu.FIT_FIT, tu.FIT_FILL, tu.FIT_NORMAL)]
PICTURE_FILTER = ("Pictures (*.png *.jpg *.jpeg *.bmp *.tga *.webp *.rx2 *.psg);;"
                  "All files (*.*)")


def _skater_num(dropdown):
    return int(dropdown.currentText().split()[-1])


def _transparent(widget):
    widget.setStyleSheet("background: transparent;")
    return widget


class ExtractWorker(QThread):
    """Downloads texture links and adds them to My Textures, off the GUI thread."""
    progress = Signal(str)
    done = Signal(str)

    def __init__(self, urls, parent=None):
        super().__init__(parent)
        self.urls = urls

    def run(self):
        """Compare every link with the ones My Textures already has first (repeats inside the
        list count once), then download and add only the ones that aren't there yet."""
        temp_dir = tempfile.mkdtemp(prefix="tmenu_ext_")
        added = have = 0
        errors = []
        # Step 1: compare. `seen` holds the normalised form of every link looked at so far, so a
        # link that appears twice in the recipe is only handled once; links that My Textures
        # already has are counted but never downloaded. Only the rest go into `todo`.
        seen, todo = set(), []
        for url in self.urls:
            key = core.link_key(url)
            if key in seen:
                continue
            seen.add(key)
            if tu.find_by_link(url) is not None:
                have += 1
            else:
                todo.append(url)
        # Step 2: download and add only the new ones.
        try:
            for i, url in enumerate(todo, 1):
                self.progress.emit(f"Extracting {i}/{len(todo)}...")
                try:
                    _entry, new = tu.extract_psg_link(url, temp_dir, self.progress.emit)
                    added, have = added + new, have + (not new)
                except tu.UploadError as e:
                    errors.append(str(e))
                except Exception as e:
                    errors.append(f"{type(e).__name__}: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        msg = (f"Found {len(seen)} link(s) in the recipe: added {added} to MY TEXTURES "
               f"(category: Extracted), {have} already there.")
        if errors:
            msg += f" {len(errors)} failed: {errors[0]}"
        self.done.emit(msg)


class UploadWorker(QThread):
    """Converts and uploads off the GUI thread (sign-in alone can take several seconds)."""
    progress = Signal(str)
    succeeded = Signal(str)     # link
    dup_name = None             # set when an identical texture was already uploaded
    failed = Signal(str)

    def __init__(self, path, res, opacity, fit, parent=None):
        super().__init__(parent)
        self.path, self.res, self.opacity, self.fit = path, res, opacity, fit

    def run(self):
        """Run."""
        temp_dir = tempfile.mkdtemp(prefix="tmenu_tex_")
        try:
            link, self.dup_name = tu.upload_image_ex(self.path, temp_dir, self.res, self.opacity,
                                                     progress=self.progress.emit, fit=self.fit)
            self.succeeded.emit(link)
        except tu.UploadError as e:
            self.failed.emit(str(e))
        except Exception as e:      # never let a thread die silently
            self.failed.emit(f"{type(e).__name__}: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)


ALL_PARTS = "All parts"


def build(tab, win, state):
    """Build."""
    root = QHBoxLayout(tab)
    root.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    root.setContentsMargins(0, 18, 0, 0)
    root.setSpacing(16)
    root.addStretch(1)

    # ------------------------------------------------------------------
    # Left column: TARGET
    # ------------------------------------------------------------------
    target_group = MetroGroupBox(tab, title="Target")
    target_group.setFixedWidth(COL_W)
    root.addWidget(target_group, alignment=Qt.AlignTop)

    skater_dd = MetroDropdown(target_group, items=[f"Skater {i}" for i in range(1, 6)], width=FIELD_W)
    target_group.add(skater_dd)
    refresh_btn = MetroButton(target_group, text="REFRESH PARTS", width=FIELD_W, height=BTN_H)
    target_group.add(refresh_btn)
    part_dd = MetroDropdown(target_group, items=[], width=FIELD_W)
    target_group.add(part_dd)
    channel_dd = MetroDropdown(target_group, items=[], width=FIELD_W)
    target_group.add(channel_dd)

    info_lbl = MetroLabel(target_group, text="")
    info_lbl.setWordWrap(True)
    info_lbl.setAlignment(Qt.AlignCenter)
    info_lbl.setStyleSheet(info_lbl.styleSheet() + " font-size: 8pt;")
    target_group.add(info_lbl)

    undo_btn = MetroButton(target_group, text="UNDO", width=FIELD_W, height=BTN_H)
    target_group.add(undo_btn)
    reroll_btn = MetroButton(target_group, text="REROLL ARENA IDS", width=FIELD_W, height=BTN_H)
    target_group.add(reroll_btn)

    # ------------------------------------------------------------------
    # Right column: TEXTURE
    # ------------------------------------------------------------------
    right = _transparent(QWidget(tab))
    right_layout = QVBoxLayout(right)
    right_layout.setContentsMargins(0, 0, 0, 0)
    right_layout.setSpacing(10)
    root.addWidget(right, alignment=Qt.AlignTop)
    root.addStretch(1)

    tex_group = MetroGroupBox(right, title="Texture")
    tex_group.setFixedWidth(COL_W)
    right_layout.addWidget(tex_group)

    path_row = _transparent(QWidget(tex_group))
    path_layout = QHBoxLayout(path_row)
    path_layout.setContentsMargins(0, 0, 0, 0)
    path_layout.setSpacing(6)
    browse_w = 78
    path_box = MetroTextBox(path_row, width=FIELD_W - browse_w - 6, height=BTN_H - 4)
    path_box.setPlaceholderText("Picture or .rx2 link")
    browse_btn = MetroButton(path_row, text="BROWSE", width=browse_w, height=BTN_H - 4)
    path_layout.addWidget(path_box)
    path_layout.addWidget(browse_btn)
    tex_group.add(path_row)

    res_dd = MetroDropdown(tex_group, items=[t for t, _ in RES_CHOICES], width=FIELD_W)
    res_dd.setCurrentIndex(DEFAULT_RES_INDEX)
    tex_group.add(res_dd)
    fit_dd = MetroDropdown(tex_group, items=[t for t, _ in FIT_CHOICES], width=FIELD_W)
    tex_group.add(fit_dd)
    opacity_dd = MetroDropdown(tex_group, items=[t for t, _ in OPACITY_CHOICES], width=FIELD_W)
    tex_group.add(opacity_dd)

    upload_btn = MetroButton(tex_group, text="UPLOAD", width=FIELD_W, height=BTN_H)
    tex_group.add(upload_btn)
    upload_apply_btn = MetroButton(tex_group, text="UPLOAD && APPLY", width=FIELD_W, height=BTN_H)
    tex_group.add(upload_apply_btn)

    link_box = MetroTextBox(tex_group, width=FIELD_W, height=BTN_H - 4)
    link_box.setPlaceholderText("Texture link")
    tex_group.add(link_box)
    link_btn = MetroButton(tex_group, text="APPLY LINK", width=FIELD_W, height=BTN_H)
    tex_group.add(link_btn)
    library_btn = MetroButton(tex_group, text="MY TEXTURES", width=FIELD_W, height=BTN_H)
    tex_group.add(library_btn)
    extract_btn = MetroButton(tex_group, text="EXTRACT TEXTURES", width=FIELD_W, height=BTN_H)
    tex_group.add(extract_btn)
    preview_btn = MetroButton(tex_group, text="TEXTURE PREVIEW", width=FIELD_W, height=BTN_H)
    tex_group.add(preview_btn)

    status_lbl = MetroLabel(right, text="")
    status_lbl.setWordWrap(True)
    status_lbl.setAlignment(Qt.AlignCenter)
    status_lbl.setFixedWidth(COL_W)
    right_layout.addWidget(status_lbl)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    worker_ref = {"w": None}
    busy_widgets = (upload_btn, upload_apply_btn, link_btn, refresh_btn, undo_btn, reroll_btn, extract_btn)

    def say(text):
        status_lbl.setText(text)

    def ready():
        """Ready."""
        if not state.is_ready():
            say("Connect and attach first.")
            return False
        return True

    def set_busy(on):
        for w in busy_widgets:
            w.setEnabled(not on)

    def _fill(dd, items, keep=None):
        """Fill."""
        dd.blockSignals(True)
        dd.clear()
        dd.addItems(items)
        if keep in items:
            dd.setCurrentText(keep)
        dd.blockSignals(False)

    def gear_parts(raw):
        """AssetInfo for every real part (not Misc folders / custom-texture decals)."""
        return [a for a in core.list_assets(raw)
                if a.folder != core.MISC and a.models
                and not all(m.model_name == DECAL_MODEL_NAME for m in a.models)]

    def fill_parts(raw, keep=None):
        parts = [a for a in gear_parts(raw) if any(c == core.DEFAULT_CHANNEL for c, _ in a.models[0].textures)]
        _fill(part_dd, ([ALL_PARTS] if len(parts) > 1 else []) + [a.label for a in parts], keep)
        fill_channels(raw)

    def fill_channels(raw):
        """Fill channels."""
        part = part_dd.currentText()
        if raw and part == ALL_PARTS:       # every channel any part has
            chans = list(dict.fromkeys(c for a in gear_parts(raw) for c, _ in a.models[0].textures))
        else:
            info = core.find_asset(raw, part) if raw and part else None
            chans = [c for c, _ in info.models[0].textures] if info and info.models else []
        chans.sort(key=lambda c: (c != core.DEFAULT_CHANNEL, c))
        _fill(channel_dd, chans, channel_dd.currentText())
        show_info(raw)

    def show_info(raw=None):
        """Show info."""
        if raw is None:
            info_lbl.setText("Refresh to load this skater's parts.")
            return
        n = core.custom_texture_count(raw)
        info_lbl.setText(f"Custom textures on this skater: {n} of {core.MAX_CUSTOM}")

    current = {"raw": None}

    def do_refresh(announce=True):
        """Do refresh."""
        if not ready():
            return
        try:
            skater = _skater_num(skater_dd)
            raw = recipe_io.read_recipe(state, skater)
            current["raw"] = raw
            fill_parts(raw, part_dd.currentText())
            if announce:
                n = part_dd.count() - (1 if part_dd.itemText(0) == ALL_PARTS else 0)
                say(f"Skater {skater} ({core.recipe_name(raw)}): {n} part(s) can take a texture.")
        except Exception as e:
            say(str(e))

    def chosen_res():
        return RES_CHOICES[res_dd.currentIndex()][1]

    def apply_link(url, res, part, channel):
        """Edit the recipe in the game so `part`'s `channel` loads `url`."""
        skater = _skater_num(skater_dd)
        raw = recipe_io.read_recipe(state, skater)
        everything = part == ALL_PARTS
        if everything:
            new_raw, how, info = core.apply_custom_texture_all(raw, url, res, channel)
        else:
            new_raw, how, info = core.apply_custom_texture(raw, part, url, res, channel)
        recipe_io.write_recipe(state, skater, raw, new_raw,
                               f"custom texture on {'all parts' if everything else part}")
        current["raw"] = new_raw
        fill_parts(new_raw, part)
        extra = f" Dropped {info['dropped_low']} low-poly model(s)." if info["dropped_low"] else ""
        if everything:
            skip = (f" Skipped {len(info['skipped'])} part(s) with no {channel} channel." if info["skipped"] else "")
            return (f"Skater {skater}: {channel} {'updated' if how == 'updated' else 'set'} on "
                    f"{info['parts']} part(s) ({tu.RES_LABELS[res]}).{skip}{extra}")
        return (f"Skater {skater}: {part} {channel} {'updated' if how == 'updated' else 'set'} "
                f"({tu.RES_LABELS[res]}).{extra}")

    lib = {"dlg": None}

    def refresh_library():
        if lib["dlg"] is not None:
            lib["dlg"].reload()

    def library_use_link(entry):
        """Library use link."""
        link_box.setText(entry.get("link", ""))
        res = tu.entry_res(entry)       # APPLY LINK needs the texture's own resolution
        for i, (_t, r) in enumerate(RES_CHOICES):
            if r == res:
                res_dd.setCurrentIndex(i)
        say(f"{entry.get('name', 'Texture')}: link loaded - pick a part and APPLY LINK.")

    def open_library():
        """Open library."""
        if lib["dlg"] is not None:
            lib["dlg"].reload()
            lib["dlg"].raise_()
            lib["dlg"].activateWindow()
            return
        dlg = TextureLibraryDialog(win, library_use_link, on_closed=lambda: lib.update(dlg=None))
        lib["dlg"] = dlg
        dlg.show()

    prev = {"dlg": None}

    def preview_raw():
        return current["raw"]

    def open_preview():
        """Open preview."""
        if prev["dlg"] is not None:
            prev["dlg"].raise_()
            prev["dlg"].activateWindow()
            return
        dlg = TexturePreviewDialog(win, preview_raw, on_closed=lambda: prev.update(dlg=None))
        prev["dlg"] = dlg
        dlg.show()

    def selection():
        """Selection."""
        part, channel = part_dd.currentText(), channel_dd.currentText()
        if not part or not channel:
            say("Refresh and pick a part first.")
            return None
        return part, channel

    # ------------------------------------------------------------------
    # callbacks
    # ------------------------------------------------------------------
    def on_browse():
        """On browse."""
        start = os.path.dirname(path_box.text()) if path_box.text() else ""
        path, _ = QFileDialog.getOpenFileName(win, "Choose a picture", start, PICTURE_FILTER)
        if path:
            path_box.setText(path)

    def start_upload(apply):
        """Upload needs no console; applying (apply=True) does, so that's checked first."""
        part = channel = None
        if apply:
            if not ready():
                return
            sel = selection()
            if sel is None:
                return
            part, channel = sel
        path = path_box.text().strip().strip('"')
        if not tu.is_rx2_url(path):
            if not path or not os.path.isfile(path):
                say("Choose a picture (or paste an .rx2 link) first.")
                return
            if os.path.splitext(path)[1].lower() not in tu.IMAGE_EXTS | {".psg", tu.RX2_EXT}:
                say("That isn't a picture TMenu can read (png, jpg, bmp, tga, webp, rx2).")
                return
        res = chosen_res()
        opacity = OPACITY_CHOICES[opacity_dd.currentIndex()][1]
        set_busy(True)
        say("Starting...")
        fit = FIT_CHOICES[fit_dd.currentIndex()][1]
        w = UploadWorker(path, res, opacity, fit, win)
        worker_ref["w"] = w
        w.progress.connect(say)

        def ok(url):
            """Ok."""
            link_box.setText(url)
            if not apply:
                say(f"Already uploaded as '{w.dup_name}' - reusing its link. Connect, pick a part and APPLY LINK to use it."
                    if w.dup_name else "Uploaded - it's in MY TEXTURES. Connect, pick a part and APPLY LINK to use it.")
            else:
                try:
                    say(apply_link(url, res, part, channel))
                except Exception as e:
                    say(f"Uploaded, but couldn't apply it: {e} (the link is in the box - APPLY LINK to retry)")
            set_busy(False)
            refresh_library()

        def bad(msg):
            say(msg)
            set_busy(False)
            refresh_library()

        w.succeeded.connect(ok)
        w.failed.connect(bad)
        w.start()

    def on_apply_link():
        """On apply link."""
        if not ready():
            return
        sel = selection()
        if sel is None:
            return
        link = link_box.text().strip()
        if tu.is_rx2_url(link):
            say("That's an Xbox .rx2 link - put it in the Picture box and press UPLOAD to convert it.")
            return
        try:
            say(apply_link(link, chosen_res(), *sel))
        except Exception as e:
            say(str(e))

    def on_reroll():
        """Give every custom texture on this skater a new texture ID so the game loads them again."""
        if not ready():
            return
        try:
            skater = _skater_num(skater_dd)
            raw = recipe_io.read_recipe(state, skater)
            new_raw, n = core.reroll_arenas(raw)
            if not n:
                say("This skater has no custom textures to re-roll.")
                return
            recipe_io.write_recipe(state, skater, raw, new_raw, "re-rolled texture IDs")
            current["raw"] = new_raw
            fill_parts(new_raw, part_dd.currentText())
            say(f"Skater {skater}: re-rolled {n} texture ID(s) - the game will fetch them again.")
        except Exception as e:
            say(str(e))

    def on_extract():
        """Add textures to My Textures from the link in the link box, or (empty box) from every
        custom texture link on the selected skater."""
        link = link_box.text().strip()
        if link.lower().startswith(("http://", "https://")) and not tu.is_rx2_url(link):
            urls = [link]
        else:
            if not ready():
                return
            try:
                urls = core.custom_texture_links(recipe_io.read_recipe(state, _skater_num(skater_dd)))
            except Exception as e:
                say(str(e))
                return
            if not urls:
                say("No custom textures on this skater. (Or paste a PSG link in the link box.)")
                return
        set_busy(True)
        w = ExtractWorker(urls, win)
        worker_ref["w"] = w
        w.progress.connect(say)

        def finished(msg):
            say(msg)
            set_busy(False)
            refresh_library()

        w.done.connect(finished)
        w.start()

    def on_undo():
        """On undo."""
        if not ready():
            return
        try:
            skater, msg = recipe_io.undo_last(state)
            say(msg)
            if skater == _skater_num(skater_dd):
                do_refresh(announce=False)
        except Exception as e:
            say(str(e))

    def refresh_undo_button():
        undo_btn.setText(recipe_io.undo_label(state))

    refresh_btn.clicked.connect(lambda: do_refresh())
    browse_btn.clicked.connect(on_browse)
    upload_btn.clicked.connect(lambda: start_upload(False))
    upload_apply_btn.clicked.connect(lambda: start_upload(True))
    link_btn.clicked.connect(on_apply_link)
    library_btn.clicked.connect(open_library)
    preview_btn.clicked.connect(open_preview)
    undo_btn.clicked.connect(on_undo)
    reroll_btn.clicked.connect(on_reroll)
    extract_btn.clicked.connect(on_extract)
    part_dd.currentTextChanged.connect(lambda _t: fill_channels(current["raw"]) if current["raw"] else None)
    skater_dd.currentTextChanged.connect(lambda _t: do_refresh(announce=False) if state.is_ready() else None)
    recipe_io.undo_stack(state).listeners.append(refresh_undo_button)
    refresh_undo_button()

    gone = tu.missing_tools()
    show_info(None)
    if gone:
        say("Missing: " + ", ".join(gone) + " - the 'tools' folder has to sit next to TMenu.")

    return {"refresh": do_refresh}
