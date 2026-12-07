"""asset_editor_tab.py
The EDIT SKATER > ASSETS subtab. A live asset editor for a skater's recipe in PS3 memory, laid out like the Xenia tool's "Asset Editor" page."""

import json
import os
import re

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QVBoxLayout, QHBoxLayout, QGridLayout, QWidget

from ui.TsUI_qt import MetroButton, MetroLabel, MetroTextBox, MetroGroupBox, MetroDropdown, MetroSwitch
from ui.color_picker import open_color_picker
from core.app_paths import export_dir
from tabs.edit_skater.edit_skater_data import RECIPE_ADDRESSES, RECIPE_LENGTH
from tabs.edit_skater.default_recipes import DefaultRecipePicker

from tabs.edit_skater import asset_core as core
from tabs.edit_skater import recipe_io
from tabs.edit_skater import texture_swap
from tabs.edit_skater import texture_preview as tp
from tabs.edit_skater.texture_library_dialog import thumbnail

ACTIONS = ["Add Saved Asset", "Remove Asset", "Apply Low Poly", "Fix Crash",
           "Make Glossy", "Remove Glossy", "Remove Dirty", "Restore Dirty"]
ALL = "All"
COL_W = 250          # width of each column of groups
FIELD_W = COL_W - 34  # dropdown / button width inside a group
BTN_H = 30

_BAD_NAME_CHARS = re.compile(r'[^A-Za-z0-9 _\-().]')


def _skater_num(dropdown):
    return int(dropdown.currentText().split()[-1])


PREVIEW_W = 115         # size of each texture preview picture (shown side by side)
PREVIEW_H = 115


class _PreviewLoader(QThread):
    """Fetches the current / swap-to pictures off the UI thread."""
    done = Signal(int, str, str)       # generation, current png ("" if none), swap-to png

    def __init__(self, gen, source, current, target, parent=None):
        super().__init__(parent)
        self.gen, self.source, self.current, self.target = gen, source, current, target

    def run(self):
        """Run."""
        cur = tgt = None
        try:
            if self.current is not None:
                cur, _kind = tp.resolve(self.source, self.current)
            if self.target is not None:
                tgt = tp.fetch_texture(self.source, self.target)
        except Exception:
            pass
        self.done.emit(self.gen, cur or "", tgt or "")


def _status_label(group):
    """Status label."""
    lbl = MetroLabel(group, text="")
    lbl.setAlignment(Qt.AlignCenter)
    lbl.setWordWrap(True)
    return lbl


def _saved_dir():
    return export_dir("assets")


def _saved_names():
    """Saved names."""
    try:
        return sorted(os.path.splitext(f)[0] for f in os.listdir(_saved_dir())
                      if f.lower().endswith(".json"))
    except OSError:
        return []


def _transparent(widget):
    widget.setStyleSheet("background: transparent;")
    return widget


