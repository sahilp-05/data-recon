"""Record level reconciliation of two versions of the same dataset.

Typical use: a legacy pipeline and its replacement run side by side, and every
output row has to agree before the old one can be retired. Rows are matched on
a key, then every shared column is compared with a per column tolerance.
Control totals (column sums) are checked too, the way finance teams tie out a
report before signing off.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class ReconResult:
    key: list[str]
    left_name: str
    right_name: str
    left_rows: int
    right_rows: int
    matched_rows: int
    only_left: pd.DataFrame
    only_right: pd.DataFrame
    duplicate_keys: dict[str, int]
    column_mismatches: dict[str, int]
    mismatches: pd.DataFrame
    control_totals: pd.DataFrame
    mismatched_rows: int = 0

    @property
    def match_rate(self) -> float:
        universe = self.matched_rows + len(self.only_left) + len(self.only_right)
        clean = self.matched_rows - self.mismatched_rows
        return clean / universe if universe else 1.0

    @property
    def ok(self) -> bool:
        return (self.match_rate == 1.0 and not any(self.duplicate_keys.values())
                and bool(self.control_totals["within_tolerance"].all()))

    def summary(self) -> dict:
        return {
            "key": self.key,
            "left": self.left_name,
            "right": self.right_name,
            "left_rows": self.left_rows,
            "right_rows": self.right_rows,
            "matched_rows": self.matched_rows,
            "only_in_left": len(self.only_left),
            "only_in_right": len(self.only_right),
            "duplicate_keys": self.duplicate_keys,
            "rows_with_differences": self.mismatched_rows,
            "differences_by_column": self.column_mismatches,
            "match_rate": round(self.match_rate, 6),
            "control_totals": self.control_totals.to_dict(orient="records"),
            "ok": self.ok,
        }


def _key_series(df: pd.DataFrame, key: list[str]) -> pd.Series:
    out = df[key[0]].astype(str)
    for col in key[1:]:
        out = out + "|" + df[col].astype(str)
    return out


def _values_differ(a: pd.Series, b: pd.Series, abs_tol: float, rel_tol: float,
                   ignore_case: bool) -> pd.Series:
    na, nb = pd.to_numeric(a, errors="coerce"), pd.to_numeric(b, errors="coerce")
    both_numeric = na.notna() & nb.notna()
    both_null = a.isna() & b.isna()

    numeric_diff = ~np.isclose(na.fillna(0), nb.fillna(0), atol=abs_tol, rtol=rel_tol)
    sa, sb = a.astype(str).str.strip(), b.astype(str).str.strip()
    if ignore_case:
        sa, sb = sa.str.lower(), sb.str.lower()
    text_diff = sa != sb
    return ~both_null & np.where(both_numeric, numeric_diff, text_diff)


def reconcile(left: pd.DataFrame, right: pd.DataFrame, key: list[str],
              tolerances: dict[str, float] | None = None, rel_tol: float = 0.0,
              ignore_columns: list[str] | None = None, ignore_case: bool = False,
              left_name: str = "left", right_name: str = "right",
              max_examples: int = 1000) -> ReconResult:
    tolerances = tolerances or {}
    ignore = set(ignore_columns or [])
    for name, df in ((left_name, left), (right_name, right)):
        missing = [k for k in key if k not in df.columns]
        if missing:
            raise KeyError(f"{name} is missing key columns {missing}")

    lk, rk = _key_series(left, key), _key_series(right, key)
    duplicate_keys = {left_name: int(lk.duplicated().sum()), right_name: int(rk.duplicated().sum())}

    l = left.assign(_key=lk).drop_duplicates("_key")
    r = right.assign(_key=rk).drop_duplicates("_key")
    only_left = l[~l["_key"].isin(r["_key"])].drop(columns="_key")
    only_right = r[~r["_key"].isin(l["_key"])].drop(columns="_key")

    shared = [c for c in left.columns if c in right.columns and c not in key and c not in ignore]
    merged = l[["_key", *key, *shared]].merge(r[["_key", *shared]], on="_key", suffixes=("__l", "__r"))

    column_mismatches, frames = {}, []
    for col in shared:
        diff = _values_differ(merged[f"{col}__l"], merged[f"{col}__r"],
                              tolerances.get(col, 0.0), rel_tol, ignore_case)
        n = int(diff.sum())
        column_mismatches[col] = n
        if n:
            part = merged.loc[diff, ["_key", *key, f"{col}__l", f"{col}__r"]].copy()
            part.columns = ["_key", *key, left_name, right_name]
            part.insert(len(key) + 1, "column", col)
            na = pd.to_numeric(part[left_name], errors="coerce")
            nb = pd.to_numeric(part[right_name], errors="coerce")
            part["difference"] = nb - na
            frames.append(part)
    mismatches = (pd.concat(frames, ignore_index=True) if frames
                  else pd.DataFrame(columns=["_key", *key, "column", left_name, right_name, "difference"]))
    mismatched_rows = int(mismatches["_key"].nunique())

    totals = []
    for col in shared:
        a, b = pd.to_numeric(left[col], errors="coerce"), pd.to_numeric(right[col], errors="coerce")
        if a.notna().mean() > 0.95 and b.notna().mean() > 0.95:
            sa, sb = float(a.sum()), float(b.sum())
            tol = tolerances.get(col, 0.0) * max(len(left), len(right)) + rel_tol * abs(sa)
            totals.append({"column": col, left_name: round(sa, 2), right_name: round(sb, 2),
                           "difference": round(sb - sa, 2), "within_tolerance": abs(sb - sa) <= tol + 1e-9})
    control_totals = pd.DataFrame(totals, columns=["column", left_name, right_name, "difference",
                                                   "within_tolerance"])

    return ReconResult(
        key=key, left_name=left_name, right_name=right_name,
        left_rows=len(left), right_rows=len(right), matched_rows=len(merged),
        only_left=only_left, only_right=only_right, duplicate_keys=duplicate_keys,
        column_mismatches=column_mismatches,
        mismatches=mismatches.head(max_examples) if max_examples else mismatches,
        control_totals=control_totals, mismatched_rows=mismatched_rows,
    )
