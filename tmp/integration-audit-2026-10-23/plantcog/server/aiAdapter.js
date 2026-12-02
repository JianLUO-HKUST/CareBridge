'use strict';

const path = require('path');
const fs = require('fs');
const baidu = require('./providers/baiduPlant');
const openai = require('./providers/openaiCompatible');
const storeApi = require('./store');
const care = require('./careAssessment');

/**
 * AI adapter — keys stay server-side.
 * Providers: mock | baidu | openai_compatible
 */

function providerName() {
  return (
    process.env.AI_PROVIDER
    || process.env.GARDEN_AI_PROVIDER
    || 'mock'
  ).toLowerCase();
}

function resolvePhotoPath(photo) {
  if (!photo?.storage_ref) return null;
  if (photo.storage_ref.startsWith('seed/')) {
    return path.join(__dirname, '..', 'public', 'seed-media', path.basename(photo.storage_ref));
  }
  return path.join(storeApi.UPLOAD_DIR, path.basename(photo.storage_ref));
}

function readPhotoBuffer(photo) {
  const filePath = resolvePhotoPath(photo);
  if (!filePath || !fs.existsSync(filePath)) {
    const err = new Error(`找不到图片文件：${photo?.photo_id || '?'}`);
    err.code = 'PHOTO_FILE_MISSING';
    throw err;
  }
  return { buffer: fs.readFileSync(filePath), filePath, mime: openai.mimeFromPath(filePath) };
}

/** Shrink large images for vision APIs (macOS sips when available). */
function readPhotoForVision(photo) {
  const { buffer, filePath, mime } = readPhotoBuffer(photo);
  if (buffer.length < 700_000) return { buffer, mime };
  try {
    const { execFileSync } = require('child_process');
    const tmp = path.join(require('os').tmpdir(), `garden_vision_${Date.now()}.jpg`);
    execFileSync('sips', ['-s', 'format', 'jpeg', '-Z', '1024', filePath, '--out', tmp], {
      stdio: 'ignore'
    });
    const small = fs.readFileSync(tmp);
    fs.unlinkSync(tmp);
    return { buffer: small, mime: 'image/jpeg' };
  } catch {
    return { buffer, mime };
  }
}

function normalizeLlmAnalysis(analysis, fallbackContext = {}) {
  const plantName = analysis.plant_name || fallbackContext.plant_name || '植物';
  const care_candidates = (analysis.care_candidates || []).map((c, i) => ({
    candidate_id: c.candidate_id || `CARE_LLM_${Date.now()}_${i}`,
    dimension: c.dimension || 'other',
    text: c.text,
    status: 'unconfirmed',
    confidence: typeof c.confidence === 'number' ? c.confidence : null
  }));

  if (!care_candidates.length) {
    care_candidates.push({
      candidate_id: `CARE_LLM_${Date.now()}_leaf`,
      dimension: 'leaf_growth',
      text: analysis.leaf_focus || '请观察叶片与上次相比的变化',
      status: 'unconfirmed',
      confidence: null
    });
  }

  const prep = analysis.activity_prep || {};
  const blocks = (prep.blocks || []).map((b) => {
    const block = { type: b.type };
    if (b.prompt) block.prompt = b.prompt;
    if (b.task) block.task = b.task;
    if (b.options) block.options = b.options;
    return block;
  }).filter((b) => b.type);

  const assessment = {
    status: 'unconfirmed',
    overall: analysis.overall || 'continuous_care',
    overall_label: analysis.overall_label || '可接续观察与照料',
    plant_name: plantName,
    species_confidence: analysis.species_confidence ?? null,
    leaf_focus: analysis.leaf_focus || '叶片变化',
    watering_code: analysis.watering_code || 'check_then_decide',
    watering_hint: analysis.watering_hint || '先摸土再决定是否浇水',
    light_hint: analysis.light_hint || '注意光照是否足够',
    visual_findings: analysis.visual_findings || null,
    care_candidates,
    activity_prep: {
      summary: prep.summary || analysis.overall_label || '',
      opening_prompt: prep.opening_prompt
        || fallbackContext.opening_prompt
        || `我们来看看这盆${plantName}。`,
      focus: prep.focus || analysis.leaf_focus || '',
      blocks: blocks.length ? blocks : undefined,
      decide_options: prep.decide_options
        || blocks.find((b) => b.type === 'decide')?.options
        || ['今天浇一点水', '今天先不浇', '请护工一起再检查'],
      caregiver_prep: prep.caregiver_prep || ['准备前后照片', '使用开场提示接续上次']
    },
    source: 'openai_compatible',
    note: '模型输出为候选养护分析，须长者/护工确认后才进入正式记录。'
  };

  if (!assessment.activity_prep.blocks) {
    const rebuilt = care.buildCareAssessment({
      previousId: { results: [{ name: plantName, score: analysis.species_confidence || 0.7 }] },
      currentId: { results: [{ name: plantName, score: analysis.species_confidence || 0.7 }] },
      hook: {
        opening_prompt: assessment.activity_prep.opening_prompt,
        previous_prediction: fallbackContext.last_prediction,
        revisit_target: fallbackContext.revisit_target
      },
      previousSession: fallbackContext.previousSession,
      plant: { plant_name: plantName }
    });
    assessment.activity_prep.blocks = rebuilt.activity_prep.blocks;
  }

  return assessment;
}

