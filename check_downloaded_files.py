# Audit downloaded AIA L1.5 FITS: QUALITY == 0, no NaNs, max > 1.
# Replace bad files from JSOC alternates, or delete the full day set if none pass.
# Known issue: some days may lack temporal alignment across bands (e.g. 2023-07-19).

import argparse
import os
import shutil
from astropy.io import fits
import numpy as np
from urllib.parse import urljoin
from aia_paths import date_from_filename, file_matches_day_wl
from config import load_config
from get_1p5_data_multi import (
    DATA_LINKS,
    FOLDER_LINKS,
    SYNOPTIC_BASE_URL,
    TIME_WINDOW,
    download_files,
    get_links_from_url,
    get_time_distance,
    local_path_for_jsoc_url,
)
import pandas as pd


def is_good_quality(metadata, data):
    """True if FITS passes QUALITY, NaN, and dynamic-range checks."""
    return (
        metadata["QUALITY"] == 0
        and np.sum(np.isnan(data)) == 0
        and np.max(data) > 1
    )


def get_files_for_wavelength_and_day(wl, year, month, day, target_time):
    """Sorted JSOC URLs for one day/wavelength, nearest to target_time first."""
    year_month_day_url = urljoin(
        urljoin(urljoin(SYNOPTIC_BASE_URL, f"{year}/"), f"{month:02d}/"),
        f"{day:02d}/",
    )
    available_time_folders = [time['href'] for time in get_links_from_url(year_month_day_url, FOLDER_LINKS)]

    day_wl_list = []
    for hour_folder in TIME_WINDOW:
        if hour_folder in available_time_folders:
            year_month_day_hour_link = urljoin(year_month_day_url, hour_folder)
            year_month_day_hour_files = get_links_from_url(year_month_day_hour_link, DATA_LINKS)
            for filename in year_month_day_hour_files:
                curr_filename_wl = filename['href'].split('_')[-1][:4]
                if curr_filename_wl == wl:
                    day_wl_list.append(urljoin(year_month_day_hour_link, filename['href']))

    return sorted(
        day_wl_list,
        key=lambda filepath: get_time_distance(filepath.split('_')[-2], target_time),
    )

def build_wl_filepath_mapping_for_date(images_dir, date, wl_list):
    """
    Map wavelength folder name to filepath for one day, or None if missing.

    Expects on-disk layout {images_dir}/{YYYY}/{wwww}/ with 4-digit wl folders
    (e.g. 0094, 0171) and filenames AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
    (e.g. AIA20100514_1952_0171.fits).

    Args:
        images_dir: Root directory of downloaded FITS.
        date: pandas Timestamp for the day to match.
        wl_list: Wavelength folder names to include (e.g. ['0094', '0171']).

    Returns:
        dict mapping wl -> filepath or None.
    """
    out_dict = {wl: None for wl in wl_list}
    date_string = date.strftime("%Y%m%d")
    year_dir = os.path.join(images_dir, str(date.year))

    for wl in wl_list:
        dir_path = os.path.join(year_dir, wl)
        if not os.path.isdir(dir_path):
            continue
        filepaths = sorted(os.listdir(dir_path))
        out_dict[wl] = next(
            (
                os.path.join(year_dir, wl, name)
                for name in filepaths
                if file_matches_day_wl(name, date_string, wl)
            ),
            None,
        )

    return out_dict


def _sorted_fits_names(wl_path):
    return sorted(n for n in os.listdir(wl_path) if n.endswith(".fits"))


def _get_date_extrema_from_wl_folder(wl_path, use_last=False):
    """Date from first or last sorted FITS in a wavelength folder."""
    fits = _sorted_fits_names(wl_path)
    if not fits:
        return None
    return date_from_filename(fits[-1] if use_last else fits[0])


