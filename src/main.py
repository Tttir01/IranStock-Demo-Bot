from __future__ import annotations

from src.config import Config
from src.data.tsetmc_client import TsetmcClient
from src.data.brsapi_client import BrsApiProvider
from src.data.tindex_client import TindexProvider
from src.analysis.scanner import scan_symbols
from src.analysis.screener import market_rows, top_gainers, top_volume, market_alerts, market_watch_symbols, market_scan_candidates
from src.dashboard.generate import write_dashboard
from src.trading.paper_account import PaperAccount
from src.trading.risk_manager import position_size, exit_reason
from src.telegram_bot import send_message
from src.broker.agah import AgahBroker, OrderRequest


def _paper_actions(results, account, cfg):
    prices = {}
    actions = []

    for item in results:
        symbol = item["symbol"]
        price = float(item.get("price") or 0)
        signal = item.get("signal", {})
        if price <= 0:
            actions.append({"symbol": symbol, "action": "NONE", "reason": "داده معتبر ندارد"})
            continue

        prices[symbol] = price

        if symbol in account.positions:
            reason = exit_reason(account.positions[symbol], price)
            if reason or signal.get("action") == "NO_TRADE":
                account.sell(symbol, price, reason or "SIGNAL")
                actions.append({"symbol": symbol, "action": "SELL", "reason": reason or "SIGNAL"})
            else:
                actions.append({"symbol": symbol, "action": "HOLD", "reason": "موقعیت باز و سیگنال خروج فعال نیست"})
        elif signal.get("action") == "BUY":
            qty = position_size(account.cash, price, cfg.max_position_pct)
            if account.buy(symbol, price, qty, cfg.stop_loss_pct, cfg.take_profit_pct):
                actions.append({
                    "symbol": symbol,
                    "action": "BUY",
                    "reason": f"score={signal.get('score', 0)}",
                    "quantity": qty,
                })
            else:
                actions.append({"symbol": symbol, "action": "NONE", "reason": "سرمایه/حجم سفارش کافی نیست"})
        else:
            actions.append({
                "symbol": symbol,
                "action": "WATCH" if signal.get("action") == "WATCH" else "NONE",
                "reason": signal.get("action", "NO_TRADE"),
            })

    account.update_risk(prices)
    return actions, prices



def _agah_dry_run(results, actions, snap, cfg):
    broker = AgahBroker(cfg.trading_mode)
    if cfg.trading_mode != "DRY_RUN":
        return broker.account_status(), []

    orders = []
    positions = snap.get("positions", {})
    for action in actions:
        side = action.get("action")
        if side not in {"BUY", "SELL"}:
            continue
        item = next((x for x in results if x.get("symbol") == action.get("symbol")), None)
        if not item or float(item.get("price") or 0) <= 0:
            continue
        qty = int(action.get("quantity") or positions.get(action["symbol"], {}).get("quantity") or 0)
        if qty <= 0:
            continue
        orders.append(
            broker.submit_order(
                OrderRequest(action["symbol"], side, qty, float(item["price"]))
            )
        )
    return broker.account_status(), orders

