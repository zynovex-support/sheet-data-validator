# Contact import review

40 rows | 33 accepted | 7 rejected | 6 warnings

## Rule failures

- `date`: 2
- `duplicate_key`: 1
- `email`: 1
- `enum`: 2
- `max_length`: 1
- `required`: 2

## Duplicate groups

- Rows 2, 5

## Warnings

- Row 4, Notes: formula-like prefix
- Row 8, Notes: formula-like prefix
- Row 14, Phone: formula-like prefix
- Row 15, Notes: formula-like prefix
- Row 16, Notes: formula-like prefix
- Rows 2, 13: near-duplicate (different Email values)

## Command

```sh
sheet-validate examples/contacts_sample.csv --schema examples/schema.yaml --default-country US --out examples
```
