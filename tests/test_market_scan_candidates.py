from src.analysis.screener import market_rows, market_scan_candidates


def _row(code, symbol, last, value, change, real_net=0, legal_net=0):
    return {
        "insCode": code,
        "lva": symbol,
        "pl": last,
        "pc": last,
        "py": 1000,
        "qTotCap": value,
        "qTotTran5J": value // 100,
        "buy_I_Volume": max(real_net, 0),
        "sell_I_Volume": max(-real_net, 0),
        "buy_N_Volume": max(legal_net, 0),
        "sell_N_Volume": max(-legal_net, 0),
        "buy_CountI": 1,
        "sell_CountI": 1,
        "buy_CountN": 1,
        "sell_CountN": 1,
    }


def test_market_scan_candidates_selects_liquid_movers_and_flows():
    raw = [
        _row("1", "LIQUID", 1000, 9_000_000, 1),
        _row("2", "MOVER", 1000, 1_000_000, 18),
        _row("3", "REALFLOW", 1000, 800_000, 2, real_net=900_000),
        _row("4", "LEGALFLOW", 1000, 700_000, 2, legal_net=850_000),
        _row("5", "INVALID", 0, 99_000_000, 20),
    ]
    rows = market_rows(raw)
    selected = market_scan_candidates(rows, limit=4)
    assert len(selected) == 4
    assert "INVALID" not in selected
    assert {"LIQUID", "MOVER", "REALFLOW", "LEGALFLOW"} == set(selected)


def test_market_scan_candidates_respects_limit_and_deduplicates():
    raw = [
        _row("1", "A", 1000, 900_000, 2),
        _row("1", "A", 1000, 900_000, 2),
        _row("2", "B", 1100, 800_000, 3),
        _row("3", "C", 1200, 700_000, 4),
    ]
    selected = market_scan_candidates(market_rows(raw), limit=2)
    assert len(selected) == 2
    assert len(set(selected)) == 2


def test_market_scan_candidates_nonpositive_limit_returns_all_usable_symbols():
    raw = [
        _row("1", "A", 1000, 900_000, 2),
        _row("2", "B", 1100, 800_000, 3),
        _row("3", "C", 0, 700_000, 4),
    ]
    assert set(market_scan_candidates(market_rows(raw), limit=0)) == {"A", "B"}
