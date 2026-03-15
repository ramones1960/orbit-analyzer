"""
Orbital mechanics math utilities.

All angles in degrees unless noted. Distances in km, velocities in km/s.
ECI frame is Earth Mean Equator J2000 (EarthMJ2000Eq in GMAT terminology).
"""

import numpy as np
from datetime import datetime, timedelta

MU_EARTH = 398600.4418      # km^3/s^2
R_EARTH = 6378.137          # km  (WGS84 equatorial)
F_EARTH = 1 / 298.257223563 # WGS84 flattening
E2_EARTH = 2 * F_EARTH - F_EARTH ** 2  # first eccentricity squared
R_SUN = 696000.0            # km  (solar radius)


# ---------------------------------------------------------------------------
# Time helpers
# ---------------------------------------------------------------------------

def parse_gmat_epoch(epoch_str: str) -> datetime:
    """Parse a GMAT UTCGregorian epoch string (or any common date format)."""
    # normalize_gmat_epoch is defined below; call it for flexible parsing
    normalized = normalize_gmat_epoch(epoch_str)
    return datetime.strptime(normalized, "%d %b %Y %H:%M:%S.%f")


def normalize_gmat_epoch(s: str) -> str:
    """
    Accept many common date formats and return a GMAT UTCGregorian string:
    ``DD Mon YYYY HH:MM:SS.mmm``

    Accepted examples:
        "01 Aug 2027 00:00:00.000"   (already correct)
        "2027-08-01"
        "2027-08-01 12:30:00"
        "Aug 1 2027"
        "1 Aug 2027"
        "2027 Aug 1"
    """
    import re
    s = s.strip()
    # Remove ordinal suffixes (1st, 2nd, 3rd, 4th …)
    s = re.sub(r'(\d+)(st|nd|rd|th)\b', r'\1', s, flags=re.IGNORECASE)

    _FMTS = [
        "%d %b %Y %H:%M:%S.%f",
        "%d %b %Y %H:%M:%S",
        "%d %b %Y",
        "%b %d %Y %H:%M:%S.%f",
        "%b %d %Y %H:%M:%S",
        "%b %d %Y",
        "%Y %b %d %H:%M:%S.%f",
        "%Y %b %d %H:%M:%S",
        "%Y %b %d",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y",
    ]
    for fmt in _FMTS:
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%d %b %Y %H:%M:%S.") + f"{dt.microsecond // 1000:03d}"
        except ValueError:
            pass
    raise ValueError(
        f"Cannot parse epoch {s!r}. "
        "Expected format: 'DD Mon YYYY HH:MM:SS.mmm'  e.g. '01 Aug 2027 00:00:00.000'"
    )


def datetime_to_jd(dt: datetime) -> float:
    """Convert a datetime object to Julian Date."""
    y, m, d = dt.year, dt.month, dt.day
    frac = (dt.hour + dt.minute / 60.0 + dt.second / 3600.0
            + dt.microsecond / 3.6e9)
    if m <= 2:
        y -= 1
        m += 12
    A = int(y / 100)
    B = 2 - A + int(A / 4)
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + frac / 24.0 + B - 1524.5


def jd_to_datetime(jd: float) -> datetime:
    """Convert Julian Date to a datetime object."""
    jd = jd + 0.5
    Z = int(jd)
    F = jd - Z
    if Z < 2299161:
        A = Z
    else:
        alpha = int((Z - 1867216.25) / 36524.25)
        A = Z + 1 + alpha - int(alpha / 4)
    B = A + 1524
    C = int((B - 122.1) / 365.25)
    D = int(365.25 * C)
    E = int((B - D) / 30.6001)
    day_frac = B - D - int(30.6001 * E) + F
    day = int(day_frac)
    hour_frac = (day_frac - day) * 24
    hour = int(hour_frac)
    min_frac = (hour_frac - hour) * 60
    minute = int(min_frac)
    sec_frac = (min_frac - minute) * 60
    second = int(sec_frac)
    microsecond = int((sec_frac - second) * 1e6)
    month = E - 1 if E < 14 else E - 13
    year = C - 4716 if month > 2 else C - 4715
    return datetime(year, month, day, hour, minute, second, microsecond)


def jd_to_utc_str(jd: float, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Convert Julian Date to a UTC string (default: '2024-01-01 12:34:56')."""
    return jd_to_datetime(jd).strftime(fmt)


def elapsed_to_utc_str(epoch_jd: float, elapsed_sec: float,
                        fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Return the UTC string for epoch_jd + elapsed_sec."""
    return jd_to_utc_str(epoch_jd + elapsed_sec / 86400.0, fmt)


def gmst_rad(jd: float) -> float:
    """Compute Greenwich Mean Sidereal Time in radians for a given Julian Date."""
    T = (jd - 2451545.0) / 36525.0
    gmst_sec = (67310.54841
                + (876600 * 3600 + 8640184.812866) * T
                + 0.093104 * T ** 2
                - 6.2e-6 * T ** 3)
    return np.radians((gmst_sec % 86400) / 240.0)


# ---------------------------------------------------------------------------
# Coordinate transforms
# ---------------------------------------------------------------------------

def eci_to_ecef(r_eci: np.ndarray, jd: float) -> np.ndarray:
    """Rotate ECI (J2000) position vector to ECEF using GMST rotation."""
    theta = gmst_rad(jd)
    ct, st = np.cos(theta), np.sin(theta)
    R = np.array([[ct, st, 0.0], [-st, ct, 0.0], [0.0, 0.0, 1.0]])
    return R @ np.asarray(r_eci, dtype=float)


def ecef_to_geodetic(r_ecef: np.ndarray):
    """
    Convert ECEF position vector to geodetic coordinates using Bowring iteration.

    Returns:
        lat (deg), lon (deg), alt (km)
    """
    x, y, z = float(r_ecef[0]), float(r_ecef[1]), float(r_ecef[2])
    lon = np.degrees(np.arctan2(y, x))
    p = np.hypot(x, y)

    # Initial latitude estimate (spherical)
    lat = np.degrees(np.arctan2(z, p * (1.0 - E2_EARTH)))

    for _ in range(8):
        sin_lat = np.sin(np.radians(lat))
        N = R_EARTH / np.sqrt(1.0 - E2_EARTH * sin_lat ** 2)
        lat_new = np.degrees(np.arctan2(z + E2_EARTH * N * sin_lat, p))
        if abs(lat_new - lat) < 1e-12:
            break
        lat = lat_new

    sin_lat = np.sin(np.radians(lat))
    cos_lat = np.cos(np.radians(lat))
    N = R_EARTH / np.sqrt(1.0 - E2_EARTH * sin_lat ** 2)
    if abs(cos_lat) > 1e-10:
        alt = p / cos_lat - N
    else:
        alt = abs(z) / abs(sin_lat) - N * (1.0 - E2_EARTH)

    return lat, lon, alt


def eci_to_geodetic(r_eci: np.ndarray, jd: float):
    """Convert ECI position to geodetic lat/lon/alt."""
    return ecef_to_geodetic(eci_to_ecef(r_eci, jd))


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float) -> np.ndarray:
    """Convert geodetic coordinates to ECEF position vector."""
    lat = np.radians(lat_deg)
    lon = np.radians(lon_deg)
    sin_lat, cos_lat = np.sin(lat), np.cos(lat)
    N = R_EARTH / np.sqrt(1.0 - E2_EARTH * sin_lat ** 2)
    return np.array([
        (N + alt_km) * cos_lat * np.cos(lon),
        (N + alt_km) * cos_lat * np.sin(lon),
        (N * (1.0 - E2_EARTH) + alt_km) * sin_lat,
    ])


# ---------------------------------------------------------------------------
# Orbital mechanics
# ---------------------------------------------------------------------------

def state_to_keplerian(r: np.ndarray, v: np.ndarray, mu: float = MU_EARTH):
    """
    Convert Cartesian state vector to Keplerian orbital elements.

    Args:
        r: ECI position vector [km]
        v: ECI velocity vector [km/s]
        mu: Gravitational parameter [km^3/s^2]

    Returns:
        tuple: (sma [km], ecc, inc [deg], raan [deg], aop [deg], ta [deg])
    """
    r = np.asarray(r, dtype=float)
    v = np.asarray(v, dtype=float)
    r_mag = np.linalg.norm(r)
    v_mag = np.linalg.norm(v)

    h = np.cross(r, v)              # angular momentum
    h_mag = np.linalg.norm(h)

    n = np.cross([0.0, 0.0, 1.0], h)   # ascending node vector
    n_mag = np.linalg.norm(n)

    e_vec = ((v_mag ** 2 - mu / r_mag) * r - np.dot(r, v) * v) / mu
    ecc = np.linalg.norm(e_vec)

    energy = v_mag ** 2 / 2.0 - mu / r_mag
    sma = -mu / (2.0 * energy) if abs(ecc - 1.0) > 1e-8 else np.inf

    inc = np.degrees(np.arccos(np.clip(h[2] / h_mag, -1.0, 1.0)))

    if n_mag > 1e-10:
        raan = np.degrees(np.arccos(np.clip(n[0] / n_mag, -1.0, 1.0)))
        if n[1] < 0.0:
            raan = 360.0 - raan
    else:
        raan = 0.0

    if n_mag > 1e-10 and ecc > 1e-8:
        aop = np.degrees(np.arccos(np.clip(np.dot(n, e_vec) / (n_mag * ecc), -1.0, 1.0)))
        if e_vec[2] < 0.0:
            aop = 360.0 - aop
    else:
        aop = 0.0

    if ecc > 1e-8:
        ta = np.degrees(np.arccos(np.clip(np.dot(e_vec, r) / (ecc * r_mag), -1.0, 1.0)))
        if np.dot(r, v) < 0.0:
            ta = 360.0 - ta
    else:
        n_hat = n / n_mag if n_mag > 1e-10 else np.array([1.0, 0.0, 0.0])
        ta = np.degrees(np.arccos(np.clip(np.dot(n_hat, r) / r_mag, -1.0, 1.0)))
        if r[2] < 0.0:
            ta = 360.0 - ta

    return sma, ecc, inc, raan, aop, ta


# ---------------------------------------------------------------------------
# Sun position & illumination
# ---------------------------------------------------------------------------

def sun_position_eci(jd: float) -> np.ndarray:
    """
    Compute approximate Sun position in ECI (J2000) in km.
    Accuracy: ~1 arcminute (Montenbruck & Gill simplified model).
    """
    T = (jd - 2451545.0) / 36525.0
    L0 = 280.46646 + 36000.76983 * T + 0.0003032 * T ** 2   # geometric mean lon
    M = np.radians(357.52911 + 35999.05029 * T - 0.0001537 * T ** 2)
    C = ((1.914602 - 0.004817 * T - 0.000014 * T ** 2) * np.sin(M)
         + (0.019993 - 0.000101 * T) * np.sin(2 * M)
         + 0.000289 * np.sin(3 * M))
    sun_lon = np.radians(L0 + C)
    eps = np.radians(23.439291 - 0.013004 * T - 1.64e-7 * T ** 2)   # obliquity

    R_AU = 149597870.7  # km per AU
    dist_au = 1.000001018 * (1.0 - 0.016708634 ** 2) / (1.0 + 0.016708634 * np.cos(M + np.radians(C)))
    dist = dist_au * R_AU

    return np.array([
        dist * np.cos(sun_lon),
        dist * np.cos(eps) * np.sin(sun_lon),
        dist * np.sin(eps) * np.sin(sun_lon),
    ])


def beta_angle_deg(r: np.ndarray, v: np.ndarray, r_sun: np.ndarray) -> float:
    """
    Compute beta angle: angle between Sun vector and the orbit plane [deg].

    Beta = arcsin(h_hat · sun_hat)
    Range: [-90, 90]
    """
    h = np.cross(r, v)
    h_mag = np.linalg.norm(h)
    if h_mag < 1e-10:
        return 0.0
    h_hat = h / h_mag
    sun_mag = np.linalg.norm(r_sun)
    if sun_mag < 1e-10:
        return 0.0
    sun_hat = r_sun / sun_mag
    return float(np.degrees(np.arcsin(np.clip(np.dot(h_hat, sun_hat), -1.0, 1.0))))


def eclipse_state(r_sat: np.ndarray, r_sun: np.ndarray) -> int:
    """
    Determine satellite eclipse state using conical shadow model.

    Returns:
        0 = sunlit
        1 = penumbra
        2 = umbra
    """
    r_sun_mag = np.linalg.norm(r_sun)
    sun_hat = r_sun / r_sun_mag

    # Projection of satellite onto Earth-Sun direction (negative = night side)
    proj = float(np.dot(r_sat, sun_hat))
    if proj > 0.0:
        return 0   # satellite is between Earth and Sun → sunlit

    x = abs(proj)
    r_perp = float(np.linalg.norm(r_sat - proj * sun_hat))

    # Cone angles from the centre of Earth
    f_pen = (R_SUN + R_EARTH) / r_sun_mag   # penumbra half-angle sin
    f_umb = (R_SUN - R_EARTH) / r_sun_mag   # umbra half-angle sin

    r_penumbra = R_EARTH + x * f_pen
    r_umbra_limit = R_EARTH - x * f_umb

    if r_perp < r_umbra_limit:
        return 2   # umbra
    elif r_perp < r_penumbra:
        return 1   # penumbra
    return 0       # sunlit


def keplerian_to_cartesian(sma: float, ecc: float, inc_deg: float,
                           raan_deg: float, aop_deg: float, ta_deg: float,
                           mu: float = MU_EARTH):
    """
    Convert Keplerian elements to ECI Cartesian state vector.

    Args:
        sma: Semi-major axis [km]
        ecc: Eccentricity
        inc_deg, raan_deg, aop_deg, ta_deg: Angles [deg]
        mu: Gravitational parameter [km^3/s^2]

    Returns:
        r [km], v [km/s] as (3,) arrays
    """
    inc  = np.radians(inc_deg)
    raan = np.radians(raan_deg)
    aop  = np.radians(aop_deg)
    ta   = np.radians(ta_deg)

    p = sma * (1.0 - ecc ** 2)
    r_mag = p / (1.0 + ecc * np.cos(ta))

    # Perifocal frame
    r_pf = r_mag * np.array([np.cos(ta), np.sin(ta), 0.0])
    v_pf = np.sqrt(mu / p) * np.array([-np.sin(ta), ecc + np.cos(ta), 0.0])

    # Rotation matrix: perifocal → ECI
    cr, sr = np.cos(raan), np.sin(raan)
    co, so = np.cos(aop),  np.sin(aop)
    ci, si = np.cos(inc),  np.sin(inc)

    R = np.array([
        [cr*co - sr*so*ci,  -cr*so - sr*co*ci,  sr*si],
        [sr*co + cr*so*ci,  -sr*so + cr*co*ci, -cr*si],
        [so*si,              co*si,              ci   ],
    ])

    return R @ r_pf, R @ v_pf


def moon_position_eci(jd: float) -> np.ndarray:
    """
    Approximate Moon position in ECI (J2000) [km].
    Accuracy: ~1000 km  (low-precision analytical model, sufficient for third-body
    perturbations).
    """
    T   = (jd - 2451545.0) / 36525.0
    # Mean longitude, anomaly, argument of latitude (deg → rad)
    L0  = np.radians(218.3165 + 481267.8813 * T)
    M   = np.radians(134.9634 + 477198.8676 * T)
    F   = np.radians(93.2721  + 483202.0175 * T)
    D   = np.radians(297.8502 + 445267.1115 * T)

    # Ecliptic longitude (rad)
    lon = L0 + np.radians(
        6.289 * np.sin(M)
        - 1.274 * np.sin(2*D - M)
        + 0.658 * np.sin(2*D)
        - 0.214 * np.sin(2*M)
        - 0.186 * np.sin(np.radians(357.5291 + 35999.0503 * T))  # Sun mean anomaly
        - 0.114 * np.sin(2*F)
    )
    # Ecliptic latitude (rad)
    lat = np.radians(5.128 * np.sin(F) + 0.280 * np.sin(M + F) - 0.277 * np.sin(M - F))
    # Distance (km)
    dist = 385000.56 + (-20905.355 * np.cos(M)
                        - 3699.111 * np.cos(2*D - M)
                        - 2955.968 * np.cos(2*D)
                        -  569.925 * np.cos(2*M))

    eps = np.radians(23.439291 - 0.013004 * T)  # obliquity
    cos_lat = np.cos(lat)
    return np.array([
        dist * cos_lat * np.cos(lon),
        dist * (np.cos(eps) * cos_lat * np.sin(lon) - np.sin(eps) * np.sin(lat)),
        dist * (np.sin(eps) * cos_lat * np.sin(lon) + np.cos(eps) * np.sin(lat)),
    ])


def elevation_azimuth(r_sat_eci: np.ndarray, jd: float,
                      gs_lat: float, gs_lon: float, gs_alt: float):
    """
    Compute topocentric elevation and azimuth of satellite from a ground station.

    Args:
        r_sat_eci: Satellite ECI position [km]
        jd: Julian Date
        gs_lat, gs_lon: Ground station geodetic coordinates [deg]
        gs_alt: Ground station altitude [km]

    Returns:
        elevation [deg], azimuth [deg], range [km]
    """
    r_gs_ecef = geodetic_to_ecef(gs_lat, gs_lon, gs_alt)
    r_sat_ecef = eci_to_ecef(r_sat_eci, jd)

    rho_ecef = r_sat_ecef - r_gs_ecef
    rho_mag = float(np.linalg.norm(rho_ecef))

    lat_r = np.radians(gs_lat)
    lon_r = np.radians(gs_lon)
    sl, cl = np.sin(lat_r), np.cos(lat_r)
    so, co = np.sin(lon_r), np.cos(lon_r)

    # SEZ (South-East-Zenith) rotation
    R_SEZ = np.array([
        [ sl * co,  sl * so, -cl],
        [-so,        co,      0.0],
        [ cl * co,  cl * so,  sl],
    ])
    rho_sez = R_SEZ @ rho_ecef

    elevation = float(np.degrees(np.arcsin(np.clip(rho_sez[2] / rho_mag, -1.0, 1.0))))
    azimuth = float(np.degrees(np.arctan2(rho_sez[1], -rho_sez[0]))) % 360.0

    return elevation, azimuth, rho_mag
