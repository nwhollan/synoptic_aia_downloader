"""Tests for config.py."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import PipelineConfig, apply_overrides, load_config

MINIMAL_CONFIG = {
    "staging_dir": "./data/staging",
    "verified_dir": "./data/verified",
    "processed_dir": "./data/processed",
    "reports_dir": "./data/reports",
    "tmp_dir": "./data/tmp",
    "wavelengths": ["94", "171"],
    "target_time": "1952",
    "start_date": "2010-05-14",
    "synoptic_base_url": "https://jsoc1.stanford.edu/data/aia/synoptic",
    "time_window": ["H1200", "H1900/"],
}


def write_config(tmp_path: Path, data: dict | None = None) -> Path:
    config_path = tmp_path / "config.yaml"
    with config_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data if data is not None else MINIMAL_CONFIG, handle)
    return config_path


def test_load_config_normalizes_values(tmp_path):
    config_path = write_config(tmp_path)
    cfg = load_config(config_path)

    assert cfg.staging_dir.endswith("/data/staging")
    assert cfg.verified_dir.endswith("/data/verified")
    assert cfg.processed_dir.endswith("/data/processed")
    assert cfg.downscale is True
    assert cfg.wavelengths == ("0094", "0171")
    assert cfg.target_time == "1952"
    assert cfg.start_date == "2010-05-14"
    assert cfg.synoptic_base_url == "https://jsoc1.stanford.edu/data/aia/synoptic/"
    assert cfg.time_window == ("H1200/", "H1900/")


def test_load_config_default_path():
    cfg = load_config()
    assert cfg.wavelengths == ("0094", "0171", "0193", "0304")
    assert cfg.synoptic_base_url.endswith("/")


def test_wavelengths_csv_property(tmp_path):
    cfg = load_config(write_config(tmp_path))
    assert cfg.wavelengths_csv == "0094,0171"


def test_load_config_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="Config file not found"):
        load_config(tmp_path / "missing.yaml")


def test_load_config_missing_required_key(tmp_path):
    data = dict(MINIMAL_CONFIG)
    del data["staging_dir"]
    with pytest.raises(ValueError, match="Missing config keys"):
        load_config(write_config(tmp_path, data))


def test_load_config_invalid_root(tmp_path):
    config_path = tmp_path / "config.yaml"
    config_path.write_text("- not_a_mapping\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Config root must be a mapping"):
        load_config(config_path)


def test_load_config_invalid_wavelength(tmp_path):
    data = dict(MINIMAL_CONFIG)
    data["wavelengths"] = ["0094", "bad"]
    with pytest.raises(ValueError, match="invalid wavelength code"):
        load_config(write_config(tmp_path, data))


def test_load_config_empty_time_window(tmp_path):
    data = dict(MINIMAL_CONFIG)
    data["time_window"] = []
    with pytest.raises(ValueError, match="time_window must be a non-empty list"):
        load_config(write_config(tmp_path, data))


def test_apply_overrides_updates_paths_and_wavelengths(tmp_path):
    base = load_config(write_config(tmp_path))
    updated = apply_overrides(
        base,
        staging_dir="./new/staging",
        wavelengths="0094,193",
        target_time=" 2000 ",
        start_date=" 2020-01-01 ",
        synoptic_base_url="https://example.com/synoptic",
        time_window=["H1200"],
        unknown_key="ignored",
        verified_dir=None,
    )

    assert updated.staging_dir.endswith("/new/staging")
    assert updated.wavelengths == ("0094", "0193")
    assert updated.target_time == "2000"
    assert updated.start_date == "2020-01-01"
    assert updated.synoptic_base_url == "https://example.com/synoptic/"
    assert updated.time_window == ("H1200/",)
    assert updated.verified_dir == base.verified_dir


def test_apply_overrides_no_changes_returns_same_object(tmp_path):
    base = load_config(write_config(tmp_path))
    assert apply_overrides(base) is base


def test_apply_overrides_returns_new_config_instance(tmp_path):
    base = load_config(write_config(tmp_path))
    updated = apply_overrides(base, target_time="2100")
    assert updated is not base
    assert isinstance(updated, PipelineConfig)
    assert updated.target_time == "2100"
    assert base.target_time == "1952"
