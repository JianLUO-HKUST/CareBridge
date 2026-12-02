'use strict';

require('./loadEnv');

const path = require('path');
const fs = require('fs');
const express = require('express');
const multer = require('multer');
const { randomUUID } = require('crypto');

const storeApi = require('./store');
const { seed } = require('./seed');
const ai = require('./aiAdapter');
const xfyunIat = require('./providers/xfyunIat');
const integration = require('./integrationExport');
const participation = require('./participation');

const PORT = process.env.PORT || 8787;
const ROOT = path.join(__dirname, '..');

storeApi.ensureDirs();
if (!fs.existsSync(storeApi.DB_PATH) || process.env.GARDEN_RESEED === '1') {
  seed();
}

const upload = multer({
  storage: multer.diskStorage({
    destination: (_req, _file, cb) => cb(null, storeApi.UPLOAD_DIR),
    filename: (_req, file, cb) => {
      const ext = path.extname(file.originalname || '') || '.jpg';
      cb(null, `${Date.now()}_${randomUUID().slice(0, 8)}${ext}`);
    }
  }),
  limits: { fileSize: 8 * 1024 * 1024 }
});

const app = express();
app.use(express.json({ limit: '8mb' }));
app.use((req, res, next) => {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET,POST,PATCH,OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
  if (req.method === 'OPTIONS') return res.sendStatus(204);
  if (/\.(js|css)$/.test(req.path)) {
    res.setHeader('Cache-Control', 'no-store');
  }
  next();
});
app.use('/uploads', express.static(storeApi.UPLOAD_DIR));
app.use('/seed-media', express.static(storeApi.SEED_MEDIA_DIR));
app.use(express.static(path.join(ROOT, 'public')));

function nowIso() {
  return new Date(Date.now() + 8*3600000).toISOString().replace(/\.\d{3}Z$/, '+08:00');
}

function notFound(res, msg) {
  return res.status(404).json({ error: msg });
}

function photoUrl(photo) {
  if (!photo) return null;
  if (photo.public_url) return photo.public_url;
  if (/^https?:\/\//.test(photo.storage_ref || '')) return photo.storage_ref;
  if (photo.storage_ref?.startsWith('seed/')) {
    return `/seed-media/${path.basename(photo.storage_ref)}`;
  }
  return `/uploads/${path.basename(photo.storage_ref)}`;
}

function enrichPhoto(photo) {
  return photo ? { ...photo, url: photoUrl(photo) } : null;
}

// —— Plants ——
app.get('/api/v1/garden/plants/:plantId', (req, res) => {
  const store = storeApi.load();
  const plant = store.plants[req.params.plantId];
  if (!plant) return notFound(res, 'plant not found');
  const hook = store.hooks[plant.plant_id] || null;
  const sessions = Object.values(store.sessions)
    .filter((s) => s.plant_id === plant.plant_id)
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  const lastCompleted = sessions.find((s) => s.status === 'completed') || null;
  res.json({
    plant,
    next_hook: hook,
    previous_session: lastCompleted
      ? {
          session_id: lastCompleted.session_id,
          completed_at: lastCompleted.completed_at,
          summary: lastCompleted.review?.confirmed_summary || lastCompleted.review?.ai_draft_summary || null,
          current_photo: enrichPhoto(store.photos[lastCompleted.current_photo_id]),
          previous_photo: enrichPhoto(store.photos[lastCompleted.previous_photo_id])
        }
      : null,
    session_count: sessions.length
  });
});

app.get('/api/v1/garden/plants/:plantId/sessions', (req, res) => {
  const store = storeApi.load();
  const list = Object.values(store.sessions)
    .filter((s) => s.plant_id === req.params.plantId)
    .sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
  res.json({ sessions: list });
});

app.get('/api/v1/garden/plants/:plantId/album', (req, res) => {
  const store = storeApi.load();
  const plantId = req.params.plantId;
  if (!store.plants[plantId]) return notFound(res, 'plant not found');
  const sessions = Object.values(store.sessions).filter((s) => s.plant_id === plantId);
  const sessionById = Object.fromEntries(sessions.map((s) => [s.session_id, s]));
  const dayKey = (value) => {
    const match = String(value || '').match(/^(\d{4}-\d{2}-\d{2})/);
    return match ? match[1] : null;
  };
  const byDay = new Map();
  const seen = new Set();
  const push = (day, photo, session) => {
    if (!day || !photo) return;
    const key = `${day}:${photo.photo_id}`;
    if (seen.has(key)) return;
    seen.add(key);
    if (!byDay.has(day)) byDay.set(day, []);
    byDay.get(day).push({
      photo_id: photo.photo_id,
      url: photoUrl(photo),
      purpose: photo.purpose || 'now',
      captured_at: photo.captured_at || null,
      session_id: session?.session_id || photo.activity_id || null,
      summary: session?.review?.confirmed_summary || session?.review?.ai_draft_summary || null
    });
  };

  for (const photo of Object.values(store.photos)) {
    const linked = photo.activity_id ? store.sessions[photo.activity_id] : null;
    const session = linked?.plant_id === plantId ? linked : sessionById[photo.activity_id];
    if (photo.plant_id !== plantId && !session) continue;
    push(dayKey(photo.captured_at || session?.completed_at || session?.created_at || photo.created_at), photo, session);
  }
  for (const session of sessions) {
    const photo = session.current_photo_id ? store.photos[session.current_photo_id] : null;
    push(dayKey(session.completed_at || session.created_at), photo, session);
  }

  const days = [...byDay.entries()]
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([date, photos]) => {
      const latest = photos.slice().sort((a, b) => String(b.captured_at || '').localeCompare(String(a.captured_at || '')))[0];
      return { date, photos: latest ? [latest] : [] };
    });
  res.json({ plant_id: plantId, days });
});

