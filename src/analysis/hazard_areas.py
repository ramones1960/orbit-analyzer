"""
Hazard-area analysis.

Provides:
  point_in_polygon  – ray-casting check for a single (lat, lon) point.
  find_area_passes  – detect entry/exit transitions for every enabled area.
"""

import logging
from typing import List, Dict, Any

import pandas as pd

from ..orbit_engine.math_utils import jd_to_utc_str

log = logging.getLogger(__name__)


def point_in_polygon(lat: float, lon: float, vertices: List[List[float]]) -> bool:
    """
    Ray-casting algorithm.

    *vertices* is a list of [lat, lon] pairs defining the polygon boundary.
    The polygon is treated as closed (last vertex connects back to first).
    Returns True when (lat, lon) is strictly inside.
    """
    n = len(vertices)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        # cast in lon (x) direction; lat is y
        yi, xi = vertices[i][0], vertices[i][1]
        yj, xj = vertices[j][0], vertices[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / (yj - yi) + xi
        ):
            inside = not inside
        j = i
    return inside


def find_area_passes(
    df: pd.DataFrame,
    areas: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Detect satellite passes over each enabled hazard area.

    Returns a list of dicts:
        area_name, entry_sec, exit_sec, entry_utc, exit_utc, duration_sec
    """
    passes: List[Dict[str, Any]] = []
    if df.empty or not areas:
        return passes

    t_arr   = df["elapsed_sec"].values
    jd_arr  = df["epoch_jd"].values
    lat_arr = df["lat"].values
    lon_arr = df["lon"].values

    for area in areas:
        if not area.get("enabled", True):
            continue
        name     = str(area.get("name", "Area"))
        vertices = area.get("vertices", [])
        if len(vertices) < 3:
            log.warning("find_area_passes: area %r has < 3 vertices – skipped", name)
            continue

        inside = [
            point_in_polygon(float(lat_arr[i]), float(lon_arr[i]), vertices)
            for i in range(len(df))
        ]

        in_pass    = False
        entry_idx  = None
        for i in range(len(inside)):
            if inside[i] and not in_pass:
                in_pass   = True
                entry_idx = i
            elif not inside[i] and in_pass:
                exit_idx = i - 1
                passes.append({
                    "area_name":    name,
                    "entry_sec":    float(t_arr[entry_idx]),
                    "exit_sec":     float(t_arr[exit_idx]),
                    "entry_utc":    jd_to_utc_str(float(jd_arr[entry_idx])),
                    "exit_utc":     jd_to_utc_str(float(jd_arr[exit_idx])),
                    "duration_sec": float(t_arr[exit_idx]) - float(t_arr[entry_idx]),
                })
                in_pass   = False
                entry_idx = None

        # Pass still open at end of data
        if in_pass and entry_idx is not None:
            exit_idx = len(t_arr) - 1
            passes.append({
                "area_name":    name,
                "entry_sec":    float(t_arr[entry_idx]),
                "exit_sec":     float(t_arr[exit_idx]),
                "entry_utc":    jd_to_utc_str(float(jd_arr[entry_idx])),
                "exit_utc":     jd_to_utc_str(float(jd_arr[exit_idx])),
                "duration_sec": float(t_arr[exit_idx]) - float(t_arr[entry_idx]),
            })

    log.info("find_area_passes: found %d passes over %d areas", len(passes), len(areas))
    return passes
