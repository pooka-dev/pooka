const assert = require("node:assert/strict");
const { test } = require("node:test");
const {
  checkDesktopUpdate,
  fetchLatestDesktopRelease,
  installers,
  releasePage,
} = require("./release-channel.cjs");

function release(tag) {
  return {
    tag_name: tag,
    draft: false,
    prerelease: false,
    assets: Object.values(installers).map((name) => ({
      name,
      state: "uploaded",
      size: 42,
      browser_download_url: `${releasePage}/download/${tag}/${name}`,
    })),
  };
}

test("offers the correct installer from the confirmed newer stable version", async ({ mock }) => {
  mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "https://api.github.com/repos/pooka-dev/pooka-downloads/releases/latest");
    assert.equal(options.credentials, "omit");
    assert.equal(options.redirect, "error");
    assert.equal(options.headers.Authorization, undefined);
    return Response.json(release("v0.10.0"));
  });
  for (const installer of Object.values(installers)) {
    assert.deepEqual(await checkDesktopUpdate("v0.9.9", installer), {
      version: "0.10.0",
      url: `${releasePage}/download/v0.10.0/${installer}`,
    });
    assert.equal(await checkDesktopUpdate("v0.10.0", installer), null);
    assert.equal(await checkDesktopUpdate("v1.0.0", installer), null);
  }
});

test("ignores an empty channel and rejects draft, incomplete, and unexpected downloads", async ({ mock }) => {
  let response = new Response(null, { status: 404 });
  mock.method(globalThis, "fetch", async () => response);
  assert.equal(await fetchLatestDesktopRelease(), null);
  response = new Response(null, { status: 503 });
  await assert.rejects(fetchLatestDesktopRelease, /503/);
  response = Response.json({ ...release("v1.0.0"), draft: true });
  await assert.rejects(fetchLatestDesktopRelease, /Invalid stable release/);
  response = Response.json(release("v1.0.0-canary.1"));
  await assert.rejects(fetchLatestDesktopRelease, /Invalid stable release/);
  const incomplete = release("v1.0.0");
  incomplete.assets.pop();
  response = Response.json(incomplete);
  await assert.rejects(fetchLatestDesktopRelease, /missing the pooka-windows-x64.exe/);
  const unexpected = release("v1.0.0");
  unexpected.assets[0].browser_download_url = "https://example.invalid/pooka-macos-arm64.dmg";
  response = Response.json(unexpected);
  await assert.rejects(fetchLatestDesktopRelease, /missing the pooka-macos-arm64.dmg/);
});
