"""
Archive panel – shows saved runs, lets the user save / load / delete / rename.
"""

from typing import Optional

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QLabel, QInputDialog, QMessageBox, QFrame,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont

from src.archive.manager import ArchiveManager


class ArchivePanel(QWidget):
    """
    Signals
    -------
    save_requested(name: str)    – user clicked Save; caller should call manager.save()
    load_requested(entry_id: str) – user selected an entry to load
    """

    save_requested = Signal(str)   # name entered by user
    load_requested = Signal(str)   # entry_id

    def __init__(self, manager: ArchiveManager):
        super().__init__()
        self._mgr = manager

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # ── List ───────────────────────────────────────────────────────
        self._list = QListWidget()
        self._list.setAlternatingRowColors(True)
        self._list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(self._on_load)
        layout.addWidget(self._list, stretch=1)

        # ── Detail label ───────────────────────────────────────────────
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(sep)

        self._detail = QLabel("Select a run to see details.")
        self._detail.setWordWrap(True)
        self._detail.setFont(QFont("Segoe UI", 8))
        self._detail.setStyleSheet("color: #888; padding: 2px 0;")
        layout.addWidget(self._detail)

        # ── Buttons ────────────────────────────────────────────────────
        btn_save   = QPushButton("💾  Save Current Run")
        btn_load   = QPushButton("📂  Load Selected")
        btn_rename = QPushButton("✏  Rename")
        btn_delete = QPushButton("🗑  Delete")

        for btn in [btn_save, btn_load, btn_rename, btn_delete]:
            btn.setFixedHeight(28)

        btn_save.setObjectName("primaryBtn")
        btn_load.setObjectName("secondaryBtn")
        btn_rename.setObjectName("secondaryBtn")
        btn_delete.setObjectName("secondaryBtn")

        self._save_btn   = btn_save
        self._load_btn   = btn_load
        self._rename_btn = btn_rename
        self._delete_btn = btn_delete

        self._save_btn.setEnabled(False)   # enabled after a run completes

        btn_save.clicked.connect(self._on_save)
        btn_load.clicked.connect(self._on_load)
        btn_rename.clicked.connect(self._on_rename)
        btn_delete.clicked.connect(self._on_delete)

        row1 = QHBoxLayout()
        row1.addWidget(btn_save)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(btn_load)
        row2.addWidget(btn_rename)
        row2.addWidget(btn_delete)
        layout.addLayout(row2)

        self.refresh()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_save_enabled(self, enabled: bool):
        """Call with True after a propagation run completes."""
        self._save_btn.setEnabled(enabled)

    def refresh(self):
        """Re-read the archive directory and rebuild the list."""
        current_id = self._current_entry_id()
        self._list.clear()
        for entry in self._mgr.list_entries():
            dur_h  = entry.get("duration_sec", 0) / 3600.0
            n      = entry.get("n_steps", 0)
            ts_raw = entry.get("timestamp", "")
            ts_fmt = (
                f"{ts_raw[:4]}-{ts_raw[4:6]}-{ts_raw[6:8]} "
                f"{ts_raw[9:11]}:{ts_raw[11:13]}:{ts_raw[13:15]}"
                if len(ts_raw) >= 15 else ts_raw
            )
            label = (
                f"{entry.get('name', entry['id'])}   "
                f"[{entry.get('spacecraft_name', '')}  {entry.get('epoch', '')}]   "
                f"{dur_h:.1f} h  ·  {n} pts  ·  {ts_fmt}"
            )
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, entry["id"])
            item.setData(Qt.ItemDataRole.UserRole + 1, entry)
            self._list.addItem(item)
            if entry["id"] == current_id:
                self._list.setCurrentItem(item)

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_selection_changed(self, current: Optional[QListWidgetItem], _prev):
        if current is None:
            self._detail.setText("Select a run to see details.")
            return
        entry = current.data(Qt.ItemDataRole.UserRole + 1)
        sc    = entry.get("spacecraft_name", "")
        epoch = entry.get("epoch", "")
        dur   = entry.get("duration_sec", 0) / 3600.0
        n     = entry.get("n_steps", 0)
        n_ev  = len(entry.get("events", []))
        n_ac  = len(entry.get("access_windows", []))
        self._detail.setText(
            f"<b>{entry.get('name', '')}</b><br>"
            f"S/C: {sc}  |  Epoch: {epoch}<br>"
            f"Duration: {dur:.2f} h  |  {n} steps<br>"
            f"Events: {n_ev}  |  Access windows: {n_ac}"
        )

    def _on_save(self):
        name, ok = QInputDialog.getText(
            self, "Save Archive", "Run name (leave blank for timestamp):"
        )
        if ok:
            self.save_requested.emit(name.strip())

    def _on_load(self, *_):
        item = self._list.currentItem()
        if item is None:
            return
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        self.load_requested.emit(entry_id)

    def _on_rename(self):
        item = self._list.currentItem()
        if item is None:
            return
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        old_name = item.data(Qt.ItemDataRole.UserRole + 1).get("name", "")
        new_name, ok = QInputDialog.getText(
            self, "Rename Run", "New name:", text=old_name
        )
        if ok and new_name.strip():
            self._mgr.rename(entry_id, new_name.strip())
            self.refresh()

    def _on_delete(self):
        item = self._list.currentItem()
        if item is None:
            return
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        name = item.data(Qt.ItemDataRole.UserRole + 1).get("name", entry_id)
        reply = QMessageBox.question(
            self, "Delete Archive",
            f"Delete  \"{name}\"?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._mgr.delete(entry_id)
            self._detail.setText("Select a run to see details.")
            self.refresh()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _current_entry_id(self) -> Optional[str]:
        item = self._list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None
