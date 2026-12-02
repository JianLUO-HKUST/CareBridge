'use strict';

require('./loadEnv');
const storeApi = require('./store');
const supabase = require('./supabaseClient');

(async () => {
  if (!supabase.isConfigured()) {
    console.error('缺少 SUPABASE_URL 或 SUPABASE_SERVICE_ROLE_KEY');
    process.exit(1);
  }
  const store = storeApi.load();
  await supabase.pushStore(store);
  console.log('已把本地 store.json 推到 Supabase');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
