'use strict';

/**
 * Care assessment layer on top of Baidu species ID.
 * Baidu plant API ≠ care diagnosis; outputs stay unconfirmed candidates
 * and are used to prepare the guided activity — elder/caregiver confirm.
 */

const CARE_KB = {
  薄荷: {
    water_hint: '表层土偏干时可少量浇水，忌积水',
    light_hint: '喜光，窗边散射光较合适',
    sense_focus: '摸土、闻叶',
    observe_focus: '新叶是否展开、叶片是否发黄'
  },
  留兰香: {
    water_hint: '保持土壤微潮，避免过干',
    light_hint: '喜充足光照',
    sense_focus: '闻香、触叶',
    observe_focus: '叶片疏密度与香味'
  },
  default: {
    water_hint: '根据土壤干湿决定是否浇水',
    light_hint: '注意光照是否足够',
    sense_focus: '摸土判断干湿',
    observe_focus: '叶片颜色与新叶变化'
  }
};

function kbFor(name) {
  if (!name) return CARE_KB.default;
  return CARE_KB[name] || CARE_KB.default;
}

function extractBaikeCareHints(description) {
  if (!description) return [];
  const hints = [];
  const text = String(description);
  if (/喜阳|喜光|充足光照/.test(text)) hints.push('百科提示：较喜光');
  if (/耐阴|略耐阴/.test(text)) hints.push('百科提示：略耐阴');
  if (/湿|潮湿|河旁|湿地/.test(text)) hints.push('百科提示：原生偏湿润环境，但仍需避免积水');
  if (/干旱|耐旱/.test(text)) hints.push('百科提示：相对耐旱');
  if (/药用|入药|疏风/.test(text)) hints.push('安全提醒：院内活动避免误食');
  return hints.slice(0, 3);
}

/**
 * @param {object} input
 * @param {object} input.previousId - baidu identify result
 * @param {object} input.currentId
 * @param {object} [input.hook]
 * @param {object} [input.previousSession]
 * @param {object} [input.context]
 * @param {object} [input.plant]
 */
function buildCareAssessment(input) {
  const topPrev = input.previousId?.results?.[0];
  const topCurr = input.currentId?.results?.[0];
  const plantName = topCurr?.name || input.plant?.plant_name || '植物';
  const kb = kbFor(plantName);
  const hook = input.hook || {};
  const prevSession = input.previousSession || {};
  const prevReview = prevSession.review || {};
  const lastDecision = extractLastDecision(prevSession);
  const lastPrediction = hook.previous_prediction
    || extractLastPrediction(prevSession)
    || null;

  const sameSpecies = Boolean(topPrev && topCurr && topPrev.name === topCurr.name);
  const speciesConfidence = topCurr?.score ?? null;

  // Care hypotheses — all unconfirmed
  const leafHypothesis = hook.revisit_target
    ? `接续观察点：${hook.revisit_target}`
    : `关注「${kb.observe_focus}」`;

  let wateringHypothesis = '建议先摸土再决定是否浇水';
  let wateringCode = 'check_then_decide';
  if (/浇|水/.test(String(lastDecision || ''))) {
    wateringHypothesis = '上次已浇过水，本次优先观察叶片变化，勿重复过量浇水';
    wateringCode = 'observe_after_water';
  } else if (/不浇|先不|不动/.test(String(lastDecision || ''))) {
    wateringHypothesis = '上次选择暂不浇水，本次适合触摸土壤后重新决定';
    wateringCode = 'revisit_soil';
  }

  const baikeHints = extractBaikeCareHints(topCurr?.baike_info?.description);
  const overall = sameSpecies
    ? (wateringCode === 'observe_after_water' ? 'recovering_or_growing' : 'continuous_care')
    : 'needs_identity_confirm';

  const overallLabel = {
    recovering_or_growing: '连续照料中，适合复看生长变化',
    continuous_care: '可接续同一植物的观察与照料',
    needs_identity_confirm: '前后识别不一致，先确认是否同一盆'
  }[overall];

  const care_candidates = [
    {
      candidate_id: `CARE_${Date.now()}_species`,
      dimension: 'species',
      text: `植物识别为「${plantName}」${speciesConfidence != null ? `（${(speciesConfidence * 100).toFixed(1)}%）` : ''}`,
      status: 'unconfirmed',
      confidence: speciesConfidence
    },
    {
      candidate_id: `CARE_${Date.now()}_leaf`,
      dimension: 'leaf_growth',
      text: leafHypothesis,
      status: 'unconfirmed',
      confidence: null
    },
    {
      candidate_id: `CARE_${Date.now()}_water`,
      dimension: 'watering',
      text: wateringHypothesis,
      code: wateringCode,
      status: 'unconfirmed',
      confidence: null
    },
    {
      candidate_id: `CARE_${Date.now()}_sense`,
      dimension: 'sensory',
      text: `建议多感官步骤：${kb.sense_focus}`,
      status: 'unconfirmed',
      confidence: null
    }
  ];

  for (const h of baikeHints) {
    care_candidates.push({
      candidate_id: `CARE_${Date.now()}_baike_${care_candidates.length}`,
      dimension: 'encyclopedia',
      text: h,
      status: 'unconfirmed',
      confidence: speciesConfidence
    });
  }

  const activity_prep = buildActivityPrep({
    plantName,
    kb,
    hook,
    lastPrediction,
    lastDecision,
    wateringCode,
    sameSpecies,
    overallLabel,
    overall,
    leafFocus: kb.observe_focus
  });

  return {
    status: 'unconfirmed',
    overall,
    overall_label: overallLabel,
    plant_name: plantName,
    same_species_across_photos: sameSpecies,
    species_confidence: speciesConfidence,
    leaf_focus: kb.observe_focus,
    watering_code: wateringCode,
    watering_hint: kb.water_hint,
    light_hint: kb.light_hint,
    care_candidates,
    activity_prep,
    source: 'baidu_species_plus_care_rules',
    note: '养护判断为候选，须经长者观察与护工确认；不作医学/诊断结论。'
  };
}

