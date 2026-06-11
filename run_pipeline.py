#!/usr/bin/env python3
"""Run AIA L1.5 download, verify, and process steps using shared config.yaml."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from config import DEFAULT_CONFIG_NAME, load_config

SCRIPT_DIR = Path(__file__).resolve().parent
STEPS = ("all", "download", "verify", "process")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Run AIA L1.5 staging download, verify, and/or process steps."
    )
    parser.add_argument(
        "step",
        nargs="?",
        default="all",
        choices=STEPS,
        help="Pipeline step to run (default: all)",
    )
    parser.add_argument(
        "--config",
        default=None,
        help=f"Path to YAML config (default: ./{DEFAULT_CONFIG_NAME})",
    )
    return parser.parse_args()


def run_script(script_name: str, config_path: str | None) -> None:
    script_path = SCRIPT_DIR / script_name
    cmd = [sys.executable, str(script_path), "--config", config_path or str(SCRIPT_DIR / DEFAULT_CONFIG_NAME)]
    subprocess.run(cmd, check=True)


def main() -> None:
    args = parse_args()
    cfg = load_config(args.config)

    for directory in (
        cfg.reports_dir,
        cfg.staging_dir,
        cfg.verified_dir,
        cfg.processed_dir,
        cfg.tmp_dir,
    ):
        os.makedirs(directory, exist_ok=True)

    config_display = args.config or str(SCRIPT_DIR / DEFAULT_CONFIG_NAME)
    print(f"Config:      {config_display}")
    print(f"Staging:     {cfg.staging_dir}")
    print(f"Verified:    {cfg.verified_dir}")
    print(f"Processed:   {cfg.processed_dir}")
    print(f"Reports:     {cfg.reports_dir}")
    print(f"Wavelengths: {cfg.wavelengths_csv}")
    print(f"Start date:  {cfg.start_date}")
    print(f"Step:        {args.step}")
    print()

    if args.step in ("download", "all"):
        run_script("get_1p5_data_multi.py", args.config)
        if args.step == "all":
            print()

    if args.step in ("verify", "all"):
        run_script("check_downloaded_files.py", args.config)
        if args.step == "all":
            print()

    if args.step in ("process", "all"):
        run_script("process_verified_files.py", args.config)


if __name__ == "__main__":
    main()
