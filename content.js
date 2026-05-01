function scrapeCoinglassData() {
  const rows = document.querySelectorAll("table tbody tr");
  const results = [];

  rows.forEach((row) => {
    const cells = row.querySelectorAll("td");
    if (cells.length > 0) {
      const coin = cells[1]?.innerText?.trim();
      const volume = cells[2]?.innerText?.trim();
      const marketCap = cells[3]?.innerText?.trim();
      const oiChange = cells[4]?.innerText?.trim();
      const oi4h = cells[5]?.innerText?.trim();
      const oi24h = cells[6]?.innerText?.trim();

      if (coin) {
        results.push({
          coin,
          volume,
          marketCap,
          oiChange,
          oi4h,
          oi24h,
        });
      }
    }
  });

  console.log("Scraped Data:", results);
  return results;
}

// Lắng nghe tin nhắn từ background.js
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.message === "scrapeData") {
    const data = scrapeCoinglassData();
    sendResponse({ data });
  }
});