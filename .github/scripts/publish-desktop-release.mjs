import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import channel from '../../desktop/release-channel.cjs';

const { compareStableTags, installers, isStableTag, repository } = channel;

function runGh(...args) {
  return execFileSync('gh', args, { encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 });
}

async function prepareAssets(tag, candidate, checksums, destination) {
  const lines = (await readFile(checksums, 'utf8')).trimEnd().split('\n');
  await mkdir(destination, { recursive: true });
  const expected = new Map();
  const sums = [];
  for (const installer of Object.values(installers)) {
    const source = installer.replace('pooka-', `pooka-${tag.slice(1)}-`);
    const line = lines.find((entry) => entry.slice(66) === source);
    const digest = line?.match(/^([a-f0-9]{64})  /)?.[1];
    if (!digest) throw Error(`Missing verified checksum for ${source}`);
    await rename(join(candidate, source), join(destination, installer));
    expected.set(installer, `sha256:${digest}`);
    sums.push(`${digest}  ${installer}`);
  }
  await writeFile(join(destination, 'SHA256SUMS'), `${sums.join('\n')}\n`);
  await rename(join(candidate, 'THIRD_PARTY_NOTICES.md'), join(destination, 'THIRD_PARTY_NOTICES.md'));
  for (const name of ['SHA256SUMS', 'THIRD_PARTY_NOTICES.md']) {
    const content = await readFile(join(destination, name));
    expected.set(name, `sha256:${createHash('sha256').update(content).digest('hex')}`);
  }
  return expected;
}

function missingAssets(release, expected) {
  if (release.isPrerelease !== false) throw Error('Expected a stable release in the download repository');
  const missing = new Set(expected.keys());
  for (const asset of release.assets) {
    if (asset.state !== 'uploaded' || !missing.has(asset.name) || asset.digest !== expected.get(asset.name)) {
      throw Error(`Unexpected or mismatched public asset: ${asset.name}`);
    }
    missing.delete(asset.name);
  }
  return [...missing];
}

export async function publishDesktopRelease(tag, candidate, checksums, destination, gh = runGh) {
  if (!isStableTag(tag) || !candidate || !checksums || !destination) {
    throw Error('Expected a stable tag, the verified assets and checksums, and a staging directory');
  }
  const expected = await prepareAssets(tag, candidate, checksums, destination);
  const releases = JSON.parse(gh('api', '--paginate', '--slurp', `repos/${repository}/releases?per_page=100`)).flat();
  const readRelease = () => JSON.parse(gh('release', 'view', tag, '--repo', repository, '--json', 'isDraft,isPrerelease,assets'));

  if (!releases.some((release) => release.tag_name === tag)) {
    gh('release', 'create', tag, '--repo', repository, '--draft', '--title', `pooka ${tag.slice(1)}`,
      '--notes', 'Stable installers for macOS (Apple Silicon) and Windows (x64). Installer checksums are listed in SHA256SUMS.');
  }
  const release = readRelease();
  const missing = missingAssets(release, expected);
  if (!release.isDraft) {
    if (missing.length > 0) throw Error(`The published release is missing ${missing.join(', ')}`);
    return;
  }
  if (missing.length > 0) {
    gh('release', 'upload', tag, '--repo', repository, ...missing.map((name) => join(destination, name)));
  }
  if (missingAssets(readRelease(), expected).length > 0) throw Error('Public release uploads are incomplete');

  const newerPublished = releases.some((item) => !item.draft && !item.prerelease &&
    isStableTag(item.tag_name) && compareStableTags(item.tag_name, tag) > 0);
  gh('release', 'edit', tag, '--repo', repository, '--draft=false', `--latest=${!newerPublished}`);
}

if (import.meta.main) {
  await publishDesktopRelease(...process.argv.slice(2));
}
