"""Tests for process_verified_files.py (no real FITS/aiapy I/O)."""

import argparse
import os
import sys
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from process_verified_files import (
    correct_image_data,
    iter_verified_fits,
    normalize_exposure_time,
    resolve_process_settings,
)

MINIMAL_CONFIG = {
    "staging_dir": "./data/staging",
    "verified_dir": "./data/verified",
    "processed_dir": "./data/processed",
    "reports_dir": "./data/reports",
    "tmp_dir": "./data/tmp",
    "wavelengths": ["94", "171"],
    "target_time": "1952",
    "start_date": "2010-05-14",
    "synoptic_base_url": "https://jsoc1.stanford.edu/data/aia/synoptic",
    "time_window": ["H1200", "H1900/"],
    "downscale": True,
}


def write_config(tmp_path: Path, data: dict | None = None) -> Path:
    config_path = tmp_path / "config.yaml"
    with config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data if data is not None else MINIMAL_CONFIG, handle)
    return config_path


def test_normalize_exposure_time_clamps_small_values():
    assert normalize_exposure_time(1e-3) == 1e-2
    assert normalize_exposure_time(2.5) == 2.5


@patch("process_verified_files.degradation", return_value=1.5)
def test_correct_image_data_applies_exposure_and_degradation(mock_degradation):
    header = {
        "WAVELNTH": 171.0,
        "DATE-OBS": "2010-05-15T19:52:00",
        "EXPTIME": 2.0,
    }
    raw_data = np.array([[10.0, 20.0], [30.0, 40.0]])
    table = MagicMock()

    corrected = correct_image_data(raw_data, header, table)

    mock_degradation.assert_called_once()
    assert corrected.tolist() == [[10 / 3.0, 20 / 3.0], [30 / 3.0, 40 / 3.0]]


def test_iter_verified_fits_yields_matching_files(tmp_path):
    verified_dir = tmp_path / "verified"
    fits_path = verified_dir / "2010" / "0171" / "AIA20100515_1952_0171.fits"
    other_wl = verified_dir / "2010" / "0094" / "AIA20100515_1952_0094.fits"
    old_day = verified_dir / "2010" / "0171" / "AIA20100513_1952_0171.fits"
    for path in (fits_path, other_wl, old_day):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fits")

    found = list(
        iter_verified_fits(
            str(verified_dir),
            ("0171",),
            start_date=date(2010, 5, 14),
        )
    )

    assert found == [str(fits_path)]


def test_iter_verified_fits_missing_dir_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="Verified directory not found"):
        list(iter_verified_fits(str(tmp_path / "missing"), ("0171",)))


def test_resolve_process_settings_from_config(tmp_path):
    config_path = write_config(tmp_path)
    args = argparse.Namespace(
        config=str(config_path),
        verified_dir=None,
        processed_dir=None,
        start_date=None,
        wavelengths=None,
        report=None,
        no_downscale=False,
    )

    (
        verified_dir,
        processed_dir,
        wavelengths,
        start_date,
        report_path,
        downscale,
    ) = resolve_process_settings(args)

    assert verified_dir.endswith("/data/verified")
    assert processed_dir.endswith("/data/processed")
    assert wavelengths == ("0094", "0171")
    assert start_date == date(2010, 5, 14)
    assert report_path.endswith(f"/data/reports/process_{date.today().isoformat()}.log")
    assert downscale is True


def test_resolve_process_settings_applies_cli_overrides(tmp_path):
    config_path = write_config(tmp_path)
    args = argparse.Namespace(
        config=str(config_path),
        verified_dir="./custom/verified",
        processed_dir="./custom/processed",
        start_date="2020-01-01",
        wavelengths="0094,193",
        report="/tmp/custom.log",
        no_downscale=True,
    )

    (
        verified_dir,
        processed_dir,
        wavelengths,
        start_date,
        report_path,
        downscale,
    ) = resolve_process_settings(args)

    assert verified_dir.endswith("/custom/verified")
    assert processed_dir.endswith("/custom/processed")
    assert wavelengths == ("0094", "0193")
    assert start_date == date(2020, 1, 1)
    assert report_path == "/tmp/custom.log"
    assert downscale is False
