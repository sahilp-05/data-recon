"""Generate the example legacy and new pipeline outputs used in the README.

The data is synthetic. It imitates a policy premium feed and plants a known set
of problems in the "new" output so the reconciliation has something to find:

* rounding noise under one cent on written premium (should NOT be flagged)
* 40 policies whose earned premium is off by one day of earning
* 25 policies relabeled from commercial_property to "commercial"
* 8 policies dropped by the new pipeline, 3 policies it added
* 2 duplicated rows in the new output

    python examples/make_example_data.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parent / "data"
N = 50_000
AS_OF = pd.Timestamp("2026-09-30")
STATES = ["CT", "NY", "MA", "NJ", "PA", "RI", "NH", "VT", "ME", "MD", "VA", "OH", "IL", "TX", "FL", "CA"]
LINES = {"auto": 1400, "home": 1900, "commercial_property": 9000, "workers_comp": 12000,
         "general_liability": 6500}

INJECTED = {"earned_off_by_one_day": 40, "relabeled_line": 25, "dropped": 8, "added": 3, "duplicated": 2}


def legacy_feed(rng: np.random.Generator) -> pd.DataFrame:
    lines = rng.choice(list(LINES), N, p=[0.45, 0.30, 0.08, 0.07, 0.10])
    written = np.round(rng.lognormal(0, 0.45, N) * np.array([LINES[x] for x in lines]), 2)
    eff = pd.Timestamp("2025-10-01") + pd.to_timedelta(rng.integers(0, 365, N), unit="D")
    days_elapsed = np.clip((AS_OF - eff).days.to_numpy(), 0, 365)
    earned = np.round(written * days_elapsed / 365, 2)
    agents = np.where(rng.random(N) < 0.9, [f"A{x:05d}" for x in rng.integers(0, 99999, N)], None)
    return pd.DataFrame({
        "policy_id": [f"P{x:07d}" for x in rng.choice(9_999_999, N, replace=False)],
        "effective_date": eff.strftime("%Y-%m-%d"),
        "state": rng.choice(STATES, N),
        "line_of_business": lines,
        "written_premium": written,
        "earned_premium": earned,
        "agent_id": agents,
    })


def new_feed(legacy: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    new = legacy.copy()
    noise_rows = rng.random(len(new)) < 0.3
    new.loc[noise_rows, "written_premium"] = np.round(
        new.loc[noise_rows, "written_premium"] + rng.uniform(-0.004, 0.004, noise_rows.sum()), 4)

    partially_earned = new.index[(new["earned_premium"] > 0) & (new["earned_premium"] < new["written_premium"])]
    off = rng.choice(partially_earned, INJECTED["earned_off_by_one_day"], replace=False)
    new.loc[off, "earned_premium"] = np.round(
        new.loc[off, "earned_premium"] + new.loc[off, "written_premium"] / 365, 2)

    commercial = new.index[(new["line_of_business"] == "commercial_property") & ~new.index.isin(off)]
    relabel = rng.choice(commercial, INJECTED["relabeled_line"], replace=False)
    new.loc[relabel, "line_of_business"] = "commercial"

    untouched = new.index[~new.index.isin(np.concatenate([off, relabel]))]
    dropped = rng.choice(untouched, INJECTED["dropped"], replace=False)
    new = new.drop(index=dropped)

    added = legacy.sample(INJECTED["added"], random_state=1).copy()
    added["policy_id"] = [f"P99999{x:02d}" for x in range(INJECTED["added"])]
    dupes = new.loc[~new.index.isin(np.concatenate([off, relabel]))].sample(INJECTED["duplicated"], random_state=2)
    return pd.concat([new, added, dupes]).sample(frac=1, random_state=3).reset_index(drop=True)


def main() -> None:
    rng = np.random.default_rng(4255)
    OUT.mkdir(exist_ok=True)
    legacy = legacy_feed(rng)
    new = new_feed(legacy, rng)
    legacy.to_csv(OUT / "legacy_premiums.csv", index=False)
    new.to_csv(OUT / "new_premiums.csv", index=False)
    print(f"legacy {len(legacy):,} rows, new {len(new):,} rows -> {OUT}")


if __name__ == "__main__":
    main()
