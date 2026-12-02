'use strict';

const fs = require('fs');
const path = require('path');
require('./loadEnv');
const storeApi = require('./store');
const integration = require('./integrationExport');

function loadExternalSeed() {
  const ds = (process.env.CAREBRIDGE_DATASET_DIR || '').trim();
  if (!ds) return null;
  const seedFile = path.join(ds, 'plantcog_seed', 'seed.json');
  if (!fs.existsSync(seedFile)) return null;
  return JSON.parse(fs.readFileSync(seedFile, 'utf8'));
}

function seed() {
  storeApi.ensureDirs();
  const store = storeApi.emptyStore();
  const external = loadExternalSeed();
  if (external) {
    Object.assign(store.plants, external.plants || {});
    Object.assign(store.photos, external.photos || {});
    Object.assign(store.sessions, external.sessions || {});
    Object.assign(store.hooks, external.hooks || {});
    const sessionId = external.seed_session_id || Object.keys(store.sessions)[0];
    if (sessionId && store.sessions[sessionId]) {
      const emittedAt = external.emitted_at || store.sessions[sessionId].completed_at || new Date().toISOString();
      integration.emitAfterConfirm(store, store.sessions[sessionId], () => emittedAt);
    }
    storeApi.save(store);
    console.log('Seeded garden-care store from dataset →', storeApi.DB_PATH);
    return store;
  }

  const plantId = 'P-MINT-01';
  const elderId = '9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21';
  const caregiverId = '2e11a5d0-7f3d-48a2-9f55-1ca1f1c6a003';
  const prevSessionId = 'GA-20260819-007';
  const prevPhotoId = 'PHOTO-20260816-001';
  const currPhotoId = 'PHOTO-20260819-001';

  store.plants[plantId] = {
    plant_id: plantId,
    plant_name: '薄荷',
    plant_location: '2号楼公共活动区·窗边植物角',
    elder_id: elderId,
    elder_name: '王奶奶',
    caregiver_id: caregiverId,
    available_actions: [
      'observe', 'touch_leaf', 'smell_leaf', 'check_soil',
      'water', 'wipe_leaf', 'take_photo', 'place_marker'
    ],
    safety_constraints: ['避免误食', '涉及剪刀等工具时需护工在场'],
    created_at: '2026-06-10T10:00:00+08:00'
  };

  store.photos[prevPhotoId] = {
    photo_id: prevPhotoId,
    plant_id: plantId,
    activity_id: 'GA-20260816-006',
    storage_ref: `seed/${prevPhotoId}.png`,
    purpose: 'before',
    captured_at: '2026-08-16T15:00:00+08:00',
    created_at: '2026-08-16T15:00:00+08:00',
    seed_visual: 'closed'
  };

  store.photos[currPhotoId] = {
    photo_id: currPhotoId,
    plant_id: plantId,
    activity_id: prevSessionId,
    storage_ref: `seed/${currPhotoId}.png`,
    purpose: 'now',
    captured_at: '2026-08-19T15:10:00+08:00',
    created_at: '2026-08-19T15:10:00+08:00',
    seed_visual: 'open'
  };

  store.sessions[prevSessionId] = {
    session_id: prevSessionId,
    plant_id: plantId,
    elder_id: elderId,
    caregiver_id: caregiverId,
    status: 'completed',
    created_at: '2026-08-19T15:00:00+08:00',
    completed_at: '2026-08-19T15:18:00+08:00',
    previous_session_id: 'GA-20260816-006',
    previous_photo_id: prevPhotoId,
    current_photo_id: currPhotoId,
    activity_plan: {
      plan_id: 'GPLAN-SEED-019',
      blocks: [
        { type: 'observe', prompt: '你觉得这盆植物和上次有什么不一样？' },
        { type: 'recall', prompt: '还记得上次我们决定先做什么吗？' },
        { type: 'sense', task: 'check_soil' },
        { type: 'decide' },
        { type: 'act' },
        { type: 'predict', prompt: '你觉得两天后这片新叶会怎么样？' }
      ],
      source: 'rule_engine'
    },
    events: [
      {
        event_id: 'EVT-1',
        block: 'observe',
        event_type: 'response',
        at: '2026-08-19T15:05:00+08:00',
        payload: {
          response: '这片叶子好像打开了一点。',
          support_level_used: 0,
          confirmed_text: '长者注意到新叶比上次展开'
        }
      },
      {
        event_id: 'EVT-2',
        block: 'recall',
        event_type: 'response',
        at: '2026-08-19T15:07:00+08:00',
        payload: {
          response: '先不动它，等几天看看。',
          support_level_used: 1,
          status: 'recalled_with_focused_cue'
        }
      },
      {
        event_id: 'EVT-3',
        block: 'sense',
        event_type: 'response',
        at: '2026-08-19T15:09:00+08:00',
        payload: {
          response: '有一点干。',
          support_level_used: 0,
          confirmed_text: '长者判断表层土偏干'
        }
      },
      {
        event_id: 'EVT-4',
        block: 'decide',
        event_type: 'response',
        at: '2026-08-19T15:11:00+08:00',
        payload: {
          choice: '今天浇一点水',
          reason: '摸起来比上次干',
          support_level_used: 2
        }
      },
      {
        event_id: 'EVT-5',
        block: 'act',
        event_type: 'response',
        at: '2026-08-19T15:13:00+08:00',
        payload: {
          action: 'water',
          completion: 'completed_with_caregiver_supervision'
        }
      },
      {
        event_id: 'EVT-6',
        block: 'predict',
        event_type: 'response',
        at: '2026-08-19T15:15:00+08:00',
        payload: {
          response: '应该会再展开一点',
          revisit_after_days: 2
        }
      }
    ],
    review: {
      status: 'confirmed',
      confirmed_activity_facts: [
        { fact_id: 'FACT_01', text: '长者注意到新叶比上次展开' },
        { fact_id: 'FACT_02', text: '长者判断表层土偏干' },
        { fact_id: 'FACT_03', text: '长者选择浇少量水' },
        { fact_id: 'FACT_04', text: '浇水动作已完成' }
      ],
      scaffolding_trace: [
        { block: 'observe', support_level: 0 },
        { block: 'recall', support_level: 1 },
        { block: 'sense', support_level: 0 },
        { block: 'decide', support_level: 2 }
      ],
      ai_draft_summary: '长者主动参与植物观察和实际照料；回忆上次决定时使用一次聚焦提示。',
      confirmed_summary: '长者主动参与植物观察和实际照料；通过触摸土壤作出浇水选择。',
      confirmed_by: caregiverId,
      confirmed_at: '2026-08-19T15:17:00+08:00',
      participation: {
        status: 'confirmed',
        human_confirmed: true,
        confirmed_at: '2026-08-19T15:17:00+08:00',
        blocks: [
          { block: 'observe', support_level: 2, support_code: 'independent', label_cn: '独立完成', response_text: '这片叶子好像打开了一点。' },
          { block: 'recall', support_level: 1, support_code: 'guided', label_cn: '引导后完成', response_text: '先不动它，等几天看看。' },
          { block: 'sense', support_level: 2, support_code: 'independent', label_cn: '独立完成', response_text: '有一点干。' },
          { block: 'decide', support_level: 1, support_code: 'guided', label_cn: '引导后完成', response_text: '今天浇一点水' },
          { block: 'predict', support_level: 2, support_code: 'independent', label_cn: '独立完成', response_text: '应该会再展开一点' }
        ],
        summary: '本次 5 个环节均完成，其中观察、感知和预测可独立完成，回忆和决定在护工引导后完成。'
      }
    }
  };

  store.hooks[plantId] = {
    hook_id: 'HOOK-20260819',
    source_activity_id: prevSessionId,
    plant_id: plantId,
    revisit_at: '2026-08-21T15:00:00+08:00',
    revisit_target: '新叶是否继续展开',
    previous_prediction: '应该会再展开一点',
    opening_prompt: '上次你觉得这片新叶还会再展开一点，我们今天一起看看结果怎么样。',
    photo_refs: [currPhotoId],
    updated_at: '2026-08-19T15:18:00+08:00'
  };

  integration.emitAfterConfirm(store, store.sessions[prevSessionId], () => '2026-08-19T15:18:00+08:00');
  storeApi.save(store);
  console.log('Seeded garden-care store →', storeApi.DB_PATH);
  if (storeApi.supabaseConfigured()) {
    storeApi.persistNow().then(() => {
      console.log('Seed also written to Supabase');
    }).catch((err) => {
      console.error('Supabase seed failed:', err.message || err);
    });
  }
  return store;
}

if (require.main === module) seed();

module.exports = { seed };
