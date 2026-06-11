"""Load shared pipeline settings from config.yaml."""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG_NAME = "config.yaml"
REQUIRED_KEYS = (
    "staging_dir",
    "verified_dir",
    "processed_dir",
    "reports_dir",
    "tmp_dir",
    "wavelengths",
    "target_time",
    "start_date",
    "synoptic_base_url",
    "time_window",
)


@dataclass(frozen=True)
class PipelineConfig:
    staging_dir: str
    verified_dir: str
    processed_dir: str
    reports_dir: str
    tmp_dir: str
    wavelengths: tuple[str, ...]
    target_time: str
    start_date: str
    synoptic_base_url: str
    time_window: tuple[str, ...]
    downscale: bool = True

    @property
    def wavelengths_csv(self) -> str:
        return ",".join(self.wavelengths)


def _default_config_path() -> Path:
    return Path(__file__).resolve().parent / DEFAULT_CONFIG_NAME


def _normalize_url(url: Any) -> str:
    text = str(url).strip()
    if not text.endswith("/"):
        text += "/"
    return text


def _normalize_time_window(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("time_window must be a non-empty list of JSOC hour folders")
    out = []
    for folder in raw:
        text = str(folder).strip()
        if not text.endswith("/"):
            text += "/"
        out.append(text)
    return tuple(out)


def _normalize_wavelengths(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list) or not raw:
        raise ValueError("wavelengths must be a non-empty list of 4-digit codes")
    out = []
    for code in raw:
        text = str(code).strip()
        if not text.isdigit():
            raise ValueError(f"invalid wavelength code: {code!r}")
        out.append(text.zfill(4))
    return tuple(out)


def load_config(path: str | Path | None = None) -> PipelineConfig:
    """
    Load pipeline config from YAML.

    Args:
        path: Config file path. Defaults to config.yaml next to this module.

    Returns:
        PipelineConfig with normalized absolute directory paths and 4-digit wavelengths.
    """
    config_path = Path(path) if path is not None else _default_config_path()
    if not config_path.is_file():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with config_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)

    if not isinstance(data, dict):
        raise ValueError(f"Config root must be a mapping: {config_path}")

    missing = [key for key in REQUIRED_KEYS if key not in data]
    if missing:
        raise ValueError(f"Missing config keys in {config_path}: {', '.join(missing)}")

    downscale = data.get("downscale", True)
    if not isinstance(downscale, bool):
        raise ValueError("downscale must be a boolean")

    return PipelineConfig(
        staging_dir=str(Path(data["staging_dir"]).expanduser().resolve()),
        verified_dir=str(Path(data["verified_dir"]).expanduser().resolve()),
        processed_dir=str(Path(data["processed_dir"]).expanduser().resolve()),
        reports_dir=str(Path(data["reports_dir"]).expanduser().resolve()),
        tmp_dir=str(Path(data["tmp_dir"]).expanduser().resolve()),
        wavelengths=_normalize_wavelengths(data["wavelengths"]),
        target_time=str(data["target_time"]).strip(),
        start_date=str(data["start_date"]).strip(),
        synoptic_base_url=_normalize_url(data["synoptic_base_url"]),
        time_window=_normalize_time_window(data["time_window"]),
        downscale=downscale,
    )


def apply_overrides(config: PipelineConfig, **overrides: Any) -> PipelineConfig:
    """
    Return a new PipelineConfig with non-None overrides applied.

    Intended for CLI flags that override config file values in later phases.
    Unknown keys are ignored.
    """
    allowed = {field.name for field in fields(PipelineConfig)}
    updates = {}
    for key, value in overrides.items():
        if key not in allowed or value is None:
            continue
        if key == "wavelengths":
            if isinstance(value, str):
                value = tuple(
                    part.strip().zfill(4)
                    for part in value.split(",")
                    if part.strip()
                )
            else:
                value = _normalize_wavelengths(list(value))
        elif key.endswith("_dir"):
            value = str(Path(value).expanduser().resolve())
        elif key == "synoptic_base_url":
            value = _normalize_url(value)
        elif key == "time_window":
            value = _normalize_time_window(list(value))
        elif key == "downscale":
            value = bool(value)
        else:
            value = (
                str(value).strip()
                if key in ("target_time", "start_date")
                else value
            )
        updates[key] = value

    if not updates:
        return config
    return PipelineConfig(**{**config.__dict__, **updates})


def add_config_argument(parser) -> None:
    """Register --config on an argparse parser."""
    parser.add_argument(
        "--config",
        default=None,
        help=f"Path to YAML config (default: ./{DEFAULT_CONFIG_NAME})",
    )