function extractLastDecision(session) {
  const events = session.events || [];
  const decide = [...events].reverse().find((e) => e.block === 'decide');
  return decide?.payload?.choice || decide?.payload?.response
    || session.review?.confirmed_summary || null;
}

function extractLastPrediction(session) {
  const events = session.events || [];
  const predict = [...events].reverse().find((e) => e.block === 'predict');
  return predict?.payload?.response || predict?.payload?.choice || null;
}

function buildActivityPrep({
  plantName, kb, hook, lastPrediction, lastDecision, wateringCode, sameSpecies, overallLabel,
  overall = 'continuous_care', leafFocus = null
}) {
  const needsAttention = overall === 'needs_attention'
    || /蔫|黄|下垂|干枯|萎/.test(`${overallLabel || ''}${leafFocus || ''}`);

  if (needsAttention) {
    return buildAttentionActivityPrep({
      plantName, hook, lastDecision, overallLabel, leafFocus
    });
  }

  const blocks = [
    {
      type: 'recall',
      prompt: lastDecision
        ? `还记得上次我们决定「${String(lastDecision).slice(0, 24)}」吗？`
        : '还记得上次我们决定先做什么吗？',
      options: ['先不动它，等几天看看', '好像浇过水了', '不太记得了']
    },
    {
      type: 'observe',
      prompt: hook.opening_prompt
        || (lastPrediction
          ? `上次你觉得「${lastPrediction}」，我们今天看看结果怎么样。`
          : `看看这盆${plantName}，和上次有什么不一样？`),
      options: ['这片叶子好像打开了一点', '好像差不多', '还不太确定']
    },
    {
      type: 'sense',
      task: wateringCode === 'observe_after_water' ? 'smell_leaf' : 'check_soil',
      prompt: wateringCode === 'observe_after_water'
        ? `轻轻闻一闻${plantName}叶子，味道还清吗？`
        : '摸摸土壤表面，感觉是偏干、刚好，还是偏湿？',
      options: wateringCode === 'observe_after_water'
        ? ['味道还清', '味道淡了点', '不太确定']
        : ['有一点干', '感觉刚好', '有点湿']
    },
    {
      type: 'decide',
      prompt: '今天你想怎么照料它？',
      options: wateringCode === 'observe_after_water'
        ? ['今天先不浇，继续观察', '少量浇水', '请护工一起再检查']
        : ['今天浇一点水', '今天先不浇', '请护工一起再检查']
    },
    {
      type: 'predict',
      prompt: `你觉得过两天这盆${plantName}会怎么样？`,
      options: ['应该会再展开一点', '差不多就这样', '说不准']
    }
  ];

  if (!sameSpecies) {
    blocks.unshift({
      type: 'observe',
      prompt: `这两张照片是不是同一盆${plantName}？我们先确认一下再照料。`,
      options: ['是同一盆', '好像不太像', '还不太确定']
    });
  }

  return {
    summary: overallLabel,
    opening_prompt: blocks.find((b) => b.type === 'observe')?.prompt
      || hook.opening_prompt
      || `我们来看看这盆${plantName}。`,
    focus: kb.observe_focus,
    recommended_actions: wateringCode === 'observe_after_water'
      ? ['observe', 'smell_leaf', 'take_photo']
      : ['observe', 'check_soil', 'water', 'take_photo'],
    blocks: blocks.slice(0, 5),
    decide_options: blocks.find((b) => b.type === 'decide')?.options || [],
    caregiver_prep: [
      '准备前后植物照片供对比',
      `开场使用：${hook.opening_prompt || '接续上次观察'}`,
      '安全：避免误食植物'
    ]
  };
}