def scan_archive(images_dir):
    """
    Discover wavelength folders and earliest/latest dates present on disk.

    Layout: {images_dir}/{YYYY}/{wl}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits

    Wavelengths are collected from all year folders. Date range uses only the
    earliest and latest year folders: first sorted file per wl for start,
    last sorted file per wl for end.

    Returns:
        (wavelengths, start_date, end_date) where wavelengths is a sorted tuple
        of folder names and dates are pandas Timestamps.
    """
    if not os.path.isdir(images_dir):
        raise FileNotFoundError(f"Images directory not found: {images_dir}")

    year_names = sorted(
        name
        for name in os.listdir(images_dir)
        if name.isdigit() and os.path.isdir(os.path.join(images_dir, name))
    )
    if not year_names:
        raise ValueError(f"No year folders found under {images_dir}")

    wavelengths = set()
    for year_name in year_names:
        year_path = os.path.join(images_dir, year_name)
        for wl in os.listdir(year_path):
            if os.path.isdir(os.path.join(year_path, wl)):
                wavelengths.add(wl)

    start_dates = []
    end_dates = []
    earliest_year_path = os.path.join(images_dir, year_names[0])
    latest_year_path = os.path.join(images_dir, year_names[-1])

    for wl in os.listdir(earliest_year_path):
        wl_path = os.path.join(earliest_year_path, wl)
        if not os.path.isdir(wl_path):
            continue
        date_str = _get_date_extrema_from_wl_folder(wl_path, use_last=False)
        if date_str is not None:
            start_dates.append(date_str)

    for wl in os.listdir(latest_year_path):
        wl_path = os.path.join(latest_year_path, wl)
        if not os.path.isdir(wl_path):
            continue
        date_str = _get_date_extrema_from_wl_folder(wl_path, use_last=True)
        if date_str is not None:
            end_dates.append(date_str)

    if not wavelengths:
        raise ValueError(f"No wavelength folders found under {images_dir}")
    if not start_dates or not end_dates:
        raise ValueError(f"No FITS dates found under {images_dir}")

    return (
        tuple(sorted(wavelengths)),
        pd.to_datetime(min(start_dates)),
        pd.to_datetime(max(end_dates)),
    )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Audit downloaded AIA L1.5 FITS and replace or remove bad files."
    )
    parser.add_argument(
        "--images-dir",
        required=True,
        help="Root directory ({images-dir}/{YYYY}/{wl}/AIAYYYYMMDD_HHMM_wwww.fits)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    images_directory = args.images_dir
    target_time = load_config().target_time
    wavelengths, start_date, end_date = scan_archive(images_directory)

    print(f"Images dir: {images_directory}")
    print(f"Wavelengths found: {', '.join(wavelengths)}")
    print(f"Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")

    for date in pd.date_range(start_date, end_date):
        curr_date_wl_filepath_mapping = build_wl_filepath_mapping_for_date(
            images_directory, date, wavelengths
        )
        # Move on if no files exist for the given day
        if all(x is None for x in curr_date_wl_filepath_mapping.values()):
            continue
        if any(x is None for x in curr_date_wl_filepath_mapping.values()):
            for path in curr_date_wl_filepath_mapping.values():
                if path is not None:
                    os.remove(path)
            continue
        
        for wl, filepath in list(curr_date_wl_filepath_mapping.items()):
            with fits.open(filepath) as hdul:
                current_filepath_metadata = hdul[1].header
                current_filepath_data = hdul[1].data
            if is_good_quality(current_filepath_metadata, current_filepath_data):
                continue

            alternates = get_files_for_wavelength_and_day(
                wl, date.year, date.month, date.day, target_time
            )
            current_basename = os.path.basename(filepath)
            alternates = [
                url for url in alternates
                if os.path.basename(url) != current_basename
            ]

            found_alternate = False
            for url in alternates:
                download_files([url], "./tmp", skip_existing=False)
                potential_replacement_filepath = local_path_for_jsoc_url(url, "./tmp")
                with fits.open(potential_replacement_filepath) as hdul:
                    potential_replacement_metadata = hdul[1].header
                    potential_replacement_data = hdul[1].data
                    print(f"Quality : {potential_replacement_metadata['QUALITY']}")
                if is_good_quality(
                    potential_replacement_metadata, potential_replacement_data
                ):
                    print(f"Deleting : {filepath}")
                    os.remove(filepath)
                    dest_dir = os.path.dirname(filepath)
                    print(
                        f"Moving file located at: {potential_replacement_filepath} "
                        f"to {dest_dir}"
                    )
                    shutil.move(potential_replacement_filepath, dest_dir)
                    curr_date_wl_filepath_mapping[wl] = os.path.join(
                        dest_dir, os.path.basename(potential_replacement_filepath)
                    )
                    found_alternate = True
                    break

                print(f"deleting {potential_replacement_filepath}")
                os.remove(potential_replacement_filepath)

            if not found_alternate:
                print("No suitable alternate was found.")
                print("Delete all files in curr_date_all_wl_files.values()")
                for path in curr_date_wl_filepath_mapping.values():
                    if path is not None:
                        os.remove(path)
                print(f"Dictionary in its current state: {curr_date_wl_filepath_mapping}")
                break
        print(curr_date_wl_filepath_mapping)


if __name__ == "__main__":
    main()

