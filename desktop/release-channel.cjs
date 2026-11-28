const { repository, installers } = require("./release-channel.json");

const releasePage = `https://github.com/${repository}/releases`;
const latestReleaseApi = `https://api.github.com/repos/${repository}/releases/latest`;

function isStableTag(tag) {
  return typeof tag === "string" && /^v(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}$/.test(tag);
}

function compareStableTags(left, right) {
  const leftParts = left.slice(1).split(".").map(BigInt);
  const rightParts = right.slice(1).split(".").map(BigInt);
  for (let i = 0; i < leftParts.length; i++) {
    if (leftParts[i] !== rightParts[i]) return leftParts[i] > rightParts[i] ? 1 : -1;
  }
  return 0;
}

/** @param {string} tag @param {string} installer */
function installerUrl(tag, installer) {
  return `${releasePage}/download/${tag}/${installer}`;
}

async function fetchLatestDesktopRelease() {
  const response = await fetch(latestReleaseApi, {
    signal: AbortSignal.timeout(5000),
    cache: "no-store",
    headers: { Accept: "application/vnd.github+json" },
    credentials: "omit",
    redirect: "error",
  });
  if (response.status === 404) return null;
  if (!response.ok) throw Error(`Could not check the latest release (${response.status})`);

  const release = await response.json();
  const tag = release?.tag_name;
  if (!isStableTag(tag) || release.draft !== false || release.prerelease !== false || !Array.isArray(release.assets)) {
    throw Error("Invalid stable release");
  }
  for (const name of Object.values(installers)) {
    if (!release.assets.some((asset) => asset?.name === name && asset.state === "uploaded" &&
          asset.size > 0 && asset.browser_download_url === installerUrl(tag, name))) {
      throw Error(`Release is missing the ${name} installer`);
    }
  }
  return /** @type {string} */ (tag);
}

async function checkDesktopUpdate(currentTag, installer) {
  const tag = await fetchLatestDesktopRelease();
  if (!tag || compareStableTags(tag, currentTag) <= 0) return null;
  return { version: tag.slice(1), url: installerUrl(tag, installer) };
}

module.exports = {
  repository,
  installers,
  releasePage,
  isStableTag,
  compareStableTags,
  fetchLatestDesktopRelease,
  checkDesktopUpdate,
};
