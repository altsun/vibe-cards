import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = new URL('../../', import.meta.url);
const read = (path) => readFileSync(new URL(path, root), 'utf8');
const json = (path) => JSON.parse(read(path));

function checkReact(manifest, lock) {
  const { dependencies } = manifest;
  const packages = lock.packages;
  const version = dependencies.react;
  assert.match(version, /^19\.\d+\.\d+$/, 'expected one exact React 19 version');
  assert.equal(dependencies['react-dom'], version, 'ReactDOM must use the same pin');
  for (const name of ['react', 'react-dom']) {
    const path = `node_modules/${name}`;
    assert.equal(packages[''].dependencies[name], version, 'root lockfile pin must agree');
    const copies = Object.keys(packages).filter((key) => key === path || key.endsWith(`/${path}`));
    assert.deepEqual(copies, [path], `lockfile must contain one root copy of ${name}`);
    assert.equal(packages[path].version, version, 'resolved lockfile version must agree');
  }
  // The accepted peer range is ^x.y.z evaluated at its exact lower bound x.y.z.
  assert.equal(packages['node_modules/react-dom'].peerDependencies.react, `^${version}`,
    'ReactDOM peer range must admit the exact locked React version');
  return version;
}

function checkCssTypes(files) {
  assert.ok(files.some((path) => path.endsWith('/src/vite-env.d.ts')), 'missing app type reference');
  assert.ok(files.some((path) => path.endsWith('/node_modules/vite/client.d.ts')),
    'Vite client types are not in the actual compiler program');
}

const manifest = json('package.json');
const lock = json('package-lock.json');
const version = checkReact(manifest, lock);

for (const name of ['react', 'react-dom']) {
  assert.equal(json(`node_modules/${name}/package.json`).version, version);
}
const tsc = fileURLToPath(new URL('node_modules/typescript/bin/tsc', root));
const tscVersion = execFileSync(process.execPath, [tsc, '--version'], { encoding: 'utf8' }).trim();
assert.match(manifest.devDependencies.typescript, /^7\.\d+\.\d+$/);
assert.equal(tscVersion, `Version ${manifest.devDependencies.typescript}`);
const listFiles = execFileSync(process.execPath, [
  tsc, '--project', 'tsconfig.json', '--noEmit', '--listFilesOnly',
], { cwd: fileURLToPath(root), encoding: 'utf8' });
const files = listFiles.split(/\r?\n/).map((path) => path.replaceAll('\\', '/'));
checkCssTypes(files);
execFileSync(process.execPath, [tsc, '--project', 'tsconfig.json', '--noEmit'], {
  cwd: fileURLToPath(root), stdio: 'inherit',
});

const wrongPin = structuredClone(manifest);
wrongPin.dependencies.react = '18.3.1';
assert.throws(() => checkReact(wrongPin, lock), /exact React 19/);
const wrongLock = structuredClone(lock);
wrongLock.packages['node_modules/react-dom'].version = '18.3.1';
assert.throws(() => checkReact(manifest, wrongLock), /resolved lockfile version/);
const extraReact = structuredClone(lock);
extraReact.packages['node_modules/example/node_modules/react'] = { version: '18.3.1' };
assert.throws(() => checkReact(manifest, extraReact), /one root copy/);
const wrongPeer = structuredClone(lock);
wrongPeer.packages['node_modules/react-dom'].peerDependencies.react = '^18.3.1';
assert.throws(() => checkReact(manifest, wrongPeer), /peer range/);
assert.throws(() => checkCssTypes(files.filter((path) => !path.endsWith('/node_modules/vite/client.d.ts'))),
  /not in the actual compiler program/);

console.log(`Frontend compatibility verified (React pair ${version}, ${tscVersion}); 5 negative controls rejected.`);
