"""Shared pipeline logging helpers."""

from __future__ import annotations

import os
from datetime import date

LABEL_WIDTH = 14


class PipelineReport:
    """Simple pipeline log written to a file and stdout."""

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

    def detail(self, message: str) -> None:
        """Indented detail line for dry-run or file-level notes."""
        self.log(f"  {message}")

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None


def default_report_path(reports_dir: str, prefix: str) -> str:
    """Default log path for today's date, e.g. download_2026-06-02.log."""
    return os.path.join(reports_dir, f"{prefix}_{date.today().isoformat()}.log")


def log_header(report: PipelineReport, fields: dict[str, str]) -> None:
    """Print aligned header fields (label: value)."""
    for label, value in fields.items():
        report.log(f"{label + ':':<{LABEL_WIDTH}} {value}")


def log_downloaded(report: PipelineReport, day: str) -> None:
    report.log(f"DOWNLOADED {day}")


def log_verified(report: PipelineReport, day: str) -> None:
    report.log(f"VERIFIED {day}")


def log_processed(report: PipelineReport, label: str) -> None:
    report.log(f"PROCESSED {label}")


def log_process_error(report: PipelineReport, label: str, error: str) -> None:
    report.log(f"ERROR {label}: {error}")


def log_skipped_missing(report: PipelineReport, day: str, wavelengths: list[str] | tuple[str, ...]) -> None:
    report.log(f"SKIPPED {day} missing: {', '.join(wavelengths)}")


def log_skipped_no_good_file(
    report: PipelineReport, day: str, wavelengths: list[str] | tuple[str, ...]
) -> None:
    report.log(f"SKIPPED {day} no good file: {', '.join(wavelengths)}")


def log_bad_quality(report: PipelineReport, day: str, wl: str) -> None:
    report.log(f"BAD_QUALITY {day} {wl}")


def log_replaced(report: PipelineReport, day: str, wl: str) -> None:
    report.log(f"REPLACED {day} {wl}")


def log_summary(report: PipelineReport, **counts: int) -> None:
    parts = ", ".join(f"{key}={value}" for key, value in counts.items())
    report.log(f"SUMMARY {parts}")
