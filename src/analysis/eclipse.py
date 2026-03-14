"""
Eclipse analysis module.

Computes per-step eclipse states (already in the propagator DataFrame) and
derives statistics and transition events.
"""

from typing import List, Dict, Any
import numpy as np
import pandas as pd


def compute_eclipse_series(df: pd.DataFrame) -> pd.DataFrame:
    """
    Return only the eclipse-related columns from the propagation DataFrame.

    The ``eclipse`` column is already populated by the propagator (0/1/2).
    This function adds human-readable labels.
    """
    out = df[["elapsed_sec", "epoch_jd", "eclipse"]].copy()
    out["eclipse_label"] = out["eclipse"].map({0: "Sunlit", 1: "Penumbra", 2: "Umbra"})
    return out


def eclipse_statistics(df: pd.DataFrame) -> Dict[str, Any]:
    """
    Compute aggregate eclipse statistics over the propagation arc.

    Returns a dict with:
        total_duration_sec, sunlit_sec, penumbra_sec, umbra_sec,
        sunlit_pct, eclipse_pct, n_umbra_entries, n_penumbra_entries,
        mean_umbra_duration_sec, mean_sunlit_duration_sec
    """
    if df.empty:
        return {}

    dt = float(df["elapsed_sec"].iloc[1] - df["elapsed_sec"].iloc[0]) if len(df) > 1 else 60.0
    total = float(df["elapsed_sec"].iloc[-1] - df["elapsed_sec"].iloc[0])

    sunlit_sec    = float((df["eclipse"] == 0).sum() * dt)
    penumbra_sec  = float((df["eclipse"] == 1).sum() * dt)
    umbra_sec     = float((df["eclipse"] == 2).sum() * dt)

    # Count transitions into umbra / penumbra
    eclipses_col = df["eclipse"].values
    n_umbra_entries    = int(np.sum((eclipses_col[1:] == 2) & (eclipses_col[:-1] != 2)))
    n_penumbra_entries = int(np.sum((eclipses_col[1:] == 1) & (eclipses_col[:-1] != 1)))

    mean_umbra_dur   = umbra_sec    / max(1, n_umbra_entries)
    mean_sunlit_dur  = sunlit_sec   / max(1, n_umbra_entries + 1)

    return {
        "total_duration_sec":    total,
        "sunlit_sec":            sunlit_sec,
        "penumbra_sec":          penumbra_sec,
        "umbra_sec":             umbra_sec,
        "sunlit_pct":            100.0 * sunlit_sec   / max(1, total),
        "eclipse_pct":           100.0 * (umbra_sec + penumbra_sec) / max(1, total),
        "n_umbra_entries":       n_umbra_entries,
        "n_penumbra_entries":    n_penumbra_entries,
        "mean_umbra_duration_sec":  mean_umbra_dur,
        "mean_sunlit_duration_sec": mean_sunlit_dur,
    }


def find_eclipse_transitions(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Return a list of eclipse transition events with time and new state.

    Each dict: {elapsed_sec, epoch_jd, from_state, to_state, label}
    """
    if df.empty:
        return []

    _labels = {0: "Sunlit", 1: "Penumbra", 2: "Umbra"}
    events = []
    prev = int(df["eclipse"].iloc[0])
    for i in range(1, len(df)):
        cur = int(df["eclipse"].iloc[i])
        if cur != prev:
            events.append({
                "elapsed_sec": float(df["elapsed_sec"].iloc[i]),
                "epoch_jd":    float(df["epoch_jd"].iloc[i]),
                "from_state":  prev,
                "to_state":    cur,
                "label":       f"{_labels[prev]} → {_labels[cur]}",
            })
            prev = cur
    return events
