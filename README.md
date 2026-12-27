# costrep-cli

Aggregate JSONL token usage into per-day and per-model cost tables. The CLI loads a usage log into SQLite, prices each model, and prints tables or JSON.

## Quick start

```sh
python -m costrep usage.jsonl --prices prices.json
```

`costrep` reads one JSON object per line, groups tokens by day and model, then applies the matching input/output prices.

## Input files

`usage.jsonl` needs a timestamp and a model. Token counts use `prompt_tokens` and `completion_tokens`, with `input_tokens` and `output_tokens` accepted as aliases.

```json
{"timestamp":"2026-01-02T10:00:00Z","model":"gpt-4o","prompt_tokens":1000,"completion_tokens":500}
```

`prices.json` maps each model to USD prices per 1,000,000 tokens.

```json
{"gpt-4o":{"input":2.5,"output":10.0},"mini":{"input":0.15,"output":0.6}}
```

Missing prices are treated as zero unless `--strict` is set.

## Flags

| Flag | Default | Purpose |
| --- | --- | --- |
| `usage` | required | JSONL file with one request per line. |
| `--prices` | required | JSON map of model input/output prices. |
| `--db` | in-memory | SQLite file used for the temporary store. |
| `--group-by` | `both` | Choose `day`, `model`, or `both`. |
| `--json` | off | Print structured JSON instead of tables. |
| `--strict` | off | Exit 3 if a model has no price entry. |
| `--version` | | Print the package version. |

## Sample output

```text
Day totals
day         prompt  completion  cost_usd
----------  ------  ----------  --------
2026-01-02  1500    750         0.011250
2026-01-03  3000    1000        0.000900

Model totals
model    prompt  completion  cost_usd
-------  ------  ----------  --------
gpt-4o   1500    750         0.011250
mini     2000    1000        0.000900
```

## Exit codes

- `0`: report written.
- `2`: invalid arguments, JSON, prices, or database error.
- `3`: `--strict` found an unpriced model.

## Tests

```sh
python -m unittest discover -s tests -v
```

## Notes

Costs use USD per 1,000,000 tokens. Unknown models are shown at zero unless `--strict` is set.

The SQLite table stores day, model, prompt tokens, and completion tokens; aggregation happens in SQL and Python. Use `--db report.db` to keep the table between runs; cron jobs should use an absolute path.
