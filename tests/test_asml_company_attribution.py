"""The direct ASML listing and existing fund attribution are one company."""
import json
from pathlib import Path

from scripts.calculate_dry_run import ROOT, SOURCE_FIELDS, calculate


def test_asml_company_alias_preserves_all_exposure(tmp_path):
    funds = ("boerse-de-aktienfonds", "ishares-global-titans-50", "ishares-core-msci-world")
    def write(path, data):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data if isinstance(data, str) else json.dumps(data))

    ids = ("asml", *funds)
    write("data/portfolio/instruments.yml", {"instruments": [
        {"id": "asml", "name": "ASML Holding NV", "asset_type": "equity", "sector": "IT"},
        *({"id": fund, "asset_type": "fund"} for fund in funds),
    ]})
    write("data/portfolio/holdings.csv", "depot,instrument_id,quantity,legacy_market_value_eur\n"
          + "".join(f"Test,{i},1,100\n" for i in ids))
    write("data/portfolio/cash.csv", "balance_eur\n20\n")
    write("data/prices/latest.json", {"prices": [
        {"instrument_id": i, "price": "100", "currency": "EUR", "status": "fresh"} for i in ids
    ]})
    write("data/legacy/index-data-2026-08-21.json", {"companies": [{
        "name": "ASML", "sector": "Information Technology",
        **{field: 10 if i in funds else 0 for i, field in SOURCE_FIELDS.items()},
    }]})
    alias_path = Path("data/lookthrough/aliases.yml")
    write(alias_path, {"aliases": []})
    previous = calculate(tmp_path)
    write(alias_path, (ROOT / alias_path).read_text())
    current = calculate(tmp_path)

    assert len(previous["companies"]) == 2
    assert current["companies"] == [{
        "name": "ASML", "sector": "Information Technology", "direct": 100.0,
        "indirect": 30.0, "total": 130.0, "sources": {"direct": 100.0, **{i: 10.0 for i in funds}},
    }]
    for field in ("positions", "cash", "total", "direct_total", "resolved", "unresolved", "assets", "validations"):
        assert current[field] == previous[field]
