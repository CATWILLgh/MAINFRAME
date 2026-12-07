// Exercise the packed routes. Host fixtures model the peer returned by native credential admission.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdir, mkdtemp, realpath, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const desktopAuth = '@deepseek-ai/dsh-host-authentication-desktop';
const rc = '0.2.2-rc.1';
const alpha = '0.2.3-alpha.2';

async function provider(modules, source) {
  const directory = path.join(modules, desktopAuth);
  await mkdir(directory, { recursive: true });
  await writeFile(path.join(directory, 'package.json'), JSON.stringify({
    name: desktopAuth, type: 'module', exports: './index.js',
  }));
  const entry = path.join(directory, 'index.js');
  await writeFile(entry, source);
  return (await import(pathToFileURL(entry))).apply;
}

async function hostFixture(base, version, providerState) {
  const modules = path.join(base, 'host/node_modules');
  const host = path.join(modules, '@deepseek-ai/dsh');
  const profile = path.join(base, 'profile');
  const profileModules = path.join(profile, 'node_modules');
  await mkdir(host, { recursive: true });
  await writeFile(path.join(host, 'package.json'), JSON.stringify({ name: '@deepseek-ai/dsh', version }));
  const verifier = 'export function apply() {}\n';
  const profileVerifier = await provider(profileModules, verifier);
  await symlink(host, path.join(profileModules, '@deepseek-ai/dsh'), 'dir');
  // The actual Host anchor and installed plugins have independent module roots.
  const hostVerifier = providerState === 'missing' ? undefined : await provider(modules,
    providerState === 'valid' ? verifier : 'export const name = "incomplete provider";\n');
  return { profile, profileModules, profileVerifier, hostVerifier };
}

function ownerPeer(callback, parentUid = 0) {
  const issuer = { runtime: { callback }, parent: { fiber: { uid: parentUid } } };
  return { principal: { kind: 'owner' }, ctx: { fiber: { parent: { fiber: issuer } } } };
}

async function checkRoute(t, name, archive, fixture, version) {
  const directory = path.join(fixture.profileModules, '@mainframe', name);
  await mkdir(directory, { recursive: true });
  execFileSync('tar', ['-xzf', archive, '--strip-components', '1', '-C', directory]);
  const plugin = await import(pathToFileURL(path.join(directory, 'index.js')));

  const browserPeer = { principal: { kind: 'owner' } };
  const disposers = [];
  let route, admission;
  const context = {
    effect(register) { disposers.unshift(register()); },
    on() {},
    agents: { list: () => [], get: () => undefined },
    tools: { register: () => () => {} },
    systemPrompt: { section: () => () => {} },
    connection: {
      browserPeer, admit: () => admission,
      fetch: { register(value) { route = value; return () => {}; } },
    },
  };
  t.after(async () => { for (const dispose of disposers) await dispose?.(); });
  await plugin.apply(context, { profileDirectory: fixture.profile });
  assert.equal(route.path, `/api/${name}/ui`);
  async function check(label, identity, allowed) {
    admission = identity;
    const result = await route.fetch(new Request(`http://localhost${route.path}`, {
      method: 'POST', headers: { 'content-type': 'application/json', [`x-${name}-ui`]: '1' },
      body: JSON.stringify({ op: name === 'secrets-vault' ? 'status' : 'bootstrap' }),
    }));
    assert.equal(result.status, allowed ? 200 : 403, label);
    if (allowed) assert.equal((await result.json()).ok, true, label);
  }
  await check('root Desktop provider', { peer: ownerPeer(fixture.hostVerifier) },
    version === alpha && typeof fixture.hostVerifier === 'function');
  await check('legacy browser identity', { peer: browserPeer }, version === rc);
  const nonOwner = { ...ownerPeer(fixture.hostVerifier), principal: { kind: 'guest' } };
  await check('Desktop lineage without owner principal', { peer: nonOwner }, false);
  await check('same provider under a different parent', { peer: ownerPeer(fixture.hostVerifier, 1) }, false);
  await check('profile-local copy of the provider', { peer: ownerPeer(fixture.profileVerifier) }, false);
  await check('ordinary owner', { peer: { principal: { kind: 'owner' } } }, false);
  await check('API owner from another provider', { peer: ownerPeer(function tokenProvider() {}) }, false);
  await check('native rejection', { rejection: 401 }, false);
  assert.equal(plugin.inject.includes('connection.authentication'), version === alpha);
}

test('packed private UI routes distinguish authenticated Desktop, browser and API peers', async t => {
  const base = await mkdtemp(path.join(await realpath(tmpdir()), 'mainframe-dsh-admission-'));
  t.after(() => rm(base, { recursive: true, force: true }));
  const output = execFileSync('python3', ['-B', 'install.py', 'dsh', 'package', '--surface', 'desktop',
    '--output', path.join(base, 'bundles')], { cwd: root, encoding: 'utf8' });
  const { bundles } = JSON.parse(output);
  for (const [version, state] of [[rc, 'missing'], [alpha, 'valid'], [alpha, 'missing'], [alpha, 'malformed']]) {
    await t.test(`${version} with ${state} Host provider`, async t => {
      const fixture = await hostFixture(path.join(base, `${version}-${state}`), version, state);
      for (const name of ['activity-analytics', 'secrets-vault']) {
        await t.test(name, t => checkRoute(t, name, bundles[name].archive, fixture, version));
      }
    });
  }
});
