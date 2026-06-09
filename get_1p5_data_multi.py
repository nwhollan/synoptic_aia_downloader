# Download AIA L1.5 synoptic FITS from JSOC: per day, pick each wavelength closest to 19:52 UT
# across hour folders H1200–H2300, then download when all requested wavelengths are present.

import argparse
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from aia_paths import date_from_filename, file_matches_day_wl, local_path_for_aia_basename
from config import add_config_argument, apply_overrides, load_config

FOLDER_LINKS = 0
DATA_LINKS = 1
REQUEST_TIMEOUT = 120  # seconds for JSOC HTTP requests

SYNOPTIC_BASE_URL = "https://jsoc1.stanford.edu/data/aia/synoptic/"
TIME_WINDOW = (
    "H1200/", "H1300/", "H1400/", "H1500/", "H1600/", "H1700/",
    "H1800/", "H1900/", "H2000/", "H2100/", "H2200/", "H2300/",
)

def get_links_from_url(url, link_type):
    """
    Fetch a JSOC directory listing and return matching <a> tags from the index page.

    Args:
        url: JSOC index URL to fetch.
        link_type: FOLDER_LINKS for subdirectories (href ends with '/'),
                   DATA_LINKS for .fits files.

    Returns:
        List of BeautifulSoup anchor elements (use tag['href']).
    """
    response = requests.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    if link_type == DATA_LINKS:
        return soup.find_all("a", href=lambda href: href and href.endswith(".fits"))
    return soup.find_all(
        "a", href=lambda href: href and href.endswith("/") and href != "../"
    )

def download_file(url, filename):
    """
    Download one file from url and write it to filename.

    Args:
        url: Full URL of the FITS file.
        filename: Local path to write (parent directory must already exist).

    Raises:
        requests.HTTPError: If the download request fails.
    """
    response = requests.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    with open(filename, "wb") as outfile:
        outfile.write(response.content)
    print(f"Downloaded {filename}")

def local_path_for_jsoc_url(url, download_dir):
    """
    Map a JSOC synoptic FITS URL to a local path under download_dir.

    Layout: {download_dir}/{year}/{wwww}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
    Year from URL path segment [-5]; wavelength folder matches the 4-digit code
    in the filename (e.g. 0171).
    """
    basename = url.split("/")[-1]
    year = url.split("/")[-5]
    return local_path_for_aia_basename(basename, year, download_dir)


def wavelength_already_downloaded(url, download_dir):
    """
    Return True if this wavelength folder already contains a file for this day.

    Expects AIA filenames such as AIA20100515_1952_0171.fits under a matching
    4-digit wavelength folder.
    """
    basename = url.split("/")[-1]
    date_str = date_from_filename(basename)
    if date_str is None:
        return False
    year = url.split("/")[-5]
    dest_path = local_path_for_jsoc_url(url, download_dir)
    wl_dir = os.path.dirname(dest_path)
    if not os.path.isdir(wl_dir):
        return False
    wl_folder = os.path.basename(wl_dir)
    return any(
        file_matches_day_wl(filename, date_str, wl_folder)
        for filename in os.listdir(wl_dir)
    )


def download_files(urls, download_dir, skip_existing=True):
    """
    Download multiple JSOC FITS URLs into download_dir in parallel.

    Args:
        urls: Iterable of full FITS URLs (typically one day, all wavelengths).
        download_dir: Root directory; each file is stored under
            {download_dir}/{year}/{wl_folder}/ per local_path_for_jsoc_url.
        skip_existing: If True, skip individual wavelengths that already have a
            file for that day; download only missing ones (for reruns).

    Raises:
        Any exception from download_file in a worker is re-raised after all
        workers finish.
    """
    url_list = list(urls)
    if not url_list:
        return

    if skip_existing:
        urls_to_download = [
            url for url in url_list
            if not wavelength_already_downloaded(url, download_dir)
        ]
        skipped = len(url_list) - len(urls_to_download)
        if skipped:
            date_str = date_from_filename(url_list[0].split("/")[-1])
            print(f"Skipping {skipped} existing wavelength(s) for {date_str}")
        if not urls_to_download:
            return
        url_list = urls_to_download

    with ThreadPoolExecutor() as executor:
        futures = []
        for url in url_list:
            dest_path = local_path_for_jsoc_url(url, download_dir)
            os.makedirs(os.path.dirname(dest_path), exist_ok=True)
            futures.append(executor.submit(download_file, url, dest_path))

        for future in futures:
            future.result()

def get_time_distance(time_str1, time_str2):
    """
    Absolute difference in minutes between two UT times in HHMM format.

    Used to pick synoptic files closest to a target time (e.g. "1952" for 19:52).

    Args:
        time_str1: First time, 4-digit HHMM (e.g. "0930").
        time_str2: Second time, 4-digit HHMM (e.g. "1952").

    Returns:
        Non-negative int, difference in minutes.
    """
    mins1 = int(time_str1[:2]) * 60 + int(time_str1[2:])
    mins2 = int(time_str2[:2]) * 60 + int(time_str2[2:])
    return abs(mins1 - mins2)


