"""
Orbit propagation engine using scipy.integrate.solve_ivp.

No external binary dependencies.  Force model:
  - Earth point-mass gravity + J2 oblateness
  - Atmospheric drag  (USSA76 exponential density model)
  - Solar radiation pressure (cannonball model)
  - Sun and Moon point-mass third-body

Usage::

    prop = OrbitPropagator(config)
    df   = prop.run(progress_callback=lambda pct, msg: print(pct, msg))
"""

import logging
import time
from typing import Callable, Optional

import numpy as np
import pandas as pd
from scipy.integrate import solve_ivp

from .math_utils import (
    parse_gmat_epoch,
    datetime_to_jd,
    state_to_keplerian,
    eci_to_geodetic,
    sun_position_eci,
    moon_position_eci,
    beta_angle_deg,
    eclipse_state,
    keplerian_to_cartesian,
    MU_EARTH,
    R_EARTH,
)

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Physical constants
# ---------------------------------------------------------------------------
J2        = 1.08262668e-3        # Earth J2 zonal harmonic
MU_SUN    = 1.32712440018e11     # km^3/s^2
MU_MOON   = 4902.800             # km^3/s^2
AU_KM     = 149597870.7          # km
# Solar radiation pressure at 1 AU: 4.56e-6 N/m^2 = 4.56e-6 kg/(m·s^2)
# In km/s^2 per (m^2/kg): 4.56e-6 * 1e-3 = 4.56e-9  km·m^2/(s^2·kg)
P_SRP_AU  = 4.56e-9              # km·m^2 / (s^2·kg)  at 1 AU

OMEGA_EARTH = 7.2921150e-5       # rad/s  (Earth rotation rate)

# ---------------------------------------------------------------------------
# USSA76 exponential atmosphere model
# Columns: base_altitude_km, base_density_kg_m3, scale_height_km
# Source: Vallado, "Fundamentals of Astrodynamics and Applications", Table 8-4
# ---------------------------------------------------------------------------
_ATM = np.array([
    [    0,   1.225000e+00,  8.44 ],
    [   25,   3.899000e-02,  6.49 ],
    [   30,   1.774000e-02,  6.75 ],
    [   40,   3.972000e-03,  7.47 ],
    [   50,   1.057000e-03,  8.38 ],
    [   60,   3.206000e-04,  7.71 ],
    [   70,   8.770000e-05,  6.70 ],
    [   80,   1.905000e-05,  6.19 ],
    [   90,   3.396000e-06,  5.77 ],
    [  100,   5.297000e-07,  5.57 ],
    [  110,   9.661000e-08,  7.40 ],
    [  120,   2.438000e-08,  9.95 ],
    [  130,   8.484000e-09, 13.07 ],
    [  140,   3.845000e-09, 16.56 ],
    [  150,   2.070000e-09, 21.64 ],
    [  180,   5.464000e-10, 27.00 ],
    [  200,   2.789000e-10, 29.74 ],
    [  250,   7.248000e-11, 37.05 ],
    [  300,   2.418000e-11, 45.95 ],
    [  350,   9.518000e-12, 52.50 ],
    [  400,   3.725000e-12, 56.29 ],
    [  450,   1.585000e-12, 59.40 ],
    [  500,   6.967000e-13, 62.22 ],
    [  600,   1.454000e-13, 68.75 ],
    [  700,   3.614000e-14, 74.88 ],
    [  800,   1.170000e-14, 84.42 ],
    [  900,   5.245000e-15, 90.20 ],
    [ 1000,   3.019000e-15, 91.15 ],
], dtype=float)


def _atm_density(alt_km: float) -> float:
    """Atmospheric density [kg/m³] at given altitude [km]."""
    if alt_km >= 1000.0:
        return 0.0
    if alt_km <= 0.0:
        return float(_ATM[0, 1])
    idx = int(np.searchsorted(_ATM[:, 0], alt_km, side="right")) - 1
    idx = min(idx, len(_ATM) - 1)
    h0, rho0, H = _ATM[idx, 0], _ATM[idx, 1], _ATM[idx, 2]
    return rho0 * np.exp(-(alt_km - h0) / H)


