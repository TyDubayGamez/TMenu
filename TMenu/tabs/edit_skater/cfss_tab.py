"""cfss_tab.py
The EDIT SKATER > CFSS subtab: take a .cfss outfit pack (a renamed zip), upload its custom textures, and turn its skater 1 recipe into one that loads them from links. The logic is in cfss_import.py; this file is the window."""

import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ui.TsUI_qt import MetroButton, MetroLabel, MetroTextBox, MetroGroupBox, MetroDropdown
from core.app_paths import export_dir
from tabs.edit_skater import asset_core as core
from tabs.edit_skater import cfss_import as ci
from tabs.edit_skater import recipe_io
from tabs.edit_skater import texture_upload as tu
from tabs.edit_skater.edit_skater_data import RECIPE_LENGTH
from tabs.edit_skater.texture_library_dialog import TextureLibraryDialog

COL_W = 250
WIDE_W = 300
FIELD_W = COL_W - 34
WIDE_FIELD_W = WIDE_W - 34
BTN_H = 30
PREVIEW = 96
CFSS_FILTER = "CFSS files (*.cfss *.zip);;All files (*.*)"
RECIPES_SUBFOLDER = "cfss"          # recipes/cfss/<title>.recipe


# Layout: two columns like TEXTURE UPLOADING. Left = pick and read the .cfss, right = upload and
# use it. `current` (inside build) remembers the loaded plan and the finished result between clicks.

def _transparent(widget):
    widget.setStyleSheet("background: transparent;")
    return widget


class _Task(QThread):
    """Runs `fn(progress)` off the GUI thread. Emits done(result) or failed(message)."""
    progress = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        """Run."""
        try:
            self.done.emit(self.fn(self.progress.emit))
        except (ci.CfssError, tu.UploadError) as e:
            self.failed.emit(str(e))
        except Exception as e:          # never let a thread die silently
            self.failed.emit(f"{type(e).__name__}: {e}")


def _short(lines, limit=3):
    """First few lines joined for a status label, with '+N more'."""
    lines = list(lines)
    text = "\n".join(lines[:limit])
    return text + (f"\n+{len(lines) - limit} more" if len(lines) > limit else "")


