from __future__ import annotations


def _num(row, *keys):
    for key in keys:
        value = row.get(key)
        try:
            if value is not None and value != "-":
                return float(value)
        except (TypeError, ValueError):
            pass
    return 0.0


def market_rows(rows):
    result = []
    for r in rows:
        symbol = (r.get("lVal18AFC") or r.get("lva") or r.get("lval18afc") or
                  r.get("symbol") or r.get("shortName") or "")
        if not symbol:
            continue
        last = _num(r, "pl", "pDrCotVal", "last")
        close = _num(r, "pc", "pClosing", "close")
        yesterday = _num(r, "py", "priceYesterday", "yesterday")
        volume = _num(r, "qTotTran5J", "volume", "zTotTran")
        value = _num(r, "qTotCap", "value")
        upper = _num(r, "pMax", "maxPrice", "priceMax", "tmax", "upper_limit")
        lower = _num(r, "pMin", "minPrice", "priceMin", "tmin", "lower_limit")
        buy_i = _num(r, "buy_I_Volume", "Buy_I_Volume")
        sell_i = _num(r, "sell_I_Volume", "Sell_I_Volume")
        buy_n = _num(r, "buy_N_Volume", "Buy_N_Volume")
        sell_n = _num(r, "sell_N_Volume", "Sell_N_Volume")
        buy_count = _num(r, "buy_CountI", "Buy_CountI")
        sell_count = _num(r, "sell_CountI", "Sell_CountI")
        buy_count_n = _num(r, "buy_CountN", "Buy_CountN")
        sell_count_n = _num(r, "sell_CountN", "Sell_CountN")
        pct = ((last - yesterday) / yesterday * 100) if yesterday else 0
        net_real = buy_i - sell_i
        net_legal = buy_n - sell_n
        avg_legal_buy = buy_n / buy_count_n if buy_count_n else 0
        avg_legal_sell = sell_n / sell_count_n if sell_count_n else 0
        legal_power_ratio = (
            avg_legal_buy / avg_legal_sell if avg_legal_sell
            else (99.0 if avg_legal_buy else None)
        ) if buy_count_n or sell_count_n else None
        legal_money_inflow = net_legal > 0
        avg_buy = buy_i / buy_count if buy_count else 0
        avg_sell = sell_i / sell_count if sell_count else 0
        power_ratio = avg_buy / avg_sell if avg_sell else (99.0 if avg_buy else 0.0)
        smart_money = net_real > 0 and power_ratio >= 1.5 and buy_i > 0
        result.append({
            "symbol": symbol,
            "last_toman": last / 10,
            "close_toman": close / 10,
            "change_pct": pct,
            "volume": volume,
            "value_toman": value / 10,
            "ins_code": str(r.get("insCode") or r.get("inscode") or r.get("ins_code") or ""),
            "upper_limit": upper,
            "lower_limit": lower,
            "real_buy_volume": buy_i,
            "real_sell_volume": sell_i,
            "legal_buy_volume": buy_n,
            "legal_sell_volume": sell_n,
            "real_buy_count": int(buy_count),
            "real_sell_count": int(sell_count),
            "legal_buy_count": int(buy_count_n),
            "legal_sell_count": int(sell_count_n),
            "real_net_buy": net_real,
            "real_buy_power_ratio": power_ratio,
            "legal_net_buy": net_legal,
            "legal_net_buy_value_toman": net_legal * last / 10,
            "legal_buy_power_ratio": legal_power_ratio,
            "legal_money_inflow": legal_money_inflow,
            "smart_money": smart_money,
        })
    return result


def _book_side(book, side):
    if not isinstance(book, list):
        return 0.0, 0.0
    price_keys = ("pMeDem", "price", "p", "buyPrice") if side == "buy" else ("pMeOf", "price", "p", "sellPrice")
    volume_keys = ("zOrdMeDem", "qTitMeDem", "volume", "quantity", "buyVolume") if side == "buy" else ("zOrdMeOf", "qTitMeOf", "volume", "quantity", "sellVolume")
    for row in book:
        if not isinstance(row, dict):
            continue
        price = _num(row, *price_keys)
        volume = _num(row, *volume_keys)
        if price > 0 or volume > 0:
            return price, volume
    return 0.0, 0.0


