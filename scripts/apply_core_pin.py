#!/usr/bin/env python3
"""Join script_parts and execute the full apply patch."""
from pathlib import Path
import sys
here = Path(__file__).resolve().parent
parts = sorted(here.joinpath("script_parts").glob("part*.txt"), key=lambda p: int(p.stem.replace("part","")))
code = "".join(p.read_text() for p in parts)
ns = {"__name__": "__main__", "__file__": str(here / "apply_core_pin_full.py")}
exec(compile(code, "apply_core_pin_full.py", "exec"), ns)