function buildAttentionActivityPrep({ plantName, hook, lastDecision, overallLabel, leafFocus }) {
  const focus = leafFocus || '叶子是不是发黄、软软地耷拉下来';
  const blocks = [
    {
      type: 'observe',
      prompt: `看看这盆${plantName}，叶子是挺着的，还是有点软、耷拉下来了？有没有发黄？`,
      options: ['叶子有点软、耷拉下来了', '有些叶子发黄了', '好像还好，不太确定']
    },
    {
      type: 'recall',
      prompt: lastDecision
        ? `还记得上次我们决定「${String(lastDecision).slice(0, 24)}」吗？和现在叶子的样子比一比。`
        : '还记得上次叶子是什么样子吗？和今天比一比。',
      options: ['上次好像精神一点', '差不多这样', '不太记得了']
    },
    {
      type: 'sense',
      task: 'check_soil',
      prompt: '叶子有点蔫的时候，先摸摸土面干不干，好决定要不要浇水。',
      options: ['有一点干', '感觉刚好', '有点湿']
    },
    {
      type: 'decide',
      prompt: '今天你想怎么照顾它，让它缓一缓？',
      options: ['今天浇一点水', '今天先不浇，再观察', '请护工一起再检查']
    },
    {
      type: 'predict',
      prompt: '如果今天好好照料，你觉得过两天叶子会怎样？',
      options: ['应该会精神一点', '还要再看看', '说不准']
    }
  ];

  return {
    summary: overallLabel || '植物需要多留意',
    opening_prompt: `今天这盆${plantName}看起来有点没精神，我们一起看看叶子和土。`,
    focus,
    recommended_actions: ['observe', 'check_soil', 'water', 'take_photo'],
    blocks,
    decide_options: blocks.find((b) => b.type === 'decide')?.options || [],
    caregiver_prep: [
      '准备前后照片，引导对比蔫软/发黄',
      '开场先看叶子姿态，再摸土',
      '安全：避免误食植物；浇水由护工在旁协助'
    ]
  };
}

/**
 * Confirm-observation options across different care aspects.
 * Prefer AI care_candidates; fill missing aspects from analysis fields.
 */
