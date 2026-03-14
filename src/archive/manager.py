"""
Archive manager – persists propagation runs to disk.

Layout on disk:
    archives/
        {timestamp}_{name}/
            data.csv       – propagation DataFrame
            meta.json      – config snapshot + events + access windows + eclipse stats
"""

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

log = logging.getLogger(__name__)


class _Encoder(json.JSONEncoder):
    """Serialize numpy scalars and other non-standard types gracefully."""
    def default(self, obj):
        if hasattr(obj, "item"):          # numpy scalar
            return obj.item()
        if hasattr(obj, "tolist"):        # numpy array
            return obj.tolist()
        return str(obj)


class ArchiveManager:
    def __init__(self, archive_dir: str):
        self._dir = Path(archive_dir)
        self._dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def save(
        self,
        df: pd.DataFrame,
        events: List[Dict[str, Any]],
        access_windows: List[Dict[str, Any]],
        eclipse_stats: Dict[str, Any],
        config: dict,
        name: str = "",
    ) -> str:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(
            c if c.isalnum() or c in "-_ " else "_"
            for c in (name or "run")
        ).strip()
        entry_id  = f"{ts}_{safe_name}" if safe_name else ts
        entry_dir = self._dir / entry_id
        log.info("ArchiveManager.save: entry_id=%s  rows=%d  events=%d  access_windows=%d",
                 entry_id, len(df), len(events), len(access_windows))
        entry_dir.mkdir(parents=True, exist_ok=True)

        log.debug("ArchiveManager.save: writing data.csv")
        df.to_csv(entry_dir / "data.csv", index=False)
        log.debug("ArchiveManager.save: data.csv written (%.1f KB)",
                  (entry_dir / "data.csv").stat().st_size / 1024)

        meta: dict = {
            "id":               entry_id,
            "name":             name or ts,
            "timestamp":        ts,
            "n_steps":          len(df),
            "duration_sec":     float(df["elapsed_sec"].iloc[-1]) if not df.empty else 0.0,
            "spacecraft_name":  config.get("spacecraft", {}).get("name", ""),
            "epoch":            config.get("spacecraft", {}).get("epoch", ""),
            "config":           config,
            "events":           events,
            "access_windows":   access_windows,
            "eclipse_stats":    eclipse_stats,
        }
        log.debug("ArchiveManager.save: writing meta.json")
        with open(entry_dir / "meta.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, cls=_Encoder)
        log.info("ArchiveManager.save: done – entry_id=%s", entry_id)

        return entry_id

    # ------------------------------------------------------------------
    # Query
    # ------------------------------------------------------------------

    def list_entries(self) -> List[dict]:
        entries = []
        for d in sorted(self._dir.iterdir(), reverse=True):
            if not d.is_dir():
                continue
            meta_file = d / "meta.json"
            if meta_file.exists():
                try:
                    with open(meta_file, encoding="utf-8") as f:
                        entries.append(json.load(f))
                except Exception:
                    pass
        return entries

    # ------------------------------------------------------------------
    # Load
    # ------------------------------------------------------------------

    def load(
        self, entry_id: str
    ) -> Tuple[pd.DataFrame, list, list, dict, dict]:
        log.info("ArchiveManager.load: entry_id=%s", entry_id)
        entry_dir = self._dir / entry_id
        log.debug("ArchiveManager.load: reading data.csv")
        df = pd.read_csv(entry_dir / "data.csv")
        log.debug("ArchiveManager.load: data.csv loaded – %d rows", len(df))
        with open(entry_dir / "meta.json", encoding="utf-8") as f:
            meta = json.load(f)
        events         = meta.get("events", [])
        access_windows = meta.get("access_windows", [])
        log.info("ArchiveManager.load: done – rows=%d  events=%d  access_windows=%d",
                 len(df), len(events), len(access_windows))
        return (
            df,
            events,
            access_windows,
            meta.get("eclipse_stats", {}),
            meta.get("config", {}),
        )

    # ------------------------------------------------------------------
    # Mutate
    # ------------------------------------------------------------------

    def delete(self, entry_id: str):
        entry_dir = self._dir / entry_id
        if entry_dir.exists():
            shutil.rmtree(entry_dir)

    def rename(self, entry_id: str, new_name: str):
        meta_file = self._dir / entry_id / "meta.json"
        if meta_file.exists():
            with open(meta_file, encoding="utf-8") as f:
                meta = json.load(f)
            meta["name"] = new_name
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=2, cls=_Encoder)
