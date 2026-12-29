import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';

test('Sidecar endpoints share desktop settings and persist the update switch', async (t) => {
  const root = mkdtempSync(join(tmpdir(), 'roxy-sidecar-test-'));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const petData = join(root, 'desktop');
  const sidecarData = join(root, 'sidecar_data', 'roxy-pet', 'pet-bridge', 'data');
  const config = join(petData, 'config.json');
  mkdirSync(petData);
  mkdirSync(sidecarData, { recursive: true });
  process.env.AGY_PET_DATA_DIR = petData;
  process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR = sidecarData;
  process.env.ANTIGRAVITY_LS_ADDRESS = '127.0.0.1:5387';
  writeFileSync(config, JSON.stringify({ x: 30, agy: { form: 'roxy_hat' } }));
  writeFileSync(join(petData, 'session_recovery.json'), JSON.stringify({
    active: true, version: '1.0.0', last_heartbeat: Date.now() / 1000,
  }));
  writeFileSync(join(sidecarData, 'bridge_settings.json'), JSON.stringify({ autoLaunchPet: false }));
  writeFileSync(join(sidecarData, 'update_check.json'), JSON.stringify({
    repoUrl: 'https://github.com/Gengetau/antigravity-pet',
    latestVersion: '99.0.0',
    checkedMs: Date.now(),
  }));

  const routes = new Map();
  globalThis.roxyTestRoutes = routes;
  const mockSdk = `export class SidecarApp {
    config = {};
    page() {}
    api(path, handler) { globalThis.roxyTestRoutes.set(path, handler); }
    async run() {}
  }
  export const Response = globalThis.Response;`;
  const hooks = registerHooks({
    resolve(specifier, context, nextResolve) {
      if (specifier === 'sidecar_sdk') {
        return { shortCircuit: true, url: `data:text/javascript,${encodeURIComponent(mockSdk)}` };
      }
      return nextResolve(specifier, context);
    },
  });
  t.after(() => hooks.deregister());

  const requests = [];
  t.mock.method(globalThis, 'fetch', async (url) => {
    const target = new URL(url);
    if (target.hostname === '127.0.0.1') return Response.json({});
    requests.push(String(url));
    if (target.hostname === 'raw.githubusercontent.com') return Response.json({ version: '2.0.0' });
    return Response.json({ sha: 'a'.repeat(40) });
  });
  await import('../sidecars/pet-bridge/main.mjs');
  const state = routes.get('/api/state');
  const patch = routes.get('/api/pet/config');
  const check = routes.get('/api/pet/check-update');

  const initial = await state();
  assert.equal(initial.petRunning, true);
  assert.equal(initial.updateStatus.latestVersion, '');
  assert.equal(initial.bridgeSettings.checkUpdates, false);
  assert.deepEqual(requests, []);

  let pyCmd = 'python';
  let pyPrefix = [];
  if (process.platform === 'win32') {
    try {
      execFileSync('python', ['-c', 'import psutil'], { stdio: 'ignore', windowsHide: true });
    } catch {
      pyCmd = 'py';
      pyPrefix = ['-3.13'];
    }
  } else {
    pyCmd = 'python3';
  }
  const pythonWriter = spawn(pyCmd, [...pyPrefix, '-B', '-u', '-c', `
import json, sys
from pathlib import Path
from settings.config import config_write_lock
path = Path(sys.argv[1])
with config_write_lock(path):
    print("locked")
    sys.stdin.readline()
    config = json.loads(path.read_text(encoding="utf-8"))
    config["x"] = 42
    path.write_text(json.dumps(config), encoding="utf-8")
`, config], { stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true });
  t.after(() => pythonWriter.kill());
  const pythonExit = once(pythonWriter, 'exit');
  const ready = await Promise.race([once(pythonWriter.stdout, 'data'), pythonExit]);
  assert.equal(String(ready[0]).trim(), 'locked');
  const pendingPatch = patch({ progress_bubbles: true });
  await delay(70);
  assert.equal(JSON.parse(readFileSync(config, 'utf8')).agy.progress_bubbles, undefined);
  pythonWriter.stdin.end('\n');
  assert.equal((await pythonExit)[0], 0);
  await pendingPatch;

  await Promise.all([patch({ progress_bubbles: true }), patch({ language: 'ja' })]);
  assert.deepEqual(JSON.parse(readFileSync(config, 'utf8')), {
    x: 42, agy: { form: 'roxy_hat', progress_bubbles: true, language: 'ja' },
  });
  assert.equal((await patch({ checkUpdates: true })).bridgeSettings.checkUpdates, true);
  const checked = (await check()).updateStatus;
  assert.equal(checked.latestVersion, '2.0.0');
  assert.equal(checked.hasUpdate, true);
  assert.equal((await state()).bridgeSettings.checkUpdates, true);
  assert.ok(requests.includes('https://raw.githubusercontent.com/Shelter061021/roxy-antigravity-pet/main/plugin.json'));
  assert.ok(requests.includes('https://api.github.com/repos/Shelter061021/roxy-antigravity-pet/commits/main'));
  await patch({ checkUpdates: false });
  assert.equal((await state()).updateStatus.hasUpdate, false);
});
