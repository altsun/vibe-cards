import assert from 'node:assert/strict';
import { isDeepStrictEqual } from 'node:util';
import { createRequire } from 'node:module';
import { realpathSync, readFileSync } from 'node:fs';

export const nodeRange = '^20.19.0 || >=22.12.0';
const pins = { vite: '8.4.2', '@vitejs/plugin-react': '6.3.1' };
const exact = /^\d+\.\d+\.\d+$/;
const versionTuple = (v) => v.split('.').map(Number);
const cmp = (a, b) => { for (let i = 0; i < 3; i++) { if (a[i] !== b[i]) return Math.sign(a[i] - b[i]); } return 0; };

// Bounded model: stable numerical versions and the range operators in this
// lockfile. Unknown grammar must fail, never silently accept a new range.
export function admits(version, range) {
  assert.match(version, exact, 'unmodeled version');
  assert.equal(typeof range, 'string', 'unmodeled range');
  const v = versionTuple(version);
  const clauses = range.trim().split(/\s*\|\|\s*/).map((part) => {
    assert.ok(part, 'empty range clause');
    return part.split(/\s+/).map((term) => {
      if (term === '*') return true;
      const match = /^(\^|~|>=|<=|>|<|=)?(\d+)(?:\.(\d+))?(?:\.(\d+))?$/.exec(term);
      assert.ok(match, `unmodeled range: ${range}`);
      const [, op = '', major, minor, patch] = match;
      const lo = [Number(major), Number(minor ?? 0), Number(patch ?? 0)];
      const lower = cmp(v, lo);
      if (op === '>=') return lower >= 0;
      if (op === '<') return lower < 0;
      if (op === '>' || op === '<=') {
        assert.ok(patch !== undefined, 'unmodeled partial comparator');
        return op === '>' ? lower > 0 : lower <= 0;
      }
      if (op === '^') {
        const upper = lo[0] > 0 || minor === undefined ? [lo[0] + 1, 0, 0]
          : lo[1] > 0 || patch === undefined ? [0, lo[1] + 1, 0] : [0, 0, lo[2] + 1];
        return lower >= 0 && cmp(v, upper) < 0;
      }
      if (op === '~') {
        const upper = minor === undefined ? [lo[0] + 1, 0, 0] : [lo[0], lo[1] + 1, 0];
        return lower >= 0 && cmp(v, upper) < 0;
      }
      if (minor === undefined) return v[0] === lo[0];
      if (patch === undefined) return v[0] === lo[0] && v[1] === lo[1];
      return lower === 0;
    });
  });
  return clauses.some((clause) => clause.every(Boolean));
}

export function checkToolchain(manifest, lock, runtime = process.versions.node) {
  const p = lock.packages;
  assert.equal(lock.lockfileVersion, 3, 'lockfile schema');
  assert.equal(manifest.engines?.node, nodeRange, 'Node engine policy');
  assert.equal(p[''].engines?.node, nodeRange, 'lockfile Node engine policy');
  assert.ok(admits(runtime, nodeRange), `unsupported Node runtime: ${runtime}`);
  for (const [name, version] of Object.entries(pins)) {
    const key = `node_modules/${name}`;
    assert.equal(manifest.devDependencies[name], version, `${name}: exact manifest pin`);
    assert.equal(p[''].devDependencies[name], version, `${name}: root lockfile pin`);
    assert.deepEqual(Object.keys(p).filter(k => k === key || k.endsWith(`/${key}`)), [key], `${name}: singleton`);
    assert.equal(p[key].version, version, `${name}: resolved lockfile version`);
    assert.equal(p[key].engines.node, nodeRange, `${name}: engine metadata`);
  }
  const peer = p['node_modules/@vitejs/plugin-react'].peerDependencies.vite;
  assert.equal(peer, '^8.0.0', 'unexpected plugin Vite peer range');
  assert.ok(admits(p['node_modules/vite'].version, peer), 'Vite peer mismatch');
}

export function checkLockGraph(manifest, lock) {
  const p = lock.packages;
  for (const kind of ['dependencies', 'devDependencies']) {
    assert.deepEqual(p[''][kind], manifest[kind], `root ${kind} drift`);
  }
  const seen = new Set(['']);
  let edges = 0, absentOptionalPeers = 0;
  const visit = (key) => {
    const pkg = p[key];
    for (const kind of ['dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies']) {
      for (const [name, range] of Object.entries(pkg[kind] ?? {})) {
        const target = `node_modules/${name}`;
        if (!p[target] && kind === 'peerDependencies' && pkg.peerDependenciesMeta?.[name]?.optional === true) {
          absentOptionalPeers++; continue;
        }
        assert.ok(p[target], `missing lock edge ${key} -> ${name}`);
        assert.ok(admits(p[target].version, range), `incompatible lock edge ${key} -> ${name}: ${range}`);
        edges++;
        if (!seen.has(target)) { seen.add(target); visit(target); }
      }
    }
  };
  // The candidate uses a flat npm layout. Reject a future nested layout rather
  // than pretending this model implements arbitrary Node resolution.
  for (const key of Object.keys(p)) assert.ok(key === '' || /^node_modules\/(?:@[^/]+\/)?[^/]+$/.test(key), `unmodeled lock location ${key}`);
  visit('');
  assert.deepEqual([...seen].sort(), Object.keys(p).sort(), 'orphan lock entries');
  return { entries: seen.size, edges, absentOptionalPeers };
}

