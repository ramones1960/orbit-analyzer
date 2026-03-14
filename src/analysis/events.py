"""
Orbital event detection.

Detects geometric events from the propagation DataFrame:
  - Ascending / Descending node crossings
  - Apoapsis / Periapsis passages
  - Maneuver epochs (from config)
  - Eclipse transitions (delegated to eclipse module)
"""

import logging
from typing import List, Dict, Any
import numpy as np
import pandas as pd
from ..orbit_engine.math_utils import jd_to_utc_str

log = logging.getLogger(__name__)


def detect_events(df: pd.DataFrame, config: dict) -> List[Dict[str, Any]]:
    """
    Detect all orbital events in the propagation arc.

    Returns a list of event dicts, each containing:
        time_sec, epoch_jd, event_type, description
    Sorted by time_sec.
    """
    events: List[Dict[str, Any]] = []

    nodes    = _node_crossings(df)
    apsis    = _apsis_passages(df)
    eclipses = _eclipse_transitions(df)
    manvrs   = _maneuver_epochs(config)

    log.debug("detect_events: nodes=%d  apsis=%d  eclipses=%d  maneuvers=%d",
              len(nodes), len(apsis), len(eclipses), len(manvrs))

    events.extend(nodes)
    events.extend(apsis)
    events.extend(eclipses)
    events.extend(manvrs)

    events.sort(key=lambda e: e["time_sec"])
    for ev in events:
        ev["utc_str"] = jd_to_utc_str(float(ev["epoch_jd"]))

    log.info("detect_events: total=%d events", len(events))
    return events


# ---------------------------------------------------------------------------
# Individual event detectors
# ---------------------------------------------------------------------------

def _node_crossings(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Detect equatorial ascending and descending node crossings."""
    events = []
    if df.empty:
        return events

    z = df["z"].values
    t = df["elapsed_sec"].values
    jd = df["epoch_jd"].values

    for i in range(1, len(z)):
        if z[i - 1] < 0.0 and z[i] >= 0.0:
            # Linear interpolation for crossing time
            frac = -z[i - 1] / (z[i] - z[i - 1])
            tc = t[i - 1] + frac * (t[i] - t[i - 1])
            jdc = jd[i - 1] + frac * (jd[i] - jd[i - 1])
            events.append({
                "time_sec":   float(tc),
                "epoch_jd":   float(jdc),
                "event_type": "Ascending Node",
                "description": "Equatorial ascending node crossing",
            })
        elif z[i - 1] >= 0.0 and z[i] < 0.0:
            frac = z[i - 1] / (z[i - 1] - z[i])
            tc = t[i - 1] + frac * (t[i] - t[i - 1])
            jdc = jd[i - 1] + frac * (jd[i] - jd[i - 1])
            events.append({
                "time_sec":   float(tc),
                "epoch_jd":   float(jdc),
                "event_type": "Descending Node",
                "description": "Equatorial descending node crossing",
            })
    return events


def _apsis_passages(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Detect apoapsis and periapsis passages using altitude extrema."""
    events = []
    if df.empty:
        return events

    alt = df["alt"].values
    t   = df["elapsed_sec"].values
    jd  = df["epoch_jd"].values

    for i in range(1, len(alt) - 1):
        if alt[i] > alt[i - 1] and alt[i] > alt[i + 1]:
            events.append({
                "time_sec":   float(t[i]),
                "epoch_jd":   float(jd[i]),
                "event_type": "Apoapsis",
                "description": f"Apoapsis passage  alt={alt[i]:.1f} km",
            })
        elif alt[i] < alt[i - 1] and alt[i] < alt[i + 1]:
            events.append({
                "time_sec":   float(t[i]),
                "epoch_jd":   float(jd[i]),
                "event_type": "Periapsis",
                "description": f"Periapsis passage  alt={alt[i]:.1f} km",
            })
    return events


def _eclipse_transitions(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Detect eclipse entry/exit events."""
    from .eclipse import find_eclipse_transitions
    transitions = find_eclipse_transitions(df)
    events = []
    for tr in transitions:
        label = tr["label"]
        if "Umbra" in label and "Penumbra" not in label:
            etype = "Umbra Entry" if "→ Umbra" in label else "Umbra Exit"
        elif "Penumbra" in label:
            etype = "Penumbra Entry" if "→ Penumbra" in label else "Penumbra Exit"
        else:
            etype = "Eclipse Change"
        events.append({
            "time_sec":   tr["elapsed_sec"],
            "epoch_jd":   tr["epoch_jd"],
            "event_type": etype,
            "description": label,
        })
    return events


def _maneuver_epochs(config: dict) -> List[Dict[str, Any]]:
    """Add maneuver epochs from the config as events."""
    from ..orbit_engine.math_utils import parse_gmat_epoch, datetime_to_jd
    events = []
    sc_epoch_str = config.get("spacecraft", {}).get("epoch", "")
    try:
        epoch_dt = parse_gmat_epoch(sc_epoch_str)
        epoch_jd0 = datetime_to_jd(epoch_dt)
    except Exception:
        return events

    for m in config.get("maneuvers", []) or []:
        t = float(m.get("time", 0.0))
        dv_vec = [float(m.get("dv_x", 0.0)),
                  float(m.get("dv_y", 0.0)),
                  float(m.get("dv_z", 0.0))]
        import numpy as np
        dv_mag = float(np.linalg.norm(dv_vec))
        events.append({
            "time_sec":   t,
            "epoch_jd":   epoch_jd0 + t / 86400.0,
            "event_type": "Maneuver",
            "description": (
                f"{m.get('name', 'Burn')}  ΔV={dv_mag*1000:.2f} m/s  "
                f"({m.get('coordinate_system','VNB')})"
            ),
        })
    return events
