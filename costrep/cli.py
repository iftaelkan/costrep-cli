import argparse
import sqlite3
import sys
from pathlib import Path

from .report import create_schema, ingest, load_prices, parse_usage, render, to_json, unknown_models


def build_parser():
    parser = argparse.ArgumentParser(prog='costrep', description='Aggregate JSONL token usage into cost tables.')
    parser.add_argument('usage', type=Path, help='JSONL usage log')
    parser.add_argument('--prices', type=Path, required=True, help='model price JSON')
    parser.add_argument('--db', type=Path, help='sqlite database path (default: in-memory)')
    parser.add_argument('--group-by', choices=('day', 'model', 'both'), default='both')
    parser.add_argument('--json', action='store_true', help='write JSON instead of tables')
    parser.add_argument('--strict', action='store_true', help='fail when a model has no price')
    parser.add_argument('--version', action='version', version='costrep 0.1.0')
    return parser


def run(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        prices = load_prices(args.prices)
        conn = sqlite3.connect(str(args.db) if args.db else ':memory:')
        try:
            create_schema(conn)
            ingest(conn, list(parse_usage(args.usage)))
            if args.strict:
                missing = unknown_models(conn, prices)
                if missing:
                    print('unpriced models: ' + ', '.join(missing), file=sys.stderr)
                    return 3
            if args.json:
                print(to_json(conn, prices, args.group_by))
            else:
                print(render(conn, prices, args.group_by))
            return 0
        finally:
            conn.close()
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f'costrep: {exc}', file=sys.stderr)
        return 2


def main():
    raise SystemExit(run())
