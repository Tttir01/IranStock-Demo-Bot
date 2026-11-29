from src.analysis.screener import market_rows, market_watch_symbols


def test_market_watch_symbols_accepts_current_tsetmc_short_field_names():
    rows = [
        {"insCode": "123456789", "lva": "فولاد"},
        {"insCode": "987654321", "lva": "فملی"},
        {"insCode": "123456789", "lva": "فولاد"},
        {"insCode": "missing-symbol"},
    ]
    assert market_watch_symbols(rows) == ["فولاد", "فملی"]


def test_market_rows_accepts_current_tsetmc_short_field_names():
    rows = market_rows([{
        "insCode": "123456789",
        "lva": "فولاد",
        "pl": 1020,
        "pc": 1010,
        "py": 1000,
        "qTotTran5J": 500000,
        "qTotCap": 505000000,
        "pMax": 1100,
        "pMin": 900,
    }])
    assert len(rows) == 1
    assert rows[0]["symbol"] == "فولاد"
    assert rows[0]["ins_code"] == "123456789"
    assert rows[0]["last_toman"] == 102
    assert rows[0]["upper_limit"] == 1100
    assert rows[0]["lower_limit"] == 900
