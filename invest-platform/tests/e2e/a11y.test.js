// End-to-end accessibility and smoke test.
// Starts nothing itself: expects the app at BASE (default http://127.0.0.1:8765) in demo mode.
// Run: scripts/e2e.sh   (starts the server, runs this, stops it)
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const BASE = process.env.BASE || "http://127.0.0.1:8765";
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const SHOTS = process.env.SHOTS;
const failures = [];
const check = (ok, msg) => { if (!ok) failures.push(msg); console.log(`${ok ? "PASS" : "FAIL"} ${msg}`); };

async function axe(page, label) {
  await page.addScriptTag({ content: AXE });
  const res = await page.evaluate(async () => (await window.axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] } })).violations
    .map((v) => `${v.id} (${v.impact}): ${v.nodes.length} node(s), e.g. ${v.nodes[0].target.join(" ")}`));
  check(res.length === 0, `axe WCAG 2.2 AA on ${label}${res.length ? "\n    " + res.join("\n    ") : ""}`);
}

(async () => {
  const browser = await chromium.launch();
  for (const theme of ["dark", "light"]) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, colorScheme: theme, bypassCSP: true });
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });

    // Seed data through the API so pages have content.
    await page.request.post(`${BASE}/api/portfolio/import`, { multipart: { file: { name: "p.csv", mimeType: "text/csv", buffer: Buffer.from("ticker,shares,cost_basis\nAAPL,10,150\nMSFT,4,300\nVTI,20,200\n") } } });
    await page.request.post(`${BASE}/api/journal`, { data: { ticker: "AAPL", rating: "Buy", thesis: "Test thesis", decided_on: "2025-05-01", horizon_days: 60 } });

    const pages = [["dashboard", "Dashboard"], ["research?t=AAPL", "AAPL: research brief"], ["portfolio", "Holdings by value"], ["backtest", "Backtest"],
      ["paper", "Account"], ["journal", "Scorecard"], ["reports", "Reports"], ["macro", "Macro"], ["settings", "AI spending limits"]];
    await page.goto(`${BASE}/#/settings`); // first load; the loop then navigates in-app like a user
    await page.waitForSelector("main h1");
    for (const [hash, expect] of pages) {
      await page.evaluate((h) => { location.hash = `#/${h}`; }, hash);
      await page.waitForFunction((t) => document.querySelector("main").innerText.includes(t), expect, { timeout: 15000 }).catch(() => {});
      check((await page.locator("main").innerText()).includes(expect), `[${theme}] #/${hash} renders "${expect}"`);
      check(await page.evaluate(() => ["H1", "H2"].includes(document.activeElement && document.activeElement.tagName)), `[${theme}] #/${hash} moves focus to the page (or results) heading`);
      await axe(page, `[${theme}] #/${hash}`);
      if (SHOTS && theme === "dark") await page.screenshot({ path: path.join(SHOTS, `${hash.split("?")[0]}.png`), fullPage: true });
    }

    // Backtest through the keyboard only.
    await page.goto(`${BASE}/#/backtest`);
    await page.locator("#bt-t").fill("QQQ");
    await page.locator("#bt-sp").fill("2025-01-02");
    await page.locator("#bt-sl").focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector("#bt-out h2", { timeout: 15000 });
    const bt = await page.locator("#bt-out").innerText();
    check(bt.includes("DEMO DATA") && bt.includes("After the split"), `[${theme}] backtest submits from the keyboard and shows warnings and out-of-sample results`);
    check(await page.locator("#bt-out figure svg[role=img] title").count() === 1 && await page.locator("#bt-out details table").count() >= 1,
      `[${theme}] backtest chart has an accessible name and a data-table alternative`);
    await axe(page, `[${theme}] backtest results`);
    if (SHOTS && theme === "dark") await page.screenshot({ path: path.join(SHOTS, "backtest-results.png"), fullPage: true });

    // Paper order through the form.
    await page.goto(`${BASE}/#/paper`);
    await page.locator("#po-t").fill("AAPL");
    await page.locator("#po-q").fill("2");
    await page.locator("#po button.primary").click();
    await page.waitForFunction(() => document.querySelector("#po-msg").innerText.includes("Filled"), null, { timeout: 10000 }).catch(() => {});
    check((await page.locator("#po-msg").innerText()).includes("Filled"), `[${theme}] paper order fills and is announced in a status region`);

    // Skip link is the first tab stop and lands on main.
    const fresh = await ctx.newPage();
    await fresh.goto(`${BASE}/#/dashboard`);
    await fresh.waitForSelector("main h1");
    await fresh.keyboard.press("Tab");
    check(await fresh.evaluate(() => document.activeElement.classList.contains("skip")), `[${theme}] first Tab on a fresh load reaches the skip link`);
    await fresh.keyboard.press("Enter");
    check(await fresh.evaluate(() => document.activeElement.id === "main"), `[${theme}] skip link moves focus to main`);
    await fresh.close();

    // Text size control scales the root font.
    const before = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
    await page.locator("#text-larger").click(); await page.locator("#text-larger").click();
    const after = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
    check(after > before * 1.15, `[${theme}] A+ enlarges text (${before}px -> ${after}px)`);
    await page.evaluate(() => localStorage.clear());

    // Verdana is the default font family.
    check((await page.evaluate(() => getComputedStyle(document.body).fontFamily)).toLowerCase().includes("verdana"), `[${theme}] Verdana is the default font`);
    check(errors.length === 0, `[${theme}] no console or page errors${errors.length ? ": " + errors.join(" | ") : ""}`);
    await ctx.close();
  }

  // Phone width: no horizontal scroll.
  const phone = await browser.newContext({ viewport: { width: 375, height: 800 } });
  const pp = await phone.newPage();
  for (const hash of ["dashboard", "research?t=MSFT", "portfolio"]) {
    await pp.goto(`${BASE}/#/${hash}`);
    await pp.waitForTimeout(1200);
    const over = await pp.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(over <= 1, `[phone] #/${hash} has no horizontal page scroll (overflow ${over}px)`);
    if (SHOTS) await pp.screenshot({ path: path.join(SHOTS, `phone-${hash.split("?")[0]}.png`), fullPage: false });
  }
  await browser.close();
  console.log(failures.length ? `\n${failures.length} FAILED` : "\nALL PASSED");
  process.exit(failures.length ? 1 : 0);
})();
