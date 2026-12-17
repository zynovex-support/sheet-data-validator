# sheet-validate

Export a Google Sheet as CSV and check your contacts before a CRM import.<br>
Keep normalized leads in one file and route rejected rows to a separate review queue.<br>
See exactly what failed and how to rerun the check, without uploading your data.

**[40 input rows](examples/contacts_sample.csv) = [33 accepted](examples/clean.csv) + [7 rejected](examples/rejects.csv)** · [6 warnings and the full report](examples/report.md)

## Quick start

With Python 3.10+ in a virtual environment, run from the repository root:

```sh
python -m pip install -e '.[yaml]'
sheet-validate examples/contacts_sample.csv --schema examples/schema.yaml --default-country US --out examples
```

The sample intentionally returns **1**. It regenerates the three linked outputs.
For your own file, choose **File → Download → Comma-separated values (.csv)**
in Google Sheets, replace the input and schema paths, and omit `--out` to write
into `output/`. Each run replaces the three output files in that directory.

CSV with JSON rules needs only `python -m pip install -e .`. For YAML and Excel
support together use `python -m pip install -e '.[yaml,xlsx]'`. Excel input reads
only the first worksheet, preserves formulas as text and uses native dates.
Use UTF-8 CSV (with or without a BOM) for the most predictable text export.

## What changes?

| Record | Input | Result |
| --- | --- | --- |
| 2 | ` MIRA@example.com ` · `(202) 555-0101` · `03/04/2026` | `mira@example.com` · `+12025550101` · `2026-03-04` |
| 4 | `=1+2` in Notes | `'=1+2` in `clean.csv`, plus a warning |
| 5 | `mira@EXAMPLE.COM` | Rejected: duplicate of row 2 |
| 13 | Same name and company as row 2, different email | Accepted with a near-duplicate warning |

Record numbers count the header as 1. A quoted newline stays inside its field.
Blank records and rows with the wrong number of cells go to `rejects.csv`;
overflow cells are stored as a JSON list in `extra_cells`. Rejected rows keep
the original values alongside all detected reasons. One row can fail several
rules, so failure counts need not sum to the number of rejected rows.

## Configure the checks

Copy [the YAML schema](examples/schema.yaml) or start with this JSON equivalent
for a single email column:

```json
{
  "columns": {"Email": {"type": "email", "required": true}},
  "duplicate_key": "Email"
}
```

- `columns` maps case-sensitive headers to rules. `required` checks both the
  header and nonblank values. `header_order: true` checks the relative order
  of declared columns. Extra named columns are retained. All text is trimmed.
- `type: email` lowercases and checks common address syntax, not deliverability.
  `duplicate_key` compares nonblank keys case-insensitively. The first valid
  occurrence wins. Duplicate groups list all occurrences, including invalid rows.
- `near_duplicate: [Name, Company]` warns when accepted rows match on all
  listed nonblank fields, ignoring case, but have different keys.
- `enum` is a case-sensitive list of allowed strings. `max_length` counts
  characters after normalization. Optional blank values skip these checks.
- `type: date` parses `date_format` using `%Y`, `%m`, `%d` (default `%Y-%m-%d`)
  and writes ISO dates. `type: phone` compacts international numbers with an
  explicit `+`. Only `--default-country US` or `CA` enables local ten-digit
  numbers with optional leading `1`. Ambiguous numbers remain unchanged.
- `warn_formulas` defaults to true. Leading `=`, `+`, `-`, or `@` triggers a
  warning, even for international phone numbers. Clean values starting with
  `=` or `@` always get a leading apostrophe. **Import CSV as plain text**:
  `+` and `-` are not escaped, and rejects retain the original input.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | All rows accepted; warnings may still need review |
| `1` | Some rows rejected; review `rejects.csv` and `report.md` |
| `2` | Usage, schema, header, file or parsing error; do not use previous outputs |

Run `python -m unittest discover -s tests -v` after installation. Optional
format tests run when their extras are installed. The table is processed in
memory, so this tool is intended for ordinary spreadsheet exports.

Independent demo project, not client work. Data is synthetic.

[MIT License](LICENSE)
