import logging
import sys
from pathlib import Path

# Setup logging
logging.basicConfig(level=logging.DEBUG, format='%(asctime)s %(levelname)-8s %(name)s %(message)s')
log = logging.getLogger(__name__)

# Add src to path
sys.path.append(str(Path(__file__).parent / "src"))

from src.orbit_engine.gmat_loader import GmatLoader
from src.orbit_engine.propagator import OrbitPropagator

def run_propagation(config):
    loader = GmatLoader(config["gmat"]["install_path"])
    gmat = loader.load()
    prop = OrbitPropagator(gmat, config)
    try:
        df = prop.run()
        print(f"Success: {len(df)} steps")
    except Exception as e:
        print(f"Caught expected exception: {e}")

if __name__ == "__main__":
    gmat_install = r"C:\Users\samli\Documents\dev\orbit_analyzer\GMAT_R2025a"
    
    config = {
        "gmat": {"install_path": gmat_install},
        "spacecraft": {
            "name": "MySatellite",
            "epoch": "01 Apr 2027 00:00:00.000",
            "sma": 35800.0,
            "ecc": 0.001,
            "inc": 51.6,
            "raan": 0.0,
            "aop": 0.0,
            "ta": 0.0,
            "dry_mass": 100.0,
            "drag_area": 2.0,
            "cd": 2.2,
            "srp_area": 2.0,
            "cr": 1.8,
            "date_format": "UTCGregorian",
            "coordinate_system": "EarthMJ2000Eq",
            "state_type": "Keplerian"
        },
        "force_model": {
            "central_body": "Earth",
            "gravity": {"model": "JGM3", "degree": 8, "order": 8},
            "drag": {"enabled": True, "model": "JacchiaRoberts"},
            "third_body": {"moon": True, "sun": True},
            "srp": {"enabled": True}
        },
        "propagator": {
            "integrator": "RungeKutta89",
            "duration": 864000.0,
            "step_size": 600.0,
            "min_step": 600.0,
            "max_step": 2700.0,
            "accuracy": 1e-12
        }
    }

    print("--- Run 1 (should fail) ---")
    run_propagation(config)
    
    print("\n--- Run 2 (should either crash or fail at gmat.Clear()) ---")
    # Change accuracy to match the user's second attempt
    config["propagator"]["accuracy"] = 0.0001
    run_propagation(config)
    
    print("\nDone.")
