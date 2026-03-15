"""
Main application window.

Wires the InputPanel → worker thread → DisplayPanel data flow.
"""

import copy
import logging
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QSplitter,
    QProgressBar, QStatusBar, QMessageBox, QApplication,
)
from PySide6.QtCore import Qt, QThread, Signal, QObject, Slot
from PySide6.QtGui import QCloseEvent

from .widgets.input_panel import InputPanel
from .widgets.display_panel import DisplayPanel
from .theme_manager import ThemeManager

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Worker thread
# ---------------------------------------------------------------------------

class PropagationWorker(QObject):
    """
    Runs the GMAT propagation + analysis pipeline in a background thread.
    """
    progress    = Signal(float, str)    # (percent, message)
    finished    = Signal(object)        # pd.DataFrame or None
    error       = Signal(str)           # error message
    stopped     = Signal()

    def __init__(self, config: dict):
        super().__init__()
        self._config = config
        self._stop_flag = False

    def stop(self):
        self._stop_flag = True

    @Slot()
    def run(self):
        try:
            self._do_run()
        except Exception as exc:
            log.exception("Propagation failed")
            self.error.emit(f"{type(exc).__name__}: {exc}\n\n{traceback.format_exc()}")

    def _do_run(self):
        from src.orbit_engine.propagator import OrbitPropagator

        def cb(pct, msg):
            if self._stop_flag:
                raise InterruptedError("Propagation stopped by user.")
            self.progress.emit(pct, msg)

        prop = OrbitPropagator(self._config)
        df = prop.run(progress_callback=cb)

        if self._stop_flag:
            self.stopped.emit()
            return

        self.finished.emit(df)


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    """Orbit Analyzer main window."""

    def __init__(self, config: dict):
        super().__init__()
        self._config = copy.deepcopy(config)
        self._theme_mgr = ThemeManager(
            config.get("visualization", {}).get("theme", {})
        )
        self._df: Optional[pd.DataFrame] = None
        self._thread: Optional[QThread] = None
        self._worker: Optional[PropagationWorker] = None

        # Last analysis results (kept for archive save)
        self._last_events: List[Dict[str, Any]] = []
        self._last_access_windows: List[Dict[str, Any]] = []
        self._last_eclipse_stats: Dict[str, Any] = {}

        # Archive manager
        from src.archive.manager import ArchiveManager
        archive_dir = Path(__file__).parent.parent / "archives"
        self._archive_mgr = ArchiveManager(str(archive_dir))

        self._setup_ui()
        self._apply_theme()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _setup_ui(self):
        self.setWindowTitle("Orbit Analyzer  –  GMAT Python API")
        self.setMinimumSize(1200, 750)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Splitter
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: input panel
        self.input_panel = InputPanel(self._config, self._archive_mgr)
        self.input_panel.setMinimumWidth(300)
        self.input_panel.setMaximumWidth(420)
        self.input_panel.run_requested.connect(self._on_run)
        self.input_panel.stop_requested.connect(self._on_stop)
        self.input_panel.theme_changed.connect(self._on_theme_changed)
        self.input_panel.archive_save_requested.connect(self._on_archive_save)
        self.input_panel.archive_load_requested.connect(self._on_archive_load)
        self.input_panel.export_csv_requested.connect(self._on_export_csv)
        self.input_panel.export_oem_requested.connect(self._on_export_oem)
        splitter.addWidget(self.input_panel)

        # Right: display panel
        self.display_panel = DisplayPanel()
        splitter.addWidget(self.display_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([360, 900])

        main_layout.addWidget(splitter)

        # Status bar + progress bar
        status_bar = QStatusBar()
        self.setStatusBar(status_bar)
        self._status_label_widget = None

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setFixedWidth(220)
        self._progress.setVisible(False)
        status_bar.addPermanentWidget(self._progress)
        status_bar.showMessage("Ready")

    # ------------------------------------------------------------------
    # Theme
    # ------------------------------------------------------------------

    def _apply_theme(self):
        QApplication.instance().setStyleSheet(self._theme_mgr.global_stylesheet())

    @Slot(dict)
    def _on_theme_changed(self, theme: dict):
        self._theme_mgr.update(theme)
        self._apply_theme()
        # Re-render plots if data is available
        if self._df is not None:
            theme = self._theme_mgr.as_dict()
            self._draw_plots(
                self._df,
                self._last_events,
                self._last_access_windows,
                self._last_eclipse_stats,
                self._config,
                theme,
            )

    # ------------------------------------------------------------------
    # Run / Stop
    # ------------------------------------------------------------------

    @Slot(dict)
    def _on_run(self, config: dict):
        if self._thread and self._thread.isRunning():
            log.warning("_on_run: run already in progress – ignoring request")
            return

        sc  = config.get("spacecraft", {})
        prp = config.get("propagator", {})
        log.info(
            "_on_run: spacecraft=%s  epoch=%s  sma=%.1f km  ecc=%.5f  "
            "inc=%.2f°  duration=%.0f s  step=%.0f s",
            sc.get("name"), sc.get("epoch"),
            sc.get("sma", 0), sc.get("ecc", 0), sc.get("inc", 0),
            prp.get("duration", 0), prp.get("step_size", 0),
        )
        log.debug("_on_run: full config = %s", config)

        self._config = config
        self.input_panel.set_running(True)
        self.statusBar().showMessage("Running propagation …")
        self._progress.setValue(0)
        self._progress.setVisible(True)

        self._worker = PropagationWorker(config)
        self._thread = QThread()          # no parent – Python owns lifetime
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.error.connect(self._on_error)
        self._worker.stopped.connect(self._on_stopped)
        # Clean up C++ objects via Qt's event loop once the thread finishes
        self._thread.finished.connect(self._thread.deleteLater)

        log.debug("_on_run: starting QThread")
        self._thread.start()

    @Slot()
    def _on_stop(self):
        if self._worker:
            self._worker.stop()

    # ------------------------------------------------------------------
    # Worker signals
    # ------------------------------------------------------------------

    @Slot(float, str)
    def _on_progress(self, pct: float, msg: str):
        self._progress.setValue(int(pct))
        self.statusBar().showMessage(msg)

    @Slot(object)
    def _on_finished(self, df):
        dur_h = df["elapsed_sec"].iloc[-1] / 3600.0 if not df.empty else 0
        log.info("_on_finished: %d steps  %.2f h  – calling _cleanup_thread", len(df), dur_h)
        self._cleanup_thread()
        self._df = df
        self.statusBar().showMessage(
            f"Done  –  {len(df)} steps  |  {dur_h:.2f} h propagated"
        )
        self._progress.setValue(100)
        self._progress.setVisible(False)
        log.debug("_on_finished: starting _render_plots")
        try:
            self._render_plots(df, self._config)
        except Exception:
            log.exception("_on_finished: _render_plots raised an exception")
            raise
        log.debug("_on_finished: _render_plots complete")
        self.input_panel.set_running(False)
        self.input_panel.set_export_enabled(True)
        self.input_panel.set_oem_enabled(True)
        if self.input_panel.archive_panel is not None:
            self.input_panel.archive_panel.set_save_enabled(True)

    @Slot(str)
    def _on_error(self, message: str):
        log.error("_on_error: propagation worker reported error:\n%s", message)
        self._cleanup_thread()
        self._progress.setVisible(False)
        self.input_panel.set_running(False)
        self.statusBar().showMessage("Error during propagation.")
        QMessageBox.critical(self, "Propagation Error", message)

    @Slot()
    def _on_stopped(self):
        log.info("_on_stopped: propagation cancelled by user")
        self._cleanup_thread()
        self._progress.setVisible(False)
        self.input_panel.set_running(False)
        self.statusBar().showMessage("Propagation stopped by user.")

    def _cleanup_thread(self):
        log.debug(
            "_cleanup_thread: thread=%s  running=%s  worker=%s",
            self._thread,
            self._thread.isRunning() if self._thread else "N/A",
            self._worker,
        )
        if self._thread:
            if self._thread.isRunning():
                log.debug("_cleanup_thread: calling quit() + wait()")
                self._thread.quit()
                self._thread.wait(5000)
            self._thread = None
        self._worker = None       # always release, regardless of thread state
        log.debug("_cleanup_thread: done")

    # ------------------------------------------------------------------
    # Plot rendering
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Archive handlers
    # ------------------------------------------------------------------

    @Slot(str)
    def _on_archive_save(self, name: str):
        log.info("_on_archive_save: name=%r  df_rows=%s",
                 name, len(self._df) if self._df is not None else "None")
        if self._df is None:
            log.warning("_on_archive_save: no run data available – skipping")
            return
        try:
            self._archive_mgr.save(
                self._df,
                self._last_events,
                self._last_access_windows,
                self._last_eclipse_stats,
                self._config,
                name,
            )
        except Exception as exc:
            log.exception("Archive save failed")
            QMessageBox.critical(self, "Save Error", str(exc))
            return
        if self.input_panel.archive_panel is not None:
            self.input_panel.archive_panel.refresh()
        self.statusBar().showMessage(
            f"Archive saved: \"{name}\"" if name else "Archive saved."
        )

    @Slot(str)
    def _on_archive_load(self, entry_id: str):
        log.info("_on_archive_load: entry_id=%s", entry_id)
        try:
            df, events, access_windows, eclipse_stats, config = \
                self._archive_mgr.load(entry_id)
        except Exception as exc:
            log.exception("_on_archive_load: failed to load entry %s", entry_id)
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(self, "Load Error", str(exc))
            return

        log.info("_on_archive_load: loaded %d rows  %d events  %d access windows",
                 len(df), len(events), len(access_windows))
        self._df                  = df
        self._last_events         = events
        self._last_access_windows = access_windows
        self._last_eclipse_stats  = eclipse_stats
        self._config              = config

        theme = self._theme_mgr.as_dict()
        log.debug("_on_archive_load: calling _draw_plots")
        self._draw_plots(df, events, access_windows, eclipse_stats, config, theme)
        self.input_panel.set_export_enabled(True)
        self.input_panel.set_oem_enabled(True)
        self.statusBar().showMessage(
            f"Loaded archive: {entry_id}  –  {len(df)} steps"
        )

    # ------------------------------------------------------------------
    # CSV export
    # ------------------------------------------------------------------

    @Slot()
    def _on_export_csv(self):
        if self._df is None:
            QMessageBox.information(self, "No Data", "Run a propagation first.")
            return

        from PySide6.QtWidgets import QFileDialog
        dir_path = QFileDialog.getExistingDirectory(
            self, "Select Export Directory", str(Path.home())
        )
        if not dir_path:
            return

        out = Path(dir_path)
        exported = []

        # 1. Orbit state vectors + Keplerian elements (full DataFrame)
        p = out / "orbit_states.csv"
        self._df.to_csv(p, index=False)
        exported.append(p.name)

        # 2. Ground-station access windows
        if self._last_access_windows:
            p = out / "access_windows.csv"
            pd.DataFrame(self._last_access_windows).to_csv(p, index=False)
            exported.append(p.name)

        # 3. Orbital events
        if self._last_events:
            p = out / "orbital_events.csv"
            pd.DataFrame(self._last_events).to_csv(p, index=False)
            exported.append(p.name)

        # 4. Eclipse statistics (key-value)
        if self._last_eclipse_stats:
            p = out / "eclipse_stats.csv"
            rows = [{"metric": k, "value": v}
                    for k, v in self._last_eclipse_stats.items()]
            pd.DataFrame(rows).to_csv(p, index=False)
            exported.append(p.name)

        log.info("_on_export_csv: wrote %s to %s", exported, dir_path)
        self.statusBar().showMessage(
            f"Exported {len(exported)} CSV file(s) to {dir_path}"
        )

    # ------------------------------------------------------------------
    # OEM export
    # ------------------------------------------------------------------

    @Slot(str)
    def _on_export_oem(self, frame: str):
        if self._df is None:
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(
            self, "Save OEM File", f"{self._config.get('spacecraft',{}).get('name','satellite')}.oem",
            "OEM Files (*.oem);;Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return
        from src.io.oem_writer import make_oem
        self.statusBar().showMessage(f"Generating OEM ({frame}) …")
        QApplication.processEvents()
        try:
            text = make_oem(self._df, self._config, frame)
        except Exception as exc:
            log.exception("OEM generation failed")
            QMessageBox.critical(self, "OEM Error", str(exc))
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        log.info("_on_export_oem: wrote %d bytes to %s", len(text), path)
        self.statusBar().showMessage(f"OEM exported ({frame}): {path}")

    # ------------------------------------------------------------------
    # Plot rendering
    # ------------------------------------------------------------------

    def _render_plots(self, df: pd.DataFrame, config: dict):
        """Run analysis then draw all plots. Called after a fresh propagation."""
        log.info("_render_plots: df.shape=%s  gs=%d  maneuvers=%d",
                 df.shape,
                 len(config.get("ground_stations", [])),
                 len(config.get("maneuvers") or []))

        from src.analysis.visibility import compute_visibility_series, find_access_windows
        from src.analysis.eclipse import eclipse_statistics
        from src.analysis.events import detect_events

        gs_list = config.get("ground_stations", [])

        log.debug("_render_plots: computing visibility series")
        vis_df = compute_visibility_series(df, gs_list)

        log.debug("_render_plots: finding access windows")
        access_windows = find_access_windows(vis_df, gs_list)

        log.debug("_render_plots: detecting events")
        events_list = detect_events(df, config)

        log.debug("_render_plots: computing eclipse statistics")
        ecl_stats = eclipse_statistics(df)

        log.info("_render_plots: analysis done – events=%d  access_windows=%d",
                 len(events_list), len(access_windows))

        # Cache for archive save
        self._last_events         = events_list
        self._last_access_windows = access_windows
        self._last_eclipse_stats  = ecl_stats

        theme = self._theme_mgr.as_dict()
        self._draw_plots(df, events_list, access_windows, ecl_stats, config, theme)

    # Maximum number of rows passed to Plotly-based views.
    # QWebEngineView.setHtml() silently truncates HTML > ~2 MB; keeping the
    # embedded JSON below that limit avoids the "24-hour only" symptom that
    # appears when a large propagation arc fills the buffer.
    _MAX_PLOT_ROWS = 8_000

    @staticmethod
    def _downsample(df: pd.DataFrame, max_rows: int) -> pd.DataFrame:
        """
        Reduce df to at most max_rows while keeping eclipse-transition rows so
        the ground track / time-series eclipse colouring stays accurate.
        """
        n = len(df)
        if n <= max_rows:
            return df

        # Always keep first, last, and every row where eclipse state changes
        ecl = df["eclipse"].values
        transitions = set(
            [0, n - 1]
            + list((ecl[:-1] != ecl[1:]).nonzero()[0] + 1)
            + list((ecl[:-1] != ecl[1:]).nonzero()[0])
        )

        # Fill the remaining slots with uniformly spaced indices
        uniform = set(
            int(i) for i in
            np.linspace(0, n - 1, max_rows - len(transitions))
        )
        keep = sorted(transitions | uniform)
        log.debug("_downsample: %d → %d rows", n, len(keep))
        return df.iloc[keep].reset_index(drop=True)

    def _draw_plots(
        self,
        df: pd.DataFrame,
        events_list: list,
        access_windows: list,
        ecl_stats: dict,
        config: dict,
        theme: dict,
    ):
        """Render every visualization tab from already-computed data."""
        log.debug("_draw_plots: starting visualisation")
        from src.analysis.hazard_areas import find_area_passes
        from src.visualization.plot_timeseries import make_timeseries_plots, make_keplerian_plot

        gs_list        = config.get("ground_stations", [])
        maneuver_times = [float(m.get("time", 0)) for m in (config.get("maneuvers") or [])]

        # Plotly views embed all data as inline JSON; downsample so the HTML
        # stays within QWebEngineView.setHtml()'s ~2 MB content limit.
        df_plot = self._downsample(df, self._MAX_PLOT_ROWS)
        log.debug("_draw_plots: df for Plotly: %d rows (original %d)", len(df_plot), len(df))

        log.debug("_draw_plots: handing 3D orbit data to display panel")
        # 3D / WebGL view: pass full df — GPU handles it natively
        self.display_panel.show_orbit3d_data(df, theme,
                                              maneuver_times=maneuver_times,
                                              events=events_list)
        log.debug("_draw_plots: 3D orbit done")

        hazard_areas = config.get("hazard_areas", [])

        log.debug("_draw_plots: building ground track")
        self.display_panel.show_ground_track(
            df_plot, theme,
            ground_stations=gs_list,
            hazard_areas=hazard_areas,
        )

        log.debug("_draw_plots: building time series")
        fig_ts = make_timeseries_plots(df_plot, theme, maneuver_times=maneuver_times)
        self.display_panel.show_timeseries(fig_ts)

        log.debug("_draw_plots: building Keplerian plot")
        fig_kep = make_keplerian_plot(df_plot, theme)
        self.display_panel.show_keplerian(fig_kep)

        log.debug("_draw_plots: computing area passes")
        area_passes = find_area_passes(df, hazard_areas)
        log.info("_draw_plots: %d area passes found", len(area_passes))

        log.debug("_draw_plots: building timeline / events")
        self.display_panel.show_events(
            events_list, access_windows, ecl_stats, theme,
            area_passes=area_passes,
        )

        log.info("_draw_plots: all visualisation tabs updated")

    # ------------------------------------------------------------------
    # Close
    # ------------------------------------------------------------------

    def closeEvent(self, event: QCloseEvent):
        if self._thread and self._thread.isRunning():
            if self._worker:
                self._worker.stop()
            self._thread.quit()
            self._thread.wait(3000)
        event.accept()
