'use strict';

const fs = require('fs');
const path = require('path');
const supabase = require('./supabaseClient');

const ROOT = path.join(__dirname, '..');
const DATA_ROOT = (process.env.PLANTCOG_DATA_DIR || '').trim() || path.join(ROOT, 'data');
const DB_PATH = path.join(DATA_ROOT, 'db', 'store.json');
const UPLOAD_DIR = path.join(DATA_ROOT, 'uploads');

function resolveSeedMediaDir() {
  const ds = (process.env.CAREBRIDGE_DATASET_DIR || '').trim();
  if (ds) {
    const injected = path.join(ds, 'plantcog_seed', 'media');
    if (fs.existsSync(injected)) return injected;
  }
  return path.join(ROOT, 'public', 'seed-media');
}

const SEED_MEDIA_DIR = resolveSeedMediaDir();

let cache = null;
let persistChain = Promise.resolve();

function ensureDirs() {
  fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
  fs.mkdirSync(UPLOAD_DIR, { recursive: true });
}

function emptyStore() {
  return supabase.emptyStore();
}

function loadJson() {
  ensureDirs();
  if (!fs.existsSync(DB_PATH)) {
    const store = emptyStore();
    fs.writeFileSync(DB_PATH, JSON.stringify(store, null, 2));
    return store;
  }
  return JSON.parse(fs.readFileSync(DB_PATH, 'utf8'));
}

function saveJson(store) {
  ensureDirs();
  fs.writeFileSync(DB_PATH, JSON.stringify(store, null, 2));
}

function load() {
  if (!cache) cache = loadJson();
  return cache;
}

function enqueuePersist(store) {
  if (!supabase.isConfigured()) return;
  persistChain = persistChain
    .then(() => supabase.pushStore(store))
    .catch((err) => {
      console.error('Supabase persist failed:', err.message || err);
    });
}

function save(store) {
  cache = store;
  saveJson(store);
  enqueuePersist(store);
}

function withStore(mutator) {
  const store = load();
  const result = mutator(store);
  save(store);
  return result;
}

async function persistNow() {
  if (cache && supabase.isConfigured()) {
    persistChain = persistChain.then(() => supabase.pushStore(cache));
  }
  await persistChain;
}

async function init() {
  cache = loadJson();
  if (!supabase.isConfigured()) return { mode: 'local' };
  try {
    const remote = await supabase.pullStore();
    if (supabase.hasAny(remote)) {
      cache = remote;
      saveJson(cache);
      return { mode: 'supabase', action: 'pulled' };
    }
    if (supabase.hasAny(cache)) {
      await supabase.pushStore(cache);
      return { mode: 'supabase', action: 'pushed_local' };
    }
    return { mode: 'supabase', action: 'empty' };
  } catch (err) {
    console.error('Supabase init failed, using local JSON:', err.message || err);
    return { mode: 'local', error: err.message };
  }
}

module.exports = {
  DB_PATH,
  UPLOAD_DIR,
  SEED_MEDIA_DIR,
  load,
  save,
  withStore,
  emptyStore,
  ensureDirs,
  init,
  persistNow,
  supabaseConfigured: supabase.isConfigured
};
