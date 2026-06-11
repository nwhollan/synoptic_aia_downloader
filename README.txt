AIA L1.5 Synoptic Download Pipeline
===================================

Downloads AIA L1.5 synoptic FITS from JSOC (one image per day per wavelength,
closest to target_time UT), verifies quality and copies passing days to a
canonical verified archive, then processes verified FITS into corrected HDF5
files. Staging and verified are read-only during verify and process.


Directory layout on disk
------------------------

  {staging_dir}/{YYYY}/{wwww}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
  {verified_dir}/{YYYY}/{wwww}/AIA{YYYYMMDD}_{HHMM}_{wwww}.fits
  {processed_dir}/{171A}/{YYYY}/{YYYYMMDD}_{HHMM}_{wl}A.hdf5

Example:
  ./data/aia/staging/2010/0171/AIA20100514_1952_0171.fits
  ./data/aia/verified/2010/0171/AIA20100514_1952_0171.fits
  ./data/aia/processed/171A/2010/20100514_1952_171A.hdf5

Wavelength folders in staging/verified use 4-digit codes (0094, 0171, 0193,
0304). Processed HDF5 files use band labels without leading zeros (94A, 171A,
193A, 304A).


Setup
-----

  python -m venv .venv
  source .venv/bin/activate
  pip install -r requirements.txt

Edit config.yaml with your paths and start_date before the first run.


config.yaml
-----------

  staging_dir    Raw downloads from JSOC (backup; verify reads only)
  verified_dir   QC-passing days copied here (canonical dataset; process reads only)
  processed_dir  Corrected HDF5 output from the process step
  reports_dir    Download, verify, and process log files
  tmp_dir        JSOC alternates during verify (temporary)
  downscale      If true, downscale 1024x1024 images to 512x512 (default: true)
  wavelengths    4-digit band list
  target_time    UT time HHMM for closest-file selection (default 1952)
  start_date     First calendar day to consider (YYYY-MM-DD)
  synoptic_base_url  JSOC synoptic index root URL
  time_window    Hour folders to search (e.g. H1200–H2300)

All pipeline settings live in config.yaml. CLI flags on individual scripts
override config values when needed.


Running the pipeline
--------------------

  python run_pipeline.py              # download + verify + process (default)
  python run_pipeline.py download
  python run_pipeline.py verify
  python run_pipeline.py process
  python run_pipeline.py --config /path/to/config.yaml all

Or run steps individually:

  python get_1p5_data_multi.py --config config.yaml
  python check_downloaded_files.py --config config.yaml
  python process_verified_files.py --config config.yaml

Dry-run (no files written):

  python get_1p5_data_multi.py --config config.yaml --dry-run
  python process_verified_files.py --config config.yaml --dry-run

Process without downscaling:

  python process_verified_files.py --config config.yaml --no-downscale


Incremental updates
-------------------

1. Find the last date present in verified_dir (check any wavelength folder).
2. Set start_date in config.yaml to the day after that date.
3. Run download to fetch new days into staging.
4. Run verify to copy new passing days into verified.
5. Run process to generate HDF5 for new verified files.

Verify skips days already complete in verified_dir, so rerunning verify is safe
and only promotes new staging data. Process skips files that already have a
matching HDF5 in processed_dir, so rerunning process is safe and only handles
new verified FITS.


What each step does
-------------------

Download (get_1p5_data_multi.py)
  - Crawls JSOC synoptic index from start_date onward
  - Downloads a day only when all configured wavelengths are found
    (subject to TIME_WINDOW)
  - Skips days before start_date and wavelengths already in staging
  - Logs to reports/download_YYYY-MM-DD.log

Verify (check_downloaded_files.py)
  - Reads staging only; never deletes or modifies staging files
  - Checks QUALITY == 0, no NaNs, max > 1
  - Tries JSOC alternates in tmp_dir for bad files
  - Copies complete passing days to verified_dir (copy2)
  - Logs to reports/verify_YYYY-MM-DD.log

Process (process_verified_files.py)
  - Reads verified_dir only; never modifies verified files
  - Applies exposure-time normalization and aiapy degradation correction
  - Optionally downscales 1024→512 (config downscale or --no-downscale)
  - Writes HDF5 to processed_dir; skips existing output files
  - Logs to reports/process_YYYY-MM-DD.log


Log format
----------

Download:
  DOWNLOADED 2010-05-14
  SKIPPED 2010-05-15 missing: 0193, 0304
  SUMMARY downloaded=120, skipped=45

Verify:
  VERIFIED 2010-05-14
  BAD_QUALITY 2010-05-16 0171
  REPLACED 2010-05-16 0171
  SKIPPED 2010-05-17 no good file: 0171
  SUMMARY verified=2, already_verified=150, skipped_missing=3, ...

Process:
  PROCESSED 171A/2010/20100514_1952_171A.hdf5
  ERROR bad_name.fits: unparseable AIA filename
  SUMMARY processed=120, skipped_existing=45, errors=0


Files in this directory
-----------------------

  config.yaml              Pipeline settings
  config.py                Config loader
  run_pipeline.py          Orchestrator (download / verify / process / all)
  get_1p5_data_multi.py    JSOC downloader → staging
  check_downloaded_files.py  QC + copy staging → verified
  process_verified_files.py  Exposure/degradation correction → processed HDF5
  aia_paths.py             Shared filename/path helpers
  pipeline_report.py       Shared logging helpers
