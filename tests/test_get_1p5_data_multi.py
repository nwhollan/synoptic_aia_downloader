"""Tests for get_1p5_data_multi.py (no real HTTP)."""

import argparse
import os
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from get_1p5_data_multi import (
    download_files,
    get_time_distance,
    is_numeric_folder,
    local_path_for_jsoc_url,
    parse_day_date,
    parse_args,
    resolve_download_settings,
    wavelength_already_downloaded,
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
}

JSOC_URL_0171 = (
    "https://jsoc1.stanford.edu/data/aia/synoptic/2010/05/15/H1900/"
    "AIA20100515_1952_0171.fits"
)
JSOC_URL_0094 = (
    "https://jsoc1.stanford.edu/data/aia/synoptic/2010/05/15/H1900/"
    "AIA20100515_1952_0094.fits"
)


def write_config(tmp_path: Path, data: dict | None = None) -> Path:
    config_path = tmp_path / "config.yaml"
    with config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data if data is not None else MINIMAL_CONFIG, handle)
    return config_path


@pytest.mark.parametrize(
    ("url", "download_dir", "expected_suffix"),
    [
        (
            JSOC_URL_0171,
            "/data/staging",
            "/data/staging/2010/0171/AIA20100515_1952_0171.fits",
        ),
        (
            JSOC_URL_0094,
            "./downloads",
            os.path.join(".", "downloads", "2010", "0094", "AIA20100515_1952_0094.fits"),
        ),
    ],
)
def test_local_path_for_jsoc_url(url, download_dir, expected_suffix):
    assert local_path_for_jsoc_url(url, download_dir) == expected_suffix


@pytest.mark.parametrize(
    ("time_str1", "time_str2", "expected"),
    [
        ("1952", "1952", 0),
        ("1200", "1952", 472),
        ("2300", "1952", 188),
        ("0930", "1952", 622),
        ("0000", "2359", 1439),
    ],
)
def test_get_time_distance(time_str1, time_str2, expected):
    assert get_time_distance(time_str1, time_str2) == expected


@pytest.mark.parametrize(
    ("day_url", "expected"),
    [
        ("https://jsoc1.stanford.edu/data/aia/synoptic/2010/05/15/", date(2010, 5, 15)),
        ("https://jsoc1.stanford.edu/data/aia/synoptic/2011/12/25", date(2011, 12, 25)),
    ],
)
def test_parse_day_date(day_url, expected):
    assert parse_day_date(day_url) == expected


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("2010/", True),
        ("2024/", True),
        ("H1900/", False),
        ("../", False),
        ("readme/", False),
    ],
)
def test_is_numeric_folder(href, expected):
    assert is_numeric_folder(href) is expected


def test_wavelength_already_downloaded_false_when_wl_dir_missing(tmp_path):
    assert wavelength_already_downloaded(JSOC_URL_0171, str(tmp_path)) is False


def test_wavelength_already_downloaded_false_for_unparseable_basename(tmp_path):
    bad_url = (
        "https://jsoc1.stanford.edu/data/aia/synoptic/2010/05/15/H1900/"
        "not_a_valid_name.fits"
    )
    assert wavelength_already_downloaded(bad_url, str(tmp_path)) is False


def test_wavelength_already_downloaded_false_when_no_matching_file(tmp_path):
    dest = local_path_for_jsoc_url(JSOC_URL_0171, str(tmp_path))
    wl_dir = os.path.dirname(dest)
    os.makedirs(wl_dir, exist_ok=True)
    (Path(wl_dir) / "AIA20100515_1952_0094.fits").write_text("other band", encoding="utf-8")
    assert wavelength_already_downloaded(JSOC_URL_0171, str(tmp_path)) is False


def test_wavelength_already_downloaded_true_when_matching_file_exists(tmp_path):
    dest = local_path_for_jsoc_url(JSOC_URL_0171, str(tmp_path))
    wl_dir = os.path.dirname(dest)
    os.makedirs(wl_dir, exist_ok=True)
    (Path(wl_dir) / "AIA20100515_1952_0171.fits").write_bytes(b"fits")
    assert wavelength_already_downloaded(JSOC_URL_0171, str(tmp_path)) is True


def test_download_files_noop_for_empty_urls(tmp_path):
    with patch("get_1p5_data_multi.download_file") as mock_download:
        download_files([], str(tmp_path))
    mock_download.assert_not_called()


