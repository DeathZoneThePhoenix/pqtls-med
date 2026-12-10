#!/usr/bin/env python3
"""Master analysis runner for PQTLS-Med (D1, D2, D3)."""

import subprocess
import sys
from pathlib import Path


def run(script, extra=None):
    cmd = [sys.executable, script] + (extra or [])
    print(f">>> Running {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def main():
    run("analysis/analyze_phase_a.py")
    run("analysis/analyze_phase_b.py")
    if Path("results_v3/phase_c_eval.csv").exists():
        run("analysis/analyze_phase_c.py", ["--input", "results_v3/phase_c_eval.csv"])
    elif Path("results_v2/phase_c_eval.csv").exists():
        run("analysis/analyze_phase_c.py", ["--input", "results_v2/phase_c_eval.csv"])
    else:
        print("[Info] results_v3/phase_c_eval.csv not yet present.")


if __name__ == "__main__":
    main()
