"""
Orbit propagation engine wrapping the GMAT Python API.

Usage::

    loader = GmatLoader(config["gmat"]["install_path"])
    gmat   = loader.load()

    prop   = OrbitPropagator(gmat, config)
    df     = prop.run(progress_callback=lambda pct, msg: print(pct, msg))
"""

import logging
from datetime import timedelta
from pathlib import Path
from typing import Callable, Optional
import time

import numpy as np
import pandas as pd

from .math_utils import (
    parse_gmat_epoch,
    normalize_gmat_epoch,
    datetime_to_jd,
    state_to_keplerian,
    eci_to_geodetic,
    sun_position_eci,
    beta_angle_deg,
    eclipse_state,
)
from .gmat_loader import GmatLoader

log = logging.getLogger(__name__)

# Map config integrator names to GMAT object names
_INTEGRATOR_MAP = {
    "PrinceDormand78": "PrinceDormand78",
    "RungeKutta89": "RungeKutta89",
    "AdamsBashforthMoulton": "AdamsBashforthMoulton",
    "DormandElMikkawy45": "DormandElMikkawy45",
}

# Gravity model filename mapping (relative to GMAT data/gravity/earth/)
_GRAVITY_FILES = {
    "JGM2": "JGM2.cof",
    "JGM3": "JGM3.cof",
    "EGM96": "EGM96.cof",
    "GGM02C": "GGM02C.cof",
}