function toComparePayload(assessment, providerMeta = {}) {
  // Always rebuild plan from care so guided activity tracks wilt vs growth
  const plan = care.careAssessmentToActivityPlan(assessment);
  if (assessment.activity_prep?.blocks?.length) {
    plan.source = providerMeta.provider === 'openai_compatible'
      ? 'openai_compatible_care'
      : plan.source;
  }

  // Elder confirms what they SEE — not caregiver inspection checklists
  const candidate_observations = care.buildConfirmObservations(assessment);

  return {
    comparison_id: `CMP_${Date.now()}`,
    provider: providerMeta.provider || providerName(),
    model: providerMeta.model,
    vision_fallback: providerMeta.vision_fallback || false,
    plant_identifications: {
      previous: {
        provider: providerMeta.provider,
        results: [{ name: assessment.plant_name, score: assessment.species_confidence || 0 }]
      },
      current: {
        provider: providerMeta.provider,
        results: [{ name: assessment.plant_name, score: assessment.species_confidence || 0 }]
      }
    },
    care_assessment: assessment,
    candidate_observations,
    activity_plan_draft: plan,
    note: assessment.note
  };
}

function mockCompare(input) {
  const store = storeApi.load();
  const plant = store.plants[input.plant_id];
  const prevSession = resolvePrevSession(store, input);
  const assessment = care.buildCareAssessment({
    previousId: { results: [{ name: plant?.plant_name || '薄荷', score: 0.9 }] },
    currentId: { results: [{ name: plant?.plant_name || '薄荷', score: 0.88 }] },
    hook: store.hooks[input.plant_id],
    previousSession: prevSession,
    context: input.context,
    plant
  });
  return toComparePayload(assessment, { provider: 'mock' });
}

function resolvePrevSession(store, input) {
  if (input.previous_session_id && store.sessions[input.previous_session_id]) {
    return store.sessions[input.previous_session_id];
  }
  if (input.session_id && store.sessions[input.session_id]?.previous_session_id) {
    return store.sessions[store.sessions[input.session_id].previous_session_id];
  }
  return Object.values(store.sessions)
    .filter((s) => s.plant_id === input.plant_id && s.status === 'completed')
    .sort((a, b) => String(b.completed_at || '').localeCompare(String(a.completed_at || '')))[0];
}