def market_alerts(rows, client):
    """Detect price-limit queues and a conservative real-money-flow proxy.

    Queue labels require both a price at the daily limit and an imbalanced
    first order-book level. Smart-money labels require positive net real
    investor volume and at least 1.5x per-capita buy power.
    """
    buy_queues, sell_queues, smart_money, legal_money = [], [], [], []
    for row in rows:
        if row.get("legal_money_inflow") or row.get("legal_net_buy", 0) > 0:
            legal_money.append({
                "symbol": row["symbol"],
                "net_buy_volume": row["legal_net_buy"],
                "net_buy_value_toman": row.get("legal_net_buy_value_toman", 0),
                "buy_power_ratio": row.get("legal_buy_power_ratio"),
                "change_pct": row.get("change_pct", 0),
            })
        if row.get("smart_money"):
            smart_money.append({
                "symbol": row["symbol"],
                "net_buy_volume": row["real_net_buy"],
                "buy_power_ratio": row["real_buy_power_ratio"],
                "change_pct": row["change_pct"],
            })
        last = row.get("last_toman", 0) * 10
        upper, lower = row.get("upper_limit", 0), row.get("lower_limit", 0)
        at_upper = upper > 0 and last >= upper * 0.999
        at_lower = lower > 0 and last <= lower * 1.001
        if not (at_upper or at_lower):
            continue
        ins_code = row.get("ins_code")
        if not ins_code:
            continue
        try:
            book = client.order_book(ins_code)
        except Exception as exc:
            print(f"ORDER BOOK UNAVAILABLE | {row['symbol']} | {exc}")
            continue
        if isinstance(book, dict):
            book = book.get("bestLimits") or book.get("bestlimits") or book.get("items") or []
        if not isinstance(book, list):
            continue
        buy_price, buy_volume = _book_side(book, "buy")
        sell_price, sell_volume = _book_side(book, "sell")
        if at_upper and buy_volume > 0 and sell_volume <= 0:
            buy_queues.append({"symbol": row["symbol"], "volume": buy_volume, "price": buy_price or upper})
        elif at_lower and sell_volume > 0 and buy_volume <= 0:
            sell_queues.append({"symbol": row["symbol"], "volume": sell_volume, "price": sell_price or lower})
    legal_money.sort(key=lambda x: x["net_buy_value_toman"], reverse=True)
    return {
        "buy_queues": buy_queues,
        "sell_queues": sell_queues,
        "smart_money": smart_money,
        "legal_money": legal_money,
    }


def top_gainers(rows, n=10):
    return sorted(rows, key=lambda x: x["change_pct"], reverse=True)[:n]


def top_volume(rows, n=10):
    return sorted(rows, key=lambda x: x["volume"], reverse=True)[:n]


def market_watch_symbols(raw_rows):
    """Return every uniquely named, currently listed instrument in market watch."""
    symbols = []
    seen = set()
    for row in raw_rows or []:
        if not isinstance(row, dict):
            continue
        symbol = (row.get("lVal18AFC") or row.get("lva") or row.get("lval18afc") or
                  row.get("symbol") or row.get("shortName") or "").strip()
        ins_code = row.get("insCode") or row.get("inscode") or row.get("ins_code")
        if not symbol or not ins_code:
            continue
        key = symbol.replace("\u200c", "").replace(" ", "").casefold()
        if key in seen:
            continue
        seen.add(key)
        symbols.append(symbol)
    return symbols

def market_scan_candidates(rows, limit=50):
    """Select a bounded deep-analysis set after screening the entire market snapshot.

    The candidate pool deliberately mixes liquidity, absolute daily movers,
    positive real-investor net flow, and positive legal-investor net flow.
    All rows are screened first; only expensive per-symbol history/fundamental
    requests are capped.
    """
    valid = [
        row for row in (rows or [])
        if row.get("symbol") and row.get("ins_code") and row.get("last_toman", 0) > 0
    ]
    if limit is None or int(limit) <= 0:
        return [row["symbol"] for row in valid]

    cap = int(limit)
    liquid_n = max(1, int(cap * 0.60))
    mover_n = max(1, int(cap * 0.14))
    real_n = max(1, int(cap * 0.14))
    legal_n = max(1, cap - liquid_n - mover_n - real_n)

    pools = [
        sorted(valid, key=lambda x: x.get("value_toman", 0), reverse=True)[:liquid_n],
        sorted(valid, key=lambda x: abs(x.get("change_pct", 0)), reverse=True)[:mover_n],
        sorted(valid, key=lambda x: x.get("real_net_buy", 0), reverse=True)[:real_n],
        sorted(valid, key=lambda x: x.get("legal_net_buy_value_toman", 0), reverse=True)[:legal_n],
    ]
    selected, seen = [], set()
    for pool in pools:
        for row in pool:
            key = row.get("ins_code") or row["symbol"]
            if key in seen:
                continue
            seen.add(key)
            selected.append(row["symbol"])
            if len(selected) >= cap:
                return selected

    for row in sorted(valid, key=lambda x: x.get("value_toman", 0), reverse=True):
        key = row.get("ins_code") or row["symbol"]
        if key in seen:
            continue
        seen.add(key)
        selected.append(row["symbol"])
        if len(selected) >= cap:
            break
    return selected