def _telegram_report(results, actions, snap, cfg, broker_status=None, broker_orders=None, alerts=None, market_universe_count=0, prescreen_count=0):
    usable = [x for x in results if x.get("price", 0) > 0]
    ranked = sorted(
        usable,
        key=lambda x: x.get("signal", {}).get("score", 0),
        reverse=True,
    )

    lines = [
        "📊 ربات حرفه‌ای دمو بورس ایران",
        "━━━━━━━━━━━━━━━━━━",
        f"🌐 نمادهای دریافت‌شده از دیده‌بان: {market_universe_count:,}",
        f"🧮 نمادهای غربال‌شده با داده لحظه‌ای: {prescreen_count:,}",
        f"🔬 تحلیل عمیق تکنیکال/فاندامنتال: {len(results):,} نماد",
        f"💰 سرمایه/ارزش پرتفوی: {snap['equity']:,.0f} تومان",
        f"📉 افت سرمایه: {snap['max_drawdown_pct']:.2f}٪",
        "",
        f"🏆 خروجی کامل اسکن ({len(ranked)} نماد دارای داده معتبر از {len(results)} نماد بررسی‌شده)",
    ]

    for item in ranked:
        s = item["signal"]
        action = next(
            (a["action"] for a in actions if a["symbol"] == item["symbol"]),
            "NONE",
        )
        lines.append(
            f"• {item['symbol']} | امتیاز {s.get('score', 0)}/100 | "
            f"{s.get('action', 'UNAVAILABLE')} | عملیات: {action}"
        )

    if not ranked:
        lines.append("• هیچ نماد دارای داده معتبر در این اجرا نبود.")

    alerts = alerts or {"buy_queues": [], "sell_queues": [], "smart_money": [], "legal_money": []}
    lines.extend(["", "🚦 صف‌های بازار"])
    lines.append("🟢 صف خرید: " + ( "، ".join(f"{x['symbol']} ({x['volume']:,.0f})" for x in alerts["buy_queues"]) if alerts["buy_queues"] else "مورد تأییدشده‌ای یافت نشد"))
    lines.append("🔴 صف فروش: " + ( "، ".join(f"{x['symbol']} ({x['volume']:,.0f})" for x in alerts["sell_queues"]) if alerts["sell_queues"] else "مورد تأییدشده‌ای یافت نشد"))
    lines.append("💸 ورود پول هوشمند (معیار حقیقی):")
    if alerts["smart_money"]:
        for x in sorted(alerts["smart_money"], key=lambda z: z["net_buy_volume"], reverse=True):
            lines.append(f"• {x['symbol']} | خالص خرید حقیقی: {x['net_buy_volume']:,.0f} | قدرت خرید: {x['buy_power_ratio']:.2f}x")
    else:
        lines.append("• سیگنال ورود پول هوشمند با داده‌های موجود تأیید نشد.")

    lines.append("🏛️ ورود پول حقوقی (خالص خرید حقوقی):")
    if alerts.get("legal_money"):
        for x in sorted(alerts["legal_money"], key=lambda z: z.get("net_buy_value_toman", 0), reverse=True):
            ratio = x.get("buy_power_ratio")
            ratio_text = f" | قدرت خرید سرانه: {ratio:.2f}x" if ratio is not None else ""
            lines.append(f"• {x['symbol']} | برآورد ارزش خالص خرید حقوقی: {x.get('net_buy_value_toman', 0):,.0f} تومان | خالص حجم: {x['net_buy_volume']:,.0f}{ratio_text}")
    else:
        lines.append("• ورود خالص پول حقوقی با داده‌های موجود تأیید نشد.")

    lines.extend(["", "📌 جزئیات نمادهای منتخب"])

    for item in ranked[:5]:
        s = item["signal"]
        f = s.get("fundamental", {})
        b = s.get("breakdown", {})
        flow = item.get("flow", {}).get("real_buy_ratio")
        flow_text = f"{flow * 100:.1f}٪" if flow is not None else "نامشخص"
        lines.extend([
            "",
            f"🔹 {item['symbol']} | {item['price']:,.0f} تومان",
            f"سیگنال: {s.get('action')} | امتیاز: {s.get('score', 0)}/100",
            f"روند: {s.get('trend', 'نامشخص')} | قدرت روند: {s.get('trend_strength', 0):.1f}/100",
            f"RSI: {s.get('rsi', 0):.2f} | MACD: {s.get('macd_state', 'نامشخص')}",
            f"واگرایی RSI: {s.get('rsi_divergence', 'ندارد')} | واگرایی MACD: {s.get('macd_divergence', 'ندارد')}",
            f"برگشت از اشباع فروش: {'تأیید' if s.get('reversal_confirmation') else 'تأیید نشده'}",
            f"حجم: {s.get('volume_ratio') if s.get('volume_ratio') is not None else 'نامشخص'}x میانگین",
            f"خرید حقیقی: {flow_text}",
            f"فاندامنتال: {b.get('fundamental', 0):+d}/20 | EPS: {f.get('eps') if f.get('eps') is not None else 'نامشخص'} | P/E: {f.get('pe') if f.get('pe') is not None else 'نامشخص'}",
            f"ROE: {f.get('roe') if f.get('roe') is not None else 'نامشخص'}٪ | P/B: {f.get('pb') if f.get('pb') is not None else 'نامشخص'}",
        ])

    lines.extend([
        "",
        "🧠 توجه: این گزارش اطلاعات تحلیلی و Paper Trading است و به‌تنهایی به معنی توصیه سرمایه‌گذاری نیست.",
        f"⚙️ حداقل امتیاز خرید تنظیم‌شده: {cfg.min_score}",
        f"🏦 کارگزاری: آگاه | حالت: {cfg.trading_mode}",
    ])
    if broker_status and cfg.trading_mode == "DRY_RUN":
        lines.extend([
            "🧪 DRY_RUN فعال است؛ هیچ سفارش واقعی به آگاه ارسال نشده است.",
            f"📨 سفارش‌های شبیه‌سازی‌شده: {len(broker_orders or [])}",
        ])
    return "\n".join(lines)