def build(tab, win, state):
    """Build."""
    root = QHBoxLayout(tab)
    root.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
    root.setContentsMargins(0, 18, 0, 0)
    root.setSpacing(16)
    root.addStretch(1)      # left spacer  }  together these centre the
                            #              }  two columns in the subtab

    # ------------------------------------------------------------------
    # Left column: EDITOR
    # ------------------------------------------------------------------
    left = _transparent(QWidget(tab))
    left_layout = QVBoxLayout(left)
    left_layout.setContentsMargins(0, 0, 0, 0)
    left_layout.setSpacing(14)
    root.addWidget(left, alignment=Qt.AlignTop)

    editor = MetroGroupBox(left, title="Editor")
    editor.setFixedWidth(COL_W)
    left_layout.addWidget(editor)

    # Texture Preview box: sits under the Editor, in the otherwise empty space.
    preview_group = MetroGroupBox(left, title="Texture Preview")
    preview_group.setFixedWidth(COL_W)
    preview_group._layout.setContentsMargins(8, 20, 8, 12)   # slim margins so the pictures can be bigger
    left_layout.addWidget(preview_group)

    skater_dd = MetroDropdown(editor, items=[f"Skater {i}" for i in range(1, 6)], width=FIELD_W)
    editor.add(skater_dd)

    refresh_btn = MetroButton(editor, text="REFRESH CURRENT ASSETS", width=FIELD_W, height=BTN_H)
    editor.add(refresh_btn)

    asset_dd = MetroDropdown(editor, items=[], width=FIELD_W)
    editor.add(asset_dd)

    info_lbl = MetroLabel(editor, text="")
    info_lbl.setWordWrap(True)
    info_lbl.setAlignment(Qt.AlignCenter)
    info_lbl.setStyleSheet(info_lbl.styleSheet() + " font-size: 8pt;")
    editor.add(info_lbl)

    action_dd = MetroDropdown(editor, items=ACTIONS, width=FIELD_W)
    editor.add(action_dd)

    apply_btn = MetroButton(editor, text="APPLY", width=FIELD_W, height=BTN_H)
    editor.add(apply_btn)

    undo_btn = MetroButton(editor, text="UNDO", width=FIELD_W, height=BTN_H)
    editor.add(undo_btn)

    name_box = MetroTextBox(editor, width=FIELD_W, height=26)
    name_box.setPlaceholderText("Asset name")
    editor.add(name_box)

    save_btn = MetroButton(editor, text="SAVE CURRENT ASSET", width=FIELD_W, height=BTN_H)
    editor.add(save_btn)

    # ------------------------------------------------------------------
    # Right column: ASSET RGB EDITOR + ASSET LIST
    # ------------------------------------------------------------------
    right = _transparent(QWidget(tab))
    right_layout = QVBoxLayout(right)
    right_layout.setContentsMargins(0, 0, 0, 0)
    right_layout.setSpacing(14)
    root.addWidget(right, alignment=Qt.AlignTop)

    rgb_group = MetroGroupBox(right, title="Asset RGB Editor")
    rgb_group.setFixedWidth(COL_W)
    right_layout.addWidget(rgb_group)

    grid_holder = _transparent(QWidget(rgb_group))
    grid = QGridLayout(grid_holder)
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(6)
    boxes = {}
    for row, channel in enumerate(("RED", "GREEN", "BLUE")):
        lbl = MetroLabel(grid_holder, text=channel)
        box = MetroTextBox(grid_holder, width=110, height=26)
        box.setPlaceholderText("float")
        grid.addWidget(lbl, row, 0, alignment=Qt.AlignLeft | Qt.AlignVCenter)
        grid.addWidget(box, row, 1, alignment=Qt.AlignRight)
        boxes[channel] = box
    rgb_group.add(grid_holder)

    half = (FIELD_W - 8) // 2
    rgb_row = _transparent(QWidget(rgb_group))
    rgb_row_layout = QHBoxLayout(rgb_row)
    rgb_row_layout.setContentsMargins(0, 0, 0, 0)
    rgb_row_layout.setSpacing(8)
    get_btn = MetroButton(rgb_row, text="GET", width=half, height=BTN_H)
    set_btn = MetroButton(rgb_row, text="SET", width=half, height=BTN_H)
    rgb_row_layout.addWidget(get_btn)
    rgb_row_layout.addWidget(set_btn)
    rgb_group.add(rgb_row)

    pick_btn = MetroButton(rgb_group, text="PICK COLOR", width=FIELD_W, height=BTN_H)
    rgb_group.add(pick_btn)

    list_group = MetroGroupBox(right, title="Asset List")
    list_group.setFixedWidth(COL_W)
    right_layout.addWidget(list_group)

    saved_dd = MetroDropdown(list_group, items=[], width=FIELD_W)
    list_group.add(saved_dd)

    delete_btn = MetroButton(list_group, text="DELETE SAVED ASSET", width=FIELD_W, height=BTN_H)
    list_group.add(delete_btn)

    # Default Recipes: same as the RECIPES subtab - inject a whole shipped
    # default recipe into a skater.
    # Third column, so the tab doesn't grow taller than it already was.
    third = _transparent(QWidget(tab))
    third_layout = QVBoxLayout(third)
    third_layout.setContentsMargins(0, 0, 0, 0)
    third_layout.setSpacing(14)
    root.addWidget(third, alignment=Qt.AlignTop)
    root.addStretch(1)      # right spacer

    default_group = MetroGroupBox(third, title="Default Recipes")
    default_group.setFixedWidth(COL_W)
    third_layout.addWidget(default_group)

    default_skater_dd = MetroDropdown(default_group, items=[f"Skater {i}" for i in range(1, 6)], width=FIELD_W)
    default_group.add(default_skater_dd)

    default_picker = DefaultRecipePicker(default_group, width=FIELD_W)

    inject_btn = MetroButton(default_group, text="INJECT", width=FIELD_W, height=BTN_H)
    default_group.add(inject_btn)

    # Texture Swapper: swaps the diffuse texture of the asset selected in
    # EDITOR for a preset texture taken from a default skater's same-named part.
    swap_group = MetroGroupBox(third, title="Texture Swapper")
    swap_group.setFixedWidth(COL_W)
    third_layout.addWidget(swap_group)

    swap_type_dd = MetroDropdown(swap_group, items=[], width=FIELD_W)
    swap_group.add(swap_type_dd)

    swap_skater_dd = MetroDropdown(swap_group, items=[], width=FIELD_W)
    swap_group.add(swap_skater_dd)

    # Search box: filters the material list below (all words must match, any order).
    swap_search = MetroTextBox(swap_group, width=FIELD_W)
    swap_search.setPlaceholderText("Search materials...")
    swap_search.setClearButtonEnabled(True)
    swap_group.add(swap_search)

    swap_tex_dd = MetroDropdown(swap_group, items=[], width=FIELD_W)
    swap_group.add(swap_tex_dd)

    def _caption(text):
        """Caption."""
        lbl = MetroLabel(swap_group, text=text)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(lbl.styleSheet() + " font-size: 8pt;")
        swap_group.add(lbl)

    _caption("Channel to replace")
    swap_chan_dd = MetroDropdown(swap_group, items=[], width=FIELD_W)
    swap_group.add(swap_chan_dd)
    _caption("Use this channel of the texture")
    swap_src_dd = MetroDropdown(swap_group, items=[], width=FIELD_W)
    swap_group.add(swap_src_dd)

    swap_info_lbl = MetroLabel(swap_group, text="")
    swap_info_lbl.setWordWrap(True)
    swap_info_lbl.setAlignment(Qt.AlignCenter)
    swap_info_lbl.setStyleSheet(swap_info_lbl.styleSheet() + " font-size: 8pt;")
    swap_group.add(swap_info_lbl)

    swap_btn = MetroButton(swap_group, text="SWAP TEXTURE", width=FIELD_W, height=BTN_H)
    swap_group.add(swap_btn)

    # optional preview of the texture the selected asset uses now (and the one it would be
    # swapped to). Off by default; needs a texture source (TEXTURE UPLOADING > TEXTURE PREVIEW).
    def _switch_row(text):
        """Switch row."""
        row = _transparent(QWidget(preview_group))
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lbl = MetroLabel(row, text=text)
        sw = MetroSwitch(row)
        lay.addStretch(1)
        lay.addWidget(lbl)
        lay.addWidget(sw)
        lay.addStretch(1)
        preview_group.add(row)
        return row, sw

    _preview_row, preview_switch = _switch_row("Texture preview")
    _alpha_row, alpha_switch = _switch_row("Alpha 255")
    _alpha_row.setVisible(False)

    preview_box = _transparent(QWidget(preview_group))
    pv = QHBoxLayout(preview_box)
    pv.setContentsMargins(0, 0, 0, 0)
    pv.setSpacing(8)
    preview_cur = MetroLabel(preview_box, text="")
    preview_new = MetroLabel(preview_box, text="")
    for lab in (preview_cur, preview_new):
        lab.setFixedSize(PREVIEW_W, PREVIEW_H)
        lab.setAlignment(Qt.AlignCenter)
    pv.addWidget(preview_cur)
    pv.addWidget(preview_new)
    preview_group.add(preview_box)
    preview_caption = MetroLabel(preview_group, text="")
    preview_caption.setWordWrap(True)
    preview_caption.setAlignment(Qt.AlignCenter)
    preview_caption.setStyleSheet(preview_caption.styleSheet() + " font-size: 8pt;")
    preview_group.add(preview_caption)
    preview_box.setVisible(False)
    preview_caption.setVisible(False)

    status_lbl = _status_label(right)
    status_lbl.setFixedWidth(COL_W)
    right_layout.addWidget(status_lbl)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------

    def say(text):
        status_lbl.setText(text)

    def read_recipe(skater):
        return recipe_io.read_recipe(state, skater)

    def write_recipe(skater, old_raw, new_raw, label="edit"):
        recipe_io.write_recipe(state, skater, old_raw, new_raw, label)

    # remembers the layer (normal map / dirt) ids that Make Glossy / Remove Dirty replaced,
    # so Remove Glossy / Restore Dirty can put them back this session
    layer_memory = {}

    def ready():
        """Ready."""
        if not state.is_ready():
            say("Connect and attach first.")
            return False
        return True

    def fill_assets(raw, keep=None):
        """Fill assets."""
        labels = [a.label for a in core.list_assets(raw)]
        asset_dd.blockSignals(True)
        asset_dd.clear()
        asset_dd.addItems(labels + [ALL])
        if keep in labels + [ALL]:
            asset_dd.setCurrentText(keep)
        asset_dd.blockSignals(False)
        show_info(raw)
        update_swap_type(raw)

    def show_info(raw=None):
        """Show info."""
        label = asset_dd.currentText()
        if not label or label == ALL or raw is None:
            info_lbl.setText("Every asset on this skater" if label == ALL else "")
            return
        info = core.find_asset(raw, label)
        info_lbl.setText(core.describe(info) if info else "")

    current_raw = {"raw": None}

    def do_refresh(keep=None, announce=True):
        """Do refresh."""
        if not ready():
            return
        try:
            skater = _skater_num(skater_dd)
            raw = read_recipe(skater)
            current_raw["raw"] = raw
            fill_assets(raw, keep)
            if announce:
                say(f"Skater {skater} ({core.recipe_name(raw)}): {asset_dd.count() - 1} asset(s) loaded.")
        except Exception as e:
            say(str(e))

    def refill_saved(keep=None):
        """Refill saved."""
        names = _saved_names()
        saved_dd.clear()
        saved_dd.addItems(names)
        if keep in names:
            saved_dd.setCurrentText(keep)

    def load_saved(name):
        """Load saved."""
        path = os.path.join(_saved_dir(), name + ".json")
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            raise core.AssetEditError(f"Couldn't read saved asset '{name}': {e}")

    # ---- texture swapper ----------------------------------------------

    def _fill(dd, items, keep=None):
        """Fill."""
        dd.blockSignals(True)
        dd.clear()
        dd.addItems(items)
        if keep in items:
            dd.setCurrentText(keep)
        dd.blockSignals(False)

    def _widen_popup(dd):
        """Make the open list as wide as its longest name; hover tooltips show full names."""
        fm = dd.fontMetrics()
        widest = max((fm.horizontalAdvance(dd.itemText(i)) for i in range(dd.count())), default=0)
        dd.view().setMinimumWidth(max(dd.width(), widest + 40))
        for i in range(dd.count()):
            dd.setItemData(i, dd.itemText(i), Qt.ToolTipRole)

    def _sync_tex_tooltip():
        """Hovering the closed dropdown shows the full selected name."""
        swap_tex_dd.setToolTip(swap_tex_dd.currentText())

    ALL_CH = "All matching channels"

    def asset_channels(raw, label):
        """Channel names of the selected asset (first model), in a sensible order."""
        info = core.find_asset(raw, label) if raw is not None and label and label != ALL else None
        names = [c for c, _t in info.models[0].textures] if info and info.models else []
        return texture_swap.sort_channels(dict.fromkeys(names)) or list(texture_swap.CHANNEL_ORDER)

    def fill_target_channels():
        """Channel-to-replace dropdown: the channels the selected asset has, plus 'all'."""
        raw, label = current_raw["raw"], asset_dd.currentText()
        _fill(swap_chan_dd, asset_channels(raw, label) + [ALL_CH], swap_chan_dd.currentText() or
              texture_swap.DIFFUSE)
        if not swap_chan_dd.currentText():
            swap_chan_dd.setCurrentText(texture_swap.DIFFUSE)

    def fill_source_channels(follow_target=False):
        """Source-channel dropdown: every channel the chosen texture set has. It starts on the
        same channel as the one being replaced (and follows it when that changes, if
        follow_target), otherwise keeps the current pick."""
        category, skater, part = (swap_type_dd.currentText(), swap_skater_dd.currentText(),
                                  swap_tex_dd.currentText())
        names = texture_swap.channels(category, skater, part) if category and skater and part else []
        target = swap_chan_dd.currentText()
        keep = swap_src_dd.currentText()
        if follow_target and target in names:
            keep = target
        elif keep not in names:
            keep = target if target in names else (names[0] if names else None)
        _fill(swap_src_dd, names, keep)
        swap_src_dd.setEnabled(target != ALL_CH)

    def fill_swap_textures():
        """Fill swap textures."""
        category = swap_type_dd.currentText()
        skater = swap_skater_dd.currentText()
        names = [part for part, _chans in texture_swap.parts(category, skater)] if category and skater else []
        words = swap_search.text().lower().split()
        if words:
            names = [n for n in names if all(w in n.lower() for w in words)]
        _fill(swap_tex_dd, names, swap_tex_dd.currentText())
        _widen_popup(swap_tex_dd)
        show_swap_info()

    def fill_swap_skaters():
        """Fill swap skaters."""
        category = swap_type_dd.currentText()
        names = texture_swap.skaters(category) if category else []
        _fill(swap_skater_dd, names, swap_skater_dd.currentText())
        fill_swap_textures()

    def swap_pairs():
        """[(channel of the asset, texture id)] the SWAP button would write right now."""
        category, skater, part = (swap_type_dd.currentText(), swap_skater_dd.currentText(),
                                  swap_tex_dd.currentText())
        if not (category and skater and part):
            return []
        chans = dict(texture_swap.parts(category, skater)).get(part, {})
        target, src = swap_chan_dd.currentText(), swap_src_dd.currentText()
        if target == ALL_CH:
            return [(c, chans[c]) for c in texture_swap.sort_channels(chans)]
        return [(target, chans[src])] if target and src in chans else []

    def show_swap_info(follow_target=False):
        """Show swap info."""
        fill_source_channels(follow_target)
        pairs = swap_pairs()
        if not pairs:
            target = swap_chan_dd.currentText()
            swap_info_lbl.setText(f"That texture has no {target} channel." if swap_tex_dd.currentText() and target
                                  and target != ALL_CH else "")
        elif len(pairs) == 1:
            swap_info_lbl.setText(f"{pairs[0][0]}: 0x{pairs[0][1]}.psg")
        else:
            swap_info_lbl.setText(f"{len(pairs)} channels: " + ", ".join(c for c, _t in pairs))
        update_preview()

    # ---- texture preview (optional) -----------------------------------
    pstate = {"gen": 0, "loader": None, "cur": None, "new": None}

    def _show_pic(label, path, text):
        label.setPixmap(QPixmap.fromImage(
            thumbnail(path or None, QSize(PREVIEW_W, PREVIEW_H), text, alpha_switch.isChecked()).toImage()))

    def render_preview():
        _show_pic(preview_cur, pstate["cur"], "no picture")
        _show_pic(preview_new, pstate["new"], "swap-to")

    def update_preview(_=None):
        """Update preview."""
        on = preview_switch.isChecked()
        for w in (_alpha_row, preview_box, preview_caption):
            w.setVisible(on)
        pstate["gen"] += 1
        if not on:
            return
        raw, label = current_raw["raw"], asset_dd.currentText()
        settings = tp.load_settings()
        if raw is None or not label or label == ALL:
            pstate.update(cur=None, new=None)
            render_preview()
            preview_caption.setText("Pick a single asset to preview its texture.")
            return
        if not tp.supported(raw):
            pstate.update(cur=None, new=None)
            render_preview()
            preview_caption.setText("Preview works for Marquee, Living World, Vehicle and Create-a-Character.")
            return
        pairs = swap_pairs()
        chan = swap_chan_dd.currentText()
        if chan == ALL_CH:
            chan = texture_swap.DIFFUSE
            pairs = [p for p in pairs if p[0] == chan] or pairs[:1]
        item = tp.texture_for_part(raw, label, chan)
        tid = pairs[0][1] if pairs else None
        try:
            target = bytes.fromhex(tid) if tid else None
        except ValueError:
            target = None
        if item is None:
            pstate.update(cur=None, new=None)
            render_preview()
            preview_caption.setText(f"{label} has no {chan or 'diffuse'} texture.")
            return
        note = "set a texture source in TEXTURE UPLOADING > TEXTURE PREVIEW" if (
            tp.is_placeholder(settings["source"]) and not item["custom_url"]) else ""
        preview_caption.setText(f"{chan}  |  Left: now" + (" (custom)" if item["custom_url"] else "")
                                + "  |  Right: swap-to" + (f"\n{note}" if note else ""))
        gen = pstate["gen"]
        loader = _PreviewLoader(gen, settings["source"], item, target, win)

        def got(g, cur, new):
            """Got."""
            if g != pstate["gen"]:
                return
            pstate.update(cur=cur or None, new=new or None)
            render_preview()
        loader.done.connect(got)
        pstate["loader"] = loader
        loader.start()

    def _match_cas_category():
        """Create-a-Character: start on the part category that matches the selected asset."""
        match = texture_swap.skater_for_asset(swap_type_dd.currentText(), asset_dd.currentText())
        if match and swap_skater_dd.currentText() != match:
            swap_skater_dd.blockSignals(True)
            _fill(swap_skater_dd, texture_swap.skaters(swap_type_dd.currentText()), match)
            swap_skater_dd.blockSignals(False)

    def update_swap_type(raw):
        """Filters the top dropdown by the recipe type in memory."""
        category = texture_swap.category_for_recipe(raw) if raw else None
        _fill(swap_type_dd, [category] if category else [])
        fill_target_channels()
        _match_cas_category()
        fill_swap_skaters()
        if category:
            if not texture_swap.skaters(category):
                swap_info_lbl.setText("No texture data found in the data folder.")
        elif raw:
            swap_info_lbl.setText("This recipe type has no texture presets.")
        else:
            swap_info_lbl.setText("Refresh to detect the recipe type.")

    # ------------------------------------------------------------------
    # callbacks
    # ------------------------------------------------------------------

    def on_inject():
        """On inject."""
        if not ready():
            return
        sel = default_picker.selected()
        if sel is None:
            say("No default recipe found - is the 'Default Recipes' folder next to the app?")
            return
        try:
            data = default_picker.read_selected()
        except OSError as e:
            say(f"Couldn't read the recipe: {e}")
            return
        if not data or len(data) > RECIPE_LENGTH:
            say("That recipe file isn't a valid size.")
            return
        skater = _skater_num(default_skater_dd)
        try:
            payload = data + b"\x00" * (RECIPE_LENGTH - len(data))
            try:
                before = bytes(state.ps3.Process.Memory.Get(state.pid, RECIPE_ADDRESSES[skater], RECIPE_LENGTH))
            except Exception:
                before = None
            recipe_io.write_full(state, skater, payload, f"injected {sel[0]}/{sel[1]}", before)
            say(f"Injected {sel[0]}/{sel[1]} into Skater {skater}.")
            if skater == _skater_num(skater_dd):
                do_refresh(announce=False)   # reload the asset list for the new recipe
        except Exception as e:
            say(str(e))

    def on_swap():
        """On swap."""
        if not ready():
            return
        target = asset_dd.currentText()
        if not target or target == ALL:
            say("Pick a single asset in EDITOR to swap its texture (not All).")
            return
        category, skater_name, part = (swap_type_dd.currentText(), swap_skater_dd.currentText(),
                                       swap_tex_dd.currentText())
        pairs = swap_pairs()
        if not pairs:
            say("Pick a type, skater, texture and channel first (the texture has to have that channel).")
            return
        all_mode = swap_chan_dd.currentText() == ALL_CH
        skater = _skater_num(skater_dd)
        try:
            raw = read_recipe(skater)
            if texture_swap.category_for_recipe(raw) != category:
                update_swap_type(raw)
                say("The recipe type changed - pick the texture again.")
                return
            new_raw, done, skipped = raw, [], []
            for chan, tid in pairs:
                try:
                    new_raw, n = core.set_asset_texture(new_raw, target, tid, chan)
                except core.AssetEditError as e:
                    if not all_mode:
                        raise
                    skipped.append(chan)
                    continue
                done.append(chan)
            if not done:
                say(f"{target} has none of that texture's channels." if all_mode else f"{target} has no such channel.")
                return
            if new_raw == raw:
                say(f"{target} already uses that texture.")
                return
            write_recipe(skater, raw, new_raw, f"texture swap on {target}")
            current_raw["raw"] = new_raw
            extra = f" (no {', '.join(skipped)} on the asset)" if skipped else ""
            say(f"Skater {skater}: {target} {', '.join(done)} now use {skater_name} / {part}{extra}.")
            update_preview()
        except Exception as e:
            say(str(e))

    def refresh_undo_button():
        undo_btn.setText(recipe_io.undo_label(state))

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

    def on_apply():
        """On apply."""
        if not ready():
            return
        action = action_dd.currentText()
        target = asset_dd.currentText()
        skater = _skater_num(skater_dd)
        try:
            raw = read_recipe(skater)
            if action == "Add Saved Asset":
                name = saved_dd.currentText()
                if not name:
                    say("Pick a saved asset in ASSET LIST first.")
                    return
                new_raw, msg = core.add_saved_asset(raw, load_saved(name))
                result, keep = f"Skater {skater}: '{name}' - {msg}", target
            elif action == "Remove Asset":
                if not target or target == ALL:
                    say("Pick a single asset to remove (not All).")
                    return
                new_raw = core.remove_asset(raw, target)
                result, keep = f"Skater {skater}: removed {target}.", None
            elif action == "Apply Low Poly":
                new_raw, n = core.apply_low_poly(raw, None if target == ALL else target)
                if n == 0:
                    say("Nothing to change - no low-poly model on that asset.")
                    return
                result, keep = f"Skater {skater}: low poly applied to {n} asset(s).", target
            elif action in ("Make Glossy", "Remove Glossy", "Remove Dirty", "Restore Dirty"):
                if not target:
                    say("Refresh to load this skater's assets first.")
                    return
                labels = None if target == ALL else [target]
                what = "every part" if target == ALL else target
                if action in ("Make Glossy", "Remove Glossy"):
                    gloss = core.gloss_texture_for(raw)
                    if gloss is None:
                        say("TMenu can't tell what kind of recipe this is, so it doesn't know "
                            "which gloss texture to use.")
                        return
                    channel, tag, layer = core.GLOSS_CHANNEL, "gloss", gloss
                else:
                    if not core.dirt_supported(raw):
                        say("Only Create-a-Character and Marquee recipes have a dirt layer to remove.")
                        return
                    channel, tag, layer = core.DIRT_CHANNEL, "dirt", core.dirt_texture_for(raw)
                if action in ("Make Glossy", "Remove Dirty"):
                    new_raw, n, total = core.set_layer(raw, labels, channel, layer, layer_memory, skater, tag)
                    if n == 0:
                        say(f"{what} {'is already glossy' if tag == 'gloss' else 'already has no dirt'}.")
                        return
                    result = (f"Skater {skater}: {what} now {'glossy' if tag == 'gloss' else 'dirt-free'} "
                              f"({n} of {total} texture(s)).")
                else:
                    new_raw, n, unknown = core.restore_layer(raw, labels, channel, layer, layer_memory, skater, tag)
                    if n == 0:
                        say(f"Nothing to restore on {what}: " + (
                            f"{unknown} texture(s) were already set when the recipe was loaded, so their "
                            "originals aren't known (use UNDO or re-inject the recipe)." if unknown else
                            "it isn't " + ("glossy." if tag == "gloss" else "dirt-free.")))
                        return
                    result = f"Skater {skater}: restored {n} texture(s) on {what}." + (
                        f" {unknown} had no remembered original." if unknown else "")
                keep = target
            else:  # Fix Crash
                new_raw, n = core.fix_crash(raw)
                if n == 0:
                    say("Nothing to fix - no asset has a low-poly model.")
                    return
                result, keep = f"Skater {skater}: fix crash removed {n} low-poly model(s).", target
            write_recipe(skater, raw, new_raw, f"{action} ({target})")
            current_raw["raw"] = new_raw
            fill_assets(new_raw, keep)
            say(result)
        except core.AssetEditError as e:
            say(str(e))
        except Exception as e:
            say(str(e))

    def on_save():
        """On save."""
        if not ready():
            return
        target = asset_dd.currentText()
        if not target or target == ALL:
            say("Pick a single asset to save (not All).")
            return
        name = _BAD_NAME_CHARS.sub("", name_box.text()).strip()
        if not name:
            say("Enter a name for the asset first.")
            return
        try:
            raw = read_recipe(_skater_num(skater_dd))
            data = core.export_saved_asset(raw, target)
            with open(os.path.join(_saved_dir(), name + ".json"), "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            refill_saved(keep=name)
            say(f"Saved {target} as '{name}'.")
        except Exception as e:
            say(str(e))

    def on_delete():
        """On delete."""
        name = saved_dd.currentText()
        if not name:
            say("No saved asset selected.")
            return
        try:
            os.remove(os.path.join(_saved_dir(), name + ".json"))
            refill_saved()
            say(f"Deleted saved asset '{name}'.")
        except OSError as e:
            say(str(e))

    def parse_rgb():
        """Parse rgb."""
        try:
            return tuple(float(boxes[c].text().strip()) for c in ("RED", "GREEN", "BLUE"))
        except ValueError:
            return None

    def on_get():
        """On get."""
        if not ready():
            return
        target = asset_dd.currentText()
        if not target or target == ALL:
            say("Pick a single asset to read its color.")
            return
        try:
            rgb = core.get_asset_rgb(read_recipe(_skater_num(skater_dd)), target)
            if rgb is None:
                say(f"{target} has no color set.")
                return
            for c, v in zip(("RED", "GREEN", "BLUE"), rgb):
                boxes[c].setText(f"{v:.4f}")
            say(f"Read {target}'s color.")
        except Exception as e:
            say(str(e))

    def on_set():
        """On set."""
        if not ready():
            return
        rgb = parse_rgb()
        if rgb is None:
            say("Enter numbers in all three color boxes.")
            return
        target = asset_dd.currentText()
        if not target:
            say("Refresh to load this skater's assets first.")
            return
        skater = _skater_num(skater_dd)
        try:
            raw = read_recipe(skater)
            labels = [a.label for a in core.list_assets(raw)] if target == ALL else [target]
            new_raw = core.set_asset_rgb(raw, labels, rgb)
            write_recipe(skater, raw, new_raw, f"color on {target}")
            current_raw["raw"] = new_raw
            fill_assets(new_raw, target)
            say(f"Color set on {len(labels)} asset(s).")
        except Exception as e:
            say(str(e))

    def on_pick():
        """On pick."""
        current = parse_rgb() or (0.0, 0.0, 0.0)

        def apply_rgb(r, g, b):
            for c, v in zip(("RED", "GREEN", "BLUE"), (r, g, b)):
                boxes[c].setText(f"{v:.4f}")

        open_color_picker(win, current, apply_rgb, title="Asset Color Picker")

    def on_asset_changed(_text=None):
        """On asset changed."""
        show_info(current_raw["raw"])
        fill_target_channels()
        _match_cas_category()
        fill_swap_skaters()

    refresh_btn.clicked.connect(lambda: do_refresh())
    apply_btn.clicked.connect(on_apply)
    undo_btn.clicked.connect(on_undo)
    recipe_io.undo_stack(state).listeners.append(refresh_undo_button)
    refresh_undo_button()
    swap_btn.clicked.connect(on_swap)
    preview_switch.toggled_on.connect(update_preview)
    alpha_switch.toggled_on.connect(lambda _on: render_preview())
    swap_type_dd.currentTextChanged.connect(lambda _t: fill_swap_skaters())
    swap_skater_dd.currentTextChanged.connect(lambda _t: fill_swap_textures())
    swap_tex_dd.currentTextChanged.connect(lambda _t: show_swap_info())
    swap_tex_dd.currentTextChanged.connect(lambda _t: _sync_tex_tooltip())
    swap_search.textChanged.connect(lambda _t: fill_swap_textures())
    swap_chan_dd.currentTextChanged.connect(lambda _t: show_swap_info(follow_target=True))
    swap_src_dd.currentTextChanged.connect(lambda _t: show_swap_info())
    inject_btn.clicked.connect(on_inject)
    save_btn.clicked.connect(on_save)
    delete_btn.clicked.connect(on_delete)
    get_btn.clicked.connect(on_get)
    set_btn.clicked.connect(on_set)
    pick_btn.clicked.connect(on_pick)
    asset_dd.currentTextChanged.connect(on_asset_changed)
    skater_dd.currentTextChanged.connect(lambda _t: do_refresh(announce=False) if state.is_ready() else None)

    refill_saved()
    update_swap_type(None)

    # re-list saved assets whenever the tab is shown, in case files were added by hand
    orig_show = tab.showEvent

    def show_event(ev):
        refill_saved(keep=saved_dd.currentText())
        default_picker.rescan()
        orig_show(ev)

    tab.showEvent = show_event

    return {"refresh": do_refresh}
