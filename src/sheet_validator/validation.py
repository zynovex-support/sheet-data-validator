"""Pure table validation. Row numbers refer to records, not physical lines."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime

from .schema import Column, Schema

Cell = str | date
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
EMAIL = re.compile(rf"[a-z0-9!#$%&'*+/=?^_`{{|}}~.\-]+@(?:{LABEL}\.)+[a-z]{{2,63}}")


@dataclass
class Result:
    headers: list[str]
    clean: list[list[str]] = field(default_factory=list)
    rejects: list[tuple[int, str, list[str]]] = field(default_factory=list)
    failures: Counter[str] = field(default_factory=Counter)
    duplicates: list[list[int]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        accepted, rejected = len(self.clean), len(self.rejects)
        return f"{accepted + rejected} rows | {accepted} accepted | {rejected} rejected | {len(self.warnings)} warnings"


def phone(value: str, country: str | None) -> str:
    if value.startswith(("-", ".")) or not value[-1:].isdigit():
        return value
    compact = re.sub(r"[ ().-]", "", value)
    if re.fullmatch(r"\+[1-9][0-9]{7,14}", compact):
        return compact
    if country in ("US", "CA") and re.fullmatch(
        r"1?[2-9][0-9]{2}[2-9][0-9]{6}", compact
    ):
        return "+1" + compact[-10:]
    return value


def normalize(
    cell: Cell, rule: Column, country: str | None
) -> tuple[str, dict[str, str]]:
    value = str(cell).strip()
    errors = {}
    if not value:
        return "", {"required": "required value is missing"} if rule.required else {}
    if rule.type == "email":
        value = value.lower()
        local = value.partition("@")[0]
        if (
            not EMAIL.fullmatch(value)
            or ".." in local
            or local.startswith(".")
            or local.endswith(".")
        ):
            errors["email"] = "invalid email address"
    elif rule.type == "date":
        fmt = rule.date_format or "%Y-%m-%d"
        try:
            if isinstance(cell, datetime):
                value = cell.date().isoformat()
            elif not isinstance(cell, date):
                value = datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            errors["date"] = f"expected a valid date ({fmt})"
    elif rule.type == "phone":
        value = phone(value, country)
    if rule.enum and value not in rule.enum:
        errors["enum"] = "expected one of " + ", ".join(rule.enum)
    if rule.max_length and len(value) > rule.max_length:
        errors["max_length"] = f"exceeds {rule.max_length} characters"
    return value, errors


def check_header(headers: list[str], schema: Schema) -> None:
    if not headers or not all(headers) or len(set(headers)) != len(headers):
        raise ValueError("Expected a header with distinct, nonempty names")
    missing = [
        name
        for name, rule in schema.columns.items()
        if rule.required and name not in headers
    ]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))
    observed = [name for name in headers if name in schema.columns]
    expected = [name for name in schema.columns if name in headers]
    if schema.header_order and observed != expected:
        raise ValueError("Expected header order: " + ", ".join(expected))


def protect(value: str) -> str:
    return "'" + value if value.startswith(("=", "@")) else value


def validate(
    table: list[list[Cell]], schema: Schema, country: str | None = None
) -> Result:
    if not table:
        raise ValueError("Empty input: expected a header")
    headers = [str(cell).strip() for cell in table[0]]
    check_header(headers, schema)
    result = Result(headers)
    accepted: dict[str, int] = {}
    groups: dict[str, list[int]] = defaultdict(list)
    matches: dict[tuple[str, ...], dict[str, int]] = defaultdict(dict)
    for number, row in enumerate(table[1:], 2):
        errors: list[str] = []
        values: dict[str, str] = {}
        if len(row) != len(headers):
            errors.append(f"expected {len(headers)} cells, found {len(row)}")
            result.failures["row_width"] += 1
        if not any(str(cell).strip() for cell in row):
            errors.append("empty row")
            result.failures["empty_row"] += 1
        for index, cell in enumerate(row):
            name = headers[index] if index < len(headers) else f"extra cell {index + 1}"
            if schema.warn_formulas and str(cell).strip().startswith(
                ("=", "+", "-", "@")
            ):
                result.warnings.append(f"Row {number}, {name}: formula-like prefix")
            if index >= len(headers):
                continue
            value, issues = normalize(cell, schema.columns.get(name, Column()), country)
            values[name] = value
            for rule, reason in issues.items():
                errors.append(f"{name}: {reason}")
                result.failures[rule] += 1

        key = values.get(schema.duplicate_key or "", "").casefold()
        if key:
            groups[key].append(number)
            if key in accepted:
                errors.append(
                    f"{schema.duplicate_key}: duplicate of row {accepted[key]}"
                )
                result.failures["duplicate_key"] += 1
        if errors:
            result.rejects.append((number, "; ".join(errors), list(map(str, row))))
            continue
        if key:
            accepted[key] = number
            identity = tuple(
                values.get(name, "").casefold() for name in schema.near_duplicate
            )
            if identity and all(identity):
                matches[identity][key] = number
        result.clean.append([protect(value) for value in values.values()])

    result.duplicates = [rows for rows in groups.values() if len(rows) > 1]
    for entries in matches.values():
        if len(entries) > 1:
            rows = ", ".join(map(str, entries.values()))
            result.warnings.append(
                f"Rows {rows}: near-duplicate (different {schema.duplicate_key} values)"
            )
    return result