# ---------------------------------------------------------------------------
# Integrator name mapping (config → scipy)
# ---------------------------------------------------------------------------
_INTEGRATOR_MAP = {
    "PrinceDormand78":       "DOP853",
    "RungeKutta89":          "DOP853",
    "AdamsBashforthMoulton": "LSODA",
    "DormandElMikkawy45":    "RK45",
}


class OrbitPropagator:
    """
    Propagates a spacecraft orbit without GMAT.

    Args:
        config: Full application config dict.
    """

    def __init__(self, config: dict):
        self._cfg = config

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, progress_callback: Optional[Callable[[float, str], None]] = None
            ) -> pd.DataFrame:
        """
        Run the orbit propagation and return results as a DataFrame.

        Returns:
            pd.DataFrame with one row per output step.
        """
        cfg      = self._cfg
        sc_cfg   = cfg.get("spacecraft", {})
        prop_cfg = cfg.get("propagator", {})
        fm_cfg   = cfg.get("force_model", {})

        def _cb(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        log.info(
            "OrbitPropagator.run: s/c=%s  epoch=%s  duration=%.0f s  step=%.0f s",
            sc_cfg.get("name"), sc_cfg.get("epoch"),
            prop_cfg.get("duration", 86400), prop_cfg.get("step_size", 60),
        )

        _cb(0.0, "Initialising propagator …")

        # --- Epoch & initial state ---
        epoch_str = str(sc_cfg.get("epoch", "01 Jan 2024 00:00:00.000"))
        epoch_jd0 = datetime_to_jd(parse_gmat_epoch(epoch_str))

        r0, v0 = keplerian_to_cartesian(
            float(sc_cfg.get("sma",  6778.0)),
            float(sc_cfg.get("ecc",  0.001)),
            float(sc_cfg.get("inc",  51.6)),
            float(sc_cfg.get("raan", 0.0)),
            float(sc_cfg.get("aop",  0.0)),
            float(sc_cfg.get("ta",   0.0)),
        )
        state0 = np.concatenate([r0, v0])

        # --- Time grid ---
        step_size = float(prop_cfg.get("step_size", 60.0))
        duration  = float(prop_cfg.get("duration",  86400.0))
        t_eval    = np.arange(0.0, duration + step_size * 0.5, step_size)

        # --- Spacecraft physical parameters ---
        sc_phys = {
            "m":   float(sc_cfg.get("dry_mass",  100.0)),  # kg
            "A_d": float(sc_cfg.get("drag_area",   2.0)),  # m^2
            "Cd":  float(sc_cfg.get("cd",           2.2)),
            "A_s": float(sc_cfg.get("srp_area",     2.0)),  # m^2
            "Cr":  float(sc_cfg.get("cr",           1.8)),
        }

        # --- Integrator ---
        method = _INTEGRATOR_MAP.get(
            prop_cfg.get("integrator", "PrinceDormand78"), "DOP853"
        )
        accuracy = float(prop_cfg.get("accuracy", 1e-9))
        rtol = max(accuracy, 1e-13)
        atol = rtol * 1e-3

        # --- Maneuvers sorted by time ---
        maneuvers = sorted(
            cfg.get("maneuvers", []) or [],
            key=lambda m: float(m.get("time", 0.0)),
        )

        _cb(2.0, "Propagating …")

        # --- Split time grid at maneuver epochs ---
        segments = self._split_segments(t_eval, maneuvers)

        records        = []
        current_state  = state0.copy()
        maneuver_idx   = 0
        wall_t0        = time.monotonic()

        for seg_t, maneuver_after in segments:
            if len(seg_t) == 0:
                continue

            t_start = seg_t[0]
            t_end   = seg_t[-1]

            # Equations of motion (closure over epoch_jd0, fm_cfg, sc_phys)
            def eom(t, y,
                    _jd0=epoch_jd0, _fm=fm_cfg, _sp=sc_phys,
                    _cb=_cb, _dur=duration, _wall=wall_t0,
                    _last=[0.0]):
                # Throttle progress callbacks to every ~0.5 s wall time
                now = time.monotonic()
                if now - _last[0] > 0.5:
                    pct = 5.0 + 93.0 * t / _dur
                    _cb(pct, f"Propagating … {t/3600:.1f} / {_dur/3600:.1f} h")
                    _last[0] = now
                r = y[0:3]
                v = y[3:6]
                jd = _jd0 + t / 86400.0
                a  = _acceleration(r, v, jd, _fm, _sp)
                return np.concatenate([v, a])

            if t_end > t_start:
                sol = solve_ivp(
                    eom,
                    (t_start, t_end),
                    current_state,
                    method=method,
                    t_eval=seg_t,
                    rtol=rtol,
                    atol=atol,
                    dense_output=False,
                )
                if not sol.success:
                    log.warning("solve_ivp: %s at t=%.1f s", sol.message, t_end)
                    # Still record whatever was computed before failure
                    for j in range(sol.y.shape[1]):
                        records.append(
                            self._make_record(sol.y[:, j], sol.t[j], epoch_jd0))
                    break

                for j in range(sol.y.shape[1]):
                    records.append(
                        self._make_record(sol.y[:, j], sol.t[j], epoch_jd0))
                current_state = sol.y[:, -1].copy()

            else:
                # Single point (t_start == t_end, only happens at t=0 segment)
                records.append(self._make_record(current_state, t_start, epoch_jd0))

            # Apply maneuver at end of segment
            if maneuver_after is not None:
                current_state = self._apply_maneuver(current_state, maneuver_after)
                log.info("Maneuver '%s' applied at t=%.1f s",
                         maneuver_after.get("name", "?"),
                         float(maneuver_after.get("time", 0.0)))

        _cb(100.0, "Done.")
        log.info("OrbitPropagator.run: %d records", len(records))
        return pd.DataFrame(records)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _split_segments(t_eval: np.ndarray, maneuvers: list):
        """
        Split t_eval into segments divided at maneuver times.
        Returns list of (segment_t_array, maneuver_or_None).
        """
        if not maneuvers:
            return [(t_eval, None)]

        segments = []
        prev_idx = 0
        for m in maneuvers:
            t_man = float(m.get("time", 0.0))
            # Find the last t_eval index at or before the maneuver time
            idx = int(np.searchsorted(t_eval, t_man, side="right"))
            if idx > prev_idx:
                segments.append((t_eval[prev_idx:idx], m))
                prev_idx = idx
            # If maneuver time falls between steps, attach maneuver to previous segment
            elif segments:
                segments[-1] = (segments[-1][0], m)
        segments.append((t_eval[prev_idx:], None))
        return segments

    @staticmethod
    def _make_record(state: np.ndarray, t: float, epoch_jd0: float) -> dict:
        r   = state[0:3]
        v   = state[3:6]
        jd  = epoch_jd0 + t / 86400.0
        sma, ecc, inc, raan, aop, ta = state_to_keplerian(r, v)
        lat, lon, alt = eci_to_geodetic(r, jd)
        r_sun = sun_position_eci(jd)
        return {
            "elapsed_sec": t,
            "epoch_jd":    jd,
            "x": r[0], "y": r[1], "z": r[2],
            "vx": v[0], "vy": v[1], "vz": v[2],
            "sma":  sma,  "ecc":  ecc,  "inc":  inc,
            "raan": raan, "aop":  aop,  "ta":   ta,
            "lat": lat, "lon": lon, "alt": alt,
            "beta_angle": beta_angle_deg(r, v, r_sun),
            "eclipse":    eclipse_state(r, r_sun),
        }

    @staticmethod
    def _apply_maneuver(state: np.ndarray, maneuver: dict) -> np.ndarray:
        r = state[0:3]
        v = state[3:6]
        dv_raw = np.array([
            float(maneuver.get("dv_x", 0.0)),
            float(maneuver.get("dv_y", 0.0)),
            float(maneuver.get("dv_z", 0.0)),
        ])
        if str(maneuver.get("coordinate_system", "VNB")).upper() == "VNB":
            v_hat = v / np.linalg.norm(v)
            n_hat = np.cross(r, v)
            n_hat /= np.linalg.norm(n_hat)
            b_hat = np.cross(v_hat, n_hat)
            dv = np.column_stack([v_hat, n_hat, b_hat]) @ dv_raw
        else:
            dv = dv_raw
        return np.concatenate([r, v + dv])


# ---------------------------------------------------------------------------
# Force model (module-level for use inside solve_ivp closure)
# ---------------------------------------------------------------------------

def _acceleration(r: np.ndarray, v: np.ndarray, jd: float,
                  fm_cfg: dict, sc_phys: dict) -> np.ndarray:
    """Total acceleration [km/s²] at position r, velocity v, Julian Date jd."""
    r_mag = float(np.linalg.norm(r))
    a = np.zeros(3)

    # --- Two-body ---
    a += -MU_EARTH / r_mag ** 3 * r

    # --- J2 oblateness ---
    grav_cfg = fm_cfg.get("gravity", {})
    degree = int(grav_cfg.get("degree", 2))
    if degree >= 2:
        z2_r2 = (r[2] / r_mag) ** 2
        k = 1.5 * J2 * MU_EARTH * R_EARTH ** 2 / r_mag ** 5
        a[0] += k * r[0] * (5.0 * z2_r2 - 1.0)
        a[1] += k * r[1] * (5.0 * z2_r2 - 1.0)
        a[2] += k * r[2] * (5.0 * z2_r2 - 3.0)

    # --- Atmospheric drag ---
    drag_cfg = fm_cfg.get("drag", {})
    if drag_cfg.get("enabled", True):
        alt_km = r_mag - R_EARTH   # approximate spherical altitude
        rho = _atm_density(alt_km)  # kg/m^3
        if rho > 0.0:
            # Velocity relative to rotating atmosphere
            omega = np.array([0.0, 0.0, OMEGA_EARTH])
            v_rel = v - np.cross(omega, r)          # km/s
            v_rel_m = v_rel * 1e3                   # m/s
            v_rel_mag = float(np.linalg.norm(v_rel_m))
            if v_rel_mag > 0.0:
                Cd = sc_phys["Cd"]
                A_d = sc_phys["A_d"]   # m^2
                m   = sc_phys["m"]     # kg
                # a_drag in m/s^2, then convert to km/s^2
                a_drag_mag = -0.5 * Cd * (A_d / m) * rho * v_rel_mag ** 2  # m/s^2
                a += (a_drag_mag / v_rel_mag * 1e-3) * v_rel_m  # km/s^2

    # --- Solar Radiation Pressure ---
    srp_cfg = fm_cfg.get("srp", {})
    if srp_cfg.get("enabled", True):
        r_sun = sun_position_eci(jd)
        if eclipse_state(r, r_sun) == 0:   # sunlit only
            r_sun_mag = float(np.linalg.norm(r_sun))
            sun_hat = r_sun / r_sun_mag
            # Scale P by (AU/dist)^2
            dist_au = r_sun_mag / AU_KM
            P = P_SRP_AU / dist_au ** 2    # km·m^2/(s^2·kg)
            Cr = sc_phys["Cr"]
            A_s = sc_phys["A_s"]  # m^2
            m   = sc_phys["m"]    # kg
            # Force on satellite points away from Sun; a = -P * Cr * A/m * sun_hat
            a += -P * Cr * (A_s / m) * sun_hat

    # --- Third-body: Sun ---
    tb_cfg = fm_cfg.get("third_body", {})
    if tb_cfg.get("sun", True):
        r_sun = sun_position_eci(jd)
        a += _third_body(r, r_sun, MU_SUN)

    # --- Third-body: Moon ---
    if tb_cfg.get("moon", True):
        r_moon = moon_position_eci(jd)
        a += _third_body(r, r_moon, MU_MOON)

    return a


def _third_body(r_sat: np.ndarray, r_body: np.ndarray, mu: float) -> np.ndarray:
    """Point-mass third-body acceleration [km/s²]."""
    d = r_body - r_sat
    d_mag = float(np.linalg.norm(d))
    rb_mag = float(np.linalg.norm(r_body))
    return mu * (d / d_mag ** 3 - r_body / rb_mag ** 3)
