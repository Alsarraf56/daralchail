// Renders the PWA / home-screen icons from static/img/logo-mark.svg (run again after the logo changes):
//   node tools/pwa/gen_icons.js
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const root = path.resolve(__dirname, "../..");
const svg = fs.readFileSync(path.join(root, "static/img/logo-mark.svg"), "utf8");
const out = path.join(root, "static/pwa");
const jobs = [
  ["icon-192.png", 192, 0, false], ["icon-512.png", 512, 0, false],
  ["maskable-512.png", 512, 0.2, true], ["apple-touch-icon.png", 180, 0.12, true], ["favicon-32.png", 32, 0, false],
];
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  for (const [name, size, pad, bg] of jobs) {
    await p.setViewportSize({ width: size, height: size });
    const inner = Math.round(size * (1 - 2 * pad));
    await p.setContent(`<html><body style="margin:0;width:${size}px;height:${size}px;display:grid;place-items:center;background:${bg ? "#0B0F14" : "transparent"}">
      <div style="width:${inner}px;height:${inner}px">${svg.replace("<svg ", `<svg width="${inner}" height="${inner}" `)}</div></body></html>`);
    await p.screenshot({ path: path.join(out, name), omitBackground: !bg });
    console.log("wrote", name);
  }
  await b.close();
})();
