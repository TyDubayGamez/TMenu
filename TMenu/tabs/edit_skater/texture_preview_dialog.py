"""texture_preview_dialog.py
The TEXTURE PREVIEW popout of the TEXTURE UPLOADING subtab: a picture of each part's diffuse texture (or every channel), with a swapped (custom) texture shown instead of the original. Optional - nothing is fetched until you press LOAD."""

from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QVBoxLayout

from ui.TsUI_qt import MetroButton, MetroDropdown, MetroForm, MetroLabel, MetroTextBox
from tabs.edit_skater import texture_preview as tp
from tabs.edit_skater.texture_library_dialog import thumbnail

DIALOG_SIZE = (900, 600)
MIN_SIZE = (760, 480)
THUMB = 128
VIEWS = ["Diffuse only", "All channels"]


class _Loader(QThread):
    """Fetches the pictures one by one so the window stays responsive."""
    got = Signal(int, str, str)      # row, png path ("" if none), "custom" | "original"
    finished_all = Signal()

    def __init__(self, source, items, parent=None):
        super().__init__(parent)
        self._source, self._items = source, items
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        """Run."""
        for i, item in enumerate(self._items):
            if self._stop:
                break
            path, kind = tp.resolve(self._source, item)
            self.got.emit(i, path or "", kind)
        self.finished_all.emit()


class TexturePreviewDialog(MetroForm):

    """Texturepreviewdialog."""
    def __init__(self, parent, get_raw, on_closed=None):
        super().__init__("Texture Preview", heading="Texture Preview", size=DIALOG_SIZE,
                         style=getattr(parent, "metro_style", None),
                         theme=getattr(parent, "theme", None),
                         resizable=True, min_size=MIN_SIZE, maximizable=False, parent=parent)
        self._get_raw = get_raw
        self._on_closed = on_closed
        self._items = []
        self._loader = None
        theme = self.theme
        settings = tp.load_settings()

        root = QVBoxLayout(self.body)
        root.setContentsMargins(16, 4, 16, 12)
        root.setSpacing(10)

        src = QHBoxLayout()
        src.setSpacing(8)
        self.source_box = MetroTextBox(self.body, width=520, height=28)
        self.source_box.setPlaceholderText("Texture source - a folder, or a link to a folder of .png textures")
        self.source_box.setText(settings["source"])
        self.save_btn = MetroButton(self.body, text="SAVE", width=90, height=28)
        src.addWidget(self.source_box, 1)
        src.addWidget(self.save_btn)
        root.addLayout(src)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.view_dd = MetroDropdown(self.body, items=VIEWS, width=150)
        self.view_dd.setCurrentIndex(1 if settings["all_channels"] else 0)
        self.load_btn = MetroButton(self.body, text="LOAD", width=110, height=28)
        self.clear_btn = MetroButton(self.body, text="CLEAR CACHE", width=130, height=28)
        for w in (self.view_dd, self.load_btn, self.clear_btn):
            bar.addWidget(w)
        bar.addStretch(1)
        root.addLayout(bar)

        self.grid = QListWidget(self.body)
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWrapping(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setGridSize(QSize(THUMB + 28, THUMB + 64))
        self.grid.setSpacing(4)
        self.grid.setWordWrap(True)
        self.grid.setTextElideMode(Qt.ElideNone)
        self.grid.setStyleSheet(f"""
            QListWidget {{ background-color: {theme['field']}; color: {theme['text']};
                           border: 1px solid {theme['border']}; outline: none; }}
            QListWidget::item {{ border: 1px solid transparent; padding: 4px; }}
            QListWidget::item:selected {{ background-color: {self.metro_style['accent']};
                                          color: {theme['bg']}; }}
        """)
        root.addWidget(self.grid, 1)

        self.status = MetroLabel(self.body, text="")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.save_btn.clicked.connect(self.on_save)
        self.load_btn.clicked.connect(self.load)
        self.clear_btn.clicked.connect(self.on_clear)
        self.view_dd.currentIndexChanged.connect(lambda _i: self.on_save(quiet=True))

        if tp.is_placeholder(settings["source"]):
            self.status.setText("Put your texture source in the box above and press SAVE, then LOAD. "
                                "(The box starts with a placeholder link.)")
        else:
            self.status.setText("Press LOAD to show this skater's textures.")

    # ------------------------------------------------------------------
    def all_channels(self):
        return self.view_dd.currentIndex() == 1

    def on_save(self, quiet=False):
        tp.save_settings(self.source_box.text(), self.all_channels())
        if not quiet:
            self.status.setText("Texture source saved.")

    def on_clear(self):
        tp.clear_cache()
        self.status.setText("Cache cleared - pictures will be fetched again.")

    def load(self):
        """Load."""
        self.on_save(quiet=True)
        source = self.source_box.text().strip()
        try:
            raw = self._get_raw()
        except Exception as e:
            self.status.setText(str(e))
            return
        if raw is None:
            self.status.setText("Refresh the skater's parts first (REFRESH PARTS).")
            return
        if not tp.supported(raw):
            self.status.setText("Preview works for Marquee, Living World, Vehicle and "
                                "Create-a-Character recipes only.")
            return
        try:
            self._items = tp.part_textures(raw, self.all_channels())
        except Exception as e:
            self.status.setText(f"Couldn't read the recipe: {e}")
            return
        if self._loader is not None:
            self._loader.stop()
        self.grid.clear()
        for it in self._items:
            tag = " (custom)" if it["custom_url"] else ""
            label = f"{it['part']}\n{it['channel']}{tag}"
            item = QListWidgetItem(QIcon(thumbnail(None, QSize(THUMB, THUMB), "loading...", False)), label)
            item.setToolTip(("Custom: " + it["custom_url"]) if it["custom_url"]
                            else "0x" + it["id"].hex().upper())
            self.grid.addItem(item)
        if not self._items:
            self.status.setText("This skater has no parts with that channel.")
            return
        if not any(it["custom_url"] for it in self._items) and tp.is_placeholder(source):
            self.status.setText("No texture source set - only swapped (custom) textures can be shown.")
        else:
            self.status.setText(f"Loading {len(self._items)} texture(s)...")
        self._loader = _Loader(source, list(self._items), self)
        self._loader.got.connect(self._on_got)
        self._loader.finished_all.connect(self._on_done)
        self._loader.start()

    def _on_got(self, row, path, kind):
        """On got."""
        item = self.grid.item(row)
        if item is None:
            return
        label = "not found" if not path else ""
        item.setIcon(QIcon(thumbnail(path or None, QSize(THUMB, THUMB), label or "", False)))
        self._items[row]["found"] = bool(path)

    def _on_done(self):
        """On done."""
        found = sum(1 for it in self._items if it.get("found"))
        custom = sum(1 for it in self._items if it["custom_url"])
        self.status.setText(f"{found} of {len(self._items)} texture(s) shown"
                            + (f" ({custom} swapped for a custom texture)." if custom else "."))

    def closeEvent(self, event):
        """Closeevent."""
        if self._loader is not None:
            self._loader.stop()
            self._loader.wait(2000)
        if self._on_closed:
            self._on_closed()
        super().closeEvent(event)