export function checkInstalledIdentity(root, lock) {
  const req = createRequire(new URL('package.json', root));
  const pluginEntry = req.resolve('@vitejs/plugin-react');
  const fromPlugin = createRequire(pluginEntry);
  for (const name of Object.keys(pins)) {
    const metadata = JSON.parse(readFileSync(new URL(`node_modules/${name}/package.json`, root), 'utf8'));
    const locked = lock.packages[`node_modules/${name}`];
    assert.equal(metadata.version, locked.version, `${name}: installed version`);
    assert.equal(metadata.engines.node, locked.engines.node, `${name}: installed engine`);
    assert.ok(isDeepStrictEqual(metadata.peerDependencies, locked.peerDependencies), `${name}: installed peer metadata`);
  }
  const pair = { app: realpathSync(req.resolve('vite/internal')), plugin: realpathSync(fromPlugin.resolve('vite/internal')) };
  checkIdentity(pair);
  assert.throws(() => checkIdentity({ ...pair, plugin: `${pair.plugin}.other` }), /vite\/internal identity/);
}
export function checkIdentity(pair) {
  assert.equal(pair.app, pair.plugin, 'vite/internal identity mismatch');
}

export function toolchainControls(manifest, lock) {
  let count = 0;
  const reject = (edit, match) => {
    const m = structuredClone(manifest), l = structuredClone(lock);
    edit(m, l);
    assert.throws(() => checkToolchain(m, l), match);
    count++;
  };
  // PR #19: Vite 8 with the 4.x plugin.
  reject((m, l) => { m.devDependencies['@vitejs/plugin-react'] = '4.7.0'; l.packages[''].devDependencies['@vitejs/plugin-react'] = '4.7.0'; l.packages['node_modules/@vitejs/plugin-react'].version = '4.7.0'; }, /exact manifest pin/);
  // PR #20: plugin 6 with Vite 6.
  reject((m, l) => { m.devDependencies.vite = '6.4.5'; l.packages[''].devDependencies.vite = '6.4.5'; l.packages['node_modules/vite'].version = '6.4.5'; }, /exact manifest pin/);
  // PR #27: reject the previous Vite patch pin.
  reject((m, l) => { m.devDependencies.vite = '8.4.1'; l.packages[''].devDependencies.vite = '8.4.1'; l.packages['node_modules/vite'].version = '8.4.1'; }, /exact manifest pin/);
  reject((_m, l) => { l.packages['node_modules/vite'].version = '6.4.5'; }, /resolved lockfile version/);
  reject((_m, l) => { l.packages[''].devDependencies.vite = '6.4.5'; }, /root lockfile pin/);
  reject((_m, l) => { l.packages['node_modules/@vitejs/plugin-react'].peerDependencies.vite = '^6.0.0'; }, /peer range/);
  reject((_m, l) => { l.packages['node_modules/example/node_modules/vite'] = { version: '8.4.2' }; }, /singleton/);
  reject((_m, l) => { l.packages['node_modules/vite'].engines.node = '>=18'; }, /engine metadata/);
  for (const runtime of ['18.20.8', '20.18.3', '21.7.3', '22.11.0']) {
    assert.throws(() => checkToolchain(manifest, lock, runtime), /unsupported Node runtime/); count++;
  }
  for (const runtime of ['20.19.0', '20.20.0', '22.12.0', '22.16.0', '24.0.0']) checkToolchain(manifest, lock, runtime);
  const badGraph = structuredClone(lock); delete badGraph.packages['node_modules/@rolldown/binding-linux-x64-gnu'];
  assert.throws(() => checkLockGraph(manifest, badGraph), /missing lock edge/); count++;
  const badRange = structuredClone(lock); badRange.packages['node_modules/rolldown'].version = '2.0.0';
  assert.throws(() => checkLockGraph(manifest, badRange), /incompatible lock edge/); count++;
  const orphan = structuredClone(lock); orphan.packages['node_modules/unreachable'] = { version: '1.0.0' };
  assert.throws(() => checkLockGraph(manifest, orphan), /orphan lock entries/); count++;
  const unknown = structuredClone(lock); unknown.packages['node_modules/vite'].dependencies.rolldown = 'latest';
  assert.throws(() => checkLockGraph(manifest, unknown), /unmodeled range/); count++;
  assert.throws(() => checkIdentity({ app: '/app/vite/internal', plugin: '/different/vite/internal' }), /identity mismatch/); count++;
  return count;
}
