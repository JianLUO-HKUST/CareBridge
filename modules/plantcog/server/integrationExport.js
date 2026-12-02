'use strict';

function existingForSession(map, sessionId, sourceKey = 'source_id') {
  return Object.values(map || {}).find((row) =>
    row[sourceKey] === sessionId || row.source_activity_id === sessionId
  ) || null;
}

function buildTask(session, store, nowIso) {
  const found = existingForSession(store.tasks, session.session_id);
  if (found) return found;
  const hook = store.hooks[session.plant_id] || session.review?.hook_draft || {};
  const plant = store.plants[session.plant_id];
  const plantName = plant?.plant_name || '植物';
  const task = {
    task_id: `TASK_${session.session_id}`,
    source_type: 'garden_activity',
    source_id: session.session_id,
    source_activity_id: session.session_id,
    resident_id: session.elder_id,
    plant_id: session.plant_id,
    title: `陪${plant?.elder_name || '长者'}复看${plantName}`,
    due_time: hook.revisit_at || null,
    due_at: hook.revisit_at || null,
    assignee_role_or_id: session.caregiver_id || 'caregiver',
    assignee_id: session.caregiver_id || 'caregiver',
    support_needed: `准备本次${plantName}照片，从标记处接着看`,
    opening_prompt: hook.opening_prompt || '',
    module: 'plantcog',
    created_at: typeof nowIso === 'function' ? nowIso() : nowIso
  };
  store.tasks[task.task_id] = task;
  return task;
}

function buildHandover(session, store, nowIso) {
  const found = existingForSession(store.handovers, session.session_id);
  if (found) return found;
  const review = session.review || {};
  const hook = store.hooks[session.plant_id] || review.hook_draft || {};
  const blockCn = {
    observe: '观察', recall: '回忆', sense: '感知',
    decide: '决定', act: '行动', predict: '预测'
  };
  const supportCn = ['开放提问', '聚焦提示', '选项支持', '护工协助'];
  const trace = review.scaffolding_trace || [];
  const item = {
    handover_id: `HANDOVER_${session.session_id}`,
    source_type: 'garden_activity',
    source_id: session.session_id,
    source_activity_id: session.session_id,
    resident_id: session.elder_id,
    plant_id: session.plant_id,
    participation_summary: review.confirmed_summary || review.ai_draft_summary || '',
    interaction_summary: trace.length
      ? trace.map((t) => `${blockCn[t.block] || t.block} · ${supportCn[t.support_level] || `提示${t.support_level}`}`).join('；')
      : '本轮主要为开放提问，未升级额外提示',
    completed_action: (review.confirmed_activity_facts || []).map((f) => f.text).filter(Boolean).slice(-1)[0] || '',
    next_step: hook.revisit_target || '',
    family_output: false,
    module: 'plantcog',
    created_at: typeof nowIso === 'function' ? nowIso() : nowIso
  };
  store.handovers[item.handover_id] = item;
  return item;
}

function persistHook(session, store, nowIso, overrides = {}) {
  const draft = session.review?.hook_draft || {};
  const prev = store.hooks[session.plant_id] || {};
  const hook = {
    hook_id: prev.hook_id || `HOOK_${session.session_id}`,
    source_activity_id: session.session_id,
    plant_id: session.plant_id,
    revisit_at: overrides.revisit_at || draft.revisit_at || prev.revisit_at,
    revisit_target: overrides.revisit_target || draft.revisit_target || prev.revisit_target,
    previous_prediction: overrides.previous_prediction || draft.previous_prediction || prev.previous_prediction,
    opening_prompt: overrides.opening_prompt || draft.opening_prompt || prev.opening_prompt,
    photo_refs: overrides.photo_refs || draft.photo_refs || prev.photo_refs || [],
    updated_at: typeof nowIso === 'function' ? nowIso() : nowIso
  };
  store.hooks[session.plant_id] = hook;
  return hook;
}

function emitAfterConfirm(store, session, nowIso, hookOverrides) {
  const hook = persistHook(session, store, nowIso, hookOverrides);
  const task = buildTask(session, store, nowIso);
  const handover = buildHandover(session, store, nowIso);
  return { hook, task, handover };
}

function publicTask(task) {
  if (!task) return null;
  return {
    task_id: task.task_id,
    title: task.title,
    due_time: task.due_time || task.due_at,
    assignee_role_or_id: task.assignee_role_or_id || task.assignee_id || 'caregiver',
    support_needed: task.support_needed,
    opening_prompt: task.opening_prompt,
    source_activity_id: task.source_activity_id || task.source_id,
    resident_id: task.resident_id || null,
    plant_id: task.plant_id || null,
    module: 'plantcog'
  };
}

function publicHandover(item) {
  if (!item) return null;
  return {
    participation_summary: item.participation_summary,
    interaction_summary: item.interaction_summary,
    completed_action: item.completed_action,
    next_step: item.next_step,
    source_activity_id: item.source_activity_id || item.source_id,
    resident_id: item.resident_id || null,
    plant_id: item.plant_id || null,
    family_output: false,
    module: 'plantcog'
  };
}

function publicPattern(pattern) {
  if (!pattern) return null;
  const range = pattern.time_range;
  const timeRange = typeof range === 'string'
    ? range
    : (range?.start && range?.end ? `${range.start}/${range.end}` : null);
  return {
    record_type: 'pattern',
    pattern_id: pattern.pattern_id,
    pattern_type: pattern.pattern_type || pattern.type,
    time_range: timeRange,
    observation_count: pattern.observation_count,
    supporting_activity_ids: pattern.supporting_activity_ids || [],
    summary: pattern.summary,
    human_confirmed: pattern.human_confirmed === true || pattern.status === 'confirmed',
    resident_id: pattern.elder_id,
    module: 'plantcog'
  };
}

function publicSessionUpdate(session) {
  if (!session) return null;
  const review = session.review || {};
  const part = review.participation;
  if (review.status !== 'confirmed' || !part || part.human_confirmed !== true) return null;
  return {
    record_type: 'session_support',
    source_activity_id: session.session_id,
    resident_id: session.elder_id || null,
    plant_id: session.plant_id || null,
    confirmed_at: part.confirmed_at || review.confirmed_at || null,
    confirmed_summary: review.confirmed_summary || '',
    participation_summary: part.summary || '',
    blocks: (part.blocks || []).map((item) => ({
      block: item.block,
      support_level: item.support_level,
      support_code: item.support_code,
      label_cn: item.label_cn
    })),
    human_confirmed: true,
    note: '本次园艺活动所需支持，供健康计划直接更新；不是认知诊断',
    module: 'plantcog'
  };
}

function buildExport(store) {
  const tasks = Object.values(store.tasks || {}).map(publicTask);
  const handovers = Object.values(store.handovers || {}).map(publicHandover);
  const sessionUpdates = Object.values(store.sessions || {}).map(publicSessionUpdate).filter(Boolean);
  return {
    module: 'plantcog',
    contract_version: '0.4',
    generated_at: new Date().toISOString(),
    routing_notes: [
      '护工确认后，本次参与情况进入健康计划（record_type=session_support）',
      '未确认的 AI 推断不进入正式记录',
      '不是认知诊断；健康计划按本次所需支持更新即可',
      '本版不输出跨次模式',
      '园艺模块第一阶段不自动进入家属总结'
    ],
    to_caregiver_work_schedule: tasks,
    to_handover_report: handovers,
    to_care_plan_co_creation: sessionUpdates
  };
}

module.exports = {
  emitAfterConfirm,
  buildExport,
  publicTask,
  publicHandover,
  publicPattern,
  publicSessionUpdate
};
