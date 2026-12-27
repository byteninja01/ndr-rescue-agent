"""Brand configuration loader and startup validator (SRD §14)."""

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator


class BrandConfig(BaseModel):
    """Per-brand configuration schema (§14). Discounts/refunds cannot be enabled."""

    display_name: str
    tone: Literal["formal", "friendly"] = "friendly"
    languages: list[Literal["en", "hi", "hinglish", "ta"]] = Field(
        default_factory=lambda: ["en", "hi", "hinglish", "ta"]
    )
    allowed_actions: list[Literal["reattempt", "address", "prepaid", "rto"]] = Field(
        default_factory=lambda: ["reattempt", "address", "prepaid", "rto"]
    )
    reminder_after_min: int = Field(default=30, ge=1)
    quiet_hours: bool = True
    max_clarifications: int = Field(default=2, ge=1, le=5)

    @field_validator("languages")
    @classmethod
    def _non_empty_langs(cls, v: list) -> list:
        if not v:
            raise ValueError("languages must not be empty")
        return v


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")


@lru_cache
def load_all_brand_configs(config_dir: str = "config/brands") -> dict[str, BrandConfig]:
    """Load and validate default.yaml and all brand YAML files at startup."""
    root = Path(config_dir)
    configs: dict[str, BrandConfig] = {}
    if not root.exists():
        configs["default"] = BrandConfig(display_name="Dellivery Partner")
        return configs

    for path in sorted(root.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        configs[path.stem] = BrandConfig.model_validate(raw)

    if "default" not in configs:
        configs["default"] = BrandConfig(display_name="Dellivery Partner")
    return configs


def get_brand_config(brand_name: str, config_dir: str = "config/brands") -> BrandConfig:
    """Return BrandConfig for `brand_name`, falling back to `default`."""
    configs = load_all_brand_configs(config_dir)
    slug = _slugify(brand_name)
    return configs.get(slug) or configs["default"]