def find_closest_files_for_day(
    day_url,
    desired_wavelengths,
    target_time,
    time_window=TIME_WINDOW,
):
    """
    For one JSOC YYYY/MM/DD/ URL, pick the FITS per wavelength closest to target_time.

    Scans hour folders in time_window that exist for that day. Returns a dict mapping
    each wavelength code to a full FITS URL, or None if no file was found for that band.
    """
    closest_file_dict = {wl: None for wl in desired_wavelengths}
    available_time_folders = [
        time_link["href"]
        for time_link in get_links_from_url(day_url, FOLDER_LINKS)
    ]

    for hour_folder in time_window:
        if hour_folder not in available_time_folders:
            continue
        hour_url = urljoin(day_url, hour_folder)
        hour_file_links = get_links_from_url(hour_url, DATA_LINKS)
        for file_link in hour_file_links:
            href = file_link["href"]
            curr_filename_wl = href.split("_")[-1][:4]
            curr_filename_time = href.split("_")[1]
            if curr_filename_wl not in desired_wavelengths:
                continue
            current_best = closest_file_dict[curr_filename_wl]
            if current_best is None or get_time_distance(
                curr_filename_time, target_time
            ) < get_time_distance(current_best.split("_")[-2], target_time):
                closest_file_dict[curr_filename_wl] = urljoin(hour_url, href)

    return closest_file_dict


class DownloadReport:
    """Simple download log written to a file and stdout."""

    def __init__(self, path: str | None):
        self.path = path
        self._handle = None
        if path:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            self._handle = open(path, "w", encoding="utf-8")

    def log(self, message: str) -> None:
        print(message)
        if self._handle is not None:
            self._handle.write(message + "\n")

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


def parse_day_date(day_url: str) -> date:
    """Extract calendar date from a JSOC synoptic day URL (.../YYYY/MM/DD/)."""
    year, month, day = (int(part) for part in day_url.rstrip("/").split("/")[-3:])
    return date(year, month, day)


def default_report_path(reports_dir: str) -> str:
    """Default download log path for today's date."""
    return os.path.join(reports_dir, f"download_{date.today().isoformat()}.log")


def resolve_download_settings(args):
    """
    Load config.yaml and apply optional CLI overrides.

    Returns:
        (download_dir, target_time, desired_wavelengths, start_date, report_path)
    """
    cfg = apply_overrides(
        load_config(args.config),
        staging_dir=args.download_dir,
        target_time=args.target_time,
        start_date=args.start_date,
        wavelengths=args.wavelengths,
    )
    return (
        cfg.staging_dir,
        cfg.target_time,
        cfg.wavelengths,
        date.fromisoformat(cfg.start_date),
        args.report or default_report_path(cfg.reports_dir),
    )


def parse_args():
    parser = argparse.ArgumentParser(
        description="Download AIA L1.5 synoptic FITS (closest to target time per day)."
    )
    add_config_argument(parser)
    parser.add_argument(
        "--download-dir",
        default=None,
        help="Override staging_dir from config.yaml",
    )
    parser.add_argument(
        "--start-date",
        default=None,
        help="First day to consider, YYYY-MM-DD (overrides config)",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Download log path (default: reports_dir/download_YYYY-MM-DD.log)",
    )
    parser.add_argument(
        "--target-time",
        default=None,
        help="Override target_time from config.yaml (HHMM UT)",
    )
    parser.add_argument(
        "--wavelengths",
        default=None,
        help="Override wavelengths from config.yaml (comma-separated 4-digit codes)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List files that would be downloaded without writing to disk",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    download_dir, target_time, desired_wavelengths, start_date, report_path = (
        resolve_download_settings(args)
    )
    report = DownloadReport(report_path)
    try:
        if args.dry_run:
            report.log("DRY RUN — no files will be downloaded")

        report.log(f"Staging dir: {download_dir}")
        if start_date is not None:
            report.log(f"Start date:  {start_date.isoformat()}")
        if report_path:
            report.log(f"Report:      {report_path}")

        year_links = get_links_from_url(SYNOPTIC_BASE_URL, FOLDER_LINKS)

        for year_link in year_links:
            year_url = urljoin(SYNOPTIC_BASE_URL, year_link["href"])
            month_links = get_links_from_url(year_url, FOLDER_LINKS)

            for month_link in month_links:
                year_month_url = urljoin(year_url, month_link["href"])
                day_links = get_links_from_url(year_month_url, FOLDER_LINKS)

                for day_link in day_links:
                    day_url = urljoin(year_month_url, day_link["href"])
                    day_date = parse_day_date(day_url)
                    if start_date is not None and day_date < start_date:
                        continue
                    closest_file_dict = find_closest_files_for_day(
                        day_url, desired_wavelengths, target_time
                    )

                    missing = [
                        wl for wl, url in closest_file_dict.items() if url is None
                    ]
                    if missing:
                        report.log(
                            f"SKIPPED {day_date.isoformat()} "
                            f"missing: {', '.join(missing)}"
                        )
                        continue

                    report.log(f"DOWNLOADED {day_date.isoformat()}")
                    if args.dry_run:
                        for url in closest_file_dict.values():
                            dest_path = local_path_for_jsoc_url(url, download_dir)
                            if wavelength_already_downloaded(url, download_dir):
                                report.log(f"  skip existing: {dest_path}")
                            else:
                                report.log(f"  would download: {dest_path}")
                    else:
                        download_files(closest_file_dict.values(), download_dir)
    finally:
        report.close()


if __name__ == "__main__":
    main()
