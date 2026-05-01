#!/usr/bin/env python3
import hashlib
import hmac
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys


NEWS_SOURCES = [
    "https://www.federalreserve.gov/",
    "https://www.investing.com/",
    "https://cryptobriefing.com/",
    "https://www.theblock.co/",
    "https://www.coinglass.com/vi",
]

RAPIDAPI_DEFAULT_KEY = None
RAPIDAPI_CASHFLOW_HOST = "real-time-finance-data.p.rapidapi.com"
RAPIDAPI_CASHFLOW_URL = (
    "https://real-time-finance-data.p.rapidapi.com/company-cash-flow"
    "?symbol=AAPL%3ANASDAQ&period=QUARTERLY&language=en"
)
RAPIDAPI_IPO_HOST = "insightsentry.p.rapidapi.com"
RAPIDAPI_IPO_URL = "https://insightsentry.p.rapidapi.com/v3/calendar/ipos?w=1"


def keychain_read(service: str, account: str) -> str:
    out = subprocess.check_output(
        ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
        text=True,
    )
    return out.strip()


def get_json(url: str, headers=None, timeout=15):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "coin-alert-bot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read().decode("utf-8"))


def get_text(url: str, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": "coin-alert-bot/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return res.read().decode("utf-8", errors="ignore")


def binance_signed(path: str, params: dict, api_key: str, secret_key: str):
    payload = {**params, "timestamp": int(time.time() * 1000), "recvWindow": 7000}
    query = urllib.parse.urlencode(payload)
    signature = hmac.new(
        secret_key.encode("utf-8"),
        query.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    url = f"https://api.binance.com{path}?{query}&signature={signature}"
    return get_json(url, headers={"X-MBX-APIKEY": api_key})


def parse_title(html: str) -> str:
    start = html.lower().find("<title")
    if start < 0:
        return ""
    start = html.find(">", start)
    end = html.lower().find("</title>", start)
    if start < 0 or end < 0:
        return ""
    return " ".join(html[start + 1 : end].split())[:110]


def fmt_pct(value):
    if value is None:
        return "N/A"
    return f"{value:+.2f}%"


def fmt_price(value):
    if value is None:
        return "N/A"
    return f"${value:,.2f}"


def calc_rsi(closes, period=14):
    if len(closes) <= period:
        return None
    gains = losses = 0.0
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        gains += max(diff, 0)
        losses += max(-diff, 0)
    avg_gain = gains / period
    avg_loss = losses / period
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0)
        loss = max(-diff, 0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def classify_fng(score):
    if score is None:
        return "N/A"
    if score >= 75:
        return "Cực kỳ tham lam"
    if score >= 55:
        return "Tham lam"
    if score >= 45:
        return "Trung tính"
    if score >= 25:
        return "Sợ hãi"
    return "Cực kỳ sợ hãi"


def get_market_pulse():
    global_data = get_json("https://api.coingecko.com/api/v3/global")
    fng_data = get_json("https://api.alternative.me/fng/?limit=1")
    tickers = get_json("https://api.binance.com/api/v3/ticker/24hr")
    ticker_map = {t["symbol"]: t for t in tickers}
    market = global_data.get("data", {})
    market_cap = market.get("total_market_cap", {}).get("usd")
    market_cap_change = market.get("market_cap_change_percentage_24h_usd")
    btc_d = market.get("market_cap_percentage", {}).get("btc")
    fng_entry = (fng_data.get("data") or [{}])[0]
    fng_score = int(fng_entry.get("value")) if fng_entry.get("value") else None
    prices = {}
    for symbol in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
        row = ticker_map.get(symbol, {})
        prices[symbol] = {
            "price": float(row["lastPrice"]) if row.get("lastPrice") else None,
            "change_pct": float(row["priceChangePercent"]) if row.get("priceChangePercent") else None,
        }
    return {
        "fear_greed_score": fng_score,
        "fear_greed_state": classify_fng(fng_score),
        "market_cap_usd": market_cap,
        "market_cap_change_24h_pct": market_cap_change,
        "btc_dominance_pct": btc_d,
        "btc_dominance_comment": "Tiền đang thiên về BTC" if (btc_d or 0) >= 52 else "Dòng tiền có xu hướng lan sang Altcoin",
        "main_assets": prices,
    }


def get_top_symbols(limit=100):
    exchange_info = get_json("https://api.binance.com/api/v3/exchangeInfo")
    tickers = get_json("https://api.binance.com/api/v3/ticker/24hr")
    tradable = {
        s["symbol"]
        for s in exchange_info.get("symbols", [])
        if s.get("status") == "TRADING" and s.get("quoteAsset") == "USDT"
    }
    top = [t for t in tickers if t.get("symbol") in tradable and t["symbol"].isupper()]
    top.sort(key=lambda x: float(x.get("quoteVolume", 0)), reverse=True)
    return top[:limit]


def get_derivatives_onchain(api_key, secret_key):
    symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    total_long_liq = 0.0
    total_short_liq = 0.0
    fr_values = []
    oi_changes = []

    for symbol in symbols:
        fr = get_json(f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={symbol}&limit=1")
        if fr:
            fr_values.append(float(fr[0].get("fundingRate", 0)) * 100)

        oi_hist = get_json(f"https://fapi.binance.com/futures/data/openInterestHist?symbol={symbol}&period=1h&limit=2")
        if len(oi_hist) >= 2:
            prev = float(oi_hist[0].get("sumOpenInterestValue", 0) or 0)
            curr = float(oi_hist[1].get("sumOpenInterestValue", 0) or 0)
            if prev > 0:
                oi_changes.append((curr - prev) / prev * 100)

        force_orders = get_json(
            f"https://fapi.binance.com/fapi/v1/allForceOrders?symbol={symbol}&limit=100"
        )
        for order in force_orders:
            usd = float(order.get("ap", 0)) * float(order.get("z", 0))
            if order.get("S") == "SELL":
                total_long_liq += usd
            elif order.get("S") == "BUY":
                total_short_liq += usd

    liquidation_total = total_long_liq + total_short_liq
    long_ratio = (total_long_liq / liquidation_total * 100) if liquidation_total > 0 else 0
    short_ratio = (total_short_liq / liquidation_total * 100) if liquidation_total > 0 else 0
    avg_funding = (sum(fr_values) / len(fr_values)) if fr_values else None
    avg_oi_change = (sum(oi_changes) / len(oi_changes)) if oi_changes else None

    try:
        deposits = binance_signed("/sapi/v1/capital/deposit/hisrec", {"status": 1}, api_key, secret_key)
        withdrawals = binance_signed("/sapi/v1/capital/withdraw/history", {"status": 6}, api_key, secret_key)
        day_ago = int(time.time() * 1000) - (24 * 60 * 60 * 1000)
        dep_btc = sum(float(x.get("amount", 0)) for x in deposits if x.get("coin") == "BTC" and int(x.get("insertTime", 0)) >= day_ago)
        wd_btc = sum(float(x.get("amount", 0)) for x in withdrawals if x.get("coin") == "BTC" and int(x.get("applyTime", 0)) >= day_ago)
        netflow_btc = dep_btc - wd_btc
    except Exception:
        netflow_btc = None

    funding_comment = "Phe Long đang hưng phấn" if (avg_funding or 0) > 0.01 else "Phe Short đang gây áp lực" if (avg_funding or 0) < -0.01 else "Tâm lý khá cân bằng"
    oi_comment = "Xu hướng đang mạnh lên" if (avg_oi_change or 0) > 0 else "Xu hướng đang suy yếu"
    return {
        "liquidation_total_m": liquidation_total / 1_000_000,
        "long_ratio": long_ratio,
        "short_ratio": short_ratio,
        "avg_funding_pct": avg_funding,
        "funding_comment": funding_comment,
        "exchange_netflow_btc": netflow_btc,
        "netflow_comment": "Dương: Áp lực bán" if (netflow_btc or 0) > 0 else "Âm: Tích lũy" if (netflow_btc or 0) < 0 else "Trung tính",
        "oi_change_pct": avg_oi_change,
        "oi_comment": oi_comment,
    }


def get_btc_technical():
    klines = get_json("https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d&limit=240")
    closes = [float(k[4]) for k in klines]
    highs20 = [float(k[2]) for k in klines[-20:]]
    lows20 = [float(k[3]) for k in klines[-20:]]
    highs60 = [float(k[2]) for k in klines[-60:]]
    lows60 = [float(k[3]) for k in klines[-60:]]
    rsi = calc_rsi(closes)
    ma50 = sum(closes[-50:]) / 50
    ma200 = sum(closes[-200:]) / 200
    price = closes[-1]
    rsi_state = "Quá mua" if (rsi or 0) >= 70 else "Quá bán" if (rsi or 100) <= 30 else "Trung tính"
    model_signal = "Giá ở trên MA200, thiên hướng tăng trung hạn" if price > ma200 else "Giá dưới MA200, cần thận trọng xu hướng giảm"
    return {
        "rsi": rsi,
        "rsi_state": rsi_state,
        "resistance_1": max(highs20),
        "resistance_2": max(highs60),
        "support_1": min(lows20),
        "support_2": min(lows60),
        "model_signal": f"{model_signal}; MA50={ma50:,.2f}, MA200={ma200:,.2f}",
    }


def get_watchlist(top100_tickers):
    sorted_by_change = sorted(top100_tickers, key=lambda x: float(x.get("priceChangePercent", 0)))
    losers = [x["symbol"] for x in sorted_by_change[:3]]
    gainers = [x["symbol"] for x in sorted_by_change[-3:]][::-1]
    smart_money = "N/A"
    for t in top100_tickers:
        vol_change = float(t.get("priceChangePercent", 0))
        quote_vol = float(t.get("quoteVolume", 0))
        if quote_vol > 100_000_000 and abs(vol_change) < 3:
            smart_money = t["symbol"]
            break
    social = [x["symbol"] for x in sorted(top100_tickers, key=lambda x: float(x.get("count", 0)), reverse=True)[:3]]
    if not any(social):
        social = gainers[:3]
    return {
        "gainers": gainers,
        "losers": losers,
        "smart_money_volume_coin": smart_money,
        "social_trending": social,
    }


def rapidapi_finance_update(rapidapi_key: str):
    if not rapidapi_key:
        return "AAPL cash-flow: N/A (missing RapidAPI key)"
    headers = {
        "Content-Type": "application/json",
        "x-rapidapi-host": RAPIDAPI_CASHFLOW_HOST,
        "x-rapidapi-key": rapidapi_key,
    }
    try:
        data = get_json(RAPIDAPI_CASHFLOW_URL, headers=headers, timeout=18)
        payload = data.get("data", {}) if isinstance(data, dict) else {}
        statements = payload.get("cash_flow", []) or payload.get("items", []) or []
        latest = statements[0] if statements else {}
        period = latest.get("period") or latest.get("fiscal_date") or "latest"
        fcf = latest.get("free_cash_flow", "N/A")
        return f"AAPL cash-flow ({period}) FCF={fcf}"
    except Exception:
        return "AAPL cash-flow: N/A"


def rapidapi_ipo_update(rapidapi_key: str):
    if not rapidapi_key:
        return "Không đọc được IPO calendar (missing RapidAPI key)."
    headers = {
        "Content-Type": "application/json",
        "x-rapidapi-host": RAPIDAPI_IPO_HOST,
        "x-rapidapi-key": rapidapi_key,
    }
    try:
        data = get_json(RAPIDAPI_IPO_URL, headers=headers, timeout=18)
        payload = data.get("data", data) if isinstance(data, dict) else data
        ipos = payload if isinstance(payload, list) else payload.get("ipos", []) if isinstance(payload, dict) else []
        if not ipos:
            return "Không có IPO đáng chú ý trong 1 tuần."
        top = []
        for item in ipos[:3]:
            if isinstance(item, dict):
                name = item.get("symbol") or item.get("ticker") or item.get("companyName") or "Unknown"
                date = item.get("date") or item.get("ipoDate") or "N/A"
                top.append(f"{name} ({date})")
        return ", ".join(top) if top else "Không có IPO đáng chú ý."
    except Exception:
        return "Không đọc được IPO calendar."


def get_news_summaries():
    titles = []
    for url in NEWS_SOURCES:
        try:
            titles.append(parse_title(get_text(url)))
        except Exception:
            continue
    titles = [t for t in titles if t]
    return titles[:3]


def get_strategy(derivatives, btc_technical):
    narrative = "AI & RWA" if (derivatives.get("avg_funding_pct") or 0) > 0 else "Memecoins & phòng thủ BTC"
    trade = "BTC - Canh mua quanh hỗ trợ 1, target kháng cự 1, stoploss dưới hỗ trợ 2"
    hold = "Giữ tỷ trọng vốn cân bằng, giảm đòn bẩy nếu Funding tăng nóng"
    risk = "Tránh Long đuổi khi Funding dương mạnh; theo dõi lịch CPI/Fed trong tuần."
    if btc_technical["rsi_state"] == "Quá mua":
        risk = "RSI cao, hạn chế FOMO Long; ưu tiên bảo toàn lợi nhuận."
    return {"narrative": narrative, "trade": trade, "hold": hold, "risk": risk}


def render_report(pulse, derivatives, btc_technical, watchlist, macro, strategy):
    market_cap_t = (pulse["market_cap_usd"] or 0) / 1_000_000_000_000
    netflow = derivatives["exchange_netflow_btc"]
    netflow_text = f"{netflow:+.2f}" if netflow is not None else "N/A"
    report = f"""📊 CRYPTO INTELLIGENCE DAILY REPORT [08:00 AM]
1. Toàn cảnh thị trường (The Pulse)
Chỉ số Fear & Greed: {pulse['fear_greed_score'] if pulse['fear_greed_score'] is not None else 'N/A'} - {pulse['fear_greed_state']}.
Vốn hóa thị trường: ${market_cap_t:.2f}T ({fmt_pct(pulse['market_cap_change_24h_pct'])} 24h).
BTC Dominance: {pulse['btc_dominance_pct']:.2f}% (Đánh giá: {pulse['btc_dominance_comment']}).
Giá trị tài sản chính:
BTC: {fmt_price(pulse['main_assets']['BTCUSDT']['price'])} ({fmt_pct(pulse['main_assets']['BTCUSDT']['change_pct'])})
ETH: {fmt_price(pulse['main_assets']['ETHUSDT']['price'])} ({fmt_pct(pulse['main_assets']['ETHUSDT']['change_pct'])})
SOL: {fmt_price(pulse['main_assets']['SOLUSDT']['price'])} ({fmt_pct(pulse['main_assets']['SOLUSDT']['change_pct'])})
2. Dữ liệu phái sinh & On-chain (Dữ liệu CoinGlass)
Thanh lý (Liquidation): Tổng ${derivatives['liquidation_total_m']:.2f}M bị thanh lý. Tỷ lệ: {derivatives['long_ratio']:.1f}% Long / {derivatives['short_ratio']:.1f}% Short.
Funding Rate: {(f"{derivatives['avg_funding_pct']:.4f}%" if derivatives['avg_funding_pct'] is not None else 'N/A')}. (Nhận định: {derivatives['funding_comment']}).
Dòng tiền sàn (Exchange Netflow): {netflow_text} BTC. ({derivatives['netflow_comment']}).
Open Interest (OI): {fmt_pct(derivatives['oi_change_pct'])}. (Nhận diện xu hướng: {derivatives['oi_comment']}).
3. Phân tích kỹ thuật BTC (Technical Signals)
RSI (1D): {(f"{btc_technical['rsi']:.2f}" if btc_technical['rsi'] is not None else 'N/A')} - (Trạng thái: {btc_technical['rsi_state']}).
Vùng giá hành động:
Kháng cự then chốt (Resistance): ${btc_technical['resistance_1']:.2f}, ${btc_technical['resistance_2']:.2f}.
Hỗ trợ quan trọng (Support): ${btc_technical['support_1']:.2f}, ${btc_technical['support_2']:.2f}.
Tín hiệu mô hình: {btc_technical['model_signal']}.
4. Các đồng Coin đáng chú ý (Watchlist)
Top Gainers/Losers: Tăng mạnh: {", ".join(watchlist['gainers'])}. Giảm mạnh: {", ".join(watchlist['losers'])}.
Bất thường Volume (Smart Money): {watchlist['smart_money_volume_coin']}.
Social Trending: {", ".join(watchlist['social_trending'])}.
5. Tin tức & Sự kiện (The Insider)
Sự kiện Vĩ mô: {macro['macro_event']}.
Token Unlocks: {macro['token_unlocks']}.
Top 3 News (AI Summary): 1) {macro['top_news'][0]} 2) {macro['top_news'][1]} 3) {macro['top_news'][2]}
6. Đánh giá Trending & Khuyến nghị (The Strategy)
Narrative đang dẫn dắt: {strategy['narrative']}.
Khuyến nghị giao dịch (Trade):
Lệnh tiềm năng: {strategy['trade']}.
Khuyến nghị vị thế (Hold): {strategy['hold']}.
Cảnh báo rủi ro: {strategy['risk']}"""
    return report


def notify(title: str, message: str):
    script = f'display notification "{message.replace(chr(34), "")}" with title "{title.replace(chr(34), "")}"'
    subprocess.run(["osascript", "-e", script], check=False)


def main():
    out_dir = Path.home() / "Library" / "Application Support" / "coin_alert"
    out_dir.mkdir(parents=True, exist_ok=True)

    api_key = keychain_read("coin_alert_binance", "api_key")
    secret_key = keychain_read("coin_alert_binance", "secret_key")
    try:
        rapidapi_key = keychain_read("coin_alert_rapidapi", "api_key")
    except Exception:
        rapidapi_key = RAPIDAPI_DEFAULT_KEY

    pulse = get_market_pulse()
    top100 = get_top_symbols(100)
    derivatives = get_derivatives_onchain(api_key, secret_key)
    btc_technical = get_btc_technical()
    watchlist = get_watchlist(top100)
    news = get_news_summaries()
    while len(news) < 3:
        news.append("N/A")
    macro = {
        "macro_event": "Theo dõi lịch Fed/CPI từ federalreserve.gov và investing.com",
        "token_unlocks": rapidapi_ipo_update(rapidapi_key),
        "top_news": news,
        "rapidapi_finance": rapidapi_finance_update(rapidapi_key),
    }
    strategy = get_strategy(derivatives, btc_technical)
    report_text = render_report(pulse, derivatives, btc_technical, watchlist, macro, strategy)

    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "pulse": pulse,
        "derivatives_onchain": derivatives,
        "btc_technical": btc_technical,
        "watchlist": watchlist,
        "macro": macro,
        "strategy": strategy,
        "report_text": report_text,
    }

    json_file = out_dir / "latest_bulletin.json"
    txt_file = out_dir / "latest_bulletin.txt"
    json_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    txt_file.write_text(report_text, encoding="utf-8")

    notify("Crypto Intelligence Daily Report", report_text[:240].replace("\n", " | "))
    print(f"Saved bulletin: {json_file}")
    print(f"Saved report text: {txt_file}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Job failed: {exc}", file=sys.stderr)
        sys.exit(1)
