import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from costrep.cli import run
from costrep.report import create_schema, ingest, load_prices, parse_usage, render, summarize


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.usage = self.root / 'usage.jsonl'
        self.prices = self.root / 'prices.json'
        entries = [
            {'timestamp': '2026-01-02T10:00:00Z', 'model': 'gpt-4o', 'prompt_tokens': 1000, 'completion_tokens': 500},
            {'timestamp': '2026-01-02T11:00:00Z', 'model': 'gpt-4o', 'prompt_tokens': 500, 'completion_tokens': 250},
            {'timestamp': '2026-01-03T09:00:00Z', 'model': 'mini', 'prompt_tokens': 2000, 'completion_tokens': 1000},
            {'timestamp': '2026-01-03T10:00:00Z', 'model': 'mystery', 'prompt_tokens': 1000, 'completion_tokens': 0},
        ]
        self.usage.write_text(chr(10).join(json.dumps(entry) for entry in entries) + chr(10), encoding='utf-8')
        self.prices.write_text(json.dumps({'gpt-4o': {'input': 2.5, 'output': 10.0}, 'mini': {'input': 0.15, 'output': 0.6}}), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def _conn(self):
        conn = sqlite3.connect(':memory:')
        create_schema(conn)
        ingest(conn, list(parse_usage(self.usage)))
        return conn

    def test_parse_usage(self):
        rows = list(parse_usage(self.usage))
        self.assertEqual(rows[0], ('2026-01-02', 'gpt-4o', 1000, 500))
        self.assertEqual(len(rows), 4)

    def test_rejects_negative_tokens(self):
        bad = self.root / 'bad.jsonl'
        bad.write_text(json.dumps({'timestamp': '2026-01-04T00:00:00Z', 'model': 'gpt-4o', 'prompt_tokens': -1}) + chr(10), encoding='utf-8')
        with self.assertRaises(ValueError):
            list(parse_usage(bad))

    def test_summarize_day(self):
        conn = self._conn()
        rows, unknown = summarize(conn, load_prices(self.prices), 'day')
        self.assertEqual([row['group'] for row in rows], ['2026-01-02', '2026-01-03'])
        self.assertAlmostEqual(rows[0]['cost_usd'], 0.01125)
        self.assertEqual(unknown, {'mystery'})

    def test_summarize_model(self):
        conn = self._conn()
        rows, _ = summarize(conn, load_prices(self.prices), 'model')
        self.assertEqual([row['group'] for row in rows], ['gpt-4o', 'mini', 'mystery'])
        self.assertAlmostEqual(rows[2]['cost_usd'], 0.0)

    def test_render_mentions_unknown(self):
        text = render(self._conn(), load_prices(self.prices))
        self.assertIn('Day totals', text)
        self.assertIn('Unknown models (priced at zero): mystery', text)

    def test_cli_json(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = run([str(self.usage), '--prices', str(self.prices), '--json'])
        self.assertEqual(code, 0)
        self.assertIn('day', output.getvalue())

    def test_cli_strict(self):
        errors = io.StringIO()
        with redirect_stderr(errors):
            code = run([str(self.usage), '--prices', str(self.prices), '--strict'])
        self.assertEqual(code, 3)
        self.assertIn('mystery', errors.getvalue())


if __name__ == '__main__':
    unittest.main()
