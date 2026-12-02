'use strict';

const BLOCKS = ['observe', 'recall', 'sense', 'decide', 'predict'];
const BLOCK_CN = {
  observe: '观察',
  recall: '回忆',
  sense: '感知',
  decide: '决定',
  predict: '预测'
};
const CODE = {
  2: 'independent',
  1: 'guided',
  0: 'assisted_or_incomplete'
};
const CODE_CN = {
  2: '独立完成',
  1: '引导后完成',
  0: '需要较多协助 / 未完成'
};

function normalizeLevel(value) {
  const n = Number(value);
  if (n === 2 || n === 1 || n === 0) return n;
  return null;
}

function joinCn(names) {
  if (!names.length) return '';
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]}和${names[1]}`;
  return `${names.slice(0, -1).join('、')}和${names[names.length - 1]}`;
}

function summaryFromItems(items) {
  if (!items.length) return '';
  const independent = items.filter((i) => i.support_level === 2).map((i) => BLOCK_CN[i.block] || i.block);
  const guided = items.filter((i) => i.support_level === 1).map((i) => BLOCK_CN[i.block] || i.block);
  const assisted = items.filter((i) => i.support_level === 0).map((i) => BLOCK_CN[i.block] || i.block);
  const head = assisted.length === 0
    ? `本次 ${items.length} 个环节均完成`
    : `本次记录 ${items.length} 个环节`;
  const bits = [];
  if (independent.length) bits.push(`${joinCn(independent)}可独立完成`);
  if (guided.length) bits.push(`${joinCn(guided)}在护工引导后完成`);
  if (assisted.length) bits.push(`${joinCn(assisted)}需要较多协助或未完成`);
  if (!bits.length) return `${head}。`;
  const glue = assisted.length === 0 ? '，其中' : '：';
  return `${head}${glue}${bits.join('，')}。`;
}

function collectFromSession(session) {
  const latest = {};
  for (const event of session.events || []) {
    if (event.event_type !== 'response') continue;
    if (!BLOCKS.includes(event.block)) continue;
    const level = normalizeLevel(event.payload?.support_level);
    if (level === null) continue;
    latest[event.block] = {
      block: event.block,
      support_level: level,
      support_code: CODE[level],
      label_cn: CODE_CN[level],
      response_text: event.payload?.response_text || event.payload?.response || ''
    };
  }
  const items = BLOCKS.map((block) => latest[block]).filter(Boolean);
  return {
    status: 'draft',
    human_confirmed: false,
    blocks: items,
    summary: summaryFromItems(items)
  };
}

function confirmParticipation(draft, nowIso) {
  if (!draft) return null;
  return {
    ...draft,
    status: 'confirmed',
    human_confirmed: true,
    confirmed_at: typeof nowIso === 'function' ? nowIso() : nowIso
  };
}

module.exports = {
  BLOCKS,
  BLOCK_CN,
  CODE,
  CODE_CN,
  collectFromSession,
  confirmParticipation
};
