'use strict';

const { createClient } = require('@supabase/supabase-js');

const COLLECTIONS = [
  'plants', 'sessions', 'photos', 'observations',
  'hooks', 'tasks', 'handovers', 'patterns', 'comparisons'
];

function isConfigured() {
  return Boolean(
    (process.env.SUPABASE_URL || '').trim()
    && (process.env.SUPABASE_SERVICE_ROLE_KEY || '').trim()
  );
}

function client() {
  if (!isConfigured()) return null;
  return createClient(
    process.env.SUPABASE_URL.trim(),
    process.env.SUPABASE_SERVICE_ROLE_KEY.trim(),
    { auth: { persistSession: false, autoRefreshToken: false } }
  );
}

function publicPhotoUrl(filename) {
  const base = (process.env.SUPABASE_URL || '').replace(/\/$/, '');
  if (!base || !filename) return null;
  return `${base}/storage/v1/object/public/garden-photos/${encodeURIComponent(filename)}`;
}

function emptyStore() {
  return Object.fromEntries(COLLECTIONS.map((key) => [key, {}]));
}

function hasAny(store) {
  return COLLECTIONS.some((key) => Object.keys(store[key] || {}).length);
}

async function pullStore() {
  const sb = client();
  if (!sb) return emptyStore();
  const { data, error } = await sb
    .from('garden_records')
    .select('collection, id, payload');
  if (error) throw error;
  const store = emptyStore();
  for (const row of data || []) {
    if (!store[row.collection]) store[row.collection] = {};
    store[row.collection][row.id] = row.payload;
  }
  return store;
}

async function pushStore(store) {
  const sb = client();
  if (!sb) return;
  const rows = [];
  for (const collection of COLLECTIONS) {
    for (const [id, payload] of Object.entries(store[collection] || {})) {
      rows.push({
        collection,
        id,
        payload,
        updated_at: new Date().toISOString()
      });
    }
  }

  const { data: existing, error: listErr } = await sb
    .from('garden_records')
    .select('collection, id');
  if (listErr) throw listErr;

  const keep = new Set(rows.map((r) => `${r.collection}:${r.id}`));
  const stale = (existing || []).filter((row) => !keep.has(`${row.collection}:${row.id}`));
  for (const row of stale) {
    const { error } = await sb
      .from('garden_records')
      .delete()
      .eq('collection', row.collection)
      .eq('id', row.id);
    if (error) throw error;
  }

  if (!rows.length) return;
  const chunk = 200;
  for (let i = 0; i < rows.length; i += chunk) {
    const { error } = await sb
      .from('garden_records')
      .upsert(rows.slice(i, i + chunk), { onConflict: 'collection,id' });
    if (error) throw error;
  }
}

async function uploadPhotoFile(filename, filePath, mime) {
  const sb = client();
  if (!sb) return null;
  const fs = require('fs');
  const buffer = fs.readFileSync(filePath);
  const { error } = await sb.storage.from('garden-photos').upload(filename, buffer, {
    contentType: mime || 'image/jpeg',
    upsert: true
  });
  if (error) throw error;
  return publicPhotoUrl(filename);
}

module.exports = {
  COLLECTIONS,
  isConfigured,
  client,
  publicPhotoUrl,
  emptyStore,
  hasAny,
  pullStore,
  pushStore,
  uploadPhotoFile
};
