const ALARM_NAME = "dailyBulletin8am";
const TZ_OFFSET_MS = 7 * 60 * 60 * 1000;

// Temporary hardcoded keys per user request.
const BINANCE_API_KEY = "";
const BINANCE_SECRET_KEY = "";

const NEWS_SOURCES = [
  "https://www.federalreserve.gov/",
  "https://changehero.io/",
  "https://www.altrady.com/",
  "https://www.investing.com/",
  "https://bloomingbit.io/",
  "https://cryptobriefing.com/",
  "https://www.bitget.com/",
  "https://www.kucoin.com/",
  "https://tokenomist.ai/",
  "https://www.mexc.com/",
  "https://crypto-corner.com/",
  "https://www.theblock.co/",
  "https://www.coinglass.com/vi",
];

function next8amUtc7Timestamp() {
  const now = new Date();
  const nowUtcMs = now.getTime() + now.getTimezoneOffset() * 60 * 1000;
  const nowUtc7 = new Date(nowUtcMs + TZ_OFFSET_MS);
  const targetUtc7 = new Date(nowUtc7);
  targetUtc7.setHours(8, 0, 0, 0);
  if (targetUtc7 <= nowUtc7) {
    targetUtc7.setDate(targetUtc7.getDate() + 1);
  }
  return targetUtc7.getTime() - TZ_OFFSET_MS;
}

function setupDailyAlarm() {
  chrome.alarms.create(ALARM_NAME, {
    when: next8amUtc7Timestamp(),
    periodInMinutes: 24 * 60,
  });
}

async function sha256HmacHex(secret, payload) {
  const encoder = new TextEncoder();
  const key = await crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const signature = await crypto.subtle.sign("HMAC", key, encoder.encode(payload));
  const bytes = Array.from(new Uint8Array(signature));
  return bytes.map((b) => b.toString(16).padStart(2, "0")).join("");
}

function toQuery(params) {
  return new URLSearchParams(params).toString();
}

async function requestJson(url, init = {}, timeoutMs = 12000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(url, { ...init, signal: controller.signal });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${url}`);
    }
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

async function binancePublic(path, params = {}) {
  const query = toQuery(params);
  const url = `https://api.binance.com${path}${query ? `?${query}` : ""}`;
  return requestJson(url, {
    headers: { "X-MBX-APIKEY": BINANCE_API_KEY },
  });
}

async function binanceFutures(path, params = {}) {
  const query = toQuery(params);
  const url = `https://fapi.binance.com${path}${query ? `?${query}` : ""}`;
  return requestJson(url);
}

async function binanceSigned(path, params = {}) {
  const fullParams = { ...params, timestamp: Date.now(), recvWindow: 7000 };
  const query = toQuery(fullParams);
  const signature = await sha256HmacHex(BINANCE_SECRET_KEY, query);
  const url = `https://api.binance.com${path}?${query}&signature=${signature}`;
  return requestJson(url, {
    headers: { "X-MBX-APIKEY": BINANCE_API_KEY },
  });
}

