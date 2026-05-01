# macOS Cronjob Setup (launchd + Keychain)

This setup runs the bulletin at 08:00 every day on macOS and stores Binance keys in Keychain.

## 1) Save keys to Keychain

```bash
security add-generic-password -U -a api_key -s coin_alert_binance -w "YOUR_BINANCE_API_KEY"
security add-generic-password -U -a secret_key -s coin_alert_binance -w "YOUR_BINANCE_SECRET_KEY"
security add-generic-password -U -a api_key -s coin_alert_rapidapi -w "YOUR_RAPIDAPI_KEY"
```

`coin_alert_rapidapi` key is used for both:
- `real-time-finance-data.p.rapidapi.com`
- `insightsentry.p.rapidapi.com`

If `coin_alert_rapidapi` is not set, RapidAPI sections will show `N/A` (secure default, no hardcoded fallback).

## 2) Make runner executable

```bash
chmod +x macos/run_bulletin.sh
```

## 3) Install launch agent

1. Open `macos/com.coinalert.bulletin.plist`
2. Replace `__PROJECT_DIR__` with your absolute project path.
3. Copy file to:

```bash
cp macos/com.coinalert.bulletin.plist ~/Library/LaunchAgents/com.coinalert.bulletin.plist
```

## 4) Load and start

```bash
launchctl unload ~/Library/LaunchAgents/com.coinalert.bulletin.plist 2>/dev/null || true
launchctl load ~/Library/LaunchAgents/com.coinalert.bulletin.plist
```

## 5) Manual run (test)

```bash
launchctl kickstart -k gui/$(id -u)/com.coinalert.bulletin
```

## 6) Check logs and output

- Runtime log: `~/Library/Logs/coin_alert.log`
- launchd stdout: `/tmp/com.coinalert.bulletin.out.log`
- launchd stderr: `/tmp/com.coinalert.bulletin.err.log`
- Last bulletin JSON:
  `~/Library/Application Support/coin_alert/latest_bulletin.json`

## 7) Rotate keys (recommended)

After verification, rotate the current Binance key pair and re-save with step 1.
