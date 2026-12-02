import json
from pathlib import Path

import pandas as pd
import pytest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(scope="session", autouse=True)
def example_data():
    """The synthetic example feeds are generated, not committed."""
    if not (EXAMPLES / "data" / "new_premiums.csv").exists():
        import runpy
        runpy.run_path(str(EXAMPLES / "make_example_data.py"), run_name="__main__")


@pytest.fixture
def contract_v1():
    from recon import Contract
    return Contract.load(EXAMPLES / "contracts" / "policy_premium_v1.json")


@pytest.fixture
def contract_v2():
    from recon import Contract
    return Contract.load(EXAMPLES / "contracts" / "policy_premium_v2.json")


@pytest.fixture
def good_rows():
    return pd.DataFrame({
        "policy_id": ["P0000001", "P0000002", "P0000003"],
        "effective_date": ["2026-01-01", "2026-02-15", "2026-03-31"],
        "state": ["CT", "NY", "MA"],
        "line_of_business": ["auto", "home", "workers_comp"],
        "written_premium": ["1200.00", "950.50", "15000"],
        "earned_premium": ["600.00", "100.25", "0"],
        "agent_id": ["A00001", None, "A12345"],
    })


@pytest.fixture
def raw_v1():
    return json.loads((EXAMPLES / "contracts" / "policy_premium_v1.json").read_text())
