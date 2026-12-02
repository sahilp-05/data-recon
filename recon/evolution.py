"""Compare two versions of a contract and classify every change.

Consumers break when a column disappears, changes type, becomes required, or
when the allowed values shrink. Additions that existing readers can ignore are
safe. The result also checks that the declared version bump matches: breaking
changes need a new major version, safe additions at least a new minor version.
"""

from __future__ import annotations

from dataclasses import dataclass

from .contract import Contract, _types

BREAKING, ADDITIVE, INFO = "breaking", "additive", "info"


@dataclass
class Change:
    column: str
    kind: str
    detail: str

    def as_dict(self) -> dict:
        return {"column": self.column, "kind": self.kind, "detail": self.detail}


def _semver(v: str) -> tuple[int, int, int]:
    parts = (v.split(".") + ["0", "0"])[:3]
    return tuple(int(p) for p in parts)  # type: ignore[return-value]


def required_bump(changes: list[Change]) -> str:
    kinds = {c.kind for c in changes}
    if BREAKING in kinds:
        return "major"
    if ADDITIVE in kinds:
        return "minor"
    return "patch"


def declared_bump(old: str, new: str) -> str:
    o, n = _semver(old), _semver(new)
    if n[0] > o[0]:
        return "major"
    if n[0] == o[0] and n[1] > o[1]:
        return "minor"
    if n[:2] == o[:2] and n[2] > o[2]:
        return "patch"
    return "none"


def diff(old: Contract, new: Contract) -> list[Change]:
    changes: list[Change] = []
    for col in sorted(set(old.columns) - set(new.columns)):
        changes.append(Change(col, BREAKING, "column removed"))
    for col in sorted(set(new.columns) - set(old.columns)):
        if col in new.required:
            changes.append(Change(col, BREAKING, "new required column (old producers cannot fill it)"))
        else:
            changes.append(Change(col, ADDITIVE, "new optional column"))

    for col in sorted(set(old.columns) & set(new.columns)):
        a, b = old.columns[col], new.columns[col]
        ta, tb = set(_types(a)) - {"null"}, set(_types(b)) - {"null"}
        if ta != tb and not (ta == {"integer"} and tb == {"number"}):
            changes.append(Change(col, BREAKING, f"type changed {sorted(ta)} -> {sorted(tb)}"))
        elif ta != tb:
            changes.append(Change(col, ADDITIVE, "type widened integer -> number"))
        if col in new.required and col not in old.required:
            changes.append(Change(col, BREAKING, "column became required"))
        if col in old.required and col not in new.required:
            changes.append(Change(col, ADDITIVE, "column became optional"))
        if "null" in _types(a) and "null" not in _types(b):
            changes.append(Change(col, BREAKING, "nulls no longer allowed"))
        if "enum" in a or "enum" in b:
            ea, eb = set(map(str, a.get("enum", []))), set(map(str, b.get("enum", [])))
            if "enum" in a and "enum" not in b:
                changes.append(Change(col, ADDITIVE, "allowed value list removed"))
            elif "enum" in b and "enum" not in a:
                changes.append(Change(col, BREAKING, "allowed value list added"))
            else:
                if ea - eb:
                    changes.append(Change(col, BREAKING, f"allowed values removed: {sorted(ea - eb)}"))
                if eb - ea:
                    changes.append(Change(col, ADDITIVE, f"allowed values added: {sorted(eb - ea)}"))
        for key, tighter in (("minimum", lambda x, y: y > x), ("maximum", lambda x, y: y < x)):
            if key in a and key in b and a[key] != b[key]:
                kind = BREAKING if tighter(a[key], b[key]) else ADDITIVE
                changes.append(Change(col, kind, f"{key} {a[key]} -> {b[key]}"))
            elif key in b and key not in a:
                changes.append(Change(col, BREAKING, f"{key} {b[key]} added"))
        if a.get("pattern") != b.get("pattern") and "pattern" in b:
            changes.append(Change(col, BREAKING, f"pattern changed to {b['pattern']}"))
        if a.get("description") != b.get("description"):
            changes.append(Change(col, INFO, "description updated"))

    if old.primary_key != new.primary_key:
        changes.append(Change("+".join(new.primary_key), BREAKING,
                              f"primary key {old.primary_key} -> {new.primary_key}"))
    return changes


def check_version(old: Contract, new: Contract) -> dict:
    changes = diff(old, new)
    needed, declared = required_bump(changes), declared_bump(old.version, new.version)
    rank = {"none": 0, "patch": 1, "minor": 2, "major": 3}
    return {
        "old_version": old.version,
        "new_version": new.version,
        "required_bump": needed,
        "declared_bump": declared,
        "version_ok": rank[declared] >= rank[needed] and declared != "none",
        "changes": [c.as_dict() for c in changes],
    }