function buildConfirmObservations(care) {
  const plantName = care.plant_name || '植物';
  const label = care.overall_label || '';
  const focus = care.leaf_focus || '';
  const needsAttention = care.overall === 'needs_attention'
    || /蔫|黄|下垂|干枯|萎|没精神/.test(`${label}${focus}`);
  const ts = Date.now();
  const vf = care.visual_findings || {};

  const conflictsGrowth = (text) => /继续生长|新叶.*(展开|打开)|打开了一点|比较健康|整体状态平稳|还在稳定生长/.test(text);

  const aspectOf = (dimension, text = '') => {
    const d = String(dimension || '').toLowerCase();
    const t = String(text || '');
    if (/leaf_color|color|黄|叶色/.test(`${d}${t}`)) return 'leaf_color';
    if (/leaf_posture|posture|软|耷拉|下垂|蔫|叶姿/.test(`${d}${t}`)) return 'leaf_posture';
    if (/leaf|生长|展开|打开|compare/.test(`${d}${t}`)) return 'leaf_growth';
    if (/soil|water|土|湿|浇/.test(`${d}${t}`)) return 'soil_moisture';
    if (/light|光|晒/.test(`${d}${t}`)) return 'light';
    if (/pest|虫|病/.test(`${d}${t}`)) return 'pest_check';
    if (/species|种类|识别/.test(`${d}${t}`)) return 'species';
    if (/observe_prompt|opening|开场/.test(`${d}${t}`)) return 'observe_prompt';
    return d || 'other';
  };

  const alignText = (raw, dimension) => {
    let text = String(raw || '').trim();
    if (!text) return null;
    if (needsAttention && conflictsGrowth(text)) return null;

    const aspect = aspectOf(dimension, text);
    if (aspect === 'soil_moisture') {
      return /干/.test(`${care.watering_hint || ''}${text}`)
        ? '土面可能偏干，摸一摸再决定要不要浇水'
        : '摸摸土面干不干，再决定要不要浇水';
    }
    if (aspect === 'light') {
      return needsAttention
        ? '窗边光照也要留意，别太晒也不要太暗'
        : (care.light_hint || '看看现在的光照是否合适');
    }
    if (aspect === 'pest_check') {
      return needsAttention
        ? '叶子发黄下垂的同时，也留意有没有虫或病斑'
        : '看看叶子上有没有虫或异常斑点';
    }
    if (/^观察发黄/.test(text) && /新生长|新叶/.test(text)) {
      return '有些叶子明显发黄了';
    }
    return text.replace(/^检查/, '看看').replace(/^确认/, '看看');
  };

  const byAspect = new Map();
  const pushAspect = (aspect, item) => {
    const text = String(item.text || '').trim();
    if (!text || byAspect.has(aspect)) return;
    byAspect.set(aspect, {
      candidate_id: item.candidate_id || `OBS_${aspect}_${ts}`,
      text,
      region: null,
      status: 'unconfirmed',
      confidence: typeof item.confidence === 'number' ? item.confidence : null,
      source: item.source || care.source || 'care_assessment',
      dimension: aspect,
      plant_name: plantName
    });
  };

  // 1) Keep AI candidates by aspect (aligned to analysis)
  for (const c of care.care_candidates || []) {
    const aligned = alignText(c.text, c.dimension);
    if (!aligned) continue;
    pushAspect(aspectOf(c.dimension, aligned), {
      candidate_id: c.candidate_id,
      text: aligned,
      confidence: c.confidence,
      source: care.source
    });
  }

  // 2) Fill missing aspects from this analysis result
  if (needsAttention) {
    if (/黄/.test(`${label}${focus}${vf.leaf_color || ''}`)) {
      pushAspect('leaf_color', { text: '有些叶子发黄了', confidence: 0.86, source: 'care_aspect_fill' });
    }
    if (/下垂|蔫|软|耷拉|没精神/.test(`${label}${focus}${vf.leaf_posture || ''}`)) {
      pushAspect('leaf_posture', { text: '叶子有点软、耷拉下来了', confidence: 0.84, source: 'care_aspect_fill' });
    }
    pushAspect('soil_moisture', {
      text: /干/.test(care.watering_hint || '')
        ? '土面可能偏干，摸一摸再决定要不要浇水'
        : '摸摸土面干不干，再决定要不要浇水',
      confidence: 0.7,
      source: 'care_aspect_fill'
    });
    pushAspect('light', {
      text: '窗边光照也要留意，别太晒也不要太暗',
      confidence: 0.62,
      source: 'care_aspect_fill'
    });
    pushAspect('pest_check', {
      text: '叶子发黄下垂的同时，也留意有没有虫或病斑',
      confidence: 0.55,
      source: 'care_aspect_fill'
    });
  } else {
    pushAspect('leaf_growth', {
      text: focus || `看看这盆${plantName}叶片和上次有什么不一样`,
      confidence: 0.7,
      source: 'care_aspect_fill'
    });
    pushAspect('soil_moisture', {
      text: care.watering_hint || '摸摸土面干不干，再决定要不要浇水',
      confidence: 0.65,
      source: 'care_aspect_fill'
    });
    if (care.light_hint) {
      pushAspect('light', { text: care.light_hint, confidence: 0.6, source: 'care_aspect_fill' });
    }
  }

  // 3) Optional opening, if consistent
  const opening = care.activity_prep?.opening_prompt;
  if (opening && !(needsAttention && conflictsGrowth(opening))) {
    pushAspect('observe_prompt', { text: opening, source: 'activity_opening' });
  }

  const order = needsAttention
    ? ['leaf_color', 'leaf_posture', 'leaf_growth', 'soil_moisture', 'light', 'pest_check', 'observe_prompt', 'species', 'other']
    : ['leaf_growth', 'leaf_color', 'soil_moisture', 'light', 'pest_check', 'observe_prompt', 'species', 'other'];

  const out = [];
  for (const key of order) {
    if (byAspect.has(key)) out.push(byAspect.get(key));
  }
  for (const [key, val] of byAspect) {
    if (!order.includes(key)) out.push(val);
  }

  if (!out.length) {
    out.push({
      candidate_id: `OBS_FALLBACK_${ts}`,
      text: label || `看看这盆${plantName}和上次有什么不一样`,
      region: null,
      status: 'unconfirmed',
      confidence: null,
      source: 'care_fallback',
      dimension: 'observe',
      plant_name: plantName
    });
  }

  return out.slice(0, 5);
}