async function compareWithOpenAI(input) {
  const store = storeApi.load();
  const plant = store.plants[input.plant_id];
  const prevPhoto = store.photos[input.previous_photo_id];
  const currPhoto = store.photos[input.current_photo_id];
  if (!prevPhoto || !currPhoto) {
    throw Object.assign(new Error('对比需要有效的前后照片'), { code: 'PHOTO_IDS_REQUIRED' });
  }

  const prev = readPhotoForVision(prevPhoto);
  const curr = readPhotoForVision(currPhoto);
  const prevSession = resolvePrevSession(store, input);
  const hook = store.hooks[input.plant_id] || {};

  const lastDecision = (() => {
    const events = prevSession?.events || [];
    const decide = [...events].reverse().find((e) => e.block === 'decide');
    return decide?.payload?.choice || decide?.payload?.response || null;
  })();
  const lastPrediction = hook.previous_prediction || (() => {
    const events = prevSession?.events || [];
    const predict = [...events].reverse().find((e) => e.block === 'predict');
    return predict?.payload?.response || predict?.payload?.choice || null;
  })();

  const llm = await openai.analyzeGardenCare({
    previousImage: prev.buffer,
    currentImage: curr.buffer,
    previousMime: prev.mime,
    currentMime: curr.mime,
    context: {
      plant_name: plant?.plant_name,
      previous_observation: input.context?.previous_observation || hook.revisit_target,
      last_decision: lastDecision,
      last_prediction: lastPrediction,
      opening_prompt: hook.opening_prompt,
      revisit_target: hook.revisit_target
    }
  });

  const assessment = normalizeLlmAnalysis(llm.analysis, {
    plant_name: plant?.plant_name,
    opening_prompt: hook.opening_prompt,
    last_prediction: lastPrediction,
    revisit_target: hook.revisit_target,
    previousSession: prevSession
  });

  return toComparePayload(assessment, {
    provider: 'openai_compatible',
    model: llm.model,
    vision_fallback: llm.vision_fallback
  });
}

async function compareWithBaidu(input) {
  const store = storeApi.load();
  const plant = store.plants[input.plant_id];
  const prevPhoto = store.photos[input.previous_photo_id];
  const currPhoto = store.photos[input.current_photo_id];
  if (!prevPhoto || !currPhoto) {
    throw Object.assign(new Error('对比需要有效的前后照片'), { code: 'PHOTO_IDS_REQUIRED' });
  }

  const baikeNum = Number(process.env.BAIDU_BAIKE_NUM || 1);
  const [prevId, currId] = await Promise.all([
    baidu.identifyPlant(readPhotoBuffer(prevPhoto).buffer, { baikeNum }),
    baidu.identifyPlant(readPhotoBuffer(currPhoto).buffer, { baikeNum })
  ]);

  const prevSession = resolvePrevSession(store, input);
  const assessment = care.buildCareAssessment({
    previousId: prevId,
    currentId: currId,
    hook: store.hooks[input.plant_id],
    previousSession: prevSession,
    context: input.context,
    plant
  });

  const payload = toComparePayload(assessment, { provider: 'baidu' });
  payload.plant_identifications = { previous: prevId, current: currId };
  return payload;
}

async function comparePlantPhotos(input) {
  const provider = providerName();
  if (provider === 'mock') return mockCompare(input);
  if (provider === 'openai_compatible' || provider === 'openai') {
    return compareWithOpenAI(input);
  }
  if (provider === 'baidu') return compareWithBaidu(input);
  throw Object.assign(
    new Error(`未知 AI_PROVIDER="${provider}"（支持 mock | baidu | openai_compatible）`),
    { code: 'UNKNOWN_PROVIDER' }
  );
}

