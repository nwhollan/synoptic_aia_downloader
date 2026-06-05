# Audit downloaded AIA L1.5 FITS: QUALITY == 0, no NaNs, max > 1.
# Replace bad files from JSOC alternates, or delete the full day set if none pass.
# Known issue: some days may lack temporal alignment across bands (e.g. 2023-07-19).

import os
from astropy.io import fits
import numpy as np
from urllib.parse import urljoin
from get_1p5_data_multi import get_links_from_url, get_time_distance, download_files
import pandas as pd

FOLDER_LINKS = 0
DATA_LINKS = 1
TIME_WINDOW = ["H1200/", "H1300/", "H1400/", "H1500/", "H1600/", "H1700/", "H1800/", "H1900/", "H2000/", "H2100/", "H2200/", "H2300/"]

# Returns a sorted list of urls by time distance to 1952.
def get_files_for_wavelength_and_day(wl, year, month, day):
    """Calculates and returns a sorted list of urls for a given day and wavelength that are closest to time 1952

    Args:
        wl (str): 4 digit wavelength string
        year (str): year string
        month (str): month string
        day (str): day string

    Returns:
        list(str): list of url strings sorted based on time distance from 1952
    """    
    base_url = "https://jsoc1.stanford.edu/data/aia/synoptic/"
    year_month_day_url = urljoin(urljoin(urljoin(base_url, f"{year}/"), f"{month:02d}/"), f"{day:02d}/")
    available_time_folders = [time['href'] for time in get_links_from_url(year_month_day_url, FOLDER_LINKS)]

    day_wl_list = []
    for hour_folder in TIME_WINDOW:
        if hour_folder in available_time_folders:
            year_month_day_hour_link = urljoin(year_month_day_url, hour_folder)
            year_month_day_hour_files = get_links_from_url(year_month_day_hour_link, DATA_LINKS)
            for filename in year_month_day_hour_files:
                curr_filename_wl = filename['href'].split('_')[-1][:4]
                curr_filename_time = filename['href'].split('_')[1]
                if curr_filename_wl == wl:
                    day_wl_list.append(urljoin(year_month_day_hour_link, filename['href']))

    return sorted(day_wl_list, key=lambda filepath: get_time_distance(filepath.split('_')[-2], '1952'))

def build_curr_date_all_wl_files(images_dir, date, wl_list):
    """builds and returns a dictionary that maps wl string to filepath for a given date, None if doesnt exist

    Args:
        images_dir (str): directory to images
        date (string): YYYYMMDD string used to match filepaths
        wl_list (list(str)): list of wavelength strings to include in the dictionary
    """  
    out_dict = {wl: None for wl in wl_list}
    for wl in wl_list:
        dir_path = os.path.join(images_dir, str(date.year), wl)
        filepaths = sorted(os.listdir(dir_path))
        date_string = date.strftime("%Y%m%d")
        out_dict[wl] = next((os.path.join(images_dir,str(date.year), wl, s) for s in filepaths if date_string in s), None)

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
                    os.system(f"rm {path}")
            continue
        
        for filepath in curr_date_all_wl_files.values():
            with fits.open(filepath) as hdul:  # open a FITS file
                current_filepath_metadata = hdul[1].header
                current_filepath_data = hdul[1].data
            if current_filepath_metadata['QUALITY'] == 0 and np.sum(np.isnan(current_filepath_data)) == 0 and np.max(current_filepath_data) > 1:
                continue
            else:
                alternates = get_files_for_wavelength_and_day(filepath.split('_')[-1][:4], date.year, date.month, date.day)
                # go through alternates, downloading and checking quality.
                found_alternate_bool = 0
                for url in alternates:
                    download_files([url], './tmp', skip_existing=False)
                    potential_replacement_filepath = os.path.join('./tmp', url.split("/")[-5], url.split("/")[-1][-8:-5], url.split("/")[-1])
                    with fits.open(potential_replacement_filepath) as hdul:  # open a FITS file
                        potential_replacement_metadata = hdul[1].header
                        potential_replacement_data = hdul[1].data
                        print(f"Quality : {potential_replacement_metadata['QUALITY']}")
                    # if replacement is of good quality:
                    if potential_replacement_metadata['QUALITY'] == 0 and np.sum(np.isnan(potential_replacement_data)) == 0 and np.max(potential_replacement_data) > 1:
                        print(f"Deleting : {filepath}")
                        os.system(f"rm {filepath}")
                        print(f"Moving file located at: {potential_replacement_filepath} to {os.path.dirname(filepath)}")
                        os.system(f"mv {potential_replacement_filepath} {os.path.dirname(filepath)}")
                        curr_date_all_wl_files[filepath.split('/')[-2]] = os.path.join(os.path.dirname(filepath), potential_replacement_filepath.split('/')[-1])
                        found_alternate_bool = 1
                        break
                    else:
                        print(f"deleting {potential_replacement_filepath}")
                        os.system(f"rm {potential_replacement_filepath}")
                # If no suitable alternate was found, delete all filepaths in curr_date_all_wl_files.values() and break
                if found_alternate_bool == 0:
                    print("No suitable alternate was found.")
                    print("Delete all files in curr_date_all_wl_files.values()")
                    for path in curr_date_all_wl_files.values():
                        if path is not None:
                            os.system(f"rm {path}")
                    print(f"Dictionary in its current state: {curr_date_all_wl_files}")
                    break
        print(curr_date_all_wl_files)


if __name__ == '__main__':
    main()

