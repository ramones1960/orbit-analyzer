"""
GMAT API loader.

Locates the GMAT installation, generates the API startup file if needed,
and imports gmatpy into the calling namespace.  Call ``load_gmat(install_path)``
once at application startup.
"""

import os
import sys
import subprocess
import logging
import threading
from pathlib import Path

log = logging.getLogger(__name__)

_gmat_loaded = False
_gmat_module = None
_gmat_dirty = False
_gmat_lock = threading.Lock()
_gmat_startup_file: str = ""


class GmatLoader:
    """Handles GMAT Python API loading and initialisation."""

    def __init__(self, install_path: str):
        """
        Args:
            install_path: Path to the top-level GMAT installation directory
                          (the folder that contains ``bin/``, ``api/``, etc.)
        """
        self.install_path = Path(install_path).resolve()
        self.bin_path = self.install_path / "bin"
        self.api_path = self.install_path / "api"
        self.startup_file = self.bin_path / "api_startup_file.txt"
        self._loaded = False

    @staticmethod
    def get_lock():
        """Return the global GMAT API lock."""
        return _gmat_lock

    @staticmethod
    def is_dirty():
        """Return True if GMAT state is potentially unstable."""
        return _gmat_dirty

    @staticmethod
    def set_dirty(dirty: bool = True):
        """Mark GMAT state as dirty (unstable)."""
        global _gmat_dirty
        _gmat_dirty = dirty

    @staticmethod
    def reset():
        """
        Clear GMAT sandbox before a new run.

        Calls gc.collect() first so that Python wrappers for C++ GMAT objects
        from the previous run are fully destroyed before Clear() touches the
        same memory.  Falls back to a full gmat.Setup() re-initialisation if
        Clear() raises (known to happen with certain atmosphere models in some
        GMAT builds).
        """
        import gc
        global _gmat_module, _gmat_startup_file, _gmat_dirty

        if _gmat_module is None:
            return

        gc.collect()
        try:
            _gmat_module.Clear()
            _gmat_dirty = False
            log.debug("GmatLoader.reset: gmat.Clear() OK")
        except Exception as exc:
            log.warning(
                "GmatLoader.reset: gmat.Clear() raised %s – falling back to gmat.Setup()",
                exc,
            )
            if not _gmat_startup_file:
                raise RuntimeError(
                    "gmat.Clear() failed and startup file path is unavailable for re-setup"
                ) from exc
            _gmat_module.Setup(_gmat_startup_file)
            _gmat_dirty = False
            log.debug("GmatLoader.reset: gmat.Setup() fallback OK")

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def load(self):
        """
        Load the GMAT Python API.  Safe to call multiple times; subsequent
        calls are no-ops if GMAT is already loaded.

        Raises:
            FileNotFoundError: GMAT installation not found.
            ImportError: gmatpy could not be imported.
            RuntimeError: GMAT Setup() failed.
        """
        global _gmat_loaded, _gmat_module, _gmat_startup_file
        if _gmat_loaded and _gmat_module is not None:
            log.debug("GmatLoader.load: returning cached gmatpy singleton")
            self._loaded = True
            return _gmat_module
        log.info("GmatLoader.load: loading GMAT from %s", self.install_path)

        self._validate_installation()
        self._ensure_startup_file()
        gmat = self._import_gmatpy()
        self._setup_gmat(gmat)

        _gmat_loaded = True
        _gmat_module = gmat
        _gmat_startup_file = str(self.startup_file)
        self._loaded = True
        log.info("GMAT API loaded successfully from %s", self.install_path)
        return gmat

    @property
    def gmat(self):
        """Return the loaded gmatpy module (call load() first)."""
        if _gmat_module is None:
            raise RuntimeError("GMAT not loaded – call GmatLoader.load() first.")
        return _gmat_module

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _validate_installation(self):
        if not self.install_path.is_dir():
            raise FileNotFoundError(
                f"GMAT installation directory not found: {self.install_path}\n"
                "Set gmat.install_path in your config file."
            )
        if not self.bin_path.is_dir():
            raise FileNotFoundError(
                f"GMAT bin directory not found: {self.bin_path}"
            )

    def _ensure_startup_file(self):
        """Generate api_startup_file.txt if it does not exist."""
        if self.startup_file.exists():
            return

        builder = self.api_path / "BuildApiStartupFile.py"
        if not builder.exists():
            # Fallback: create a minimal startup file by patching the stock one
            stock = self.bin_path / "gmat_startup_file.txt"
            if not stock.exists():
                raise FileNotFoundError(
                    f"Cannot find GMAT startup file: {stock}"
                )
            text = stock.read_text()
            text = text.replace("..", str(self.install_path).replace("\\", "/"))
            self.startup_file.write_text(text)
            log.info("Created api_startup_file.txt (manual patch).")
            return

        log.info("Generating api_startup_file.txt via BuildApiStartupFile.py …")
        result = subprocess.run(
            [sys.executable, str(builder)],
            cwd=str(self.api_path),
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"BuildApiStartupFile.py failed:\n{result.stderr}"
            )
        if not self.startup_file.exists():
            raise RuntimeError(
                "BuildApiStartupFile.py ran but api_startup_file.txt was not created."
            )
        log.info("api_startup_file.txt generated.")

    def _import_gmatpy(self):
        """Add bin to sys.path and import gmatpy."""
        bin_str = str(self.bin_path)
        if bin_str not in sys.path:
            sys.path.insert(0, bin_str)
        try:
            import gmatpy as gmat  # noqa: F401
            return gmat
        except ImportError as exc:
            raise ImportError(
                f"Could not import gmatpy from {self.bin_path}.\n"
                f"Ensure a compatible Python version is being used.\n"
                f"Original error: {exc}"
            ) from exc

    def _setup_gmat(self, gmat):
        """Call gmat.Setup() with the API startup file."""
        startup_str = str(self.startup_file)
        try:
            gmat.Setup(startup_str)
        except Exception as exc:
            raise RuntimeError(
                f"gmat.Setup() failed with: {exc}\n"
                f"Startup file used: {startup_str}"
            ) from exc
