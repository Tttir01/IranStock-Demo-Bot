import pytest

from src.data.tsetmc_client import TsetmcClient, TsetmcError


def test_parse_legacy_market_watch_rows():
    fields = [
        "123456789", "IR0000000000", "فولاد", "فولاد مبارکه",
        "123000", "1000", "1010", "1020", "50", "500000",
        "505000000", "990", "1030", "980", "250", "100000",
        "200", "1", "27", "1078", "882", "1", "0", "0", "0", "0",
    ]
    raw = "messages@market-state@" + ",".join(fields) + ";@0"
    rows = TsetmcClient.parse_legacy_market_watch(raw)

    assert len(rows) == 1
    assert rows[0]["insCode"] == "123456789"
    assert rows[0]["lVal18AFC"] == "فولاد"
    assert rows[0]["pc"] == "1010"
    assert rows[0]["pl"] == "1020"
    assert rows[0]["qTotTran5J"] == "500000"


def test_parse_legacy_market_watch_rejects_empty_or_malformed_payload():
    with pytest.raises(TsetmcError):
        TsetmcClient.parse_legacy_market_watch("only-one-section")
    with pytest.raises(TsetmcError):
        TsetmcClient.parse_legacy_market_watch("messages@state@not-a-valid-row@0")
