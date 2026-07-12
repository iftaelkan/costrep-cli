import json
import sqlite3
from datetime import datetime
from pathlib import Path

PRICE_SCALE = 1_000_000


def load_prices(path):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    prices = {}
    for model, spec in raw.items():
        if not isinstance(spec, dict):
            raise ValueError(f'price for {model} must be an object')
        try:
            input_price = float(spec.get('input', 0.0))
            output_price = float(spec.get('output', 0.0))
        except (TypeError, ValueError) as exc:
            raise ValueError(f'invalid price for {model}') from exc
        if input_price < 0 or output_price < 0:
            raise ValueError(f'negative price for {model}')
        prices[str(model)] = (input_price, output_price)
    return prices


def _day(value):
    text = str(value)
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00')).date().isoformat()
    except ValueError as exc:
        raise ValueError(f'invalid timestamp: {text}') from exc


def _tokens(item, primary, fallback, lineno):
    value = item.get(primary, item.get(fallback, 0))
    try:
        count = int(value or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'line {lineno}: invalid token count') from exc
    if count < 0:
        raise ValueError(f'line {lineno}: negative token count')
    return count


def parse_usage(path):
    path = Path(path)
    with path.open(encoding='utf-8') as handle:
        for lineno, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f'line {lineno}: invalid json') from exc
            if not isinstance(item, dict):
                raise ValueError(f'line {lineno}: expected object')
            if 'timestamp' not in item:
                raise ValueError(f'line {lineno}: missing timestamp')
            model = str(item.get('model', 'unknown'))
            prompt = _tokens(item, 'prompt_tokens', 'input_tokens', lineno)
            completion = _tokens(item, 'completion_tokens', 'output_tokens', lineno)
            yield (_day(item['timestamp']), model, prompt, completion)


def create_schema(conn):
    conn.execute('CREATE TABLE IF NOT EXISTS usage (day TEXT NOT NULL, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL, completion_tokens INTEGER NOT NULL)')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_usage_day_model ON usage(day, model)')
    conn.commit()


def ingest(conn, rows):
    conn.executemany('INSERT INTO usage(day, model, prompt_tokens, completion_tokens) VALUES (?, ?, ?, ?)', rows)
    conn.commit()


def _cost(prompt, completion, price):
    return prompt / PRICE_SCALE * price[0] + completion / PRICE_SCALE * price[1]


def summarize(conn, prices, group_by):
    if group_by not in ('day', 'model'):
        raise ValueError('group_by must be day or model')
    sql = 'SELECT day, model, SUM(prompt_tokens), SUM(completion_tokens) FROM usage GROUP BY day, model ORDER BY day, model'
    unknown = set()
    buckets = {}
    for day, model, prompt, completion in conn.execute(sql):
        price = prices.get(model)
        if price is None:
            unknown.add(model)
            price = (0.0, 0.0)
        key = day if group_by == 'day' else model
        bucket = buckets.setdefault(key, {'prompt_tokens': 0, 'completion_tokens': 0, 'cost_usd': 0.0})
        bucket['prompt_tokens'] += prompt
        bucket['completion_tokens'] += completion
        bucket['cost_usd'] += _cost(prompt, completion, price)
    rows = []
    for key in sorted(buckets):
        item = {'group': key}
        item.update(buckets[key])
        rows.append(item)
    return rows, unknown


def unknown_models(conn, prices):
    models = {row[0] for row in conn.execute('SELECT DISTINCT model FROM usage')}
    return sorted(model for model in models if model not in prices)


def _table(headers, rows):
    rendered = []
    for row in rows:
        rendered.append([str(row.get(header, '')) for header in headers])
    widths = [len(header) for header in headers]
    for row in rendered:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = ['  '.join(header.ljust(widths[index]) for index, header in enumerate(headers))]
    lines.append('  '.join('-' * widths[index] for index in range(len(headers))))
    for row in rendered:
        lines.append('  '.join(cell.ljust(widths[index]) for index, cell in enumerate(row)))
    return chr(10).join(lines)


def render(conn, prices, group_by='both'):
    sections = []
    unknown = set()
    groups = ('day', 'model') if group_by == 'both' else (group_by,)
    for group in groups:
        rows, missing = summarize(conn, prices, group)
        unknown.update(missing)
        formatted = []
        for row in rows:
            formatted.append({
                group: row['group'],
                'prompt': row['prompt_tokens'],
                'completion': row['completion_tokens'],
                'cost_usd': format(row['cost_usd'], '.6f'),
            })
        sections.append(f'{group.capitalize()} totals')
        sections.append(_table([group, 'prompt', 'completion', 'cost_usd'], formatted))
    if unknown:
        sections.append('Unknown models (priced at zero): ' + ', '.join(sorted(unknown)))
    return (chr(10) * 2).join(sections)


def to_json(conn, prices, group_by='both'):
    groups = ('day', 'model') if group_by == 'both' else (group_by,)
    payload = {}
    unknown = set()
    for group in groups:
        rows, missing = summarize(conn, prices, group)
        unknown.update(missing)
        payload[group] = rows
    payload['unknown_models'] = sorted(unknown)
    return json.dumps(payload, indent=2, sort_keys=True)