function careAssessmentToActivityPlan(care, constraints = {}) {
  const max = constraints.max_blocks || 5;
  const needsAttention = care.overall === 'needs_attention'
    || /蔫|黄|下垂|干枯|萎/.test(`${care.overall_label || ''}${care.leaf_focus || ''}`);

  const fallbackPrep = needsAttention
    ? buildAttentionActivityPrep({
      plantName: care.plant_name || '植物',
      hook: {},
      lastDecision: null,
      overallLabel: care.overall_label,
      leafFocus: care.leaf_focus
    })
    : (care.activity_prep || {});

  const llmBlocks = (care.activity_prep?.blocks || []).filter((b) => b?.type);
  const baseBlocks = (llmBlocks.length ? llmBlocks : fallbackPrep.blocks || []).slice(0, max);

  // Ensure each block has elder-friendly options aligned with care state
  const templateByType = Object.fromEntries(
    (fallbackPrep.blocks || []).map((b) => [b.type, b])
  );

  const blocks = baseBlocks.map((b) => {
    const template = templateByType[b.type] || {};
    const block = {
      type: b.type,
      prompt: b.prompt || template.prompt,
      ...(b.task || template.task ? { task: b.task || template.task } : {}),
      options: (Array.isArray(b.options) && b.options.length)
        ? b.options
        : (template.options || undefined)
    };
    // If LLM still talks about "新叶展开" while plant needs attention, replace prompt
    if (needsAttention && block.prompt && /新叶|展开|继续生长|打开了一点/.test(block.prompt)) {
      block.prompt = template.prompt || block.prompt;
      if (template.options) block.options = template.options;
    }
    return block;
  });

  // Guarantee observe → sense → decide coverage for attention cases
  if (needsAttention) {
    const types = new Set(blocks.map((b) => b.type));
    for (const needed of fallbackPrep.blocks || []) {
      if (!types.has(needed.type) && blocks.length < max) {
        blocks.push(needed);
        types.add(needed.type);
      }
    }
  }

  return {
    plan_id: `GPLAN_CARE_${Date.now()}`,
    blocks: blocks.slice(0, max),
    source: care.activity_prep?.blocks?.length ? 'care_assessment_merged' : 'care_assessment',
    care_summary: care.overall_label,
    care_overall: care.overall,
    opening_prompt: (needsAttention
      ? (fallbackPrep.opening_prompt || care.activity_prep?.opening_prompt)
      : (care.activity_prep?.opening_prompt || fallbackPrep.opening_prompt)),
    focus: care.activity_prep?.focus || fallbackPrep.focus || care.leaf_focus,
    decide_options: care.activity_prep?.decide_options
      || fallbackPrep.decide_options
      || blocks.find((b) => b.type === 'decide')?.options
      || [],
    caregiver_prep: care.activity_prep?.caregiver_prep || fallbackPrep.caregiver_prep || []
  };
}

module.exports = {
  buildCareAssessment,
  careAssessmentToActivityPlan,
  buildAttentionActivityPrep,
  buildConfirmObservations,
  kbFor
};
