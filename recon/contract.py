"""Data contracts: a versioned JSON Schema that every row of a dataset must satisfy.

A contract is a normal JSON Schema (draft 2020-12) describing one row, plus a
few ``x-`` keys for the table level rules JSON Schema cannot express:

    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "title": "policy_premium",
      "x-version": "2.0.0",
      "x-primary-key": ["policy_id", "effective_date"],
      "type": "object",
      "required": ["policy_id", ...],
      "properties": {"policy_id": {"type": "string", "pattern": "^P[0-9]{7}$"}, ...}
    }

Rows are checked column by column with vectorized pandas operations instead of
one row at a time, so a million row file validates in seconds. Only the keywords
listed in ``SUPPORTED`` are allowed; anything else raises instead of being
silently ignored.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from jsonschema import Draft202012Validator

SUPPORTED = {"type", "enum", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
             "pattern", "format", "minLength", "maxLength", "description"}
TABLE_KEYS = {"$schema", "$id", "title", "description", "type", "required", "properties",
              "additionalProperties", "x-version", "x-primary-key", "x-owner"}


class ContractError(ValueError):
    """The contract file itself is invalid."""


@dataclass
class Contract:
    name: str
    version: str
    primary_key: list[str]
    columns: dict[str, dict]
    required: set[str]
    allow_extra_columns: bool
    raw: dict = field(repr=False)

    @classmethod
    def load(cls, path: str | Path) -> "Contract":
        return cls.from_dict(json.loads(Path(path).read_text()))

    @classmethod
    def from_dict(cls, schema: dict) -> "Contract":
        try:
            Draft202012Validator.check_schema(schema)
        except Exception as exc:  # jsonschema raises SchemaError with a long message
            raise ContractError(f"not a valid JSON Schema: {exc}") from exc
        unknown = set(schema) - TABLE_KEYS
        if unknown:
            raise ContractError(f"unsupported top level keys: {sorted(unknown)}")
        if schema.get("type") != "object" or "properties" not in schema:
            raise ContractError("a contract must describe one row: type object with properties")
        if "x-version" not in schema:
            raise ContractError("a contract must declare x-version")
        for col, rule in schema["properties"].items():
            extra = set(rule) - SUPPORTED
            if extra:
                raise ContractError(f"column {col!r} uses unsupported keywords {sorted(extra)}")
        pk = schema.get("x-primary-key", [])
        missing_pk = [c for c in pk if c not in schema["properties"]]
        if missing_pk:
            raise ContractError(f"primary key columns not in properties: {missing_pk}")
        return cls(
            name=schema.get("title", "dataset"),
            version=str(schema["x-version"]),
            primary_key=list(pk),
            columns=schema["properties"],
            required=set(schema.get("required", [])),
            allow_extra_columns=schema.get("additionalProperties", True) is not False,
            raw=schema,
        )


@dataclass
class Violation:
    column: str
    rule: str
    count: int
    examples: list

    def as_dict(self) -> dict:
        return {"column": self.column, "rule": self.rule, "count": self.count,
                "examples": self.examples}


@dataclass
class ValidationResult:
    contract: str
    version: str
    rows: int
    violations: list[Violation]

    @property
    def ok(self) -> bool:
        return not self.violations

    @property
    def bad_values(self) -> int:
        return sum(v.count for v in self.violations)

    def as_dict(self) -> dict:
        return {"contract": self.contract, "version": self.version, "rows": self.rows,
                "ok": self.ok, "violations": [v.as_dict() for v in self.violations]}


def _types(rule: dict) -> list[str]:
    t = rule.get("type", [])
    return [t] if isinstance(t, str) else list(t)


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_column(name: str, s: pd.Series, rule: dict, required: bool) -> list[tuple[str, pd.Series]]:
    """Return (rule, boolean mask of failing rows) pairs for one column."""
    failures = []
    types = _types(rule)
    nullable = "null" in types
    is_null = s.isna() | (s.astype(str).str.strip() == "")

    if required and not nullable:
        failures.append(("not null", is_null))
    present = ~is_null
    text = s.astype(str).str.strip()

    numeric = None
    if {"number", "integer"} & set(types):
        numeric = pd.to_numeric(s, errors="coerce")
        bad = present & numeric.isna()
        if "integer" in types and "number" not in types:
            bad |= present & numeric.notna() & (numeric % 1 != 0)
        failures.append(("type " + "/".join(t for t in types if t != "null"), bad))
        for key, op in (("minimum", np.less), ("exclusiveMinimum", np.less_equal),
                        ("maximum", np.greater), ("exclusiveMaximum", np.greater_equal)):
            if key in rule:
                failures.append((f"{key} {rule[key]}", present & numeric.notna() & op(numeric, rule[key])))
    elif "boolean" in types:
        ok = text.str.lower().isin({"true", "false", "1", "0"})
        failures.append(("type boolean", present & ~ok))

    if "enum" in rule:
        allowed = {str(v) for v in rule["enum"] if v is not None}
        failures.append(("enum", present & ~text.isin(allowed)))
    if "pattern" in rule:
        failures.append((f"pattern {rule['pattern']}", present & ~text.str.contains(rule["pattern"], regex=True)))
    if rule.get("format") == "date":
        parsed = pd.to_datetime(text.where(text.str.match(_ISO_DATE)), errors="coerce", format="%Y-%m-%d")
        failures.append(("format date", present & parsed.isna()))
    if "minLength" in rule:
        failures.append((f"minLength {rule['minLength']}", present & (text.str.len() < rule["minLength"])))
    if "maxLength" in rule:
        failures.append((f"maxLength {rule['maxLength']}", present & (text.str.len() > rule["maxLength"])))
    return failures


def validate(df: pd.DataFrame, contract: Contract, max_examples: int = 5) -> ValidationResult:
    violations: list[Violation] = []

    missing = sorted(contract.required - set(df.columns))
    for col in missing:
        violations.append(Violation(col, "required column missing", len(df), []))
    if not contract.allow_extra_columns:
        for col in sorted(set(df.columns) - set(contract.columns)):
            violations.append(Violation(col, "column not in contract", len(df), []))

    for col, rule in contract.columns.items():
        if col not in df.columns:
            continue
        for rule_name, mask in _check_column(col, df[col], rule, col in contract.required):
            n = int(mask.sum())
            if n:
                examples = df.loc[mask, col].head(max_examples).tolist()
                violations.append(Violation(col, rule_name, n, [None if pd.isna(e) else e for e in examples]))

    pk = [c for c in contract.primary_key if c in df.columns]
    if pk and len(pk) == len(contract.primary_key):
        dup = df.duplicated(subset=pk, keep=False)
        n = int(dup.sum())
        if n:
            examples = df.loc[dup, pk].head(max_examples).astype(str).agg("|".join, axis=1).tolist()
            violations.append(Violation("+".join(pk), "primary key unique", n, examples))

    return ValidationResult(contract.name, contract.version, len(df), violations)
