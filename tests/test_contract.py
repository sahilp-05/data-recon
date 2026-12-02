import pytest

from recon import Contract, ContractError, validate


def rules(result):
    return {(v.column, v.rule): v.count for v in result.violations}


def test_clean_data_passes(good_rows, contract_v1):
    result = validate(good_rows, contract_v1)
    assert result.ok, result.violations


def test_each_rule_is_enforced(good_rows, contract_v1):
    bad = good_rows.copy()
    bad.loc[0, "policy_id"] = "X123"            # pattern
    bad.loc[1, "effective_date"] = "2026-02-30"  # impossible date
    bad.loc[2, "state"] = "ZZ"                   # enum
    bad.loc[0, "written_premium"] = "-5"         # minimum
    bad.loc[1, "earned_premium"] = "abc"         # type
    bad.loc[2, "line_of_business"] = None        # required
    found = rules(validate(bad, contract_v1))
    assert found[("policy_id", "pattern ^P[0-9]{7}$")] == 1
    assert found[("effective_date", "format date")] == 1
    assert found[("state", "enum")] == 1
    assert found[("written_premium", "minimum 0")] == 1
    assert found[("earned_premium", "type number")] == 1
    assert found[("line_of_business", "not null")] == 1


def test_nullable_column_allows_nulls_but_checks_values(good_rows, contract_v1):
    bad = good_rows.copy()
    bad.loc[0, "agent_id"] = "B1"
    found = rules(validate(bad, contract_v1))
    assert found == {("agent_id", "pattern ^A[0-9]{5}$"): 1}


def test_primary_key_duplicates(good_rows, contract_v1):
    import pandas as pd
    dup = pd.concat([good_rows, good_rows.iloc[[0]]], ignore_index=True)
    found = rules(validate(dup, contract_v1))
    assert found[("policy_id+effective_date", "primary key unique")] == 2


def test_missing_and_unexpected_columns(good_rows, contract_v1):
    df = good_rows.drop(columns="state").assign(surprise=1)
    found = rules(validate(df, contract_v1))
    assert ("state", "required column missing") in found
    assert ("surprise", "column not in contract") in found


def test_contract_rejects_unsupported_keywords(raw_v1):
    raw_v1["properties"]["state"]["oneOf"] = [{"type": "string"}]
    with pytest.raises(ContractError, match="unsupported"):
        Contract.from_dict(raw_v1)


def test_contract_requires_version(raw_v1):
    del raw_v1["x-version"]
    with pytest.raises(ContractError, match="x-version"):
        Contract.from_dict(raw_v1)
