"""Compatibility entry for the current full UI validation."""
from pathlib import Path
import runpy
if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("ui_v4_check.py")), run_name="__main__")
