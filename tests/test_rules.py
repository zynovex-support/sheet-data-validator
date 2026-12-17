import unittest

from sheet_validator.schema import parse
from sheet_validator.validation import phone, validate


class Rules(unittest.TestCase):
    def setUp(self):
        self.schema = parse(
            {
                "columns": {
                    "name": {"required": True},
                    "company": {},
                    "email": {"type": "email", "required": True},
                    "status": {"enum": ["New", "Paused"]},
                    "date": {"type": "date", "date_format": "%m/%d/%Y"},
                    "notes": {"max_length": 8},
                },
                "duplicate_key": "email",
                "near_duplicate": ["name", "company"],
                "header_order": True,
            }
        )
        self.headers = list(self.schema.columns)
        self.row = [" Zoë ", " Studio ", " ZOE@EXAMPLE.ORG ", "New", "02/29/2024", ""]

    def check(self, **changes):
        values = dict(zip(self.headers, self.row))
        values.update(changes)
        return validate([self.headers, list(values.values())], self.schema)

    def test_trim_unicode_and_normalize(self):
        self.assertEqual(
            self.check().clean,
            [["Zoë", "Studio", "zoe@example.org", "New", "2024-02-29", ""]],
        )

    def test_missing_required_header(self):
        with self.assertRaisesRegex(ValueError, "Missing required columns: name"):
            validate([self.headers[1:]], self.schema)

    def test_header_order(self):
        with self.assertRaisesRegex(ValueError, "order"):
            validate([self.headers[::-1]], self.schema)

    def test_disabled_order(self):
        schema = parse({"columns": {"a": {}, "b": {}}})
        self.assertEqual(validate([["b", "a"], ["1", "2"]], schema).clean, [["1", "2"]])

    def test_invalid_headers(self):
        for header in ([], ["name", " name "], ["name", ""]):
            with (
                self.subTest(header=header),
                self.assertRaisesRegex(ValueError, "distinct"),
            ):
                validate([header], self.schema)

    def test_unknown_named_column_preserved(self):
        result = validate(
            [["name", "other", "email"], ["Z", " extra ", "z@example.com"]], self.schema
        )
        self.assertEqual(result.clean[0][1], "extra")

    def test_blank_required(self):
        self.assertIn("name: required", self.check(name="   ").rejects[0][1])

    def test_all_empty_rows_reconciled(self):
        result = validate([self.headers, [], [""] * 6, self.row], self.schema)
        self.assertEqual([n for n, _, _ in result.rejects], [2, 3])
        self.assertEqual(result.failures["empty_row"], 2)
        self.assertEqual(len(result.clean), 1)

    def test_bad_email(self):
        for value in [
            "missing",
            "z@@example.org",
            "a..b@example.com",
            "z@bad",
            "z @example.com",
        ]:
            with self.subTest(value=value):
                self.assertEqual(self.check(email=value).failures, {"email": 1})

    def test_plus_address(self):
        self.assertEqual(
            self.check(email="z+tag@example.com").clean[0][2], "z+tag@example.com"
        )

    def test_enum_is_case_sensitive(self):
        self.assertIn("New, Paused", self.check(status="new").rejects[0][1])

    def test_length_boundary(self):
        self.assertTrue(self.check(notes="abcdefgh ").clean)
        self.assertEqual(self.check(notes="abcdefghi").failures, {"max_length": 1})

    def test_date_format_and_calendar(self):
        for date in ("2024-02-29", "02/29/2025"):
            self.assertIn("date", self.check(date=date).failures)

    def test_all_reasons(self):
        result = self.check(name="", date="yesterday", status="bad")
        self.assertEqual(result.failures, {"required": 1, "date": 1, "enum": 1})
        self.assertEqual(result.rejects[0][1].count(";"), 2)

    def test_duplicate_case_and_spacing(self):
        result = validate(
            [self.headers, self.row, [*self.row[:2], "zoe@example.org", *self.row[3:]]],
            self.schema,
        )
        self.assertEqual(result.duplicates, [[2, 3]])
        self.assertIn("duplicate of row 2", result.rejects[0][1])
        self.assertFalse(result.warnings)

    def test_invalid_first_row_does_not_reserve_key(self):
        result = validate([self.headers, ["", *self.row[1:]], self.row], self.schema)
        self.assertEqual(len(result.clean), 1)
        self.assertEqual(result.rejects[0][0], 2)

    def test_near_match_warning_only(self):
        result = validate(
            [
                self.headers,
                self.row,
                ["zoë", "STUDIO", "other@example.org", "", "", ""],
            ],
            self.schema,
        )
        self.assertEqual(len(result.clean), 2)
        self.assertIn("near-duplicate", result.warnings[0])

    def test_incomplete_identity_not_matched(self):
        self.assertFalse(
            validate(
                [["name", "email"], ["Z", "a@example.org"], ["Z", "b@example.org"]],
                self.schema,
            ).warnings
        )

    def test_formula_prefixes(self):
        for prefix in "=+-@":
            result = self.check(notes="  " + prefix + "abc")
            self.assertEqual(len(result.warnings), 1)
            expected = ("'" if prefix in "=@" else "") + prefix + "abc"
            self.assertEqual(result.clean[0][-1], expected)

    def test_warning_setting_does_not_disable_escaping(self):
        schema = parse({"columns": {"x": {}}, "warn_formulas": False})
        result = validate([["x"], ["=42"]], schema)
        self.assertFalse(result.warnings)
        self.assertEqual(result.clean, [["'=42"]])

    def test_explicit_country_prefix(self):
        self.assertEqual(phone("+1 (202) 555 0101", None), "+12025550101")

    def test_local_number_needs_country(self):
        value = "202-555-0101"
        self.assertEqual(phone(value, None), value)
        self.assertEqual(phone(value, "US"), "+12025550101")

    def test_negative_value_is_not_a_phone(self):
        self.assertEqual(phone("-2025550101", "US"), "-2025550101")

    def test_ambiguous_phone_unchanged(self):
        for value in ("555-0101", "2025550101 ext 2", "0123456789"):
            self.assertEqual(phone(value, "CA"), value)

    def test_schema_typos(self):
        for rules in (
            {"reqired": True},
            {"max_length": True},
            {"enum": "New"},
            {"required": "yes"},
            {"type": "date", "date_format": "%Q"},
        ):
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                parse({"columns": {"field": rules}})

    def test_unknown_duplicate_key(self):
        with self.assertRaisesRegex(ValueError, "duplicate_key"):
            parse({"columns": {"field": {}}, "duplicate_key": "unknown"})
