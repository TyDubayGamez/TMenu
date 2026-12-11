"""texture_library_dialog.py
The MY TEXTURES popout of the TEXTURE UPLOADING subtab: every texture that has been through the uploader (kept in <app folder>/uploaded textures/ and listed in uploaded_textures.json - see texture_upload.py), shown as thumbnails you can filter."""

import os
from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout, QWidget,
)

from ui.TsUI_qt import (
    MetroButton, MetroDropdown, MetroForm, MetroLabel, MetroTextBox,
)
from tabs.edit_skater import texture_upload as tu

DIALOG_SIZE = (960, 620)
MIN_SIZE = (820, 520)
DETAIL_W = 270
THUMB = 120

ALL = "All"
RES_FILTERS = [("All resolutions", None),
               (tu.RES_LABELS[tu.RES_LOW], tu.RES_LOW),
               (tu.RES_LABELS[tu.RES_HIGH], tu.RES_HIGH)]
DATE_FILTERS = [("Any date", None), ("Today", 1), ("Last 7 days", 7), ("Last 30 days", 30),
                ("Last year", 365)]
# The category dropdown. The categories themselves (Extracted / cfss / Uploaded) live in
# texture_upload.py (CATEGORIES, entry_category) so the uploader and this window agree.
ALL_CATEGORIES = "All categories"
SORTS = ["Newest first", "Oldest first", "Name A-Z"]
OPACITY_VIEWS = ["Alpha: Original", "Alpha: 255"]     # preview alpha: as saved, or forced fully opaque (255)


def opacity_lines(entry):
    """The two opacity lines of a texture's details. Opacity = what was chosen when it was
    made ("original"; a ready-made PSG/RX2 has none). Average alpha = measured across the
    whole image. Each is written as a percent and as a value out of 255."""
    def show(frac):
        return f"{round(frac * 100)}% ({int(frac * 255 + 0.5)} / 255)"
    chosen = entry.get("opacity")
    first = (f"Opacity: {show(float(chosen))} (original)" if chosen is not None
             else "Opacity: not set (came from a PSG / RX2 file)")
    avg = tu.entry_avg_alpha(entry)
    second = "Average alpha across image: " + (show(avg / 255.0) if avg is not None else "-")
    return [first, second]


def entry_time(entry):
    """When a texture was made (falls back to its upload time for older entries)."""
    for key in ("created", "uploaded"):
        try:
            return datetime.fromisoformat(entry[key])
        except (KeyError, TypeError, ValueError):
            continue
    return datetime.min


def categories_of(entries):
    """The categories to offer: Extracted, cfss and Uploaded (always), then any other the saved textures are filed under."""
    extra = {tu.entry_category(e) for e in entries} - set(tu.CATEGORIES)
    return list(tu.CATEGORIES) + sorted(extra, key=str.lower)


def filter_entries(entries, text="", res=None, days=None, sort="Newest first", now=None, category=ALL_CATEGORIES):
    """The entries that pass the filters, in the chosen order. Pure function (no Qt)."""
    now = now or datetime.now()
    text = text.strip().lower()
    out = []
    for e in entries:
        if text and text not in str(e.get("name", "")).lower() and text not in str(e.get("file", "")).lower():
            continue
        if res and tu.entry_res(e) != res:
            continue
        if category and category != ALL_CATEGORIES and tu.entry_category(e) != category:
            continue
        if days:
            when = entry_time(e)
            cutoff = (now.replace(hour=0, minute=0, second=0, microsecond=0)
                      if days == 1 else now - timedelta(days=days))
            if when < cutoff:
                continue
        out.append(e)
    if sort == "Name A-Z":
        out.sort(key=lambda e: str(e.get("name", "")).lower())
    else:
        out.sort(key=entry_time, reverse=(sort != "Oldest first"))
    return out


