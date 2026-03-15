"""
Coordinate frame transformations.

Frames supported:
  J2000  – Geocentric ECI, equinox J2000 (native propagator frame)
  MOD    – Mean of Date  (J2000 + IAU 1976 precession)
  TOD    – True of Date  (MOD + IAU 1980 nutation, dominant terms)
  ITRF   – International Terrestrial Reference Frame (Earth-fixed)

All state vectors are numpy arrays shape (3,), units km / km/s.
transform_df() operates on the full propagation DataFrame.
"""

import math
import numpy as np

OMEGA_EARTH = 7.292115e-5  # rad/s


def _rot_x(a):
    """3x3 rotation matrix about X axis by angle a (radians)."""
    ca, sa = math.cos(a), math.sin(a)
    return np.array([
        [1.0,  0.0,  0.0],
        [0.0,   ca,   sa],
        [0.0,  -sa,   ca],
    ])


def _rot_y(a):
    """3x3 rotation matrix about Y axis by angle a (radians)."""
    ca, sa = math.cos(a), math.sin(a)
    return np.array([
        [ ca,  0.0,  -sa],
        [0.0,  1.0,  0.0],
        [ sa,  0.0,   ca],
    ])


def _rot_z(a):
    """3x3 rotation matrix about Z axis by angle a (radians)."""
    ca, sa = math.cos(a), math.sin(a)
    return np.array([
        [ ca,   sa,  0.0],
        [-sa,   ca,  0.0],
        [0.0,  0.0,  1.0],
    ])


def _precession_matrix(jd: float) -> np.ndarray:
    """IAU 1976 precession: J2000 -> MOD."""
    T = (jd - 2451545.0) / 36525.0
    # arc-seconds
    zeta_A  = ((2306.2181 + (1.39656 - 0.000139*T)*T)*T
               + (0.30188 - 0.000344*T)*T**2 + 0.017998*T**3)
    theta_A = ((2004.3109 - (0.85330 + 0.000217*T)*T)*T
               - (0.42665 + 0.000217*T)*T**2 - 0.041775*T**3)
    z_A     = ((2306.2181 + (1.39656 - 0.000139*T)*T)*T
               + (1.09468 + 0.000066*T)*T**2 + 0.018203*T**3)
    za  = math.radians(zeta_A  / 3600.0)
    th  = math.radians(theta_A / 3600.0)
    z   = math.radians(z_A     / 3600.0)
    return _rot_z(-z) @ _rot_y(th) @ _rot_z(-za)


def _nutation_angles(jd):
    """Returns (dpsi_rad, deps_rad, eps0_rad) using 4 dominant IAU 1980 terms."""
    T = (jd - 2451545.0) / 36525.0
    eps0 = math.radians((84381.448 - 46.8150*T - 0.00059*T**2 + 0.001813*T**3) / 3600.0)
    Om = math.radians((125.04452 - 1934.136261*T) % 360.0)
    F  = math.radians((93.27191  + 483202.01753*T) % 360.0)
    D  = math.radians((297.85036 + 445267.11148*T) % 360.0)
    # dominant nutation terms (arcsec)
    dpsi = ((-17.20 - 0.1742*T)*math.sin(Om)
            + (-1.317 - 0.0131*T)*math.sin(2*(F - D + Om))
            + (-0.2274 - 0.0022*T)*math.sin(2*(F + Om))
            + 0.2062*math.sin(2*Om))
    deps = ((9.2025 + 0.0089*T)*math.cos(Om)
            + (0.5736 - 0.0031*T)*math.cos(2*(F - D + Om))
            + (0.0977 - 0.0010*T)*math.cos(2*(F + Om))
            - 0.0895*math.cos(2*Om))
    return math.radians(dpsi/3600.0), math.radians(deps/3600.0), eps0


def _nutation_matrix(jd):
    dpsi, deps, eps0 = _nutation_angles(jd)
    eps = eps0 + deps
    return _rot_x(-eps) @ _rot_z(-dpsi) @ _rot_x(eps0)


def _gast(jd):
    """Greenwich Apparent Sidereal Time [rad]."""
    T = (jd - 2451545.0) / 36525.0
    gmst_deg = (280.46061837
                + 360.98564736629*(jd - 2451545.0)
                + 0.000387933*T**2
                - T**3/38710000.0) % 360.0
    dpsi, _, eps0 = _nutation_angles(jd)
    eq_eq = math.degrees(dpsi * math.cos(eps0))
    return math.radians((gmst_deg + eq_eq) % 360.0)


def _full_matrix_itrf(jd):
    P = _precession_matrix(jd)
    N = _nutation_matrix(jd)
    theta = _gast(jd)
    W = _rot_z(theta)
    return W @ N @ P


def j2000_to_mod(r, v, jd):
    P = _precession_matrix(jd)
    return P @ r, P @ v


def j2000_to_tod(r, v, jd):
    M = _nutation_matrix(jd) @ _precession_matrix(jd)
    return M @ r, M @ v


def j2000_to_itrf(r, v, jd):
    M = _full_matrix_itrf(jd)
    r_itrf = M @ r
    omega = np.array([0.0, 0.0, OMEGA_EARTH])
    v_itrf = M @ v - np.cross(omega, r_itrf)
    return r_itrf, v_itrf


def transform_df(df, frame: str):
    """
    Return (r_arr, v_arr) numpy arrays (shape Nx3) in the requested frame.
    frame: 'J2000' | 'MOD' | 'TOD' | 'ITRF'
    """
    r_arr = df[['x', 'y', 'z']].values.astype(float)
    v_arr = df[['vx', 'vy', 'vz']].values.astype(float)
    if frame == 'J2000':
        return r_arr, v_arr
    fn = {'MOD': j2000_to_mod, 'TOD': j2000_to_tod, 'ITRF': j2000_to_itrf}[frame]
    jds = df['epoch_jd'].values
    r_out = np.empty_like(r_arr)
    v_out = np.empty_like(v_arr)
    for i in range(len(df)):
        r_out[i], v_out[i] = fn(r_arr[i], v_arr[i], float(jds[i]))
    return r_out, v_out
