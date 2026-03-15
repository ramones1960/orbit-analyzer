"""
CCSDS OEM (Orbit Ephemeris Message) version 2.0 writer.
"""
import datetime
import numpy as np
import pandas as pd
from ..orbit_engine.math_utils import jd_to_datetime
from ..orbit_engine.frames import transform_df

_FRAME_LABELS = {
    'J2000': 'EME2000',
    'MOD':   'MOD',
    'TOD':   'TOD',
    'ITRF':  'ITRF',
}


def _oem_epoch(jd: float) -> str:
    dt = jd_to_datetime(jd)
    doy = dt.timetuple().tm_yday
    return f"{dt.year}-{doy:03d}T{dt.hour:02d}:{dt.minute:02d}:{dt.second:02d}.{dt.microsecond//1000:03d}"


def make_oem(df: pd.DataFrame, config: dict, frame: str = 'J2000') -> str:
    """Generate CCSDS OEM 2.0 text."""
    sc  = config.get('spacecraft', {})
    now = datetime.datetime.utcnow()
    now_doy = now.timetuple().tm_yday
    creation = f"{now.year}-{now_doy:03d}T{now.hour:02d}:{now.minute:02d}:{now.second:02d}.{now.microsecond//1000:03d}"

    start_ep = _oem_epoch(float(df['epoch_jd'].iloc[0]))
    stop_ep  = _oem_epoch(float(df['epoch_jd'].iloc[-1]))
    frame_label = _FRAME_LABELS.get(frame, 'EME2000')

    r_arr, v_arr = transform_df(df, frame)
    jds = df['epoch_jd'].values

    lines = [
        "CCSDS_OEM_VERS = 2.0",
        f"CREATION_DATE  = {creation}",
        "ORIGINATOR     = OrbitAnalyzer",
        "",
        "META_START",
        f"OBJECT_NAME    = {sc.get('name', 'SATELLITE')}",
        "OBJECT_ID      = 0000-000A",
        "CENTER_NAME    = EARTH",
        f"REF_FRAME      = {frame_label}",
        "TIME_SYSTEM    = UTC",
        f"START_TIME     = {start_ep}",
        f"STOP_TIME      = {stop_ep}",
        "META_STOP",
        "",
    ]
    for i in range(len(df)):
        ep  = _oem_epoch(float(jds[i]))
        r, v = r_arr[i], v_arr[i]
        lines.append(
            f"{ep}  "
            f"{r[0]:15.6f} {r[1]:15.6f} {r[2]:15.6f}  "
            f"{v[0]:12.9f} {v[1]:12.9f} {v[2]:12.9f}"
        )
    return "\n".join(lines) + "\n"
