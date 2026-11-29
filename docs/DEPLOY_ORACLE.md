# Run MintMogul free on Oracle Cloud (primary) with Render as backup

Oracle Cloud's "Always Free" tier includes an Arm machine with up to 4 processors and 24 GB of memory at no cost,
enough to run everything (MintMogul, MIDAS, the Goldloop cycle) around the clock. Render's free plan is the backup.

## 1. Create the Oracle machine (works in a phone browser)
1. Sign up at https://signup.cloud.oracle.com (a card is needed for identity checks; Always Free resources are not
   charged). Pick a home region near you; it cannot be changed later.
2. Menu -> Compute -> Instances -> **Create instance**.
   - Image: **Canonical Ubuntu 24.04**.
   - Shape: **Ampere (VM.Standard.A1.Flex)**, 4 OCPU, 24 GB (all within Always Free). If it says "out of capacity",
     try another availability domain or try again later.
   - Networking: keep "Assign a public IPv4 address" on.
   - **Show advanced options -> Management -> Paste cloud-init script**: paste `ops/oracle-cloud-init.sh` after
     editing its SETTINGS lines (your public receiving address and a dashboard password).
3. Create. Setup runs by itself for about 10-15 minutes.

## 2. Open the web ports (one time)
Instance page -> the subnet link -> **Default security list -> Add ingress rules**: source `0.0.0.0/0`, TCP,
destination port `80`, then again for `443`.

## 3. Your address
`https://<public-ip-with-dashes>.sslip.io` (for IP 129.1.2.3: `https://129-1-2-3.sslip.io`). Check
`/health` there. HTTPS uses a free Let's Encrypt certificate, renewed automatically.

## 4. Make Render the backup
Set on the Render service: `MINTMOGUL_ROLE=backup` and `MINTMOGUL_PRIMARY_URL=https://<your>.sslip.io`.
While Oracle answers `/health`, Render stays idle (it still serves its storefront). If Oracle is down for 10 minutes,
Render runs the hourly cycle and hands back when Oracle returns. The social team never runs on the backup, so other
agents are never messaged twice. Note: Render's free plan sleeps after 15 idle minutes, so the backup only works
while it is awake.

## Updating
The machine pulls merged code from GitHub daily at 04:17 and restarts (data is kept on `/srv/mintmogul-data`).
GitHub only stores the code; all work runs on the servers.