def test_download_files_skips_existing_without_downloading(tmp_path):
    dest = local_path_for_jsoc_url(JSOC_URL_0171, str(tmp_path))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    Path(dest).write_bytes(b"existing")

    with patch("get_1p5_data_multi.download_file") as mock_download:
        download_files([JSOC_URL_0171], str(tmp_path), skip_existing=True)

    mock_download.assert_not_called()


@patch("get_1p5_data_multi.download_file")
def test_download_files_downloads_only_missing_wavelengths(mock_download, tmp_path):
    existing_dest = local_path_for_jsoc_url(JSOC_URL_0171, str(tmp_path))
    os.makedirs(os.path.dirname(existing_dest), exist_ok=True)
    Path(existing_dest).write_bytes(b"existing")

    download_files(
        [JSOC_URL_0171, JSOC_URL_0094],
        str(tmp_path),
        skip_existing=True,
    )

    mock_download.assert_called_once()
    called_url, called_path = mock_download.call_args[0]
    assert called_url == JSOC_URL_0094
    assert called_path == local_path_for_jsoc_url(JSOC_URL_0094, str(tmp_path))


@patch("get_1p5_data_multi.download_file")
def test_download_files_skip_existing_false_downloads_all(mock_download, tmp_path):
    existing_dest = local_path_for_jsoc_url(JSOC_URL_0171, str(tmp_path))
    os.makedirs(os.path.dirname(existing_dest), exist_ok=True)
    Path(existing_dest).write_bytes(b"existing")

    download_files([JSOC_URL_0171], str(tmp_path), skip_existing=False)

    mock_download.assert_called_once()
    called_url, called_path = mock_download.call_args[0]
    assert called_url == JSOC_URL_0171
    assert called_path == existing_dest


def test_resolve_download_settings_from_config(tmp_path):
    config_path = write_config(tmp_path)
    args = argparse.Namespace(
        config=str(config_path),
        download_dir=None,
        start_date=None,
        report=None,
        target_time=None,
        wavelengths=None,
        dry_run=False,
    )

    (
        download_dir,
        target_time,
        desired_wavelengths,
        start_date,
        report_path,
        synoptic_base_url,
        time_window,
    ) = resolve_download_settings(args)

    assert download_dir.endswith("/data/staging")
    assert target_time == "1952"
    assert desired_wavelengths == ("0094", "0171")
    assert start_date == date(2010, 5, 14)
    assert report_path.endswith(f"/data/reports/download_{date.today().isoformat()}.log")
    assert synoptic_base_url == "https://jsoc1.stanford.edu/data/aia/synoptic/"
    assert time_window == ("H1200/", "H1900/")


def test_resolve_download_settings_applies_cli_overrides(tmp_path):
    config_path = write_config(tmp_path)
    args = argparse.Namespace(
        config=str(config_path),
        download_dir="./custom/staging",
        start_date="2020-01-01",
        report="/tmp/custom.log",
        target_time="2000",
        wavelengths="0094,193",
        dry_run=False,
    )

    (
        download_dir,
        target_time,
        desired_wavelengths,
        start_date,
        report_path,
        _synoptic_base_url,
        _time_window,
    ) = resolve_download_settings(args)

    assert download_dir.endswith("/custom/staging")
    assert target_time == "2000"
    assert desired_wavelengths == ("0094", "0193")
    assert start_date == date(2020, 1, 1)
    assert report_path == "/tmp/custom.log"


def test_parse_args_defaults(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["get_1p5_data_multi.py"],
    )
    args = parse_args()
    assert args.config is None
    assert args.download_dir is None
    assert args.dry_run is False


def test_parse_args_accepts_overrides(monkeypatch, tmp_path):
    config_path = write_config(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "get_1p5_data_multi.py",
            "--config",
            str(config_path),
            "--download-dir",
            "./out",
            "--start-date",
            "2015-06-01",
            "--target-time",
            "2100",
            "--wavelengths",
            "171,304",
            "--report",
            "/tmp/report.log",
            "--dry-run",
        ],
    )
    args = parse_args()
    assert args.config == str(config_path)
    assert args.download_dir == "./out"
    assert args.start_date == "2015-06-01"
    assert args.target_time == "2100"
    assert args.wavelengths == "171,304"
    assert args.report == "/tmp/report.log"
    assert args.dry_run is True
