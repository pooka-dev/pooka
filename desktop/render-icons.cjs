// Render the app and tray PNGs from the brand SVGs in icons/ (copied from pooka-landing).
// Run after changing an SVG: node render-icons.cjs
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require(require.resolve("playwright", { paths: [path.join(__dirname, "../frontend")] }));

const outputs = [
  ["icons/icon.svg", "icons/icon.png", 1024],
  ["icons/icon.svg", "tray.png", 16],
  ["icons/icon.svg", "tray@1.5x.png", 24],
  ["icons/icon.svg", "tray@2x.png", 32],
  ["icons/tray-template.svg", "trayTemplate.png", 16],
  ["icons/tray-template.svg", "trayTemplate@2x.png", 32],
];

async function main() {
  const browser = await chromium.launch();
  try {
    // The color SVG switches its visor color on prefers-color-scheme; app and tray files use the light variant.
    const page = await browser.newPage({ colorScheme: "light", deviceScaleFactor: 1 });
    for (const [source, target, size] of outputs) {
      const svg = fs.readFileSync(path.join(__dirname, source)).toString("base64");
      await page.setViewportSize({ width: size, height: size });
      await page.setContent(
        `<style>html,body{margin:0;background:transparent}img{display:block}</style>` +
          `<img width="${size}" height="${size}" alt="" src="data:image/svg+xml;base64,${svg}">`,
      );
      await page.locator("img").evaluate((image) => image.decode());
      await page.screenshot({
        path: path.join(__dirname, target),
        omitBackground: true,
        clip: { x: 0, y: 0, width: size, height: size },
      });
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