app.get('/api/v1/garden/plants/:plantId/next-hook', (req, res) => {
  const store = storeApi.load();
  const hook = store.hooks[req.params.plantId];
  if (!hook) return notFound(res, 'next hook not found');
  res.json(hook);
});

app.patch('/api/v1/garden/plants/:plantId/next-hook', (req, res) => {
  const result = storeApi.withStore((store) => {
    const plantId = req.params.plantId;
    const hook = store.hooks[plantId];
    if (!hook) return { error: 'next hook not found', status: 404 };
    const revisitAt = String(req.body?.revisit_at || '').trim();
    const parsed = Date.parse(revisitAt);
    if (!revisitAt || Number.isNaN(parsed)) {
      return { error: 'revisit_at is required', status: 400 };
    }
    if (parsed <= Date.now()) {
      return { error: 'new revisit time must be in the future', status: 400 };
    }
    hook.revisit_at = revisitAt;
    hook.updated_at = nowIso();
    const sourceId = hook.source_activity_id;
    let task = null;
    for (const row of Object.values(store.tasks || {})) {
      if (row.plant_id !== plantId) continue;
      if (sourceId && row.source_activity_id !== sourceId && row.source_id !== sourceId) continue;
      row.due_time = revisitAt;
      row.due_at = revisitAt;
      task = row;
    }
    return {
      body: {
        hook,
        task: task ? integration.publicTask(task) : null
      }
    };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.json(result.body);
});

// —— Sessions ——
app.get('/api/v1/garden/sessions/:sessionId', (req, res) => {
  const store = storeApi.load();
  const session = store.sessions[req.params.sessionId];
  if (!session) return notFound(res, 'session not found');
  res.json({
    ...session,
    previous_photo: enrichPhoto(store.photos[session.previous_photo_id]),
    current_photo: enrichPhoto(store.photos[session.current_photo_id])
  });
});

app.post('/api/v1/garden/sessions', (req, res) => {
  const { plant_id, elder_id, caregiver_id } = req.body || {};
  const result = storeApi.withStore((store) => {
    const plant = store.plants[plant_id];
    if (!plant) return { error: 'plant not found', status: 404 };

    const externalId = req.body?.external_request_id;
    if (externalId) {
      const old = Object.values(store.sessions).find(s => s.external_request_id === externalId);
      if (old) {
        if (old.plant_id !== plant_id || old.elder_id !== elder_id) return {error:'request identity conflict',status:409};
        return {status:200,body:{session_id:old.session_id,status:old.status,session:old}};
      }
    }
    const prev = Object.values(store.sessions)
      .filter((s) => s.plant_id === plant_id && ['completed', 'confirmed'].includes(s.status))
      .sort((a, b) => String(b.completed_at).localeCompare(String(a.completed_at)))[0];

    const sessionId = `GA_${new Date().toISOString().slice(0, 10).replace(/-/g, '')}_${String(Object.keys(store.sessions).length + 1).padStart(3, '0')}`;
    const session = {
      session_id: sessionId,
      external_request_id: externalId || null,
      plant_id,
      elder_id: elder_id || plant.elder_id,
      caregiver_id: caregiver_id || plant.caregiver_id,
      status: 'in_progress',
      created_at: nowIso(),
      previous_session_id: prev?.session_id || null,
      previous_photo_id: prev?.current_photo_id || null,
      current_photo_id: null,
      activity_plan: null,
      events: [],
      review: null,
      comparison_id: null
    };
    store.sessions[sessionId] = session;
    return { status: 201, body: { session_id: sessionId, status: 'in_progress', session } };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.status(result.status).json(result.body);
});

app.post('/api/v1/garden/sessions/:sessionId/activity-plan', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    const plant = store.plants[session.plant_id];
    // Rebuild from latest care assessment when present so activity tracks analysis
    const plan = session.care_assessment
      ? ai.generateActivityPlan({
        plant_id: session.plant_id,
        previous_session_id: session.previous_session_id,
        care_assessment: session.care_assessment,
        available_blocks: req.body?.available_blocks,
        constraints: req.body?.constraints || { max_blocks: 5, duration_minutes: 15 },
        available_actions: plant?.available_actions,
        safety_constraints: plant?.safety_constraints
      })
      : (session.activity_plan_draft || ai.generateActivityPlan({
        plant_id: session.plant_id,
        previous_session_id: session.previous_session_id,
        care_assessment: null,
        available_blocks: req.body?.available_blocks,
        constraints: req.body?.constraints || { max_blocks: 5, duration_minutes: 15 },
        available_actions: plant?.available_actions,
        safety_constraints: plant?.safety_constraints
      }));
    // Keep draft in sync with served plan
    session.activity_plan_draft = plan;
    session.activity_plan = plan;
    return { body: plan };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.json(result.body);
});

app.post('/api/v1/garden/sessions/:sessionId/events', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    if (session.status !== 'in_progress') return { error: 'session not in progress', status: 409 };
    const externalEventId = req.body?.external_event_id;
    if (externalEventId) {
      const old = session.events.find(e => e.external_event_id === externalEventId);
      if (old) {
        if (JSON.stringify(old.payload) !== JSON.stringify(req.body?.payload || {}) || old.block !== req.body?.block) return {error:'event retry conflict',status:409};
        return {body:{ok:true,event:old}};
      }
    }
    const event = {
      external_event_id: externalEventId || null,
      event_id: `EVT_${randomUUID().slice(0, 8)}`,
      block: req.body?.block,
      event_type: req.body?.event_type || 'response',
      at: nowIso(),
      payload: req.body?.payload || {}
    };
    session.events.push(event);
    return { body: { ok: true, event } };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.status(201).json(result.body);
});

app.post('/api/v1/garden/sessions/:sessionId/scaffold', (req, res) => {
  const store = storeApi.load();
  const session = store.sessions[req.params.sessionId];
  if (!session) return notFound(res, 'session not found');
  const care = session.care_assessment || {};
  const suggestion = ai.generateScaffold({
    ...(req.body || {}),
    care_overall: care.overall,
    care_overall_label: care.overall_label,
    care_summary: session.activity_plan_draft?.care_summary
  });
  res.json(suggestion);
});

app.post('/api/v1/garden/sessions/:sessionId/complete', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    if (session.review && ['awaiting_review','confirmed'].includes(session.status)) return {body:{session_id:session.session_id,status:session.status,review:session.review}};
    session.status = 'awaiting_review';
    session.completed_at = nowIso();

    const draft = ai.summarizeSession(session);
    const hookDraft = ai.generateNextSessionHook(session);
    const factCandidates = [];
    for (const e of session.events) {
      if (e.payload?.confirmed_text) {
        factCandidates.push({
          fact_id: `FACT_${factCandidates.length + 1}`,
          text: e.payload.confirmed_text,
          source_event_id: e.event_id,
          status: 'candidate'
        });
      } else if (e.block === 'decide' && (e.payload?.choice || e.payload?.response)) {
        factCandidates.push({
          fact_id: `FACT_${factCandidates.length + 1}`,
          text: `长者选择：${e.payload.choice || e.payload.response}`,
          source_event_id: e.event_id,
          status: 'candidate'
        });
      } else if (e.block === 'act' && e.payload?.action) {
        factCandidates.push({
          fact_id: `FACT_${factCandidates.length + 1}`,
          text: `已完成动作：${e.payload.action}`,
          source_event_id: e.event_id,
          status: 'candidate'
        });
      }
    }

    session.review = {
      status: 'draft',
      confirmed_activity_facts: factCandidates,
      scaffolding_trace: draft.scaffolding_trace,
      participation: participation.collectFromSession(session),
      ai_draft_summary: draft.ai_draft_summary,
      hook_draft: hookDraft,
      routing_candidates: [
        { type: 'task', label: '护工工作安排' },
        { type: 'handover', label: '院内交接' }
      ]
    };

    return {
      body: {
        session_id: session.session_id,
        status: session.status,
        review: session.review
      }
    };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.json(result.body);
});

// —— Photos ——
app.post('/api/v1/garden/photos', upload.single('file'), async (req, res) => {
  if (!req.file) return res.status(400).json({ error: 'file required' });
  const { plant_id, activity_id, purpose, captured_at } = req.body || {};
  const result = storeApi.withStore((store) => {
    if (plant_id && !store.plants[plant_id]) return { error: 'plant not found', status: 404 };
    const photoId = `PHOTO_${Date.now()}`;
    const photo = {
      photo_id: photoId,
      plant_id: plant_id || null,
      activity_id: activity_id || null,
      storage_ref: req.file.filename,
      purpose: purpose || 'now',
      captured_at: captured_at || nowIso(),
      created_at: nowIso(),
      original_name: req.file.originalname,
      mime: req.file.mimetype,
      size: req.file.size
    };
    store.photos[photoId] = photo;
    if (activity_id && store.sessions[activity_id]) {
      store.sessions[activity_id].current_photo_id = photoId;
    }
    return { body: photo };
  });
  if (result.error) {
    fs.unlink(req.file.path, () => {});
    return res.status(result.status).json({ error: result.error });
  }
  if (storeApi.supabaseConfigured()) {
    try {
      const publicUrl = await require('./supabaseClient').uploadPhotoFile(
        req.file.filename,
        req.file.path,
        req.file.mimetype
      );
      if (publicUrl) {
        storeApi.withStore((store) => {
          if (store.photos[result.body.photo_id]) {
            store.photos[result.body.photo_id].public_url = publicUrl;
          }
        });
        result.body.public_url = publicUrl;
      }
    } catch (err) {
      console.error('Supabase photo upload failed:', err.message || err);
    }
  }
  res.status(201).json({ ...result.body, url: photoUrl(result.body) });
});

app.get('/api/v1/garden/photos/:photoId', (req, res) => {
  const store = storeApi.load();
  const photo = store.photos[req.params.photoId];
  if (!photo) return notFound(res, 'photo not found');
  res.json(enrichPhoto(photo));
});

// —— AI ——
app.post('/api/v1/garden/ai/compare-photos', async (req, res) => {
  const { plant_id, previous_photo_id, current_photo_id, context, simulate_failure } = req.body || {};
  if (simulate_failure || process.env.GARDEN_AI_FAIL === '1') {
    return res.status(503).json({
      error: 'AI comparison failed',
      fallback: 'manual_compare',
      message: '活动可继续：请长者/护工自行对比两张照片。'
    });
  }
  const store = storeApi.load();
  if (!store.photos[previous_photo_id] || !store.photos[current_photo_id]) {
    return res.status(400).json({ error: 'photo ids required and must exist' });
  }
  try {
    const sid = req.body?.session_id;
    const session = sid ? store.sessions[sid] : null;
    const comparison = await ai.comparePlantPhotos({
      plant_id,
      previous_photo_id,
      current_photo_id,
      context,
      session_id: sid,
      previous_session_id: session?.previous_session_id || undefined
    });
    storeApi.withStore((s) => {
      s.comparisons[comparison.comparison_id] = {
        ...comparison,
        plant_id,
        previous_photo_id,
        current_photo_id,
        created_at: nowIso()
      };
      for (const c of comparison.candidate_observations) {
        s.observations[c.candidate_id] = { ...c, comparison_id: comparison.comparison_id };
      }
      if (sid && s.sessions[sid]) {
        s.sessions[sid].comparison_id = comparison.comparison_id;
        s.sessions[sid].care_assessment = comparison.care_assessment || null;
        s.sessions[sid].activity_plan_draft = comparison.activity_plan_draft || null;
        // Clear frozen plan so next activity uses the new care-adapted draft
        s.sessions[sid].activity_plan = null;
      }
    });
    res.json(comparison);
  } catch (err) {
    console.error('[ai/compare-photos]', err);
    res.status(503).json({
      error: err.message || 'AI comparison failed',
      code: err.code || 'AI_FAILED',
      fallback: 'manual_compare',
      message: '活动可继续：请长者/护工自行对比两张照片。',
      detail: err.detail || undefined
    });
  }
});

app.post('/api/v1/garden/ai/identify-plant', async (req, res) => {
  const { photo_id, baike_num } = req.body || {};
  if (!photo_id) return res.status(400).json({ error: 'photo_id required' });
  try {
    const result = await ai.identifyPlantPhoto(photo_id, { baikeNum: baike_num });
    res.json(result);
  } catch (err) {
    console.error('[ai/identify-plant]', err);
    res.status(503).json({
      error: err.message || 'plant identification failed',
      code: err.code || 'AI_FAILED',
      detail: err.detail || undefined
    });
  }
});

app.post('/api/v1/garden/observations/:candidateId/confirm', (req, res) => {
  const result = storeApi.withStore((store) => {
    const obs = store.observations[req.params.candidateId];
    if (!obs) return { error: 'candidate not found', status: 404 };
    obs.status = 'confirmed';
    obs.confirmed_by = req.body?.confirmed_by || 'caregiver';
    obs.confirmed_at = nowIso();
    obs.confirmed_text = req.body?.edited_text || obs.text;
    const sessionId = req.body?.session_id;
    if (sessionId && store.sessions[sessionId]) {
      store.sessions[sessionId].events.push({
        event_id: `EVT_${randomUUID().slice(0, 8)}`,
        block: 'observe',
        event_type: 'observation_confirmed',
        at: nowIso(),
        payload: {
          candidate_id: obs.candidate_id,
          confirmed_text: obs.confirmed_text,
          support_level_used: req.body?.support_level_used ?? 0
        }
      });
    }
    return { body: obs };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.json(result.body);
});

// —— Review ——
app.get('/api/v1/garden/sessions/:sessionId/review', (req, res) => {
  const store = storeApi.load();
  const session = store.sessions[req.params.sessionId];
  if (!session) return notFound(res, 'session not found');
  if (!session.review) return notFound(res, 'review not ready; complete session first');
  res.json(session.review);
});

app.post('/api/v1/garden/sessions/:sessionId/review/confirm', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session?.review) return { error: 'review not found', status: 404 };
    if (session.review.status === 'confirmed') return {body:session.review};
    const {
      edited_summary,
      confirmed_fact_ids = [],
      rejected_candidate_ids = [],
      confirmed_by
    } = req.body || {};

    const facts = (session.review.confirmed_activity_facts || [])
      .filter((f) => confirmed_fact_ids.includes(f.fact_id) || (!confirmed_fact_ids.length && f.status !== 'rejected'))
      .filter((f) => !rejected_candidate_ids.includes(f.fact_id))
      .map((f) => ({ ...f, status: 'confirmed' }));

    session.review = {
      ...session.review,
      status: 'confirmed',
      confirmed_activity_facts: facts,
      confirmed_summary: edited_summary || session.review.ai_draft_summary,
      confirmed_by: confirmed_by || session.caregiver_id,
      confirmed_at: nowIso(),
      rejected_candidate_ids,
      participation: participation.confirmParticipation(
        session.review.participation || participation.collectFromSession(session),
        nowIso
      )
    };
    session.status = 'confirmed';
    const downstream = integration.emitAfterConfirm(store, session, nowIso, {
      revisit_at: req.body?.revisit_at,
      revisit_target: req.body?.revisit_target,
      opening_prompt: req.body?.opening_prompt,
      previous_prediction: req.body?.previous_prediction
    });
    return {
      body: {
        ...session.review,
        hook: downstream.hook,
        task: integration.publicTask(downstream.task),
        handover: integration.publicHandover(downstream.handover)
      }
    };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.json(result.body);
});

// —— Next hook ——
app.post('/api/v1/garden/sessions/:sessionId/next-hook', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    const draft = session.review?.hook_draft || ai.generateNextSessionHook(session);
    const hook = {
      hook_id: `HOOK_${Date.now()}`,
      source_activity_id: session.session_id,
      plant_id: session.plant_id,
      revisit_at: req.body?.revisit_at || draft.revisit_at,
      revisit_target: req.body?.revisit_target || draft.revisit_target,
      previous_prediction: req.body?.previous_prediction || draft.previous_prediction,
      opening_prompt: req.body?.opening_prompt || draft.opening_prompt,
      photo_refs: req.body?.photo_refs || draft.photo_refs || [],
      updated_at: nowIso()
    };
    store.hooks[session.plant_id] = hook;
    return { body: hook };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.status(201).json(result.body);
});

