"""Load a small, explicit schema. Reject typos rather than skipping checks."""

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Column:
    required: bool = False
    type: str = "text"
    enum: tuple[str, ...] = ()
    max_length: int | None = None
    date_format: str | None = None


@dataclass(frozen=True)
class Schema:
    columns: dict[str, Column]
    header_order: bool = False
    duplicate_key: str | None = None
    near_duplicate: tuple[str, ...] = ()
    warn_formulas: bool = True


def check_keys(data: Any, model: type, label: str) -> None:
    if not isinstance(data, dict):
        raise ValueError(f"{label} must be a mapping")
    for key, value in data.items():
        if key not in model.__annotations__:
            raise ValueError(f"Unknown {label} option: {key}")
        if value is None:
            raise ValueError(f"{label}.{key} cannot be null")
        if (
            key in ("required", "header_order", "warn_formulas")
            and type(value) is not bool
        ):
            raise ValueError(f"{label}.{key} should be true or false")


def strings(values: Any, label: str) -> tuple[str, ...]:
    if (
        not isinstance(values, list)
        or not values
        or not all(isinstance(v, str) and v.strip() for v in values)
    ):
        raise ValueError(f"{label} must be a nonempty list of strings")
    return tuple(values)


def column(name: str, rules: Any) -> Column:
    if not isinstance(name, str) or not name or name.strip() != name:
        raise ValueError("Column names must be nonempty, trimmed strings")
    check_keys(rules, Column, name)
    kind = rules.get("type", "text")
    if kind not in ("text", "email", "phone", "date"):
        raise ValueError(f"{name}: unknown type {kind}")
    limit = rules.get("max_length", 1)
    if type(limit) is not int or limit < 1:
        raise ValueError(f"{name}: max_length must be a positive integer")
    if "enum" in rules:
        rules = dict(rules, enum=strings(rules["enum"], name + ".enum"))
    if "date_format" in rules and kind != "date":
        raise ValueError(f"{name}: date_format requires type date")
    if kind == "date":
        fmt = rules.get("date_format", "%Y-%m-%d")
        if not isinstance(fmt, str) or sorted(re.findall(r"%[a-zA-Z]", fmt)) != [
            "%Y",
            "%d",
            "%m",
        ]:
            raise ValueError(f"{name}: use %Y, %m and %d in date_format")
        try:
            datetime.strptime(datetime(2024, 12, 31).strftime(fmt), fmt)
        except (ValueError, KeyError) as exc:
            raise ValueError(f"{name}: invalid date_format") from exc
        rules = dict(rules, date_format=fmt)
    return Column(**rules)


def parse(data: Any) -> Schema:
    check_keys(data, Schema, "schema")
    fields = data.get("columns")
    if not isinstance(fields, dict) or not fields:
        raise ValueError("Define columns as a nonempty mapping")
    columns = {name: column(name, rules) for name, rules in fields.items()}
    key = data.get("duplicate_key")
    if key is not None and (not isinstance(key, str) or key not in columns):
        raise ValueError("duplicate_key must name a column")
    near = ()
    if "near_duplicate" in data:
        near = strings(data["near_duplicate"], "near_duplicate")
        if not key or not set(near) <= columns.keys():
            raise ValueError(
                "near_duplicate requires existing columns and a duplicate_key"
            )
    return Schema(**dict(data, columns=columns, near_duplicate=near))


def load(path: Path) -> Schema:
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        return parse(json.loads(text))
    if path.suffix.lower() not in (".yaml", ".yml"):
        raise ValueError("Schema must be JSON or YAML")
    try:
        import yaml
    except ImportError as exc:
        raise ValueError("YAML unsupported: install PyYAML or use JSON") from exc
    try:
        return parse(yaml.safe_load(text))
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML: {exc}") from exc
