from astropy.io import fits
import astropy.units as u
from aiapy.calibrate.utils import get_correction_table
from aiapy.calibrate import degradation
import astropy.time
import numpy as np
import os
import h5py
import skimage.transform

DOWNSCALE = True

years = [str(year) for year in range(2010, 2026)]
wavelengths = ['094', '171', '193', '304']

# years = [str(year) for year in range(2019, 2026)]
# wavelengths = ['094']

download_dir = "/media/faraday/DATA/solar/SDO/AIA/LVL1.5/backups/all_lvl1p5_before_exp_and_deg_correction"
new_dataset_dir =  "/media/faraday/DATA/solar/SDO/AIA/LVL1.5/all_corrected_downscaled_v2_20260602"

correction_table = get_correction_table("JSOC")

for year in years:
    for wl in wavelengths:
        year_wl_base_dir = os.path.join(download_dir, year, wl)
        if not os.path.isdir(year_wl_base_dir):
            print(f"SKIP missing dir: {year_wl_base_dir}")
            continue
        year_wl_filepaths = [f for f in os.listdir(year_wl_base_dir) if f.endswith('.fits')]
        for file in sorted(year_wl_filepaths):
            new_filename = os.path.join(new_dataset_dir, f"{wl.lstrip('0')}A", year, f"{'_'.join(file.split('_')[:-1])[3:]}_{wl.lstrip('0')}A.hdf5")
            if os.path.exists(new_filename):
                continue
            try:
                with fits.open(os.path.join(year_wl_base_dir, file)) as hdu_list:
                    # get metadata and data fields from fits file
                    hdu_list[1].verify('fix')
                    curr_file_metadata = hdu_list[1].header
                    curr_file_data = hdu_list[1].data

                    # Calculate correction factor and extract exposure time
                    channel = curr_file_metadata['WAVELNTH'] * u.angstrom
                    correction = degradation(channel, astropy.time.Time(curr_file_metadata['DATE-OBS']),  correction_table=correction_table)
                    expTime = curr_file_metadata['EXPTIME']
                    if expTime < 1e-2:
                        print(f"Exposure time is less than 1e-2 seconds for file {file}")
                        print("Setting exposure time to 1e-2 seconds")
                        expTime = 1e-2

                    # Apply the degradation correction and exposure time normalizations
                    corrected_image_data = curr_file_data / (expTime*correction)

                    if DOWNSCALE == True:
                        divide_factor = int(1024/512)
                        corrected_image_data = skimage.transform.downscale_local_mean(corrected_image_data,(divide_factor,divide_factor))


                    # Initialize folder in new dataset, match to filename convention used in previous dataset.
                    os.makedirs(os.path.join(new_dataset_dir, f"{wl.lstrip('0')}A", year), exist_ok=True)

                    # Write corrected_image_data and metadata from AIA-LVL1.5 files to hdf5 file.
                    with h5py.File(new_filename, 'w') as hf:
                        dataset = hf.create_dataset('image_data', data=corrected_image_data)
                        dataset.attrs['DATE-OBS'] = curr_file_metadata['DATE-OBS']
                        for key, value in curr_file_metadata.items():
                            if key != "" and key is not None:
                                if value == None:
                                    value = 'nan'
                                dataset.attrs[str(key)] = value


                    print(f"File: {new_filename}")
                    print(f"Date from Metadata: {curr_file_metadata['T_OBS']}")
                    print(f"    Image mean before exposure time and degradation correction: {np.mean(hdu_list[1].data)}")
                    print(f"    Image mean after exposure time and degradation correction: {np.mean(corrected_image_data)}")
                    print()
            except Exception as e:
                print(f"ERROR processing {file}: {e}")
                continue