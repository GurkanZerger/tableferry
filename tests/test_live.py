"""Against running servers. TABLEFERRY_TEST_URLS holds their addresses, separated by spaces; each database must be empty."""

import os

import pytest
from shop import build

from tableferry import core

URLS = os.environ.get("TABLEFERRY_TEST_URLS", "").split()


@pytest.mark.skipif(not URLS, reason="no server given")
@pytest.mark.parametrize("url", URLS or ["none"])
def test_there_and_back(tmp_path, url):
    shop = build(tmp_path / "shop.sqlite")
    there = core.convert({"input": shop, "output": url, "yes": "test"})
    assert there["check"]["all_equal"], there
    assert there["check"]["links"] == "2 of 2", there
    back = core.convert({"input": url, "output": str(tmp_path / "back.duckdb")})
    assert back["check"]["all_equal"], back
    assert set(core.compare({"input": shop, "other": str(tmp_path / "back.duckdb")})["tables"].values()) == {"equal"}
