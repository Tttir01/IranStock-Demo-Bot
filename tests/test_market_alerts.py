from src.analysis.screener import market_rows, market_alerts


def test_market_rows_detects_real_money_inflow():
    rows = market_rows([{
        "lVal18AFC": "فولاد", "pl": 1100, "pc": 1090, "py": 1000,
        "qTotTran5J": 100000, "qTotCap": 110000000,
        "buy_I_Volume": 90000, "sell_I_Volume": 30000,
        "buy_N_Volume": 10000, "sell_N_Volume": 70000,
        "buy_CountI": 10, "sell_CountI": 20,
    }])
    assert rows[0]["real_net_buy"] == 60000
    assert rows[0]["smart_money"] is True
    assert rows[0]["real_buy_power_ratio"] == 6.0


def test_market_alerts_confirm_buy_queue_only_at_upper_limit():
    class FakeClient:
        def order_book(self, ins_code):
            return [{"pMeDem": 1100, "qTitMeDem": 50000,
                     "pMeOf": 0, "qTitMeOf": 0}]

    row = {
        "symbol": "فولاد", "ins_code": "123", "last_toman": 110,
        "upper_limit": 1100, "lower_limit": 900, "change_pct": 10,
        "smart_money": False, "real_net_buy": 0, "real_buy_power_ratio": 0,
    }
    alerts = market_alerts([row], FakeClient())
    assert len(alerts["buy_queues"]) == 1
    assert alerts["buy_queues"][0]["volume"] == 50000
    assert alerts["sell_queues"] == []


def test_market_alerts_do_not_call_order_book_away_from_limit():
    class FakeClient:
        def order_book(self, ins_code):
            raise AssertionError("order book should not be requested")

    row = {
        "symbol": "فولاد", "ins_code": "123", "last_toman": 100,
        "upper_limit": 1100, "lower_limit": 900, "change_pct": 0,
        "smart_money": False, "real_net_buy": 0, "real_buy_power_ratio": 0,
    }
    alerts = market_alerts([row], FakeClient())
    assert alerts["buy_queues"] == []
    assert alerts["sell_queues"] == []


def test_market_rows_detects_legal_money_inflow():
    rows = market_rows([{
        "lVal18AFC": "فملی", "pl": 2100, "pc": 2080, "py": 2000,
        "buy_N_Volume": 80000, "sell_N_Volume": 20000,
        "buy_CountN": 4, "sell_CountN": 2,
    }])
    assert rows[0]["legal_net_buy"] == 60000
    assert rows[0]["legal_net_buy_value_toman"] == 12600000
    assert rows[0]["legal_money_inflow"] is True
    assert rows[0]["legal_buy_power_ratio"] == 2.0


def test_market_alerts_reports_legal_net_buy():
    class FakeClient:
        def order_book(self, ins_code):
            raise AssertionError("order book should not be requested")

    row = {
        "symbol": "فملی", "ins_code": "456", "last_toman": 100,
        "upper_limit": 1100, "lower_limit": 900, "change_pct": 0,
        "smart_money": False, "real_net_buy": 0, "real_buy_power_ratio": 0,
        "legal_money_inflow": True, "legal_net_buy": 60000,
        "legal_net_buy_value_toman": 12600000,
        "legal_buy_power_ratio": 2.0,
    }
    alerts = market_alerts([row], FakeClient())
    assert alerts["legal_money"][0]["symbol"] == "فملی"
    assert alerts["legal_money"][0]["net_buy_volume"] == 60000
    assert alerts["legal_money"][0]["net_buy_value_toman"] == 12600000
    assert alerts["legal_money"][0]["buy_power_ratio"] == 2.0
