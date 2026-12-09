# Cron & Time

- `{"op": "next", "cron": "0 9 * * mon-fri", "tz": "America/New_York", "n": 3, "after"?: ISO}` returns next runs.
- `{"op": "convert", "time": "2026-11-20T12:00:00Z", "to": "Asia/Tokyo"}` converts time zones.
- `{"op": "duration", "duration": "PT1H30M"}` returns seconds.

## Use it

As a pay-per-call API: `POST /api/cron-time` (x402, USDC; send `X-Agent-Id` for free daily trial calls; an empty request runs the documented example). Also available over MCP as the `cron_time` tool.

As a zero-dependency Python library (`import cron_time`):

```pythonfrom cron_time import next_runs
print(next_runs('*/15 9-17 * * mon-fri', 'Europe/London', 3))
print('OK')
```

## Known limitations
- Standard 5-field cron only.
- Durations: weeks, days, hours, minutes, seconds.
