"""Load and check config.yml."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


class ConfigError(ValueError):
    """The configuration is missing something or has an impossible value."""


@dataclass(frozen=True)
class Config:
    root: Path
    paths: dict
    warning: dict
    backtest: dict
    quality: dict
    site: dict

    def path(self, name: str) -> Path:
        return self.root / self.paths[name]


def load_config(path: str | Path) -> Config:
    path = Path(path).resolve()
    if not path.exists():
        raise ConfigError(f"config file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    missing = {"paths", "warning", "backtest", "quality", "site"} - raw.keys()
    if missing:
        raise ConfigError(f"config is missing: {', '.join(sorted(missing))}")
    w = raw["warning"]
    if not 1 <= w["first_week"] <= w["last_week"]:
        raise ConfigError("warning.first_week must be between 1 and last_week")
    if not 0 < w["weekly_call_share"] <= 1:
        raise ConfigError("warning.weekly_call_share must be above 0 and at most 1")
    if w["horizon_days"] < 7:
        raise ConfigError("warning.horizon_days must be at least 7")
    return Config(root=path.parent, **{k: raw[k] for k in ("paths", "warning", "backtest", "quality", "site")})
