# Audit downloaded AIA L1.5 FITS: QUALITY == 0, no NaNs, max > 1.
# Replace bad files from JSOC alternates, or delete the full day set if none pass.
# Known issue: some days may lack temporal alignment across bands (e.g. 2023-07-19).

import os
import shutil
from astropy.io import fits
import numpy as np
from urllib.parse import urljoin
from get_1p5_data_multi import (
    DATA_LINKS,
    FOLDER_LINKS,
    SYNOPTIC_BASE_URL,
    TARGET_TIME,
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


def get_files_for_wavelength_and_day(wl, year, month, day):
    """Sorted JSOC URLs for one day/wavelength, nearest to TARGET_TIME first."""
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
        key=lambda filepath: get_time_distance(filepath.split('_')[-2], TARGET_TIME),
    )

def build_curr_date_all_wl_files(images_dir, date, wl_list):
    """
    Map wavelength folder name to filepath for one day, or None if missing.

    Expects on-disk layout {images_dir}/{YYYY}/{wl}/ with 3-digit wl folders
    (e.g. 094, 171) and filenames containing the date as YYYYMMDD.

    Args:
        images_dir: Root directory of downloaded FITS.
        date: pandas Timestamp for the day to match.
        wl_list: Wavelength folder names to include (e.g. ['094', '171']).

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
                if date_string in name
            ),
            None,
        )

    return out_dict


def main():
    images_directory = '/media/faraday/DATA/solar/SDO/AIA/LVL1.5/all'
    wavelengths = ['094', '171', '193', '304']

    for date in pd.date_range(pd.to_datetime("2010-05-13"), pd.to_datetime("2025-09-05")):
        curr_date_all_wl_files = build_curr_date_all_wl_files(images_directory, date, wavelengths)
        # Move on if no files exist for the given day
        if all(x is None for x in curr_date_all_wl_files.values()):
            continue
        if any(x is None for x in curr_date_all_wl_files.values()):
            for path in curr_date_all_wl_files.values():
                if path is not None:
                    os.remove(path)
            continue
        
        for filepath in curr_date_all_wl_files.values():
            with fits.open(filepath) as hdul:  # open a FITS file
                current_filepath_metadata = hdul[1].header
                current_filepath_data = hdul[1].data
            if is_good_quality(current_filepath_metadata, current_filepath_data):
                continue
            else:
                alternates = get_files_for_wavelength_and_day(filepath.split('_')[-1][:4], date.year, date.month, date.day)
                # go through alternates, downloading and checking quality.
                found_alternate_bool = 0
                for url in alternates:
                    download_files([url], './tmp', skip_existing=False)
                    potential_replacement_filepath = local_path_for_jsoc_url(url, './tmp')
                    with fits.open(potential_replacement_filepath) as hdul:  # open a FITS file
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
                        curr_date_all_wl_files[filepath.split('/')[-2]] = os.path.join(
                            dest_dir, os.path.basename(potential_replacement_filepath)
                        )
                        found_alternate_bool = 1
                        break
                    else:
                        print(f"deleting {potential_replacement_filepath}")
                        os.remove(potential_replacement_filepath)
                # If no suitable alternate was found, delete all filepaths in curr_date_all_wl_files.values() and break
                if found_alternate_bool == 0:
                    print("No suitable alternate was found.")
                    print("Delete all files in curr_date_all_wl_files.values()")
                    for path in curr_date_all_wl_files.values():
                        if path is not None:
                            os.remove(path)
                    print(f"Dictionary in its current state: {curr_date_all_wl_files}")
                    break
        print(curr_date_all_wl_files)


if __name__ == '__main__':
    main()

