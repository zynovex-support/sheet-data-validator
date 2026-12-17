"""Command line, table readers and review artifacts."""

import argparse
import csv
import json
import shlex
import sys
from datetime import date
from pathlib import Path
from typing import Sequence

from .schema import load
from .validation import Cell, Result, protect, validate


def read_sheet(path: Path) -> list[list[Cell]]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.reader(stream, strict=True))
    if path.suffix.lower() != ".xlsx":
        raise ValueError("Expected a CSV or XLSX file")
    try:
        import openpyxl
    except ImportError as exc:
        raise ValueError("XLSX unsupported: install openpyxl or export CSV") from exc
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=False)
        try:
            return [
                [
                    cell
                    if isinstance(cell, date)
                    else ""
                    if cell is None
                    else str(cell)
                    for cell in row
                ]
                for row in book.worksheets[0].values
            ]
        finally:
            book.close()
    except Exception as exc:
        raise ValueError(f"Cannot read XLSX: {exc}") from exc


def report(result: Result, command: str) -> str:
    lines = ["# Contact import review", "", result.summary, "", "## Rule failures", ""]
    for name, count in sorted(result.failures.items()):
        lines.append(f"- `{name}`: {count}")
    if not result.failures:
        lines.append("None.")
    lines.extend(["", "## Duplicate groups", ""])
    for group in result.duplicates:
        lines.append("- Rows " + ", ".join(map(str, group)))
    if not result.duplicates:
        lines.append("None.")
    lines.extend(["", "## Warnings", ""])
    lines.extend(f"- {text}" for text in result.warnings)
    if not result.warnings:
        lines.append("None.")
    lines.extend(["", "## Command", "", "```sh", command, "```", ""])
    return "\n".join(lines)


def write_outputs(result: Result, output: Path, command: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    headers = list(map(protect, result.headers))
    with (output / "clean.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writerow(headers)
        writer.writerows(result.clean)
    with (output / "rejects.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, quoting=csv.QUOTE_ALL, lineterminator="\n")
        writer.writerow(["row_number", "reasons", *headers, "extra_cells"])
        for number, reasons, row in result.rejects:
            cells = row[: len(headers)]
            cells.extend([""] * (len(headers) - len(cells)))
            extra = row[len(headers) :]
            writer.writerow(
                [
                    number,
                    reasons,
                    *cells,
                    json.dumps(extra, ensure_ascii=False) if extra else "",
                ]
            )
    (output / "report.md").write_text(report(result, command), encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="sheet-validate", description="Check a contacts export before import."
    )
    parser.add_argument(
        "input", type=Path, help="CSV export or first sheet of an XLSX workbook"
    )
    parser.add_argument("--schema", type=Path, required=True, help="JSON or YAML rules")
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("output"),
        help="output directory (default: output)",
    )
    parser.add_argument(
        "--default-country", choices=["US", "CA"], help="interpret local phone numbers"
    )
    tokens = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(tokens)
    try:
        for name in ("clean.csv", "rejects.csv", "report.md"):
            target = args.out / name
            if target.exists() and (
                target.samefile(args.input) or target.samefile(args.schema)
            ):
                raise ValueError(f"Output would overwrite source: {target}")
        schema = load(args.schema)
        result = validate(read_sheet(args.input), schema, args.default_country)
        write_outputs(result, args.out, shlex.join([parser.prog, *tokens]))
    except (OSError, ValueError, csv.Error) as exc:
        print(f"{parser.prog}: {exc}", file=sys.stderr)
        return 2
    print(result.summary)
    return int(bool(result.rejects))


if __name__ == "__main__":
    sys.exit(main())
