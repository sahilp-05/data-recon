from recon import Contract, check_version, diff


def kinds(changes):
    return {(c.column, c.kind) for c in changes}


def test_example_v2_is_a_correct_major_bump(contract_v1, contract_v2):
    report = check_version(contract_v1, contract_v2)
    assert report["required_bump"] == "major"
    assert report["declared_bump"] == "major"
    assert report["version_ok"]
    found = kinds(diff(contract_v1, contract_v2))
    assert ("agent_id", "breaking") in found        # became required, nulls removed
    assert ("currency", "additive") in found        # new optional column
    assert ("line_of_business", "additive") in found  # new allowed value


def test_breaking_change_with_minor_bump_fails(raw_v1):
    new = dict(raw_v1, **{"x-version": "1.1.0"})
    new["properties"] = {k: v for k, v in raw_v1["properties"].items() if k != "agent_id"}
    report = check_version(Contract.from_dict(raw_v1), Contract.from_dict(new))
    assert report["required_bump"] == "major" and not report["version_ok"]


def test_additive_change_needs_minor(raw_v1):
    new = dict(raw_v1, **{"x-version": "1.0.1"})
    new["properties"] = dict(raw_v1["properties"], channel={"type": "string"})
    report = check_version(Contract.from_dict(raw_v1), Contract.from_dict(new))
    assert report["required_bump"] == "minor" and not report["version_ok"]


def test_tightening_and_loosening_ranges(raw_v1):
    import copy
    tight = copy.deepcopy(raw_v1)
    tight["x-version"] = "2.0.0"
    tight["properties"]["written_premium"]["minimum"] = 1
    loose = copy.deepcopy(tight)
    loose["x-version"] = "2.1.0"
    loose["properties"]["written_premium"]["minimum"] = 0
    a, b, c = (Contract.from_dict(x) for x in (raw_v1, tight, loose))
    assert ("written_premium", "breaking") in kinds(diff(a, b))
    assert ("written_premium", "additive") in kinds(diff(b, c))