// —— Routing ——
app.post('/api/v1/garden/sessions/:sessionId/route/task', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    if (session.review?.status !== 'confirmed') {
      return { error: 'human confirmation required before routing', status: 409 };
    }
    const task = integration.emitAfterConfirm(store, session, nowIso).task;
    return { body: { routed_to: 'caregiver_task_module', task: integration.publicTask(task) } };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.status(201).json(result.body);
});

app.post('/api/v1/garden/sessions/:sessionId/route/handover', (req, res) => {
  const result = storeApi.withStore((store) => {
    const session = store.sessions[req.params.sessionId];
    if (!session) return { error: 'session not found', status: 404 };
    if (session.review?.status !== 'confirmed') {
      return { error: 'human confirmation required before routing', status: 409 };
    }
    const item = integration.emitAfterConfirm(store, session, nowIso).handover;
    return { body: { routed_to: 'handover_report_module', handover: integration.publicHandover(item) } };
  });
  if (result.error) return res.status(result.status).json({ error: result.error });
  res.status(201).json(result.body);
});

app.post('/api/v1/garden/speech/iat', async (req, res) => {
  if (!xfyunIat.isConfigured()) {
    return res.status(503).json({
      error: '讯飞语音未配置',
      code: 'XFYUN_CREDENTIALS_MISSING',
      message: '请在 .env 配置 XFYUN_APP_ID / XFYUN_API_KEY / XFYUN_API_SECRET'
    });
  }
  try {
    let pcm;
    if (req.body?.audio_base64) {
      pcm = Buffer.from(String(req.body.audio_base64), 'base64');
    } else {
      return res.status(400).json({ error: 'audio_base64 required (16k PCM)' });
    }
    if (pcm.length < 320) {
      return res.status(400).json({ error: '音频过短，请再说长一点' });
    }
    // Cap ~20s @ 16k 16bit mono
    if (pcm.length > 16_000 * 2 * 20) {
      pcm = pcm.subarray(0, 16_000 * 2 * 20);
    }
    const result = await xfyunIat.recognizePcm(pcm);
    res.json({
      text: result.text || '',
      sid: result.sid,
      provider: 'xfyun_iat'
    });
  } catch (err) {
    console.error('[speech/iat]', err);
    res.status(503).json({
      error: err.message || '语音识别失败',
      code: err.code || 'XFYUN_FAILED',
      detail: err.detail || undefined
    });
  }
});