def _checker(size, cell=8):
    """Checkerboard pixmap so transparent parts of a texture are visible."""
    pm = QPixmap(size)
    pm.fill(QColor("#2b2b2b"))
    p = QPainter(pm)
    light = QColor("#3a3a3a")
    for y in range(0, size.height(), cell):
        for x in range(0, size.width(), cell):
            if (x // cell + y // cell) % 2:
                p.fillRect(x, y, cell, cell, light)
    p.end()
    return pm


def thumbnail(path, size, label="PSG", opaque=False):
    """A pixmap of `size`: the preview scaled to fit over a checkerboard, or a plain tile
    with `label` when there is no preview. opaque=True drops the alpha channel first, so
    every pixel is shown at alpha 255."""
    canvas = _checker(size)
    p = QPainter(canvas)
    src = QPixmap(path) if path else QPixmap()
    if opaque and not src.isNull():
        src = QPixmap.fromImage(src.toImage().convertToFormat(QImage.Format_RGB32))
    if src.isNull():
        p.setPen(QColor("#888888"))
        p.drawText(canvas.rect(), Qt.AlignCenter, label)
    else:
        src = src.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((size.width() - src.width()) // 2, (size.height() - src.height()) // 2, src)
    p.end()
    return canvas


def _pretty_time(dt):
    return "-" if dt == datetime.min else dt.strftime("%b %d, %Y  %I:%M %p")


class TextureLibraryDialog(MetroForm):

    """Texturelibrarydialog."""
    def __init__(self, parent, use_link, on_closed=None, start_category=None):
        super().__init__("My Textures", heading="My Textures", size=DIALOG_SIZE,
                         style=getattr(parent, "metro_style", None),
                         theme=getattr(parent, "theme", None),
                         resizable=True, min_size=MIN_SIZE, maximizable=False, parent=parent)
        self._use_link = use_link
        self._on_closed = on_closed
        self._entries = []
        self._current = None
        self._delete_armed = False
        self._start_category = start_category
        theme = self.theme

        root = QVBoxLayout(self.body)
        root.setContentsMargins(16, 4, 16, 12)
        root.setSpacing(10)

        # -- filters ------------------------------------------------------
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = MetroTextBox(self.body, width=160, height=28)
        self.search.setPlaceholderText("Search name")
        self.res_dd = MetroDropdown(self.body, items=[t for t, _ in RES_FILTERS], width=160)
        self.date_dd = MetroDropdown(self.body, items=[t for t, _ in DATE_FILTERS], width=120)
        self.sort_dd = MetroDropdown(self.body, items=SORTS, width=120)
        self.category_dd = MetroDropdown(self.body, items=[ALL_CATEGORIES], width=140)
        self.opacity_dd = MetroDropdown(self.body, items=OPACITY_VIEWS, width=140)
        for w in (self.search, self.res_dd, self.date_dd, self.category_dd,
                  self.sort_dd, self.opacity_dd):
            bar.addWidget(w)
        bar.addStretch(1)
        root.addLayout(bar)

        # -- grid + details -------------------------------------------------
        mid = QHBoxLayout()
        mid.setSpacing(12)
        root.addLayout(mid, 1)

        self.grid = QListWidget(self.body)
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWrapping(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 24, THUMB + 56))
        self.grid.setSpacing(4)
        self.grid.setWordWrap(True)
        self.grid.setTextElideMode(Qt.ElideNone)
        self.grid.setStyleSheet(f"""
            QListWidget {{ background-color: {theme['field']}; color: {theme['text']};
                           border: 1px solid {theme['border']}; outline: none; }}
            QListWidget::item {{ border: 1px solid transparent; padding: 4px; }}
            QListWidget::item:selected {{ background-color: {self.metro_style['accent']};
                                          color: {theme['bg']}; }}
            QListWidget::item:hover:!selected {{ border: 1px solid {theme['border_strong']}; }}
        """)
        mid.addWidget(self.grid, 1)

        side = QWidget(self.body)
        side.setFixedWidth(DETAIL_W)
        side.setStyleSheet("background: transparent;")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        mid.addWidget(side)

        self.preview = MetroLabel(side, text="")
        self.preview.setFixedSize(DETAIL_W, DETAIL_W * 3 // 4)
        self.preview.setAlignment(Qt.AlignCenter)
        sl.addWidget(self.preview)

        self.info = MetroLabel(side, text="")
        self.info.setWordWrap(True)
        self.info.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setStyleSheet(self.info.styleSheet() + " font-size: 9pt;")
        sl.addWidget(self.info, 1)

        self.use_btn = MetroButton(side, text="USE LINK", width=DETAIL_W, height=30)
        self.copy_btn = MetroButton(side, text="COPY LINK", width=DETAIL_W, height=30)
        self.delete_btn = MetroButton(side, text="DELETE", width=DETAIL_W, height=30)
        for b in (self.use_btn, self.copy_btn, self.delete_btn):
            sl.addWidget(b)

        # -- footer ---------------------------------------------------------
        self.count_lbl = MetroLabel(self.body, text="")
        self.status_lbl = MetroLabel(self.body, text="")
        self.status_lbl.setWordWrap(True)
        foot = QHBoxLayout()
        foot.addWidget(self.count_lbl)
        foot.addStretch(1)
        foot.addWidget(self.status_lbl)
        root.addLayout(foot)

        # -- wiring ---------------------------------------------------------
        self.search.textChanged.connect(lambda _t: self.refresh_list())
        for dd in (self.res_dd, self.date_dd, self.category_dd, self.sort_dd):
            dd.currentIndexChanged.connect(lambda _i: self.refresh_list())
        self.opacity_dd.currentIndexChanged.connect(lambda _i: self.refresh_list())
        self.grid.currentItemChanged.connect(lambda cur, _prev: self._select(cur))
        self.use_btn.clicked.connect(self._on_use)
        self.copy_btn.clicked.connect(self._on_copy)
        self.delete_btn.clicked.connect(self._on_delete)

        self.reload()

    def _opaque(self):
        return self.opacity_dd.currentIndex() == 1

    # -- data ---------------------------------------------------------------
    def reload(self):
        """Re-read the saved list from disk (also after the uploader adds one)."""
        # only textures that really got a link (a failed upload is removed by the uploader;
        # this also hides any left over from earlier builds)
        self._entries = [e for e in tu.load_uploads() if e.get("link")]
        self._fill_categories()
        self.refresh_list()

    def _fill_categories(self):
        """List the categories that exist, keeping the one that is picked (the first time,
        the one the dialog was opened on)."""
        keep = self._start_category or self.category_dd.currentText()
        self._start_category = None
        names = [ALL_CATEGORIES] + categories_of(self._entries)
        self.category_dd.blockSignals(True)
        self.category_dd.clear()
        self.category_dd.addItems(names)
        self.category_dd.setCurrentText(keep if keep in names else ALL_CATEGORIES)
        self.category_dd.blockSignals(False)

    def _filters(self):
        """Filters."""
        return dict(text=self.search.text(),
                    res=RES_FILTERS[self.res_dd.currentIndex()][1],
                    days=DATE_FILTERS[self.date_dd.currentIndex()][1],
                    sort=self.sort_dd.currentText(),
                    category=self.category_dd.currentText() or ALL_CATEGORIES)

    def refresh_list(self):
        """Refresh list."""
        keep = self._current
        shown = filter_entries(self._entries, **self._filters())
        self.grid.blockSignals(True)
        self.grid.clear()
        select_row = -1
        for row, e in enumerate(shown):
            _psg, preview = tu.entry_files(e)
            item = QListWidgetItem(QIcon(thumbnail(preview, QSize(THUMB, THUMB), opaque=self._opaque())),
                                   e.get("name") or "texture")
            item.setData(Qt.UserRole, e)
            item.setToolTip(str(e.get("file", "")))
            self.grid.addItem(item)
            if keep is not None and tu._same(e, keep):
                select_row = row
        self.grid.blockSignals(False)
        total = len(self._entries)
        self.count_lbl.setText(f"{len(shown)} of {total} texture{'s' if total != 1 else ''}"
                               + (f"   -   saved in {tu.library_dir()}" if total else ""))
        if select_row >= 0:
            self.grid.setCurrentRow(select_row)
        elif shown:
            self.grid.setCurrentRow(0)
        else:
            self._select(None)

    # -- selection ------------------------------------------------------------
    def _select(self, item):
        """Select."""
        self._delete_armed = False
        self.delete_btn.setText("DELETE")
        e = item.data(Qt.UserRole) if item is not None else None
        self._current = e
        has = e is not None
        self.use_btn.setEnabled(has)
        self.copy_btn.setEnabled(has)
        self.delete_btn.setEnabled(has)
        if not has:
            self.preview.setPixmap(QPixmap())
            self.preview.setText("No textures" if not self._entries else "Nothing matches the filters")
            self.info.setText("")
            return
        _psg, preview = tu.entry_files(e)
        self.preview.setPixmap(thumbnail(preview, self.preview.size(), opaque=self._opaque()))
        self._show_details()

    def _show_details(self):
        """Show details."""
        e = self._current
        if e is None:
            return
        lines = [f"<b>{_esc(e.get('name', 'texture'))}</b>",
                 f"File: {_esc(e.get('file', '-'))}",
                 f"Resolution: {_esc(e.get('resolution', '-'))}"]
        lines.append(f"Category: {_esc(tu.entry_category(e))}")
        if e.get("cfss") and e.get("cfss") != e.get("name"):
            lines.append(f"From CFSS: {_esc(e['cfss'])}")
        if e.get("fit") in tu.FIT_LABELS:
            lines.append(f"Fit: {_esc(tu.FIT_LABELS[e['fit']])}")
        lines += [_esc(t) for t in opacity_lines(e)]
        lines.append(f"Made: {_pretty_time(entry_time(e))}")
        lines.append(f"Link: {_esc(e.get('link', ''))}")
        self.info.setText("<br>".join(lines))

    # -- buttons ----------------------------------------------------------------
    def say(self, text):
        self.status_lbl.setText(text)

    def _on_use(self):
        if self._current and self._current.get("link"):
            self._use_link(self._current)
            self.say("Link put in the Texture link box.")

    def _on_copy(self):
        if self._current and self._current.get("link"):
            QApplication.clipboard().setText(self._current["link"])
            self.say("Link copied.")

    def _on_delete(self):
        """On delete."""
        if not self._current:
            return
        if not self._delete_armed:
            self._delete_armed = True
            self.delete_btn.setText("CLICK AGAIN TO DELETE")
            return
        name = self._current.get("name", "texture")
        ok = tu.delete_texture(self._current)
        self._current = None
        self.say(f"Deleted {name}." if ok else "Couldn't update the list file.")
        self.reload()

    def closeEvent(self, event):
        super().closeEvent(event)
        if self._on_closed:
            self._on_closed()


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
