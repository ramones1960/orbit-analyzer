"""
Visibility and communication access analysis.

Computes elevation angles from ground stations and detects AOS / LOS events.
"""

import logging
from typing import List, Dict, Any, Optional
import numpy as np
import pandas as pd

from ..orbit_engine.math_utils import elevation_azimuth, jd_to_utc_str, jd_to_datetime

log = logging.getLogger(__name__)


def compute_visibility_series(
    df: pd.DataFrame,
    ground_stations: List[Dict[str, Any]],
) -> pd.DataFrame:
    """
    Compute elevation angle from each ground station for every row in df.

    Adds columns: ``el_<GS_NAME>`` and ``az_<GS_NAME>`` and ``rng_<GS_NAME>`` [km].
    Returns a copy of df with those columns appended.
    """
    if df.empty or not ground_stations:
        log.debug("compute_visibility_series: empty df or no ground stations – skipping")
        return df.copy()

    log.info("compute_visibility_series: %d rows × %d stations",
             len(df), len(ground_stations))

    r_eci = df[["x", "y", "z"]].values
    jds   = df["epoch_jd"].values
    result = df.copy()

    for gs in ground_stations:
        name  = str(gs.get("name", "GS"))
        lat   = float(gs["lat"])
        lon   = float(gs["lon"])
        alt   = float(gs.get("alt", 0.0))

        elevs, azims, rngs = [], [], []
        for i in range(len(df)):
            el, az, rng = elevation_azimuth(r_eci[i], float(jds[i]), lat, lon, alt)
            elevs.append(el)
            azims.append(az)
            rngs.append(rng)

        col = name.replace(" ", "_")
        result[f"el_{col}"]  = elevs
        result[f"az_{col}"]  = azims
        result[f"rng_{col}"] = rngs
        log.debug("compute_visibility_series: %s done  max_el=%.1f°", name, max(elevs))

    return result


def _jd_to_utc_precise(jd: float) -> str:
    """Format JD as UTC string with 1 decimal second, e.g. '2024-01-15 12:34:56.3'."""
    dt = jd_to_datetime(jd)
    tenths = dt.microsecond // 100000
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{tenths}"


def _interp_crossing(t_arr, jd_arr, el_arr, i_before, i_after, threshold):
    """
    Linearly interpolate the exact time and JD where elevation crosses threshold
    between samples i_before and i_after.
    """
    el0, el1 = el_arr[i_before], el_arr[i_after]
    t0,  t1  = t_arr[i_before],  t_arr[i_after]
    jd0, jd1 = jd_arr[i_before], jd_arr[i_after]
    frac = (threshold - el0) / (el1 - el0)
    return t0 + frac * (t1 - t0), jd0 + frac * (jd1 - jd0)


def find_access_windows(
    vis_df: pd.DataFrame,
    ground_stations: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Detect AOS / LOS events and return access windows for all ground stations.

    AOS and LOS times are linearly interpolated to sub-step precision so that
    durations are not snapped to multiples of the propagation step size.

    Returns a list of dicts:
        gs_name, aos_sec, los_sec, aos_jd, los_jd,
        duration_sec, max_elevation_deg, max_el_sec
    """
    windows = []
    if vis_df.empty or not ground_stations:
        log.debug("find_access_windows: empty df or no ground stations – returning []")
        return windows
    log.info("find_access_windows: checking %d stations", len(ground_stations))

    for gs in ground_stations:
        name   = str(gs.get("name", "GS"))
        min_el = float(gs.get("min_elevation", 5.0))
        col    = name.replace(" ", "_")
        el_col = f"el_{col}"
        if el_col not in vis_df.columns:
            continue

        el_arr  = vis_df[el_col].values
        t_arr   = vis_df["elapsed_sec"].values
        jd_arr  = vis_df["epoch_jd"].values
        visible = el_arr >= min_el

        in_pass = False
        aos_idx = None
        for i in range(len(visible)):
            if visible[i] and not in_pass:
                in_pass = True
                aos_idx = i
            elif not visible[i] and in_pass:
                los_idx = i - 1
                # Interpolate exact AOS
                if aos_idx > 0:
                    t_aos, jd_aos = _interp_crossing(
                        t_arr, jd_arr, el_arr, aos_idx - 1, aos_idx, min_el)
                else:
                    t_aos, jd_aos = t_arr[aos_idx], jd_arr[aos_idx]
                # Interpolate exact LOS
                t_los, jd_los = _interp_crossing(
                    t_arr, jd_arr, el_arr, los_idx, i, min_el)

                seg_el = el_arr[aos_idx:los_idx + 1]
                peak_i = int(np.argmax(seg_el)) + aos_idx
                windows.append({
                    "gs_name":           name,
                    "aos_sec":           t_aos,
                    "los_sec":           t_los,
                    "aos_jd":            jd_aos,
                    "los_jd":            jd_los,
                    "aos_utc":           _jd_to_utc_precise(jd_aos),
                    "los_utc":           _jd_to_utc_precise(jd_los),
                    "duration_sec":      t_los - t_aos,
                    "max_elevation_deg": float(el_arr[peak_i]),
                    "max_el_sec":        float(t_arr[peak_i]),
                    "max_el_utc":        jd_to_utc_str(float(jd_arr[peak_i])),
                })
                in_pass = False
                aos_idx = None

        # Pass still open at end of data – no LOS interpolation possible
        if in_pass and aos_idx is not None:
            los_idx = len(visible) - 1
            if aos_idx > 0:
                t_aos, jd_aos = _interp_crossing(
                    t_arr, jd_arr, el_arr, aos_idx - 1, aos_idx, min_el)
            else:
                t_aos, jd_aos = t_arr[aos_idx], jd_arr[aos_idx]
            seg_el = el_arr[aos_idx:]
            peak_i = int(np.argmax(seg_el)) + aos_idx
            windows.append({
                "gs_name":           name,
                "aos_sec":           t_aos,
                "los_sec":           float(t_arr[los_idx]),
                "aos_jd":            jd_aos,
                "los_jd":            float(jd_arr[los_idx]),
                "aos_utc":           jd_to_utc_str(jd_aos),
                "los_utc":           jd_to_utc_str(float(jd_arr[los_idx])),
                "duration_sec":      float(t_arr[los_idx]) - t_aos,
                "max_elevation_deg": float(el_arr[peak_i]),
                "max_el_sec":        float(t_arr[peak_i]),
                "max_el_utc":        jd_to_utc_str(float(jd_arr[peak_i])),
            })

    log.info("find_access_windows: found %d total access windows", len(windows))
    return windows
