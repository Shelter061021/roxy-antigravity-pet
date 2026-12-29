import { existsSync, mkdirSync, mkdtempSync, readdirSync, renameSync, rmdirSync, unlinkSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';

export function desktopDataDir(root, packaged) {
  const override = process.env.AGY_PET_DATA_DIR;
  if (override) return resolve(root, override.replace(/^~(?=[/\\]|$)/, homedir()));
  if (packaged && process.env.LOCALAPPDATA) {
    return join(process.env.LOCALAPPDATA, 'RoxyAntigravityPet');
  }
  return root;
}

function removeEmptyLock(path) {
  try {
    rmdirSync(path);
  } catch (error) {
    if (!['ENOENT', 'ENOTEMPTY', 'EEXIST', 'EPERM'].includes(error.code)) throw error;
  }
}

export async function withConfigWriteLock(configPath, write) {
  const lock = `${configPath}.lock`;
  const owner = String(process.pid);
  mkdirSync(dirname(lock), { recursive: true });
  const candidate = mkdtempSync(`${lock}-`);
  writeFileSync(join(candidate, owner), '');
  const deadline = Date.now() + 1000;
  try {
    while (true) {
      try {
        renameSync(candidate, lock);
        break;
      } catch (error) {
        if (Date.now() >= deadline) throw error;
      }
      // A populated lock directory is never replaced. Recover one left by a crash.
      let markers;
      try {
        markers = readdirSync(lock);
      } catch (error) {
        if (error.code !== 'ENOENT') throw error;
        continue;
      }
      for (const marker of markers) {
        if (!/^[1-9]\d*$/.test(marker)) continue;
        try {
          process.kill(Number(marker), 0);
        } catch (error) {
          if (error.code !== 'ESRCH') continue;
          try {
            unlinkSync(join(lock, marker));
          } catch (unlinkError) {
            if (unlinkError.code !== 'ENOENT') throw unlinkError;
          }
        }
      }
      removeEmptyLock(lock);
      await delay(20);
    }
    try {
      return await write();
    } finally {
      unlinkSync(join(lock, owner));
      removeEmptyLock(lock);
    }
  } finally {
    if (existsSync(candidate)) {
      unlinkSync(join(candidate, owner));
      removeEmptyLock(candidate);
    }
  }
}
