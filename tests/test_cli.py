import json
from pathlib import Path

from recon.cli import main

EX = Path(__file__).resolve().parents[1] / "examples"


def test_cli_compare_on_example_data(tmp_path):
    out = tmp_path / "result.json"
    html = tmp_path / "report.html"
    code = main([
        "compare", str(EX / "data" / "legacy_premiums.csv"), str(EX / "data" / "new_premiums.csv"),
        "--key", "policy_id", "effective_date",
        "--tolerance", "written_premium=0.01", "earned_premium=0.01",
        "--left-name", "legacy", "--right-name", "new",
        "--json", str(out), "--html", str(html),
    ])
    assert code == 1
    summary = json.loads(out.read_text())["reconciliation"]
    # exactly the problems planted by examples/make_example_data.py
    assert summary["only_in_left"] == 8
    assert summary["only_in_right"] == 3
    assert summary["duplicate_keys"] == {"legacy": 0, "new": 2}
    assert summary["differences_by_column"]["earned_premium"] == 40
    assert summary["differences_by_column"]["line_of_business"] == 25
    assert summary["differences_by_column"]["written_premium"] == 0
    assert "<html" in html.read_text()


def test_cli_validate_and_evolve():
    assert main(["validate", str(EX / "data" / "legacy_premiums.csv"),
                 "--contract", str(EX / "contracts" / "policy_premium_v1.json")]) == 0
    assert main(["validate", str(EX / "data" / "new_premiums.csv"),
                 "--contract", str(EX / "contracts" / "policy_premium_v1.json")]) == 1
    assert main(["evolve", str(EX / "contracts" / "policy_premium_v1.json"),
                 str(EX / "contracts" / "policy_premium_v2.json")]) == 0


def test_min_match_rate_threshold():
    args = ["compare", str(EX / "data" / "legacy_premiums.csv"), str(EX / "data" / "new_premiums.csv"),
            "--key", "policy_id", "effective_date", "--tolerance", "written_premium=0.01",
            "earned_premium=0.01"]
    assert main(args + ["--min-match-rate", "0.99"]) == 0
    assert main(args + ["--min-match-rate", "0.9999"]) == 1