app.get('/api/v1/garden/integration/export', (_req, res) => {
  res.json(integration.buildExport(storeApi.load()));
});

app.get('/api/v1/garden/sessions/:sessionId/downstream', (req, res) => {
  const store = storeApi.load();
  const session = store.sessions[req.params.sessionId];
  if (!session) return notFound(res, 'session not found');
  const bundle = integration.buildExport(store);
  res.json({
    session_id: session.session_id,
    confirmed: session.review?.status === 'confirmed',
    hook: store.hooks[session.plant_id] || null,
    task: bundle.to_caregiver_work_schedule.find((t) => t.source_activity_id === session.session_id) || null,
    handover: bundle.to_handover_report.find((h) => h.source_activity_id === session.session_id) || null
  });
});

app.get('/api/v1/garden/meta/health', (_req, res) => {
  const provider = process.env.AI_PROVIDER || process.env.GARDEN_AI_PROVIDER || 'mock';
  const hasOpenAI = Boolean(
    (process.env.AI_API_KEY || process.env.GARDEN_AI_API_KEY)
    && (process.env.AI_API_BASE_URL || process.env.GARDEN_AI_API_BASE_URL)
  );
  const hasBaiduKeys = Boolean(process.env.BAIDU_API_KEY && process.env.BAIDU_SECRET_KEY);
  res.json({
    ok: true,
    module: 'garden_care',
    version: '0.2',
    ai_provider: provider,
    ai_model: process.env.AI_MODEL || process.env.GARDEN_AI_MODEL || null,
    ai_vision_model: process.env.AI_VISION_MODEL || process.env.GARDEN_AI_VISION_MODEL || null,
    openai_configured: provider.includes('openai') ? hasOpenAI : undefined,
    baidu_configured: provider === 'baidu' ? hasBaiduKeys : undefined,
    xfyun_iat_configured: xfyunIat.isConfigured(),
    supabase_configured: storeApi.supabaseConfigured(),
    integration_export: '/api/v1/garden/integration/export'
  });
});

