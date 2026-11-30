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
    if Path("results/phase_c_eval.csv").exists():
        run("analysis/analyze_phase_c.py", ["--input", "results/phase_c_eval.csv"])
    elif Path("results/phase_c_dryrun.csv").exists():
        run("analysis/analyze_phase_c.py", ["--input", "results/phase_c_dryrun.csv"])
    else:
        print("[Info] results/phase_c_eval.csv not yet present — run Phase C in Ubuntu VM, then re-run this script.")


if __name__ == "__main__":
    main()
