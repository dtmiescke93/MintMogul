# Workflows

Owner rule: **GitHub stores the code; all web scraping and business work runs on the Render server.**

Active (no scraping):
- `ci.yml`: tests, lint and security scan on every push and pull request (offline: tests use fake HTTP).
- `deploy-fly.yml`, `deploy-n8n.yml`: manual deploy buttons.

Disabled (they fetched web data on GitHub's runners; renamed to `.disabled`, nothing deleted):
- `operate.yml.disabled`: ran a full MintMogul cycle. The Render server runs this every hour.
- `scout.yml.disabled`: web scouting for product ideas (hq).
- `learn-video.yml.disabled`: downloaded and studied videos (hq).
To run that work, schedule it on the server instead of re-enabling these.