def main():
    cfg = Config()
    client = TsetmcClient(cfg)
    brs = BrsApiProvider(cfg.brs_api_key, cfg.brs_api_timeout)
    tindex = TindexProvider(cfg.tindex_api_key, cfg.tindex_api_timeout)
    account = PaperAccount.load(initial_cash=cfg.initial_cash)

    market_universe_count = 0
    prescreen_count = 0
    market_symbols = []
    try:
        raw_watch = client.market_watch()
        rows = market_rows(raw_watch)
        market_symbols = market_watch_symbols(raw_watch)
        market_universe_count = len(market_symbols)
        prescreen_count = len(rows)
        if market_symbols:
            symbols_to_scan = market_scan_candidates(rows, cfg.max_deep_scan_symbols)
            print(
                f"MARKET PRE-SCREEN | source=TSETMC market watch | "
                f"universe={market_universe_count} | usable_rows={prescreen_count}"
            )
            print(
                f"DEEP SCAN SELECTION | selected={len(symbols_to_scan)} | "
                f"limit={cfg.max_deep_scan_symbols} | mix=liquidity,movers,real_flow,legal_flow"
            )
        else:
            symbols_to_scan = []
            sample = raw_watch[0] if raw_watch and isinstance(raw_watch[0], dict) else {}
            print(
                "MARKET DATA ERROR | TSETMC returned rows but none matched the symbol schema; "
                f"rows={len(raw_watch)} | sample_keys={list(sample.keys())[:60]} | "
                f"sample={repr(sample)[:1800]} | refusing fixed 10-symbol fallback"
            )
        gainers = top_gainers(rows)
        volume = top_volume(rows)
        alerts = market_alerts(rows, client)
    except Exception as exc:
        print(f"MARKET WATCH UNAVAILABLE | {exc}")
        rows, gainers, volume = [], [], []
        alerts = {"buy_queues": [], "sell_queues": [], "smart_money": [], "legal_money": []}
        symbols_to_scan = []
        market_universe_count = 0
        prescreen_count = 0
        market_symbols = []

    if cfg.max_symbols > 0:
        symbols_to_scan = symbols_to_scan[:cfg.max_symbols]
    results = scan_symbols(symbols_to_scan, client, brs, tindex, cfg) if symbols_to_scan else []
    valid_count = sum(1 for item in results if item.get("price", 0) > 0)
    if not symbols_to_scan:
        print("SCAN ABORTED | no verified market universe; no fallback symbols will be presented as a full-market scan")
    elif valid_count == 0:
        print("SCAN DATA ERROR | every instrument failed to return valid price history")
    actions, prices = _paper_actions(results, account, cfg)
    snap = account.snapshot(prices)
    account.save()
    broker_status, broker_orders = _agah_dry_run(results, actions, snap, cfg)
    print(f"BROKER | {broker_status}")

    payload = {
        "summary": {
            "symbols": list(symbols_to_scan),
            "market_universe": market_universe_count,
            "prescreened": prescreen_count,
            "deep_scanned": len(results),
            "scanned": len(results),
            "provider": "MULTI",
        },
        "scan_results": results,
        "actions": actions,
        "paper": snap,
        "top_gainers": gainers,
        "top_volume": volume,
        "market_alerts": alerts,
    }
    write_dashboard(payload)

    print(
        f"IRAN STOCK PROFESSIONAL PAPER | scanned={len(results)} | "
        f"equity={snap['equity']:,.0f} | P/L={snap['realized_pnl']:,.0f} | "
        f"DD={snap['max_drawdown_pct']:.2f}%"
    )

    if cfg.telegram_enabled:
        if not market_symbols:
            send_message(
                "⚠️ دریافت فهرست نمادهای بازار ناموفق بود\n"
                "فهرست نمادهای TSETMC دریافت/استخراج نشد؛ هیچ فهرست ثابت جایگزین نشده است."
            )
        elif not symbols_to_scan:
            send_message(
                f"⚠️ غربال اولیه بازار انجام شد اما نماد واجد شرایطی برای تحلیل عمیق پیدا نشد.\n"
                f"نمادهای دیده‌بان: {market_universe_count} | ردیف‌های دارای داده: {prescreen_count}"
            )
        elif valid_count == 0:
            send_message(
                f"⚠️ دریافت داده معتبر ناموفق بود\n"
                f"تعداد نمادهای دریافت‌شده از دیده‌بان: {len(symbols_to_scan)}\n"
                "برای هیچ نمادی تاریخچه قیمت معتبر دریافت نشد؛ هیچ سیگنال معاملاتی صادر نشده است."
            )
        else:
            send_message(_telegram_report(
                results, actions, snap, cfg, broker_status, broker_orders, alerts,
                market_universe_count, prescreen_count
            ))


if __name__ == "__main__":
    main()
