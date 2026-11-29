import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { test } from 'node:test';
import { publishDesktopRelease } from './publish-desktop-release.mjs';

const tag = 'v0.9.0';
const repo = 'pooka-dev/pooka-downloads';
const mac = 'pooka-macos-arm64.dmg';
const win = 'pooka-windows-x64.exe';
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

function draft() {
  return { isDraft: true, isPrerelease: false, assets: [] };
}

function fixture(t, { newer = false } = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'pooka-public-release-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const outgoing = join(dir, 'public-assets');
  const candidate = join(dir, 'candidate');
  const checksums = join(dir, 'SHA256SUMS');
  mkdirSync(candidate);
  const state = { release: null, failUpload: false, promotions: [] };

  function gh(...args) {
    if (args[0] === 'api') {
      assert.equal(args.at(-1), `repos/${repo}/releases?per_page=100`);
      const releases = newer ? [{ tag_name: 'v0.10.0', draft: false, prerelease: false }] : [];
      if (state.release) releases.push({ tag_name: tag, draft: state.release.isDraft, prerelease: false });
      return JSON.stringify([releases]);
    }
    assert.deepEqual(args.slice(2, 5), [tag, '--repo', repo]);
    switch (args[1]) {
      case 'create':
        assert.ok(args.includes('--draft'));
        state.release = draft();
        break;
      case 'view':
        return JSON.stringify(state.release);
      case 'upload':
        assert.ok(state.release.isDraft);
        for (const file of args.slice(5)) {
          const name = basename(file);
          assert.ok(!state.release.assets.some((asset) => asset.name === name));
          state.release.assets.push({ name, state: 'uploaded', digest: `sha256:${sha256(readFileSync(file))}` });
          if (state.failUpload) throw Error('interrupted upload');
        }
        break;
      case 'edit':
        assert.equal(state.release.assets.length, 4);
        assert.ok(args.includes('--draft=false'));
        state.release.isDraft = false;
        state.promotions.push(args.at(-1));
        break;
      default:
        assert.fail(`Unexpected GitHub command: ${args.join(' ')}`);
    }
  }

  function publish() {
    const sources = [[`pooka-${tag.slice(1)}-macos-arm64.dmg`, 'mac'], [`pooka-${tag.slice(1)}-windows-x64.exe`, 'win']];
    for (const [name, content] of sources) writeFileSync(join(candidate, name), content);
    writeFileSync(checksums, sources.map(([name, content]) => `${sha256(content)}  ${name}\n`).join(''));
    writeFileSync(join(candidate, 'THIRD_PARTY_NOTICES.md'), 'notices');
    return publishDesktopRelease(tag, candidate, checksums, outgoing, gh);
  }

  return { state, outgoing, publish };
}

test('resumes an incomplete draft, publishes fixed asset names together, and tolerates reruns', async (t) => {
  const { state, outgoing, publish } = fixture(t);
  state.failUpload = true;
  await assert.rejects(publish, /interrupted upload/);
  assert.ok(state.release.isDraft);
  assert.deepEqual(state.promotions, []);
  state.failUpload = false;
  await publish();
  assert.deepEqual(state.release.assets.map(({ name }) => name), [mac, win, 'SHA256SUMS', 'THIRD_PARTY_NOTICES.md']);
  assert.equal(readFileSync(join(outgoing, 'SHA256SUMS'), 'utf8'), `${sha256('mac')}  ${mac}\n${sha256('win')}  ${win}\n`);
  assert.deepEqual(state.promotions, ['--latest=true']);
  await publish();
  assert.deepEqual(state.promotions, ['--latest=true']);
});

test('keeps a newer published version as latest when archiving an older version', async (t) => {
  const { state, publish } = fixture(t, { newer: true });
  await publish();
  assert.deepEqual(state.promotions, ['--latest=false']);
});

test('blocks publication when a draft attachment differs from the verified bytes', async (t) => {
  const { state, publish } = fixture(t);
  state.release = draft();
  state.release.assets = [{ name: mac, state: 'uploaded', digest: `sha256:${sha256('different bytes')}` }];
  await assert.rejects(publish, /mismatched public asset/);
  assert.ok(state.release.isDraft);
  assert.deepEqual(state.promotions, []);
});