async function identifyPlantPhoto(photoId, opts = {}) {
  const store = storeApi.load();
  const photo = store.photos[photoId];
  if (!photo) {
    throw Object.assign(new Error('photo not found'), { code: 'PHOTO_NOT_FOUND' });
  }
  const provider = providerName();
  if (provider === 'baidu') {
    const result = await baidu.identifyPlant(readPhotoBuffer(photo).buffer, {
      baikeNum: opts.baikeNum ?? Number(process.env.BAIDU_BAIKE_NUM || 1)
    });
    return { photo_id: photoId, ...result };
  }
  if (provider === 'openai_compatible' || provider === 'openai') {
    const { buffer, mime } = readPhotoBuffer(photo);
    const llm = await openai.analyzeGardenCare({
      previousImage: buffer,
      currentImage: buffer,
      previousMime: mime,
      currentMime: mime,
      context: { plant_name: store.plants[photo.plant_id]?.plant_name }
    });
    return {
      photo_id: photoId,
      provider: 'openai_compatible',
      model: llm.model,
      results: [{
        name: llm.analysis.plant_name || '未知',
        score: llm.analysis.species_confidence || 0,
        baike_info: null
      }]
    };
  }
  return {
    photo_id: photoId,
    provider: 'mock',
    results: [{ name: '薄荷', score: 0.91, baike_info: null }]
  };
}

function generateActivityPlan(input) {
  if (input.care_assessment) {
    return care.careAssessmentToActivityPlan(input.care_assessment, input.constraints || {});
  }
  const max = input.constraints?.max_blocks || 5;
  const preferred = ['observe', 'recall', 'sense', 'decide', 'predict'];
  return {
    plan_id: `GPLAN_${Date.now()}`,
    blocks: preferred.slice(0, max).map((type) => {
      const block = { type };
      if (type === 'observe') block.prompt = '看看这片新叶，和上次有什么不一样？';
      if (type === 'recall') block.prompt = '还记得上次我们决定先做什么吗？';
      if (type === 'sense') {
        block.task = 'check_soil';
        block.prompt = '摸摸土壤表面，感觉怎么样？';
      }
      if (type === 'decide') block.prompt = '今天你想怎么照料它？';
      if (type === 'predict') block.prompt = '你觉得过两天会怎么样？';
      return block;
    }),
    source: 'rule_engine'
  };
}

function generateScaffold(input) {
  const next = Math.min(3, (input.current_support_level || 0) + 1);
  const careLabel = input.care_overall_label || input.care_summary || '';
  const needsAttention = input.care_overall === 'needs_attention'
    || /蔫|黄|下垂|干枯|萎/.test(careLabel);
  const block = input.block || 'observe';

  const attention = {
    1: {
      observe: '看看叶子是挺着的，还是软软地耷拉下来？',
      recall: '还记得上次叶子更精神一点，还是差不多？',
      sense: '土面摸起来偏干、刚好，还是偏湿？',
      decide: '要不要今天浇一点水，还是先请护工一起看？',
      predict: '你觉得照料之后，过两天会精神一点吗？',
      act: '我们慢慢来，护工在旁边帮你。'
    },
    2: {
      observe: '你觉得是「软软下垂」「有点发黄」，还是「还好」？',
      recall: '上次和今天比，是「更蔫了」「差不多」，还是「不确定」？',
      sense: '选一个：有一点干 / 刚好 / 有点湿',
      decide: '选一个：浇一点水 / 先不浇 / 请护工一起检查',
      predict: '选一个：会精神一点 / 还要再看 / 说不准',
      act: '需要护工帮忙完成，还是你来做、护工看着？'
    },
    3: {
      observe: '护工可以把前后照片放一起，一起看叶子有没有更蔫或发黄，但不替你下结论。',
      recall: '护工可以轻轻提醒上次做过什么，再请你自己说。',
      sense: '护工可以示范怎么摸土面，再请你自己感受。',
      decide: '护工可以复述三个选项，请你自己选。',
      predict: '护工可以问：过两天你希望它怎样？',
      act: '这一步由护工协助完成，并记下来。'
    }
  };

  const growth = {
    1: '上次我们是在看那片新叶。这个提示有帮助吗？',
    2: '你觉得它是展开了一点、差不多，还是不确定？',
    3: '护工可以把前后照片放一起，一起看，但不替你下结论。'
  };

  let suggested;
  if (needsAttention) {
    suggested = attention[next]?.[block] || attention[next]?.observe || attention[3].observe;
  } else {
    suggested = growth[next] || growth[3];
  }

  return {
    next_support_level: next,
    suggested_prompt: suggested,
    capped: next >= 3,
    care_adapted: needsAttention
  };
}

