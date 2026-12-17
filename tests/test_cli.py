import csv
import io
import json
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sheet_validator.cli import main


class Command(unittest.TestCase):
    def setUp(self):
        self.root = Path("output-" + uuid4().hex)
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.source = self.root / "leads.csv"
        self.schema = self.root / "rules.json"
        self.schema.write_text(
            '{"columns":{"Email":{"type":"email","required":true}}}', encoding="utf-8"
        )
        self.out = self.root / "results here"
        self.err = io.StringIO()

    def invoke(self, text=None):
        if text is not None:
            self.source.write_text(text, encoding="utf-8")
        with redirect_stdout(io.StringIO()), redirect_stderr(self.err):
            return main(
                [str(self.source), "--out", str(self.out), "--schema", str(self.schema)]
            )

    def rows(self, filename="clean.csv"):
        with (self.out / filename).open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def test_bom_quoted_newline_unicode(self):
        code = self.invoke('\ufeffEmail,Name\n M@example.org ,"Mía\nVale"\n')
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(), [{"Email": "m@example.org", "Name": "Mía\nVale"}])
        self.assertEqual(self.rows("rejects.csv"), [])
        self.assertIn(
            f"'{self.out}'", (self.out / "report.md").read_text(encoding="utf-8")
        )

    def test_embedded_carriage_return_stays_in_one_cell(self):
        self.assertEqual(self.invoke('Email,Note\na@example.org,"A\rB"\n'), 0)
        self.assertEqual(self.rows()[0]["Note"], "A\rB")

    def test_record_numbers_not_line_numbers(self):
        self.assertEqual(self.invoke('Email,Name\na@example.org,"A\nB"\n\nbad,C\n'), 1)
        self.assertEqual(
            [r["row_number"] for r in self.rows("rejects.csv")], ["3", "4"]
        )

    def test_extra_cells_retained(self):
        self.assertEqual(self.invoke('Email\na@example.org,"x,y",z\n'), 1)
        reject = self.rows("rejects.csv")[0]
        self.assertEqual(json.loads(reject["extra_cells"]), ["x,y", "z"])
        self.assertIn("found 3", reject["reasons"])

    def test_empty_file(self):
        self.assertEqual(self.invoke(""), 2)
        self.assertIn("header", self.err.getvalue())

    def test_missing_source(self):
        self.assertEqual(self.invoke(), 2)
        self.assertIn("leads.csv", self.err.getvalue())

    def test_header_only(self):
        self.assertEqual(self.invoke("Email\n"), 0)
        self.assertEqual(self.rows(), [])

    def test_unclosed_quote(self):
        self.assertEqual(self.invoke('Email\n"broken'), 2)
        self.assertFalse(self.out.exists())

    def test_malformed_schema(self):
        self.schema.write_text("{bad", encoding="utf-8")
        self.assertEqual(self.invoke("Email\n"), 2)
        self.assertFalse(self.out.exists())

    def test_input_never_overwritten(self):
        self.out = self.root
        self.source = self.root / "clean.csv"
        text = "Email\n BAD \n"
        self.assertEqual(self.invoke(text), 2)
        self.assertEqual(self.source.read_text(encoding="utf-8"), text)

    def test_no_excel_extra(self):
        self.source = self.source.with_suffix(".xlsx")
        with patch.dict(sys.modules, {"openpyxl": None}):
            self.assertEqual(self.invoke(""), 2)
            self.assertIn("install openpyxl", self.err.getvalue())

    def test_no_yaml_extra(self):
        self.schema = self.schema.with_suffix(".yaml")
        self.schema.write_text("columns: {Email: {}}", encoding="utf-8")
        with patch.dict(sys.modules, {"yaml": None}):
            self.assertEqual(self.invoke("Email\n"), 2)
            self.assertIn("install PyYAML", self.err.getvalue())

    @unittest.skipUnless(find_spec("openpyxl"), "requires openpyxl")
    def test_excel_dates_and_formulas(self):
        from openpyxl import Workbook

        self.source = self.source.with_suffix(".xlsx")
        self.schema.write_text(
            '{"columns":{"Joined":{"type":"date","date_format":"%m/%d/%Y"}}}',
            encoding="utf-8",
        )
        workbook = Workbook()
        workbook.active.append(["Joined", "Notes"])
        workbook.active.append([date(2024, 2, 29), "=1+2"])
        workbook.save(self.source)
        workbook.close()
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(self.rows(), [{"Joined": "2024-02-29", "Notes": "'=1+2"}])

    @unittest.skipUnless(find_spec("yaml"), "requires PyYAML")
    def test_sample_end_to_end(self):
        examples = Path("examples")
        command = (
            ["sheet-validate"]
            if shutil.which("sheet-validate")
            else [sys.executable, "-m", "sheet_validator.cli"]
        )
        run = subprocess.run(
            [
                *command,
                "examples/contacts_sample.csv",
                "--schema",
                "examples/schema.yaml",
                "--default-country",
                "US",
                "--out",
                str(self.out),
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertIn("40 rows | 33 accepted | 7 rejected | 6 warnings", run.stdout)
        self.assertEqual(len(self.rows()) + len(self.rows("rejects.csv")), 40)
        for name in ("clean.csv", "rejects.csv", "report.md"):
            expected = (examples / name).read_text(encoding="utf-8")
            actual = (self.out / name).read_text(encoding="utf-8")
            self.assertEqual(
                actual.replace(f"--out '{self.out}'", "--out examples"), expected
            )
