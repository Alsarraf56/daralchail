// T52/T53: WCAG 2.1 AA scan (axe-core) + screenshots of key storefront and admin pages, AR and EN, desktop and mobile.
// Usage: (cd tools/a11y && npm ci) && node tools/a11y/axe_scan.js http://127.0.0.1:8010 docs/evidence/screenshots
const { chromium, devices } = require("playwright");
const fs = require("fs");
const path = require("path");
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const base = process.argv[2] || "http://127.0.0.1:8010";
const shots = process.argv[3] || "";

// Keyboard-only journey (T53): reach and use "add to cart", open checkout, submit with Enter, focus lands on the error summary.
async function keyboardJourney(page, prod) {
  const out = [];
  const tabTo = async (pred, max = 80) => {
    for (let i = 0; i < max; i++) {
      await page.keyboard.press("Tab");
      if (await page.evaluate(pred)) return true;
    }
    return false;
  };
  await page.goto(base + `/en/p/${prod}/`);
  const skip = await tabTo(() => document.activeElement && document.activeElement.classList.contains("skip"), 3);
  out.push(["skip link is the first focusable element", skip]);
  const visibleFocus = await page.evaluate(() => getComputedStyle(document.activeElement).outlineStyle !== "none" || getComputedStyle(document.activeElement).boxShadow !== "none");
  out.push(["focus indicator visible", visibleFocus]);
  const add = await tabTo(() => document.activeElement && document.activeElement.matches("form.unit-form button[type=submit]"));
  out.push(["add-to-cart reachable by Tab", add]);
  if (add) await Promise.all([page.waitForNavigation(), page.keyboard.press("Enter")]);
  await page.goto(base + "/en/checkout/");
  const submit = await tabTo(() => document.activeElement && document.activeElement.matches("form.checkout button[type=submit]"), 120);
  out.push(["checkout submit reachable by Tab", submit]);
  if (submit) await Promise.all([page.waitForNavigation(), page.keyboard.press("Enter")]);
  out.push(["after invalid submit, focus moves to error summary", await page.evaluate(() => document.activeElement && document.activeElement.id === "errs")]);
  out.push(["invalid fields expose aria-invalid + described-by", await page.evaluate(() => !!document.querySelector('[aria-invalid="true"][aria-describedby]'))]);
  return out;
}

async function scan(page, name, url, shoot, results) {
  const resp = await page.goto(base + url, { waitUntil: "networkidle" });
  const errors = [];
  await page.addScriptTag({ content: AXE });
  const r = await page.evaluate(async () => axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1 || window.innerWidth > screen.width + 1);
  results.push({ name, url, status: resp.status(), violations: r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length,
    sample: v.nodes[0] && v.nodes[0].target.join(" ") })), passes: r.passes.length, overflow });
  if (shoot && shots) await page.screenshot({ path: path.join(shots, name + ".png"), fullPage: false });
}

(async () => {
  const browser = await chromium.launch();
  const results = [];
  const consoleErrors = [];
  const keyboard = [];
  for (const [vp, opts] of [["desktop", { viewport: { width: 1366, height: 900 }, deviceScaleFactor: 1 }], ["mobile", devices["Pixel 7"]]]) {
    const ctx = await browser.newContext({ ...opts, bypassCSP: true });  // the site CSP blocks injected scripts (as it should); test-only bypass
    const page = await ctx.newPage();
    page.on("console", m => { if (m.type() === "error" && !page.url().includes("no-such-page")) consoleErrors.push(`${vp} ${page.url()}: ${m.text()}`); });
    await page.goto(base + "/sitemap.xml");
    const sm = await page.content();
    const prods = [...new Set([...sm.matchAll(/\/ar\/p\/([^/<]+)\//g)].map(m => m[1]))];
    let prod = prods[0];
    for (const p of prods) {  // first product that can be added to the cart
      await page.goto(base + `/ar/p/${p}/`);
      if (await page.locator("form.unit-form button[type=submit]:not([disabled])").count()) { prod = p; break; }
    }
    const cat = (sm.match(/\/ar\/c\/([^/<]+)\//) || [])[1];
    for (const lang of ["ar", "en"]) {
      const pages = [["home", `/${lang}/`], ["category", `/${lang}/c/${cat}/`], ["product", `/${lang}/p/${prod}/`],
        ["search", `/${lang}/search/?q=${lang === "ar" ? "منظف" : "soap"}`], ["login", `/${lang}/account/login/`],
        ["register", `/${lang}/account/register/`], ["notfound", `/${lang}/no-such-page/`]];
      for (const [n, u] of pages) await scan(page, `${vp}-${lang}-${n}`, u, true, results);
      // cart + checkout with one item, then an invalid checkout submit to check the error state
      await page.goto(base + `/${lang}/p/${prod}/`);
      await Promise.all([page.waitForNavigation(), page.click("form.unit-form button[type=submit]")]);
      await scan(page, `${vp}-${lang}-cart`, `/${lang}/cart/`, true, results);
      await scan(page, `${vp}-${lang}-checkout`, `/${lang}/checkout/`, true, results);
      await Promise.all([page.waitForNavigation(), page.click("form.checkout button[type=submit]")]);
      await page.addScriptTag({ content: AXE });
      const r = await page.evaluate(async () => axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } }));
      results.push({ name: `${vp}-${lang}-checkout-errors`, url: "POST checkout (empty)", status: 200,
        violations: r.violations.map(v => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes[0] && v.nodes[0].target.join(" ") })), passes: r.passes.length,
        overflow: await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1 || window.innerWidth > screen.width + 1) });
      if (shots) await page.screenshot({ path: path.join(shots, `${vp}-${lang}-checkout-errors.png`) });
    }
    await scan(page, `${vp}-admin-login`, "/admin-panel/login/", true, results);
    if (vp === "desktop") keyboard.push(...await keyboardJourney(page, prod));
    await ctx.close();
  }
  await browser.close();
  let total = 0;
  for (const r of results) {
    total += r.violations.length;
    console.log(`${r.violations.length ? "FAIL" : "ok  "} ${r.name.padEnd(30)} http=${r.status} rules_passed=${r.passes} overflow=${r.overflow}` +
      r.violations.map(v => `\n       - ${v.id} [${v.impact}] x${v.nodes} e.g. ${v.sample}`).join(""));
  }
  keyboard.forEach(([k, ok]) => console.log(`${ok ? "ok  " : "FAIL"} keyboard: ${k}`));
  const kbFail = keyboard.filter(([, ok]) => !ok).length;
  console.log(`pages=${results.length} violations=${total} overflow_pages=${results.filter(r => r.overflow).length} console_errors=${consoleErrors.length}`);
  consoleErrors.slice(0, 10).forEach(e => console.log("console:", e));
  process.exit(total || consoleErrors.length || kbFail ? 1 : 0);
})();
