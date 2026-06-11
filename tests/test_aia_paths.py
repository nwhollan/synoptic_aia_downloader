"""Tests for aia_paths.py."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aia_paths import (
    date_from_filename,
    file_matches_day_wl,
    local_path_for_aia_basename,
    local_path_for_processed_hdf5,
    parse_aia_filename,
    processed_hdf5_basename,
    processed_wavelength_label,
    wl_folder_from_basename,
)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("AIA20100514_1952_0171.fits", ("20100514", "1952", "0171")),
        ("AIA20111225_2000_0094.fits", ("20111225", "2000", "0094")),
        ("AIA20230601_1952_0304.fits", ("20230601", "1952", "0304")),
    ],
)
def test_parse_aia_filename_valid(filename, expected):
    assert parse_aia_filename(filename) == expected


@pytest.mark.parametrize(
    "filename",
    [
        "AIA20100514_1952_0171",           # missing .fits
        "AIA_1952_20100514.fits",          # old underscore-after-AIA format
        "sdoaia20100514_1952_0171.fits",   # JSOC-style prefix
        "AIA2010051_1952_0171.fits",       # date too short
        "AIA20100514_195_0171.fits",       # time too short
        "AIA20100514_1952_171.fits",       # wavelength too short
        "AIA20100514_1952_0171_extra.fits",  # too many underscore segments
        "not_a_fits_file.txt",
        "",
    ],
)
def test_parse_aia_filename_invalid(filename):
    assert parse_aia_filename(filename) is None


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("AIA20100514_1952_0171.fits", "20100514"),
        ("AIA20111225_2000_0094.fits", "20111225"),
        ("AIA20230601_1952_0304.fits", "20230601"),
    ],
)
def test_date_from_filename_valid(filename, expected):
    assert date_from_filename(filename) == expected


@pytest.mark.parametrize(
    "filename",
    [
        "AIA20100514_1952_0171",
        "AIA_1952_20100514.fits",
        "sdoaia20100514_1952_0171.fits",
        "not_a_fits_file.txt",
        "",
    ],
)
def test_date_from_filename_invalid(filename):
    assert date_from_filename(filename) is None


@pytest.mark.parametrize(
    ("basename", "expected"),
    [
        ("AIA20100514_1952_0171.fits", "0171"),
        ("AIA20111225_2000_0094.fits", "0094"),
        ("AIA20230601_1952_0304.fits", "0304"),
    ],
)
def test_wl_folder_from_basename_valid(basename, expected):
    assert wl_folder_from_basename(basename) == expected


@pytest.mark.parametrize(
    "basename",
    [
        "AIA20100514_1952_0171",
        "not_a_fits_file.txt",
        "",
    ],
)
def test_wl_folder_from_basename_invalid(basename):
    with pytest.raises(ValueError, match="Not an AIA synoptic FITS basename"):
        wl_folder_from_basename(basename)


@pytest.mark.parametrize(
    ("name", "date_string", "wl_folder", "expected"),
    [
        ("AIA20100514_1952_0171.fits", "20100514", "0171", True),
        ("AIA20100514_1952_0171.fits", "20100514", "171", False),
        ("AIA20100514_1952_0171.fits", "20100515", "0171", False),
        ("AIA20100514_1952_0171.fits", "20100514", "0094", False),
        ("legacy_20100514_backup.fits", "20100514", "0171", True),
    ],
)
def test_file_matches_day_wl_parsed(name, date_string, wl_folder, expected):
    assert file_matches_day_wl(name, date_string, wl_folder) is expected


@pytest.mark.parametrize(
    ("name", "date_string", "wl_folder", "expected"),
    [
        ("legacy_20100514_backup.fits", "20100514", "0171", True),
        ("legacy_20100515_backup.fits", "20100514", "0171", False),
    ],
)
def test_file_matches_day_wl_unparsed_fallback(name, date_string, wl_folder, expected):
    assert file_matches_day_wl(name, date_string, wl_folder) is expected


@pytest.mark.parametrize(
    ("basename", "year", "root_dir", "expected"),
    [
        (
            "AIA20100514_1952_0171.fits",
            "2010",
            "/data/staging",
            "/data/staging/2010/0171/AIA20100514_1952_0171.fits",
        ),
        (
            "AIA20111225_2000_0094.fits",
            "2011",
            "./data/aia/verified",
            os.path.join(".", "data", "aia", "verified", "2011", "0094", "AIA20111225_2000_0094.fits"),
        ),
    ],
)
def test_local_path_for_aia_basename(basename, year, root_dir, expected):
    assert local_path_for_aia_basename(basename, year, root_dir) == expected


def test_local_path_for_aia_basename_invalid_raises():
    with pytest.raises(ValueError, match="Not an AIA synoptic FITS basename"):
        local_path_for_aia_basename("bad_name.txt", "2010", "/data/staging")


@pytest.mark.parametrize(
    ("wl_folder", "expected"),
    [
        ("0171", "171A"),
        ("0094", "94A"),
        ("0304", "304A"),
    ],
)
def test_processed_wavelength_label(wl_folder, expected):
    assert processed_wavelength_label(wl_folder) == expected


@pytest.mark.parametrize(
    ("fits_basename", "expected"),
    [
        ("AIA20100515_1952_0171.fits", "20100515_1952_171A.hdf5"),
        ("AIA20111225_2000_0094.fits", "20111225_2000_94A.hdf5"),
    ],
)
def test_processed_hdf5_basename(fits_basename, expected):
    assert processed_hdf5_basename(fits_basename) == expected


def test_local_path_for_processed_hdf5():
    path = local_path_for_processed_hdf5(
        "AIA20100515_1952_0171.fits",
        "2010",
        "/data/processed",
    )
    assert path == "/data/processed/171A/2010/20100515_1952_171A.hdf5"