def build(tab, win, state):
    """Build."""
    root = QHBoxLayout(tab)
    root.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    root.setContentsMargins(0, 18, 0, 0)
    root.setSpacing(16)
    root.addStretch(1)

    # ------------------------------------------------------------------
    # Left column: the .cfss file
    # ------------------------------------------------------------------
    file_group = MetroGroupBox(tab, title="CFSS file")
    file_group.setFixedWidth(COL_W)
    root.addWidget(file_group, alignment=Qt.AlignTop)

    path_row = _transparent(QWidget(file_group))
    path_layout = QHBoxLayout(path_row)
    path_layout.setContentsMargins(0, 0, 0, 0)
    path_layout.setSpacing(6)
    browse_w = 78
    path_box = MetroTextBox(path_row, width=FIELD_W - browse_w - 6, height=BTN_H - 4)
    path_box.setPlaceholderText(".cfss file")
    browse_btn = MetroButton(path_row, text="BROWSE", width=browse_w, height=BTN_H - 4)
    path_layout.addWidget(path_box)
    path_layout.addWidget(browse_btn)
    file_group.add(path_row)

    load_btn = MetroButton(file_group, text="LOAD CFSS", width=FIELD_W, height=BTN_H)
    file_group.add(load_btn)

    preview_lbl = MetroLabel(file_group, text="")
    preview_lbl.setAlignment(Qt.AlignCenter)
    preview_lbl.setFixedHeight(PREVIEW)
    preview_lbl.hide()
    file_group.add(preview_lbl)

    pack_lbl = MetroLabel(file_group, text="Pick a .cfss file and press LOAD CFSS.")
    pack_lbl.setWordWrap(True)
    pack_lbl.setAlignment(Qt.AlignCenter)
    pack_lbl.setStyleSheet(pack_lbl.styleSheet() + " font-size: 8pt;")
    file_group.add(pack_lbl)

    # ------------------------------------------------------------------
    # Right column: upload + use
    # ------------------------------------------------------------------
    right = _transparent(QWidget(tab))
    right_layout = QVBoxLayout(right)
    right_layout.setContentsMargins(0, 0, 0, 0)
    right_layout.setSpacing(10)
    root.addWidget(right, alignment=Qt.AlignTop)
    root.addStretch(1)

    use_group = MetroGroupBox(right, title="Upload && use")
    use_group.setFixedWidth(WIDE_W)
    right_layout.addWidget(use_group)

    tex_lbl = MetroLabel(use_group, text="")
    tex_lbl.setWordWrap(True)
    tex_lbl.setAlignment(Qt.AlignCenter)
    tex_lbl.setStyleSheet(tex_lbl.styleSheet() + " font-size: 8pt;")
    use_group.add(tex_lbl)

    upload_btn = MetroButton(use_group, text="UPLOAD TEXTURES", width=WIDE_FIELD_W, height=BTN_H)
    use_group.add(upload_btn)

    skater_dd = MetroDropdown(use_group, items=[f"Skater {i}" for i in range(1, 6)], width=WIDE_FIELD_W)
    use_group.add(skater_dd)
    inject_btn = MetroButton(use_group, text="INJECT RECIPE", width=WIDE_FIELD_W, height=BTN_H)
    use_group.add(inject_btn)
    library_btn = MetroButton(use_group, text="MY TEXTURES (CFSS)", width=WIDE_FIELD_W, height=BTN_H)
    use_group.add(library_btn)

    status_lbl = MetroLabel(right, text="")
    status_lbl.setWordWrap(True)
    status_lbl.setAlignment(Qt.AlignCenter)
    status_lbl.setFixedWidth(WIDE_W)
    right_layout.addWidget(status_lbl)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    # plan   = the loaded pack (set by LOAD CFSS), result = the rebuilt recipe (set by UPLOAD TEXTURES),
    # task   = the running background thread (kept so it isn't garbage collected).
    current = {"plan": None, "result": None, "task": None}
    busy_widgets = (load_btn, upload_btn, inject_btn, browse_btn)

    def say(text):
        status_lbl.setText(text)

    def set_busy(on):
        """Grey the buttons out while a background job runs, then re-enable what makes sense."""
        for w in busy_widgets:
            w.setEnabled(not on)
        if not on:
            sync_buttons()

    def sync_buttons():
        upload_btn.setEnabled(bool(current["plan"] and current["plan"].uses))
        inject_btn.setEnabled(current["result"] is not None)

    def run_task(fn, on_done, on_fail=None):
        """Run `fn(progress)` on a worker thread; `on_done(result)` runs back on the GUI thread."""
        set_busy(True)
        task = _Task(fn, win)
        current["task"] = task
        task.progress.connect(say)

        def finished(result):
            set_busy(False)
            on_done(result)

        def failed(msg):
            set_busy(False)
            (on_fail or say)(msg)

        task.done.connect(finished)
        task.failed.connect(failed)
        task.start()

    lib = {"dlg": None}

    def library_use_link(entry):
        """Copy a texture's link (the window's USE LINK button)."""
        QApplication.clipboard().setText(entry.get("link", ""))
        say(f"{entry.get('name', 'Texture')}: link copied.")

    def open_library():
        """Open library."""
        if lib["dlg"] is not None:
            lib["dlg"].reload()
            lib["dlg"].raise_()
            lib["dlg"].activateWindow()
            return
        dlg = TextureLibraryDialog(win, library_use_link, on_closed=lambda: lib.update(dlg=None),
                                   start_category=ci.CATEGORY)
        lib["dlg"] = dlg
        dlg.show()

    def refresh_library():
        if lib["dlg"] is not None:
            lib["dlg"].reload()

    # ------------------------------------------------------------------
    # callbacks
    # ------------------------------------------------------------------
    def on_browse():
        """On browse."""
        start = os.path.dirname(path_box.text()) if path_box.text() else ""
        path, _ = QFileDialog.getOpenFileName(win, "Choose a .cfss file", start, CFSS_FILTER)
        if path:
            path_box.setText(path)
            on_load()

    def show_plan(plan):
        """Show what was found in the pack."""
        current.update(plan=plan, result=None)
        pack = plan.pack
        head = [f"<b>{_esc(pack.title)}</b>"]
        if pack.desc:
            head.append(_esc(pack.desc))
        head.append(f"Skater 1 of {plan.skater_count} ({_esc(plan.recipe_name)}) - "
                    f"{len(plan.uses)} of {len(pack.textures)} texture(s) used")
        pack_lbl.setText("<br>".join(head))
        if pack.preview:
            pm = QPixmap()
            if pm.loadFromData(pack.preview):
                preview_lbl.setPixmap(pm.scaled(PREVIEW, PREVIEW, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                preview_lbl.show()
            else:
                preview_lbl.hide()
        else:
            preview_lbl.hide()
        if plan.uses:
            tex_lbl.setText("\n".join(ci.describe_use(u) for u in plan.uses))
        else:
            tex_lbl.setText("")
        notes = list(plan.warnings)
        warn = ci.limit_warning(plan)
        if warn:
            notes.insert(0, warn)
        if plan.unused:
            notes.append(f"{len(plan.unused)} texture file(s) aren't used by skater 1 and won't be uploaded.")
        if not plan.uses:
            say("Skater 1's recipe doesn't use any of this pack's textures - nothing to upload.")
        else:
            say("Ready - press UPLOAD TEXTURES." + (("\n" + _short(notes, 4)) if notes else ""))
        sync_buttons()

    def on_load():
        """On load."""
        path = path_box.text().strip().strip('"')
        if not path:
            say("Choose a .cfss file first.")
            return
        current.update(plan=None, result=None)
        sync_buttons()

        def work(progress):          # runs on the worker thread
            progress("Reading the pack...")
            return ci.analyze(ci.read_cfss(path))

        run_task(work, show_plan)

    def on_upload():
        """On upload."""
        plan = current["plan"]
        if plan is None or not plan.uses:
            say("Load a .cfss first.")
            return

        def work(progress):          # runs on the worker thread: upload, rebuild, save the .recipe file
            result = ci.run(plan, progress)
            if any(r.status != "failed" for r in result.results):
                path = ci.save_recipe_file(plan, result.new_raw, os.path.join(export_dir("recipes"), RECIPES_SUBFOLDER))
                return result, path
            return result, None

        def finished(payload):
            result, path = payload
            current["result"] = result if path else None
            up = sum(r.status == "uploaded" for r in result.results)
            reused = sum(r.status == "reused" for r in result.results)
            bad = sum(r.status == "failed" for r in result.results)
            # Warnings (5 texture limit, textures that couldn't be resized) go first so they aren't missed.
            lines = list(result.warnings)
            lines.append(f"Textures: {up} uploaded" + (f", {reused} already in MY TEXTURES" if reused else "")
                     + (f", {bad} failed" if bad else "") + " (category cfss).")
            if path:
                lines.append(f"Recipe now has {result.links} texture link(s). Saved "
                             f"{os.path.relpath(path, os.path.dirname(export_dir('recipes')))} - press INJECT RECIPE to use it.")
            if result.problems:
                lines.append(_short(result.problems, 2))
            say("\n".join(lines))
            sync_buttons()
            refresh_library()

        run_task(work, finished)

    def on_inject():
        """On inject."""
        result = current["result"]
        if result is None:
            say("Press UPLOAD TEXTURES first.")
            return
        if not state.is_ready():
            say("Connect and attach first.")
            return
        skater = int(skater_dd.currentText().split()[-1])
        new_raw = result.new_raw
        if len(new_raw) > RECIPE_LENGTH:
            say(f"The rebuilt recipe is {len(new_raw)} bytes, over the {RECIPE_LENGTH}-byte limit.")
            return
        try:
            try:
                before = recipe_io.read_recipe(state, skater)
            except core.AssetEditError:
                before = None                       # empty slot: nothing to undo back to
            # The game reads a fixed-size block, so pad with zeros (like a skater.p import) so nothing
            # of the old recipe is left behind. `before` lets UNDO put the old recipe back.
            payload = new_raw + b"\x00" * (RECIPE_LENGTH - len(new_raw))
            recipe_io.write_full(state, skater, payload, f"injected {current['plan'].title}", before=before)
            say(f"Injected {current['plan'].title} into Skater {skater}.")
        except Exception as e:
            say(str(e))

    browse_btn.clicked.connect(on_browse)
    load_btn.clicked.connect(on_load)
    upload_btn.clicked.connect(on_upload)
    inject_btn.clicked.connect(on_inject)
    library_btn.clicked.connect(open_library)
    sync_buttons()

    return {}


def _esc(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