(async () => {
  const boot = await storeApi.init();
  app.listen(PORT, '127.0.0.1', () => {
    const provider = process.env.AI_PROVIDER || process.env.GARDEN_AI_PROVIDER || 'mock';
    console.log(`Garden-care MVP running at http://127.0.0.1:${PORT}`);
    console.log(`AI provider: ${provider}`);
    if (provider.includes('openai')) {
      console.log(`AI model: ${process.env.AI_MODEL || process.env.GARDEN_AI_MODEL}`);
      console.log(`AI vision model: ${process.env.AI_VISION_MODEL || process.env.GARDEN_AI_VISION_MODEL || '(same as AI_MODEL)'}`);
      const ok = Boolean(
        (process.env.AI_API_KEY || process.env.GARDEN_AI_API_KEY)
        && (process.env.AI_API_BASE_URL || process.env.GARDEN_AI_API_BASE_URL)
      );
      console.log(`OpenAI-compatible credentials: ${ok ? 'loaded' : 'missing'}`);
    }
    console.log(`Xunfei IAT: ${xfyunIat.isConfigured() ? 'configured' : 'not configured'}`);
    console.log(`Supabase: ${storeApi.supabaseConfigured() ? `configured · ${boot.action || boot.mode}` : 'not configured · local JSON'}`);
  });
})();
