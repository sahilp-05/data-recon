# recon: data contracts and reconciliation for pipeline migrations

[![tests](https://github.com/sahilp-05/data-recon/actions/workflows/tests.yml/badge.svg)](https://github.com/sahilp-05/data-recon/actions/workflows/tests.yml)

When a company replaces an old data pipeline, the new one has to run side by side with the legacy process until every output row agrees. `recon` is a small command line tool for exactly that job:

1. **Validate** a dataset against a versioned data contract (a JSON Schema for one row plus table level rules like a primary key).
2. **Compare** the legacy and new outputs record by record, with tolerances, and tie out the control totals.
3. **Evolve** a contract safely: classify every change between two versions as breaking or additive and check the version number was bumped correctly.

Every command exits with code 1 when the check fails, so it can block a CI job or a scheduled pipeline run before bad data reaches a report.

**[See an example report](https://sahilp-05.github.io/data-recon/)**

![Example reconciliation report](docs/report_screenshot.png)

## Quick start

```bash
pip install -e .
python examples/make_example_data.py      # writes a 50,000 row legacy feed and its "new pipeline" version

recon compare examples/data/legacy_premiums.csv examples/data/new_premiums.csv \
  --key policy_id effective_date \
  --tolerance written_premium=0.01 earned_premium=0.01 \
  --contract examples/contracts/policy_premium_v1.json \
  --left-name legacy --right-name new \
  --html report.html --json result.json
```

The example data is synthetic: an insurance policy premium feed where the "new pipeline" output has a known set of planted problems. `recon` finds all of them and nothing else:

| Planted in the new output | What recon reports |
|---|---|
| Rounding noise under one cent on 30% of written premiums | Nothing (within the 0.01 tolerance) |
| 40 policies earned one extra day of premium | `earned_premium` differs on 40 rows, each off by about written / 365 |
| 25 policies relabeled `commercial_property` to `commercial` | Contract `enum` violation on 25 rows and 25 `line_of_business` differences |
| 8 policies dropped by a join | 8 rows only in legacy |
| 3 policies added | 3 rows only in new |
| 2 duplicated rows | 2 duplicate keys, primary key violation |

Abridged terminal output:

```
## Contract policy_premium (new) v1.0.0: 49,997 rows (FAIL)

| Column                   | Rule               | Rows |
|--------------------------|--------------------|------|
| line_of_business         | enum               | 25   |
| policy_id+effective_date | primary key unique | 4    |

## Reconciliation: legacy vs new (FAIL)

| Check                                      | Result           |
|--------------------------------------------|------------------|
| Rows                                       | 50,000 vs 49,997 |
| Matched on key (policy_id, effective_date) | 49,992           |
| Only in legacy                             | 8                |
| Only in new                                | 3                |
| Duplicate keys                             | 0 / 2            |
| Matched rows with differences              | 65               |
| Clean match rate                           | 99.85%           |

Control totals
| Column          | legacy         | new            | Difference | Ties out |
|-----------------|----------------|----------------|------------|----------|
| written_premium | 190,281,649.41 | 190,273,947.86 | -7,701.55  | no       |
| earned_premium  | 95,217,235.40  | 95,213,125.42  | -4,109.98  | no       |
```

## Data contracts

A contract is a plain JSON Schema (draft 2020-12) describing one row, so any JSON Schema tooling can read it, plus a few `x-` keys for rules JSON Schema cannot express:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "policy_premium",
  "x-version": "1.0.0",
  "x-primary-key": ["policy_id", "effective_date"],
  "type": "object",
  "required": ["policy_id", "effective_date", "state", "line_of_business", "written_premium", "earned_premium"],
  "additionalProperties": false,
  "properties": {
    "policy_id": {"type": "string", "pattern": "^P[0-9]{7}$"},
    "effective_date": {"type": "string", "format": "date"},
    "written_premium": {"type": "number", "minimum": 0},
    "agent_id": {"type": ["string", "null"], "pattern": "^A[0-9]{5}$"}
  }
}
```

Supported column rules: `type` (string, number, integer, boolean, null), `enum`, `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `pattern`, `format: date`, `minLength`, `maxLength`. Anything else is rejected when the contract loads instead of being silently ignored.

Rules are checked one column at a time with vectorized pandas operations rather than one row at a time. In the included benchmark a one million row file validates in about 3.5 seconds and reconciles against another million rows in about 11 seconds.

## Contract evolution

```bash
recon evolve examples/contracts/policy_premium_v1.json examples/contracts/policy_premium_v2.json
```

```
## Contract change 1.0.0 -> 2.0.0 (OK)
Required bump: major, declared bump: major

| Column           | Kind     | Change                          |
|------------------|----------|---------------------------------|
| currency         | additive | new optional column             |
| agent_id         | breaking | column became required          |
| agent_id         | breaking | nulls no longer allowed         |
| earned_premium   | info     | description updated             |
| line_of_business | additive | allowed values added: ['cyber'] |
```

Breaking changes (a removed column, a type change, a column becoming required, fewer allowed values, a tighter range, a new primary key) require a new major version. Additions existing readers can ignore require a new minor version. Had v2 been labeled 1.1.0, the command would exit 1.

## How the comparison works

* Rows are matched on the key columns; unmatched rows on either side and duplicate keys are reported separately.
* Every shared column is compared on matched rows. Numbers use an absolute tolerance per column (`--tolerance col=0.01`) and an optional relative tolerance (`--rel-tol`); text is compared after trimming, optionally ignoring case.
* Control totals sum every numeric column on both sides, the same tie out a finance team does before signing off on a report.
* `--min-match-rate 0.999` lets a run pass while a known small backlog is worked down; the default demands a perfect match.

## Project layout

```
recon/
  contract.py    load and check contracts, vectorized row validation
  compare.py     keyed reconciliation, tolerances, control totals
  evolution.py   breaking vs additive changes, semantic version check
  report.py      Markdown, JSON and HTML output
  cli.py         recon validate | compare | evolve
examples/        contracts and a generator for the synthetic example data
tests/           pytest suite (21 tests), run in CI on Python 3.10 and 3.12
docs/            the example HTML report, served with GitHub Pages
```

## Tests

```bash
pip install -e ".[dev]"
pytest
```