function calcRsi(closes, period = 14) {
  if (closes.length <= period) return null;
  let gains = 0;
  let losses = 0;
  for (let i = 1; i <= period; i += 1) {
    const diff = closes[i] - closes[i - 1];
    if (diff >= 0) gains += diff;
    else losses += Math.abs(diff);
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;
  for (let i = period + 1; i < closes.length; i += 1) {
    const diff = closes[i] - closes[i - 1];
    const gain = diff > 0 ? diff : 0;
    const loss = diff < 0 ? Math.abs(diff) : 0;
    avgGain = (avgGain * (period - 1) + gain) / period;
    avgLoss = (avgLoss * (period - 1) + loss) / period;
  }
  if (avgLoss === 0) return 100;
  const rs = avgGain / avgLoss;
  return 100 - 100 / (1 + rs);
}

function parseSimpleHeadline(html) {
  const titleMatch = html.match(/<title[^>]*>(.*?)<\/title>/i);
  return (titleMatch?.[1] || "")
    .replace(/\s+/g, " ")
    .replace(/<[^>]+>/g, "")
    .trim()
    .slice(0, 90);
}

async function fetchTopSymbols(limit = 10) {
  const exchangeInfo = await binancePublic("/api/v3/exchangeInfo");
  const tickers = await binancePublic("/api/v3/ticker/24hr");
  const tradable = new Set(
    (exchangeInfo.symbols || [])
      .filter((s) => s.status === "TRADING" && s.quoteAsset === "USDT")
      .map((s) => s.symbol)
  );
  return (tickers || [])
    .filter((t) => tradable.has(t.symbol))
    .sort((a, b) => Number(b.quoteVolume) - Number(a.quoteVolume))
    .slice(0, limit)
    .map((x) => x.symbol);
}

async function getTechnicalSection(symbols) {
  const lines = [];
  for (const symbol of symbols.slice(0, 3)) {
    const klines = await binancePublic("/api/v3/klines", {
      symbol,
      interval: "4h",
      limit: 120,
    });
    const closes = klines.map((k) => Number(k[4]));
    const lows = klines.slice(-20).map((k) => Number(k[3]));
    const highs = klines.slice(-20).map((k) => Number(k[2]));
    const rsi = calcRsi(closes);
    const support = Math.min(...lows);
    const resistance = Math.max(...highs);
    lines.push(
      `${symbol}: RSI ${rsi ? rsi.toFixed(1) : "N/A"} | S ${support.toFixed(2)} / R ${resistance.toFixed(2)}`
    );
  }
  return `KT ${lines.join("; ")}`;
}

async function getDerivativesSection(symbols) {
  const picks = symbols.slice(0, 3);
  const lines = [];
  for (const symbol of picks) {
    const [funding, oiNow] = await Promise.all([
      binanceFutures("/fapi/v1/fundingRate", { symbol, limit: 1 }),
      binanceFutures("/fapi/v1/openInterest", { symbol }),
    ]);
    const fundingRate = Number(funding?.[0]?.fundingRate || 0) * 100;
    const openInterest = Number(oiNow?.openInterest || 0);
    lines.push(`${symbol}: FR ${fundingRate.toFixed(3)}% | OI ${openInterest.toFixed(0)}`);
  }
  return `PS ${lines.join("; ")}`;
}

async function getExchangeFlowSection() {
  try {
    const [deposits, withdrawals] = await Promise.all([
      binanceSigned("/sapi/v1/capital/deposit/hisrec", { status: 1 }),
      binanceSigned("/sapi/v1/capital/withdraw/history", { status: 6 }),
    ]);
    const now = Date.now();
    const dayAgo = now - 24 * 60 * 60 * 1000;
    const dep24h = (deposits || []).filter((d) => Number(d.insertTime || 0) >= dayAgo).length;
    const wd24h = (withdrawals || []).filter((w) => Number(w.applyTime || 0) >= dayAgo).length;
    const bias = dep24h > wd24h ? "sell-pressure" : dep24h < wd24h ? "accumulation" : "neutral";
    return `Flow Binance account 24h: in ${dep24h}, out ${wd24h}, bias ${bias}`;
  } catch (error) {
    console.warn("Flow section fallback:", error);
    return "Flow N/A (signed endpoint unavailable)";
  }
}

async function getMacroNewsSection() {
  const snippets = [];
  for (const url of NEWS_SOURCES.slice(0, 6)) {
    try {
      const res = await fetch(url, { method: "GET" });
      const html = await res.text();
      const headline = parseSimpleHeadline(html);
      if (headline) snippets.push(headline);
    } catch (e) {
      console.warn("News crawl failed:", url, e);
    }
  }
  const compact = snippets.slice(0, 2).join(" | ");
  return `News/Macro: ${compact || "N/A"}`;
}

function inferMarketLabel(text) {
  const bullishHints = /(RSI\s[0-9]*[6-9][0-9]?|FR\s0\.[0-9]|accumulation)/i.test(text);
  const bearishHints = /(RSI\s[0-2][0-9]|sell-pressure|FR\s-\d)/i.test(text);
  if (bullishHints && !bearishHints) return "Bullish";
  if (bearishHints && !bullishHints) return "Bearish";
  return "Neutral";
}

function compactMessage(parts) {
  const raw = parts.join("\n");
  if (raw.length <= 360) return raw;
  return `${raw.slice(0, 355)}...`;
}

async function buildAndSendBulletin(reason = "scheduled") {
  try {
    const symbols = await fetchTopSymbols(10);
    const [technical, derivatives, flow, macro] = await Promise.all([
      getTechnicalSection(symbols),
      getDerivativesSection(symbols),
      getExchangeFlowSection(),
      getMacroNewsSection(),
    ]);
    const label = inferMarketLabel(`${technical} ${derivatives} ${flow}`);
    const message = compactMessage([
      `Top10: ${symbols.join(", ")}`,
      technical,
      derivatives,
      flow,
      macro,
      `Outlook: ${label}`,
      `Mode: ${reason}`,
    ]);

    chrome.notifications.create({
      type: "basic",
      iconUrl: "icons/icon128.png",
      title: "Coin Alert 8:00 AM Bulletin",
      message,
      priority: 2,
    });
  } catch (error) {
    console.error("Bulletin failed:", error);
    chrome.notifications.create({
      type: "basic",
      iconUrl: "icons/icon128.png",
      title: "Coin Alert Bulletin Error",
      message: `Không thể tạo bản tin: ${String(error).slice(0, 240)}`,
      priority: 1,
    });
  }
}

chrome.runtime.onInstalled.addListener(() => {
  setupDailyAlarm();
  console.log("Extension installed. 8:00 AM (UTC+7) bulletin scheduled.");
});

chrome.runtime.onStartup.addListener(() => {
  setupDailyAlarm();
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === ALARM_NAME) {
    await buildAndSendBulletin("scheduled");
  }
});

// Manual test trigger by clicking extension icon.
chrome.action.onClicked.addListener(async () => {
  await buildAndSendBulletin("manual");
});
