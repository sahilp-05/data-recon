import pandas as pd
import pytest

from recon import reconcile

KEY = ["policy_id", "effective_date"]


def test_identical_frames_reconcile(good_rows):
    r = reconcile(good_rows, good_rows.copy(), key=KEY)
    assert r.ok and r.match_rate == 1.0 and r.mismatched_rows == 0


def test_tolerance_absorbs_rounding(good_rows):
    right = good_rows.copy()
    right["written_premium"] = (pd.to_numeric(right["written_premium"]) + 0.004).astype(str)
    assert reconcile(good_rows, right, key=KEY, tolerances={"written_premium": 0.01}).ok
    assert not reconcile(good_rows, right, key=KEY).ok


def test_finds_missing_extra_changed_and_duplicates(good_rows):
    right = good_rows.copy()
    right.loc[1, "earned_premium"] = "101.25"
    right.loc[2, "state"] = "RI"
    right = right.drop(index=0)
    extra = good_rows.iloc[[1]].assign(policy_id="P0000009")
    right = pd.concat([right, extra, right.iloc[[0]]], ignore_index=True)

    r = reconcile(good_rows, right, key=KEY, left_name="old", right_name="new")
    assert len(r.only_left) == 1 and r.only_left["policy_id"].item() == "P0000001"
    assert len(r.only_right) == 1 and r.only_right["policy_id"].item() == "P0000009"
    assert r.duplicate_keys == {"old": 0, "new": 1}
    assert r.column_mismatches["earned_premium"] == 1
    assert r.column_mismatches["state"] == 1
    assert r.mismatched_rows == 2
    diff = r.mismatches.set_index("column").loc["earned_premium", "difference"]
    assert diff == pytest.approx(1.0)
    assert not r.ok


def test_nulls_on_both_sides_are_equal(good_rows):
    assert reconcile(good_rows, good_rows.copy(), key=KEY).column_mismatches["agent_id"] == 0


def test_ignore_case_and_ignore_columns(good_rows):
    right = good_rows.assign(state=good_rows["state"].str.lower(), agent_id="A99999")
    r = reconcile(good_rows, right, key=KEY, ignore_case=True, ignore_columns=["agent_id"])
    assert r.ok


def test_missing_key_column_raises(good_rows):
    with pytest.raises(KeyError):
        reconcile(good_rows, good_rows.drop(columns="effective_date"), key=KEY)


def test_control_totals_flag_dropped_rows(good_rows):
    r = reconcile(good_rows, good_rows.drop(index=2), key=KEY)
    totals = r.control_totals.set_index("column")
    assert not totals.loc["written_premium", "within_tolerance"]
    assert totals.loc["written_premium", "difference"] == pytest.approx(-15000)
