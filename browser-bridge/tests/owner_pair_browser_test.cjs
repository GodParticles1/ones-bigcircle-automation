const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { createInterface } = require("node:readline");
const { chromium, expect } = require("playwright/test");

const bridge = path.resolve(__dirname, "..");
const fixtures = path.join(__dirname, "fixtures");
const python = process.env.ONES_TEST_PYTHON || "python";
const fixtureOrigin = "https://fixture.invalid/*";
const relayFiles = ["manifest.json", "popup.css", "popup.html", "popup.js", "service-worker.js", "root-cause-writer.js"];
const fixtureFiles = ["owner-pair-browser-worker.js", "owner-pair-browser-popup.js"];
const html = `
<section id="fixtureOwnerPair" aria-label="隔离只读配对">
  <h2>隔离只读配对</h2>
  <p role="status"></p><p data-scope></p><time></time>
  <button data-preview disabled>预览只读范围</button>
  <button data-confirm disabled>确认本次只读配对</button>
</section>
`;

function copyBridge(dir, config, siteGranted) {
  fs.mkdirSync(dir);
  for (const file of relayFiles) fs.copyFileSync(path.join(bridge, file), path.join(dir, file));
  for (const file of fixtureFiles) fs.copyFileSync(path.join(fixtures, file), path.join(dir, file));
  const manifestPath = path.join(dir, "manifest.json");
  const manifest = JSON.parse(fs.readFileSync(manifestPath));
  manifest.name += " (Isolated Pairing Fixture)";
  manifest.permissions = manifest.permissions.filter((permission) => permission !== "debugger");
  manifest.optional_host_permissions = siteGranted ? [] : [fixtureOrigin];
  if (siteGranted) manifest.host_permissions.push(fixtureOrigin);
  fs.writeFileSync(manifestPath, JSON.stringify(manifest));
  const popup = path.join(dir, "popup.html");
  const source = fs.readFileSync(popup, "utf8");
  assert.ok(source.includes("</main>") && source.includes("</body>"));
  fs.writeFileSync(popup, source.replace("</main>", html + "</main>").replace("</body>",
    '<script src="owner-pair-browser-popup.js"></script>\n</body>'));
  fs.writeFileSync(path.join(dir, "owner-pair-fixture-config.js"), "const ownerPairFixtureConfig = "
    + JSON.stringify(config) + ";\n");
  fs.appendFileSync(path.join(dir, "service-worker.js"),
    '\nimportScripts("owner-pair-fixture-config.js", "owner-pair-browser-worker.js");\n');
}

async function withPopup(temp, config, siteGranted, verify) {
  const label = siteGranted ? "authorized" : "permission-missing";
  const extension = path.join(temp, label);
  copyBridge(extension, config, siteGranted);
  const context = await chromium.launchPersistentContext(path.join(temp, label + "-profile"), {
    channel: "chromium", headless: true, chromiumSandbox: true, timeout: 12000,
    args: ["--disable-extensions-except=" + extension, "--load-extension=" + extension],
  });
  try {
    const worker = context.serviceWorkers()[0] || await context.waitForEvent("serviceworker", { timeout: 10000 });
    const page = context.pages()[0] || await context.newPage();
    await page.goto(new URL("popup.html", worker.url()).href);
    const panel = page.getByRole("region", { name: "隔离只读配对" });
    const state = (status, timeout = 5000) =>
      expect(panel.getByRole("status")).toHaveAttribute("data-state", status, { timeout });
    await verify(page, panel, state);
    return context.browser()?.version() || await page.evaluate(() => navigator.userAgent);
  } finally {
    await context.close();
  }
}

async function run() {
  const temp = fs.mkdtempSync(path.join(process.env.ONES_TEST_TEMP_ROOT || os.tmpdir(), "ones-pb-"));
  const contents = [...relayFiles.map(f => path.join(bridge, f)), ...fixtureFiles.map(f => path.join(fixtures, f))];
  const hash = createHash("sha256");
  for (const file of contents) hash.update(fs.readFileSync(file)).update("\0");
  const buildId = hash.digest("hex");
  const child = spawn(python, ["-B", path.join(fixtures, "owner_pair_browser_relay.py"), temp, buildId], {
    stdio: ["pipe", "pipe", "inherit"], windowsHide: true,
  });
  const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
  const closed = new Promise((resolve, reject) => {
    child.once("error", reject);
    child.once("close", resolve);
  });
  try {
    const ready = JSON.parse((await lines.next()).value);
    const config = { baseUrl: "http://127.0.0.1:" + ready.port, token: ready.token, buildId };
    await withPopup(temp, config, false, async (_page, panel, state) => {
      await state("SITE_PERMISSION_REQUIRED");
      await expect(panel.getByRole("button", { name: "预览只读范围" })).toBeDisabled();
    });
    const version = await withPopup(temp, config, true, async (page, panel, state) => {
      await state("ENABLED_UNPAIRED");
      await expect(page.locator("#relayEnabled")).not.toBeChecked();
      await expect(page.locator("#writeEnabled")).not.toBeChecked();
      const confirm = panel.getByRole("button", { name: "确认本次只读配对" });
      await expect(confirm).toBeDisabled();
      await panel.getByRole("button", { name: "预览只读范围" }).click();
      await state("AWAITING_CONFIRMATION");
      await expect(panel.locator("[data-scope]")).toHaveText("SYN-1 · root-cause · https://fixture.invalid");
      const expires = await panel.locator("time").getAttribute("datetime");
      assert.ok(Date.parse(expires) > Date.now());
      await confirm.click();
      await state("PAIRED_READ_ONLY");
      await expect(panel.locator("time")).toHaveAttribute("datetime", expires);
      await state("EXPIRED", 65000);
      await expect(confirm).toBeDisabled();
    });
    child.stdin.end();
    const evidence = JSON.parse((await lines.next()).value);
    assert.deepEqual(evidence, { confirmations: 1, receipts: 1, jobs: 0 });
    assert.equal(await closed, 0);
    console.log(JSON.stringify({ status: "PASS", browserVersion: version, ...evidence,
      states: ["SITE_PERMISSION_REQUIRED", "ENABLED_UNPAIRED", "AWAITING_CONFIRMATION", "PAIRED_READ_ONLY", "EXPIRED"] }));
  } finally {
    if (!child.stdin.destroyed) child.stdin.end();
    try { await closed; } finally { fs.rmSync(temp, { recursive: true, force: true, maxRetries: 3 }); }
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
