# Verify AIA L1.5 FITS in staging and copy complete, QC-passing days to verified.
# Staging is read-only; JSOC alternates are fetched to tmp_dir only.

import argparse
import os
import shutil
from datetime import date

from astropy.io import fits
import numpy as np
from urllib.parse import urljoin
import pandas as pd

from aia_paths import date_from_filename, file_matches_day_wl
from config import add_config_argument, apply_overrides, load_config
from pipeline_report import (
    PipelineReport,
    default_report_path,
    log_bad_quality,
    log_header,
    log_replaced,
    log_skipped_missing,
    log_skipped_no_good_file,
    log_summary,
    log_verified,
)
from get_1p5_data_multi import (
    DATA_LINKS,
    FOLDER_LINKS,
    download_files,
    get_links_from_url,
    get_time_distance,
    local_path_for_jsoc_url,
)


def is_good_quality_file(filepath):
    """True if a FITS file on disk passes quality checks."""
    with fits.open(filepath) as hdul:
        metadata = hdul[1].header
        data = hdul[1].data

        return (
            metadata["QUALITY"] == 0
            and np.sum(np.isnan(data)) == 0
            and np.max(data) > 1
            )


def get_files_for_wavelength_and_day(
    wl, year, month, day, target_time, synoptic_base_url, time_window
):
    """Sorted JSOC URLs for one day/wavelength, nearest to target_time first."""
    year_month_day_url = urljoin(
        urljoin(urljoin(synoptic_base_url, f"{year}/"), f"{month:02d}/"),
        f"{day:02d}/",
    )
    available_time_folders = [
        time["href"] for time in get_links_from_url(year_month_day_url, FOLDER_LINKS)
    ]

    day_wl_list = []
    for hour_folder in time_window:
        if hour_folder in available_time_folders:
            year_month_day_hour_link = urljoin(year_month_day_url, hour_folder)
            year_month_day_hour_files = get_links_from_url(
                year_month_day_hour_link, DATA_LINKS
            )
            for filename in year_month_day_hour_files:
                curr_filename_wl = filename["href"].split("_")[-1][:4]
                if curr_filename_wl == wl:
                    day_wl_list.append(
                        urljoin(year_month_day_hour_link, filename["href"])
                    )

    return sorted(
        day_wl_list,
        key=lambda filepath: get_time_distance(filepath.split("_")[-2], target_time),
    )