function summarizeSession(session) {
  const facts = (session.events || [])
    .filter((e) => e.event_type === 'response' || e.event_type === 'observation_confirmed')
    .map((e) => e.payload?.confirmed_text || e.payload?.response || e.payload?.choice)
    .filter(Boolean);
  return {
    ai_draft_summary: facts.length
      ? `本次园艺中：${facts.slice(0, 4).join('；')}。待护工确认后可进入下游。`
      : '本次活动尚无足够事件，请护工补充确认。',
    confirmed_activity_facts: [],
    scaffolding_trace: (session.events || [])
      .filter((e) => e.payload?.support_level_used != null)
      .map((e) => ({ block: e.block, support_level: e.payload.support_level_used }))
  };
}

function formatRevisitAt(year, month, day) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${year}-${pad(month)}-${pad(day)}T07:00:00+08:00`;
}

function parseCareDateFromDecide(session) {
  const decide = [...(session.events || [])]
    .reverse()
    .find((e) => e.block === 'decide' && e.event_type === 'response');
  if (!decide) return null;
  const payload = decide.payload || {};
  if (payload.care_date) {
    const m = String(payload.care_date).match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
    if (m) return formatRevisitAt(Number(m[1]), Number(m[2]), Number(m[3]));
  }
  const text = `${payload.response || ''} ${payload.choice || ''}`;
  const full = text.match(/(\d{4})年(\d{1,2})月(\d{1,2})日/);
  if (full) return formatRevisitAt(Number(full[1]), Number(full[2]), Number(full[3]));
  const md = text.match(/(\d{1,2})月(\d{1,2})日/);
  if (md) {
    const year = Number(String(session.created_at || '').slice(0, 4)) || new Date().getFullYear();
    return formatRevisitAt(year, Number(md[1]), Number(md[2]));
  }
  return null;
}

function generateNextSessionHook(session) {
  const predict = [...(session.events || [])]
    .reverse()
    .find((e) => e.block === 'predict' && e.event_type === 'response');
  const prediction = predict?.payload?.response || predict?.payload?.choice || '继续观察植物变化';
  const care = session.care_assessment || {};
  const needsAttention = care.overall === 'needs_attention'
    || /蔫|黄|下垂|干枯|萎/.test(`${care.overall_label || ''}${care.leaf_focus || ''}`);
  const fromPlan = parseCareDateFromDecide(session);
  const fallback = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000);
  const said = String(prediction).trim().replace(/[。！？!?…]+$/g, '');
  return {
    revisit_at: fromPlan || formatRevisitAt(fallback.getFullYear(), fallback.getMonth() + 1, fallback.getDate()),
    revisit_target: needsAttention
      ? '叶子是否比今天更精神、发黄有没有减轻'
      : (care.leaf_focus || '继续观察叶片变化'),
    previous_prediction: prediction,
    opening_prompt: needsAttention
      ? `上次叶子有点没精神，你觉得${said}。我们今天一起看看有没有好一点。`
      : `上次你觉得${said}，我们今天一起看看结果怎么样。`,
    photo_refs: session.current_photo_id ? [session.current_photo_id] : []
  };
}

module.exports = {
  providerName,
  comparePlantPhotos,
  identifyPlantPhoto,
  generateActivityPlan,
  generateScaffold,
  summarizeSession,
  generateNextSessionHook
};