class OrbitPropagator:
    """
    Wraps the GMAT API to propagate a spacecraft and return a tidy DataFrame.

    DataFrame columns
    -----------------
    elapsed_sec, epoch_jd,
    x, y, z  [km ECI],  vx, vy, vz  [km/s ECI],
    sma [km], ecc, inc [deg], raan [deg], aop [deg], ta [deg],
    lat [deg], lon [deg], alt [km],
    beta_angle [deg], eclipse (0=sun/1=pen/2=umb)
    """

    def __init__(self, gmat, config: dict):
        """
        Args:
            gmat:   The imported gmatpy module (from GmatLoader.load()).
            config: Full application config dict (loaded from YAML).
        """
        self._gmat = gmat
        self._cfg = config
        self._gmat_install = Path(config["gmat"]["install_path"]).resolve()
        # Use full timestamp + random element for unique run ID
        self._run_id = f"{int(time.time())}_{id(self) % 1000}"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(self, progress_callback: Optional[Callable[[float, str], None]] = None
            ) -> pd.DataFrame:
        """
        Run the orbit propagation and return results as a DataFrame.

        Args:
            progress_callback: Optional callable(percent: float, message: str).

        Returns:
            pd.DataFrame with one row per output step.

        Raises:
            RuntimeError: If GMAT initialisation or propagation fails.
        """
        gmat = self._gmat

        def _cb(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        sc_cfg   = self._cfg.get("spacecraft", {})
        prop_cfg = self._cfg.get("propagator", {})
        log.info(
            "OrbitPropagator.run: s/c=%s  epoch=%s  duration=%.0f s  step=%.0f s  integrator=%s",
            sc_cfg.get("name"), sc_cfg.get("epoch"),
            prop_cfg.get("duration", 0), prop_cfg.get("step_size", 0),
            prop_cfg.get("integrator", "PrinceDormand78"),
        )

        _cb(0.0, "Clearing GMAT state …")
        lock = GmatLoader.get_lock()
        log.debug("run: calling gmat.Clear()")
        try:
            with lock:
                if GmatLoader.is_dirty():
                    log.warning("run: GMAT state is dirty – SKIPPING Clear() to avoid crash")
                else:
                    gmat.Clear()
                    log.debug("run: gmat.Clear() OK")
            GmatLoader.set_dirty(False)
        except Exception as exc:
            log.warning("run: gmat.Clear() raised %s – continuing", exc)
            GmatLoader.set_dirty(True)

        _cb(2.0, "Building spacecraft …")
        log.debug("run: _build_spacecraft()")
        sc = self._build_spacecraft()
        log.debug("run: spacecraft object created")

        _cb(5.0, "Building force model …")
        log.debug("run: _build_force_model()")
        fm = self._build_force_model()
        log.debug("run: force model object created")

        _cb(8.0, "Building propagator …")
        prop_cfg = self._cfg["propagator"]
        integrator_name = _INTEGRATOR_MAP.get(
            prop_cfg.get("integrator", "PrinceDormand78"), "PrinceDormand78"
        )
        log.debug("run: constructing Propagator with integrator=%s", integrator_name)
        pdprop    = gmat.Construct("Propagator", f"PDProp_{self._run_id}")
        gator_obj = gmat.Construct(integrator_name, f"Gator_{self._run_id}")
        pdprop.SetReference(gator_obj)
        pdprop.SetReference(fm)
        pdprop.SetField("InitialStepSize", float(prop_cfg.get("step_size", 60.0)))
        pdprop.SetField("Accuracy",        float(prop_cfg.get("accuracy", 1e-12)))
        pdprop.SetField("MinStep",         float(prop_cfg.get("min_step", 0.001)))
        pdprop.SetField("MaxStep",         float(prop_cfg.get("max_step", 2700.0)))
        log.debug("run: propagator configured")

        _cb(10.0, "Initialising GMAT …")
        log.debug("run: calling gmat.Initialize()")
        with lock:
            gmat.Initialize()
        log.debug("run: gmat.Initialize() OK")

        pdprop.AddPropObject(sc)
        pdprop.PrepareInternals()
        gator = pdprop.GetPropagator()
        log.debug("run: gator ready – type=%s", type(gator).__name__)

        _cb(12.0, "Propagating …")
        log.info("run: starting propagation loop")
        records = self._propagate(gator, sc, prop_cfg, _cb)
        log.info("run: propagation loop done – %d records", len(records))

        _cb(100.0, "Done.")
        return pd.DataFrame(records)

    # ------------------------------------------------------------------
    # GMAT object construction helpers
    # ------------------------------------------------------------------

    def _build_spacecraft(self):
        gmat = self._gmat
        sc_cfg = self._cfg["spacecraft"]

        sc = gmat.Construct("Spacecraft", f"{sc_cfg.get('name', 'SC')}_{self._run_id}")
        sc.SetField("DateFormat",        str(sc_cfg.get("date_format", "UTCGregorian")))
        raw_epoch = str(sc_cfg.get("epoch", "01 Jan 2024 00:00:00.000"))
        normalised = normalize_gmat_epoch(raw_epoch)
        log.debug("_build_spacecraft: raw_epoch=%r  normalised=%r", raw_epoch, normalised)
        sc.SetField("Epoch",             normalised)
        sc.SetField("CoordinateSystem",  str(sc_cfg.get("coordinate_system", "EarthMJ2000Eq")))
        sc.SetField("DisplayStateType",  str(sc_cfg.get("state_type", "Keplerian")))

        sc.SetField("SMA",  float(sc_cfg.get("sma",  6778.0)))
        sc.SetField("ECC",  float(sc_cfg.get("ecc",  0.001)))
        sc.SetField("INC",  float(sc_cfg.get("inc",  51.6)))
        sc.SetField("RAAN", float(sc_cfg.get("raan", 0.0)))
        sc.SetField("AOP",  float(sc_cfg.get("aop",  0.0)))
        sc.SetField("TA",   float(sc_cfg.get("ta",   0.0)))

        sc.SetField("DryMass",  float(sc_cfg.get("dry_mass", 100.0)))
        sc.SetField("DragArea", float(sc_cfg.get("drag_area", 2.0)))
        sc.SetField("Cd",       float(sc_cfg.get("cd", 2.2)))
        sc.SetField("SRPArea",  float(sc_cfg.get("srp_area", 2.0)))
        sc.SetField("Cr",       float(sc_cfg.get("cr", 1.8)))

        return sc

    def _build_force_model(self):
        gmat = self._gmat
        fm_cfg = self._cfg["force_model"]
        gravity_data_path = str(self._gmat_install / "data" / "gravity" / "earth")

        fm = gmat.Construct("ForceModel", f"FM_{self._run_id}")
        fm.SetField("CentralBody", str(fm_cfg.get("central_body", "Earth")))

        # --- Gravity ---
        grav_cfg = fm_cfg.get("gravity", {})
        grav_model = grav_cfg.get("model", "JGM3")
        grav_file = _GRAVITY_FILES.get(grav_model, "JGM3.cof")
        earthgrav = gmat.Construct("GravityField", f"EarthGrav_{self._run_id}")
        earthgrav.SetField("BodyName",      "Earth")
        earthgrav.SetField("PotentialFile", f"{gravity_data_path}/{grav_file}")
        earthgrav.SetField("Degree",        int(grav_cfg.get("degree", 8)))
        earthgrav.SetField("Order",         int(grav_cfg.get("order", 8)))
        fm.AddForce(earthgrav)

        # --- Third-body ---
        tb_cfg = fm_cfg.get("third_body", {})
        if tb_cfg.get("moon", True):
            moon = gmat.Construct("PointMassForce", f"MoonGrav_{self._run_id}")
            moon.SetField("BodyName", "Luna")
            fm.AddForce(moon)
        if tb_cfg.get("sun", True):
            sun = gmat.Construct("PointMassForce", f"SunGrav_{self._run_id}")
            sun.SetField("BodyName", "Sun")
            fm.AddForce(sun)
        for body, gmat_name in [("jupiter", "Jupiter"), ("venus", "Venus")]:
            if tb_cfg.get(body, False):
                pb = gmat.Construct("PointMassForce", f"{gmat_name}Grav_{self._run_id}")
                pb.SetField("BodyName", gmat_name)
                fm.AddForce(pb)

        # --- Drag ---
        drag_cfg = fm_cfg.get("drag", {})
        if drag_cfg.get("enabled", True):
            drag_model_name = drag_cfg.get("model", "JacchiaRoberts")
            drag = gmat.Construct("DragForce", f"Drag_{self._run_id}")
            drag.SetField("AtmosphereModel", drag_model_name)
            atmos = gmat.Construct(drag_model_name, f"Atmos_{self._run_id}")
            drag.SetReference(atmos)
            fm.AddForce(drag)

        # --- SRP ---
        srp_cfg = fm_cfg.get("srp", {})
        if srp_cfg.get("enabled", True):
            srp = gmat.Construct("SolarRadiationPressure", f"SRP_{self._run_id}")
            fm.AddForce(srp)

        return fm

    # ------------------------------------------------------------------
    # Propagation loop
    # ------------------------------------------------------------------

    def _propagate(self, gator, sc, prop_cfg: dict, cb) -> list:
        sc_cfg = self._cfg["spacecraft"]
        maneuvers = self._cfg.get("maneuvers", []) or []

        step_size = float(prop_cfg.get("step_size", 60.0))
        duration  = float(prop_cfg.get("duration",  86400.0))
        n_steps   = int(duration / step_size)
        log.info("_propagate: n_steps=%d  step=%.1f s  duration=%.1f s  maneuvers=%d",
                 n_steps, step_size, duration, len(maneuvers))

        # Parse epoch
        epoch_str = str(sc_cfg.get("epoch", "01 Jan 2024 00:00:00.000"))
        epoch_dt = parse_gmat_epoch(epoch_str)
        epoch_jd0 = datetime_to_jd(epoch_dt)

        # Sort maneuvers by time
        maneuvers = sorted(maneuvers, key=lambda m: float(m.get("time", 0.0)))
        maneuver_idx = 0

        records = []

        for step_num in range(n_steps + 1):
            elapsed = step_num * step_size
            jd = epoch_jd0 + elapsed / 86400.0

            # Apply any pending maneuvers before this step
            while maneuver_idx < len(maneuvers):
                m = maneuvers[maneuver_idx]
                if float(m.get("time", 0.0)) <= elapsed:
                    self._apply_maneuver(gator, m)
                    maneuver_idx += 1
                else:
                    break

            # Step (skip step for t=0)
            if step_num > 0:
                try:
                    with GmatLoader.get_lock():
                        gator.Step(step_size)
                except Exception as exc:
                    # Catch altitude limits and other API exceptions
                    msg = str(exc)
                    if "altitudes below 100 km" in msg or "Atmosphere model exception" in msg:
                        log.warning("Satellite re-entry detected (alt < 100km) at t=%.1f s. Stopping propagation.", elapsed)
                        break
                    if "Accuracy settings will be violated" in msg:
                        log.warning("Accuracy violation at t=%.1f s. Stopping propagation.", elapsed)
                        GmatLoader.set_dirty(True)
                        break
                    
                    # For other API exceptions, mark dirty and re-raise
                    GmatLoader.set_dirty(True)
                    raise

            state = list(gator.GetState())
            r = np.array(state[0:3])
            v = np.array(state[3:6])

            sma, ecc, inc, raan, aop, ta = state_to_keplerian(r, v)
            lat, lon, alt = eci_to_geodetic(r, jd)
            r_sun = sun_position_eci(jd)
            beta = beta_angle_deg(r, v, r_sun)
            ecl = eclipse_state(r, r_sun)

            records.append({
                "elapsed_sec": elapsed,
                "epoch_jd":    jd,
                "x": r[0], "y": r[1], "z": r[2],
                "vx": v[0], "vy": v[1], "vz": v[2],
                "sma":  sma,  "ecc":  ecc,  "inc":  inc,
                "raan": raan, "aop":  aop,  "ta":   ta,
                "lat": lat, "lon": lon, "alt": alt,
                "beta_angle": beta,
                "eclipse":    ecl,
            })

            # Progress callback every ~5%
            if step_num % max(1, n_steps // 20) == 0:
                pct = 12.0 + 86.0 * step_num / max(1, n_steps)
                cb(pct, f"Propagating … {elapsed/3600:.1f} / {duration/3600:.1f} h")

        return records

    def _apply_maneuver(self, gator, maneuver: dict):
        """
        Apply an impulsive maneuver by directly modifying the propagator state.

        VNB-frame maneuvers are converted to ECI before application.
        """
        state = list(gator.GetState())
        r = np.array(state[0:3])
        v = np.array(state[3:6])

        dv_raw = np.array([
            float(maneuver.get("dv_x", 0.0)),
            float(maneuver.get("dv_y", 0.0)),
            float(maneuver.get("dv_z", 0.0)),
        ])

        coord_sys = str(maneuver.get("coordinate_system", "VNB")).upper()

        if coord_sys == "VNB":
            dv_eci = self._vnb_to_eci(r, v, dv_raw)
        else:
            # Assume ECI
            dv_eci = dv_raw

        new_v = v + dv_eci
        new_state = list(r) + list(new_v)
        gator.SetState(new_state)
        log.info("Maneuver '%s' applied: ΔV=%.4f km/s (ECI)",
                 maneuver.get("name", "?"), float(np.linalg.norm(dv_eci)))

    @staticmethod
    def _vnb_to_eci(r: np.ndarray, v: np.ndarray,
                    dv_vnb: np.ndarray) -> np.ndarray:
        """Convert a ΔV from VNB (Velocity-Normal-Binormal) frame to ECI."""
        v_hat = v / np.linalg.norm(v)
        h = np.cross(r, v)
        n_hat = h / np.linalg.norm(h)
        b_hat = np.cross(v_hat, n_hat)
        R = np.column_stack([v_hat, n_hat, b_hat])
        return R @ dv_vnb
