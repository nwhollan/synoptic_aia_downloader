"""Shared path and filename helpers for AIA L1.5 synoptic FITS."""

from __future__ import annotations

import os


def parse_aia_filename(name: str):
    """
    Parse AIA{YYYYMMDD}_{HHMM}_{wwww}.fits.

    Example: AIA20100514_1952_0171.fits
    Returns (date_str, time_str, wl_code) or None.
    """
    if not name.endswith(".fits"):
        return None
    stem = name[: -len(".fits")]
    if not stem.startswith("AIA") or len(stem) < 11:
        return None
    parts = stem.split("_")
    if len(parts) != 3 or parts[0][:3] != "AIA":
        return None
    date_str = parts[0][3:]
    time_str, wl_code = parts[1], parts[2]
    if len(date_str) != 8 or not date_str.isdigit():
        return None
    if len(time_str) != 4 or not time_str.isdigit():
        return None
    if len(wl_code) != 4 or not wl_code.isdigit():
        return None
    return date_str, time_str, wl_code


def date_from_filename(name: str) -> str | None:
    """Extract YYYYMMDD from a FITS basename, or None."""
    parsed = parse_aia_filename(name)
    if parsed is not None:
        return parsed[0]
    return None


def wl_folder_from_basename(basename: str) -> str:
    """
    Return the 4-digit wavelength folder for an AIA synoptic FITS basename.

    Example: AIA20100515_1952_0171.fits -> 0171
    """
    parsed = parse_aia_filename(basename)
    if parsed is None:
        raise ValueError(f"Not an AIA synoptic FITS basename: {basename!r}")
    return parsed[2]


def file_matches_day_wl(name: str, date_string: str, wl_folder: str) -> bool:
    """
    True if basename is the expected AIA file for date_string and wl folder.
    
    or if the basename is is unparsed but contains the date string and wl folder.
    (need to support legacy filenames)
    """
    parsed = parse_aia_filename(name)
    if parsed is None:
        return date_string in name
    date_str, _time_str, wl_code = parsed
    return date_str == date_string and wl_code == wl_folder


def local_path_for_aia_basename(basename: str, year: str, root_dir: str) -> str:
    """Build {root_dir}/{year}/{wwww}/{basename} for an AIA FITS basename."""
    wl_folder = wl_folder_from_basename(basename)
    return os.path.join(root_dir, year, wl_folder, basename)


def processed_wavelength_label(wl_folder: str) -> str:
    """Map 4-digit wavelength folder to processed HDF5 band label (e.g. 0171 -> 171A)."""
    return f"{wl_folder.lstrip('0')}A"


def processed_hdf5_basename(fits_basename: str) -> str:
    """
    Map AIA FITS basename to processed HDF5 basename.

    Example: AIA20100515_1952_0171.fits -> 20100515_1952_171A.hdf5
    """
    parsed = parse_aia_filename(fits_basename)
    if parsed is None:
        raise ValueError(f"Not an AIA synoptic FITS basename: {fits_basename!r}")
    date_str, time_str, wl_code = parsed
    wl_label = processed_wavelength_label(wl_code)
    return f"{date_str}_{time_str}_{wl_label}.hdf5"


def local_path_for_processed_hdf5(fits_basename: str, year: str, processed_dir: str) -> str:
    """Build {processed_dir}/{171A}/{year}/{20100515_1952_171A.hdf5}."""
    parsed = parse_aia_filename(fits_basename)
    if parsed is None:
        raise ValueError(f"Not an AIA synoptic FITS basename: {fits_basename!r}")
    _date_str, _time_str, wl_code = parsed
    wl_label = processed_wavelength_label(wl_code)
    hdf5_name = processed_hdf5_basename(fits_basename)
    return os.path.join(processed_dir, wl_label, year, hdf5_name)
