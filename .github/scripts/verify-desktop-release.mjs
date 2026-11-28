import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { execFileSync } from 'node:child_process';

const [tag, directory, platform, runtimeManifest] = process.argv.slice(2);
if (!/^v\d+\.\d+\.\d+$/.test(tag ?? '') || !directory) {
  throw Error('Expected a stable tag and a directory of release assets');
}
const version = tag.slice(1);
const sha = execFileSync('git', ['rev-parse', tag + '^{commit}'], { encoding: 'utf8' }).trim();
const pkg = (await readFile('desktop/package.json', 'utf8'));
if (JSON.parse(pkg).version !== version || execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim() !== sha) {
  throw Error('The desktop package must be checked out at its matching release tag');
}

const files = new Set(await readdir(directory));
const targets = {
  macos: `pooka-${version}-macos-arm64.dmg`,
  windows: `pooka-${version}-windows-x64.exe`,
};
if (platform && !Object.hasOwn(targets, platform)) throw Error('Unknown installer platform');
for (const file of files) {
  if (/\.(dmg|exe)$/i.test(file) && !Object.values(targets).includes(file)) {
    throw Error('Unexpected installer: ' + file);
  }
}
const veilkit = JSON.parse(await readFile('desktop/veilkit-lock.json', 'utf8')).version;
if (runtimeManifest) {
  const bundle = JSON.parse(await readFile(runtimeManifest, 'utf8'));
  if (bundle.app_version !== version || bundle.source_commit !== sha || bundle.veilkit_version !== veilkit) {
    throw Error('Installed runtime does not match the tagged build');
  }
}

for (const [name, installer] of Object.entries(targets)) {
  if (platform && platform !== name) continue;
  const evidence = `${name}-acceptance.json`;
  if (!files.has(installer) || !files.has(evidence)) throw Error('Missing ' + installer + ' or ' + evidence);
  const accepted = JSON.parse(await readFile(join(directory, evidence), 'utf8'));
  if (accepted.version !== version || accepted.commit !== sha || accepted.platform !== name ||
      accepted.asset !== installer || typeof accepted.osBuild !== 'string' || !accepted.osBuild.trim() ||
      accepted.offlineInstall !== true || accepted.update !== true || accepted.recovery !== true ||
      accepted.documentRoundTrip !== true || (name === 'macos' && accepted.macReleaseScope !== true)) {
    throw Error('Incomplete or mismatched acceptance evidence: ' + evidence);
  }

  const digest = createHash('sha256');
  for await (const data of createReadStream(join(directory, installer))) digest.update(data);
  const checksum = digest.digest('hex');
  if (checksum !== accepted.sha256) throw Error('Installer checksum differs from tested file: ' + installer);
  if (!platform) {
    const inventory = JSON.parse(await readFile(join(directory, name + '-sbom.json'), 'utf8'));
    const component = inventory.metadata?.component;
    const packageName = name === 'macos' ? 'pooka-macos-arm64' : 'pooka-windows-x64';
    if (inventory.bomFormat !== 'CycloneDX' || component?.name !== packageName || component?.version !== version ||
        !Array.isArray(inventory.components) ||
        !inventory.components.some((item) => item.name === 'veilkit' && item.version === veilkit)) {
      throw Error('The SBOM does not match the tagged runtime: ' + name);
    }
  }
  console.log(`${checksum}  ${installer}`);
}
