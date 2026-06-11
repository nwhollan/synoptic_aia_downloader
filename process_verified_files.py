# Process verified AIA L1.5 FITS: exposure/degradation correction, optional downscale, write HDF5.
# Verified dir is read-only; output goes to processed_dir.

import argparse
import os
from datetime import date

import astropy.time
import astropy.units as u
import h5py
import numpy as np
import skimage.transform
from aiapy.calibrate import degradation
from aiapy.calibrate.utils import get_correction_table
from astropy.io import fits

from aia_paths import (
    date_from_filename,
    local_path_for_processed_hdf5,
    parse_aia_filename,
)
from config import add_config_argument, apply_overrides, load_config
from pipeline_report import (
    PipelineReport,
    default_report_path,
    log_header,
    log_process_error,
    log_processed,
    log_summary,
)

MIN_EXPOSURE_TIME = 1e-2
DOWNSCALE_FACTOR = 2  # 1024 -> 512


def normalize_exposure_time(exp_time: float) -> float:
    """Clamp very small exposure times before normalization."""
    if exp_time < MIN_EXPOSURE_TIME:
        return MIN_EXPOSURE_TIME
    return exp_time


def correct_image_data(raw_data, header, correction_table):
    """Apply exposure-time and degradation corrections to AIA image data."""
    channel = header["WAVELNTH"] * u.angstrom
    correction = degradation(
        channel,
        astropy.time.Time(header["DATE-OBS"]),
        correction_table=correction_table,
    )
    exp_time = normalize_exposure_time(float(header["EXPTIME"]))
    return raw_data / (exp_time * correction)


def downscale_image(image_data):
    """Downscale 1024x1024 AIA images to 512x512 using local mean pooling."""
    return skimage.transform.downscale_local_mean(
        image_data, (DOWNSCALE_FACTOR, DOWNSCALE_FACTOR)
    )


def write_processed_hdf5(output_path, image_data, header):
    """Write corrected image data and FITS header metadata to HDF5."""
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with h5py.File(output_path, "w") as handle:
        dataset = handle.create_dataset("image_data", data=image_data)
        dataset.attrs["DATE-OBS"] = header["DATE-OBS"]
        for key, value in header.items():
            if key != "" and key is not None:
                if value is None:
                    value = "nan"
                dataset.attrs[str(key)] = value


def iter_verified_fits(verified_dir, wavelengths, start_date=None):
    """
    Yield FITS paths under verified_dir/{YYYY}/{wwww}/.

    Only configured wavelength folders are scanned. Optional start_date skips
    older files based on the AIA filename date.
    """
    if not os.path.isdir(verified_dir):
        raise FileNotFoundError(f"Verified directory not found: {verified_dir}")

    for year_name in sorted(
        name
        for name in os.listdir(verified_dir)
        if name.isdigit() and os.path.isdir(os.path.join(verified_dir, name))
    ):
        year_path = os.path.join(verified_dir, year_name)
        for wl in wavelengths:
            wl_path = os.path.join(year_path, wl)
            if not os.path.isdir(wl_path):
                continue
            for name in sorted(
                entry for entry in os.listdir(wl_path) if entry.endswith(".fits")
            ):
                if start_date is not None:
                    date_str = date_from_filename(name)
                    if date_str is None:
                        continue
                    file_date = date(
                        int(date_str[:4]),
                        int(date_str[4:6]),
                        int(date_str[6:8]),
                    )
                    if file_date < start_date:
                        continue
                yield os.path.join(wl_path, name)


def process_fits_file(
    fits_path,
    output_path,
    correction_table,
    downscale=True,
):
    """
    Read one verified FITS file and write the processed HDF5 output.

    Returns:
        (raw_mean, corrected_mean) for logging.
    """
    with fits.open(fits_path) as hdul:
        hdul[1].verify("fix")
        header = hdul[1].header
        raw_data = hdul[1].data
        raw_mean = float(np.mean(raw_data))

        corrected_data = correct_image_data(raw_data, header, correction_table)
        if downscale:
            corrected_data = downscale_image(corrected_data)
        corrected_mean = float(np.mean(corrected_data))

        write_processed_hdf5(output_path, corrected_data, header)

    return raw_mean, corrected_mean


def resolve_process_settings(args):
    """Load config.yaml and apply optional CLI overrides."""
    cfg = apply_overrides(
        load_config(args.config),
        verified_dir=args.verified_dir,
        processed_dir=args.processed_dir,
        start_date=args.start_date,
        wavelengths=args.wavelengths,
        downscale=False if args.no_downscale else None,
    )
    return (
        cfg.verified_dir,
        cfg.processed_dir,
        cfg.wavelengths,
        date.fromisoformat(cfg.start_date),
        args.report or default_report_path(cfg.reports_dir, "process"),
        cfg.downscale,
    )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Process verified AIA L1.5 FITS into corrected HDF5 files."
    )
    add_config_argument(parser)
    parser.add_argument(
        "--verified-dir",
        default=None,
        help="Override verified_dir from config.yaml (read-only input)",
    )
    parser.add_argument(
        "--processed-dir",
        default=None,
        help="Override processed_dir from config.yaml (HDF5 output)",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="Override start_date from config.yaml (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--wavelengths",
        default=None,
        help="Override wavelengths from config.yaml (comma-separated 4-digit codes)",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Process log path (default: reports_dir/process_YYYY-MM-DD.log)",
    )
    parser.add_argument(
        "--no-downscale",
        action="store_true",
        help="Skip 1024->512 downscaling",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List files that would be processed without writing HDF5",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    (
        verified_dir,
        processed_dir,
        wavelengths,
        start_date,
        report_path,
        downscale,
    ) = resolve_process_settings(args)

    os.makedirs(processed_dir, exist_ok=True)

    report = PipelineReport(report_path)
    counts = {"processed": 0, "skipped_existing": 0, "errors": 0}
    correction_table = get_correction_table("JSOC")

    try:
        if args.dry_run:
            report.log("DRY RUN — no HDF5 files will be written")

        header = {
            "Verified dir": verified_dir,
            "Processed dir": processed_dir,
            "Wavelengths": ", ".join(wavelengths),
            "Start date": start_date.isoformat(),
            "Downscale": str(downscale),
        }
        if report_path:
            header["Report"] = report_path
        log_header(report, header)

        for fits_path in iter_verified_fits(verified_dir, wavelengths, start_date):
            basename = os.path.basename(fits_path)
            parsed = parse_aia_filename(basename)
            if parsed is None:
                log_process_error(report, basename, "unparseable AIA filename")
                counts["errors"] += 1
                continue

            year = parsed[0][:4]
            output_path = local_path_for_processed_hdf5(
                basename, year, processed_dir
            )
            label = os.path.relpath(output_path, processed_dir)

            if os.path.exists(output_path):
                counts["skipped_existing"] += 1
                continue

            if args.dry_run:
                report.detail(f"would process: {fits_path} -> {output_path}")
                counts["processed"] += 1
                continue

            try:
                raw_mean, corrected_mean = process_fits_file(
                    fits_path,
                    output_path,
                    correction_table,
                    downscale=downscale,
                )
                log_processed(report, label)
                report.detail(f"mean before correction: {raw_mean:.6g}")
                report.detail(f"mean after correction: {corrected_mean:.6g}")
                counts["processed"] += 1
            except Exception as exc:
                log_process_error(report, basename, str(exc))
                counts["errors"] += 1

        log_summary(report, **counts)
    finally:
        report.close()


if __name__ == "__main__":
    main()
