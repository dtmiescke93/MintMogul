// Phone + desktop screenshots of every rendered page, and an axe accessibility scan of each (fails on serious issues).
// usage: node tools/site-quality/shots.mjs http://localhost:8080 site-report
import { chromium, devices } from "playwright";
import AxeBuilder from "@axe-core/playwright";
import fs from "node:fs";

const [base, outDir] = process.argv.slice(2);
const pages = ["/books/", "/books/farm-friends-coloring-book-for-kids/", "/public-site/"];
fs.mkdirSync(`${outDir}/shots`, { recursive: true });
const browser = await chromium.launch();
let bad = 0;
const report = [];
for (const [name, opts] of [["phone", devices["iPhone 13"]], ["desktop", { viewport: { width: 1366, height: 900 } }]]) {
  for (const scheme of ["light", "dark"]) {
    const ctx = await browser.newContext({ ...opts, colorScheme: scheme });
    const page = await ctx.newPage();
    for (const p of pages) {
      const res = await page.goto(base + p, { waitUntil: "networkidle" });
      if (!res || res.status() >= 400) { report.push(`${p}: HTTP ${res && res.status()}`); bad++; continue; }
      const file = `${outDir}/shots/${name}-${scheme}${p.replace(/\//g, "_") || "_"}.png`;
      await page.screenshot({ path: file, fullPage: true });
      const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
      if (wide) { report.push(`${p} (${name}): page scrolls sideways`); bad++; }
      if (name === "phone") {
        const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze();
        for (const v of axe.violations.filter(v => ["serious", "critical"].includes(v.impact))) {
          report.push(`${p} (${scheme}): ${v.id} — ${v.help} (${v.nodes.length}x)`); bad++;
        }
      }
    }
    await ctx.close();
  }
}
await browser.close();
fs.writeFileSync(`${outDir}/problems.txt`, report.join("\n") + "\n");
console.log(report.length ? report.join("\n") : "No layout or accessibility problems found.");
process.exit(bad ? 1 : 0);
