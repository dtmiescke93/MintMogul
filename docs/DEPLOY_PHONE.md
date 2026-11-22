# Deploy MintMogul to Fly.io from a phone

No terminal needed: GitHub builds and deploys it to Fly when you press a button.

1. **Fly account**: sign up at fly.io (it asks for a card; small apps may fit in any monthly credit Fly offers).
2. **Fly token**: Fly dashboard → Account → **Access Tokens** → Create token. Copy it.
3. **GitHub secrets**: on github.com (mobile browser works), open the mintmogul repo → **Settings → Secrets and
   variables → Actions → New repository secret**, and add:
   - `FLY_API_TOKEN`: the Fly token
   - `MINTMOGUL_PAY_TO_EVM`: your public receiving address (0x...)
   - `MINTMOGUL_OWNER_TOKEN`: a long password you choose (your dashboard login)
4. **Deploy**: repo → **Actions → deploy-fly → Run workflow**. Keep `mainnet` off for the first run (test network).
5. When the run is green, open `https://<app-name>.fly.dev/health`.

Real payments later: add `CDP_API_KEY_ID` and `CDP_API_KEY_SECRET` (portal.cdp.coinbase.com) as repository
secrets, then run the workflow again with `mainnet` on. Secrets are copied into Fly's secret store; they are
never written to the repository or printed in logs.