def build_wl_filepath_mapping_for_date(images_dir, date, wl_list):
    """
    Map wavelength folder name to filepath for one day, or None if missing.

    Layout: {images_dir}/{YYYY}/{wwww}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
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


def scan_archive_date_range(images_dir):
    """
    Return (start_date, end_date) from staging using earliest/latest year folders.

    Layout: {images_dir}/{YYYY}/{wwww}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
    """
    if not os.path.isdir(images_dir):
        raise FileNotFoundError(f"Staging directory not found: {images_dir}")

    year_names = sorted(
        name
        for name in os.listdir(images_dir)
        if name.isdigit() and os.path.isdir(os.path.join(images_dir, name))
    )
    if not year_names:
        raise ValueError(f"No year folders found under {images_dir}")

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

    if not start_dates or not end_dates:
        raise ValueError(f"No FITS dates found under {images_dir}")

    return pd.to_datetime(min(start_dates)), pd.to_datetime(max(end_dates))


def day_already_verified(verified_dir, day, wavelengths):
    """True if every configured wavelength exists in verified for this day."""
    mapping = build_wl_filepath_mapping_for_date(verified_dir, day, wavelengths)
    return all(path is not None for path in mapping.values())


def find_good_alternate(
    wl, staging_path, day, target_time, tmp_dir, synoptic_base_url, time_window
):
    """
    Download JSOC alternates to tmp_dir and return the first good-quality path.

    Returns None if no suitable alternate is found. Removes rejected tmp files.
    """
    alternates = get_files_for_wavelength_and_day(
        wl,
        day.year,
        day.month,
        day.day,
        target_time,
        synoptic_base_url,
        time_window,
    )
    staging_basename = os.path.basename(staging_path)
    alternates = [
        url for url in alternates if os.path.basename(url) != staging_basename
    ]

    for url in alternates:
        download_files([url], tmp_dir, skip_existing=False)
        tmp_path = local_path_for_jsoc_url(url, tmp_dir)
        if is_good_quality_file(tmp_path):
            return tmp_path
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    return None


def copy_day_to_verified(sources_by_wl, verified_dir, day):
    """Copy one file per wavelength into verified using the same layout as staging."""
    for wl, src_path in sources_by_wl.items():
        dest_dir = os.path.join(verified_dir, str(day.year), wl)
        os.makedirs(dest_dir, exist_ok=True)
        dest_path = os.path.join(dest_dir, os.path.basename(src_path))
        shutil.copy2(src_path, dest_path)


def cleanup_tmp_paths(paths, tmp_dir):
    """Remove temporary alternate files after a day is processed."""
    tmp_root = os.path.abspath(tmp_dir)
    for path in paths:
        abs_path = os.path.abspath(path)
        if abs_path.startswith(tmp_root) and os.path.exists(abs_path):
            os.remove(abs_path)


def resolve_verify_settings(args):
    """Load config.yaml and apply optional CLI overrides."""
    cfg = apply_overrides(
        load_config(args.config),
        staging_dir=args.staging_dir,
        verified_dir=args.verified_dir,
        tmp_dir=args.tmp_dir,
        start_date=args.start_date,
        wavelengths=args.wavelengths,
    )
    return (
        cfg.staging_dir,
        cfg.verified_dir,
        cfg.tmp_dir,
        cfg.wavelengths,
        cfg.target_time,
        date.fromisoformat(cfg.start_date),
        args.report or default_report_path(cfg.reports_dir, "verify"),
        cfg.synoptic_base_url,
        cfg.time_window,
    )


def process_day(
    day,
    staging_dir,
    verified_dir,
    tmp_dir,
    wavelengths,
    target_time,
    synoptic_base_url,
    time_window,
    report,
):
    """
    Verify one day from staging and copy to verified when all bands pass.

    Staging is never modified. Returns a status string for summary counts.
    """
    day_label = day.strftime("%Y-%m-%d")

    if day_already_verified(verified_dir, day, wavelengths):
        return "skipped_verified"

    staging_map = build_wl_filepath_mapping_for_date(staging_dir, day, wavelengths)
    if all(path is None for path in staging_map.values()):
        return "skipped_empty"

    missing = [wl for wl, path in staging_map.items() if path is None]
    if missing:
        log_skipped_missing(report, day_label, missing)
        return "incomplete"

    sources = {}
    failed_wl = []

    for wl, staging_path in staging_map.items():
        if is_good_quality_file(staging_path):
            sources[wl] = staging_path
            continue

        log_bad_quality(report, day_label, wl)
        alternate_path = find_good_alternate(
            wl,
            staging_path,
            day,
            target_time,
            tmp_dir,
            synoptic_base_url,
            time_window,
        )
        if alternate_path is not None:
            log_replaced(report, day_label, wl)
            sources[wl] = alternate_path
        else:
            failed_wl.append(wl)

    if failed_wl:
        log_skipped_no_good_file(report, day_label, failed_wl)
        cleanup_tmp_paths(sources.values(), tmp_dir)
        return "failed"

    copy_day_to_verified(sources, verified_dir, day)
    cleanup_tmp_paths(sources.values(), tmp_dir)
    log_verified(report, day_label)
    return "copied"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Verify staging FITS and copy complete days to verified."
    )
    add_config_argument(parser)
    parser.add_argument(
        "--staging-dir",
        default=None,
        help="Override staging_dir from config.yaml",
    )
    parser.add_argument(
        "--verified-dir",
        default=None,
        help="Override verified_dir from config.yaml",
    )
    parser.add_argument(
        "--tmp-dir",
        default=None,
        help="Override tmp_dir from config.yaml (JSOC alternates)",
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
        help="Verify log path (default: reports_dir/verify_YYYY-MM-DD.log)",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    (
        staging_dir,
        verified_dir,
        tmp_dir,
        wavelengths,
        target_time,
        config_start_date,
        report_path,
        synoptic_base_url,
        time_window,
    ) = resolve_verify_settings(args)

    os.makedirs(verified_dir, exist_ok=True)
    os.makedirs(tmp_dir, exist_ok=True)

    scan_start, scan_end = scan_archive_date_range(staging_dir)
    start_date = max(scan_start, pd.Timestamp(config_start_date))
    end_date = scan_end

    report = PipelineReport(report_path)
    counts = {
        "verified": 0,
        "already_verified": 0,
        "skipped_empty": 0,
        "skipped_missing": 0,
        "skipped_no_good_file": 0,
    }

    try:
        header = {
            "Staging dir": staging_dir,
            "Verified dir": verified_dir,
            "Tmp dir": tmp_dir,
            "Wavelengths": ", ".join(wavelengths),
            "Date range": (
                f"{start_date.strftime('%Y-%m-%d')} to "
                f"{end_date.strftime('%Y-%m-%d')}"
            ),
        }
        if report_path:
            header["Report"] = report_path
        log_header(report, header)

        for day in pd.date_range(start_date, end_date):
            status = process_day(
                day,
                staging_dir,
                verified_dir,
                tmp_dir,
                wavelengths,
                target_time,
                synoptic_base_url,
                time_window,
                report,
            )
            if status == "copied":
                counts["verified"] += 1
            elif status == "skipped_verified":
                counts["already_verified"] += 1
            elif status == "skipped_empty":
                counts["skipped_empty"] += 1
            elif status == "incomplete":
                counts["skipped_missing"] += 1
            elif status == "failed":
                counts["skipped_no_good_file"] += 1

        log_summary(report, **counts)
    finally:
        report.close()


if __name__ == "__main__":
    main()
