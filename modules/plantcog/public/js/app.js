const PLANT_ID = 'P-MINT-01';
const app = document.getElementById('app');
const catalog = document.getElementById('screenCatalog');
const apiHealth = document.getElementById('apiHealth');

const SCREENS = [
  ['植物主页', 'plant'],
  ['拍照上传', 'upload'],
  ['AI对比确认', 'compare'],
  ['引导式活动', 'activity'],
  ['护工确认', 'review'],
  ['交接', 'routed']
];

const state = {
  screen: 'plant',
  role: 'elder',
  plantBundle: null,
  session: null,
  plan: null,
  step: 0,
  supportLevel: 0,
  currentPrompt: '',
  choice: null,
  uploadStatus: 'idle', // idle|uploading|uploaded|failed
  uploadedPhoto: null,
  aiStatus: 'not_requested', // not_requested|loading|candidate_ready|failed
  comparison: null,
  selectedCandidateId: null,
  review: null,
  selectedFactIds: [],
  editedSummary: '',
  routed: { task: null, handover: null, hook: null },
  exportBundle: null,
  busy: false,
  error: null,
  voiceListening: false,
  voiceHint: '',
  carePlan: null,
  careSpoken: '',
  careDate: null,
  careDateIso: null,
  calendarOpen: false,
  albumOpen: false,
  album: null,
  albumDate: null,
  albumYear: null,
  albumMonth: null,
  postponeOpen: false,
  postponeDateIso: null,
  postponeTime: '15:00',
  postponeYear: null,
  postponeMonth: null,
  stageSupport: null
};

const BLOCK_LABEL = {
  observe: '观察', recall: '回忆', sense: '感知',
  decide: '决定', act: '行动', predict: '预测'
};

const BLOCK_OPTIONS = {
  observe: ['这片叶子好像打开了一点', '好像差不多', '还不太确定'],
  recall: ['先不动它，等几天看看', '好像浇过水了', '不太记得了'],
  sense: ['有一点干', '感觉刚好', '有点湿'],
  decide: ['今天浇一点水', '今天先不浇', '请护工一起再检查'],
  act: ['已浇少量水（护工在旁）', '需要护工帮忙完成', '先暂停'],
  predict: ['应该会再展开一点', '差不多就这样', '说不准']
};

const BLOCK_OPTIONS_ATTENTION = {
  observe: ['叶子有点软、耷拉下来了', '有些叶子发黄了', '好像还好，不太确定'],
  recall: ['上次好像精神一点', '差不多这样', '不太记得了'],
  sense: ['有一点干', '感觉刚好', '有点湿'],
  decide: ['今天浇一点水', '今天先不浇，再观察', '请护工一起再检查'],
  act: ['已浇少量水（护工在旁）', '需要护工帮忙完成', '先暂停'],
  predict: ['应该会精神一点', '还要再看看', '说不准']
};

const icon = {
  home: '⌂', people: '♧', capture: '＋', plan: '✦', report: '▤',
  garden: '❧', bell: '♢', note: '⌑', ai: '✦', calendar: '◫'
};

function tidyOpening(text) {
  return String(text || '')
    .replace(/[「」『』“”"]/g, '')
    .replace(/。{2,}/g, '。')
    .trim();
}

function tag(kind, text) {
  return `<span class="tag ${kind}">${text}</span>`;
}

function topStatus() {
  return `<div class="statusbar"><span>9:41</span><span class="status-icons">▮▮▮　◔　<i></i></span></div>`;
}

function header(title, subtitle = '', backTo = null) {
  const back = backTo
    ? `<button class="back-button" data-nav="${backTo}" aria-label="返回">‹</button>`
    : '';
  return `<div class="page-header">
    <div class="${backTo ? 'title-with-back' : ''}">${back}<div><h2>${title}</h2>${subtitle ? `<p>${subtitle}</p>` : ''}</div></div>
    <span class="header-icon app-icon" aria-label="PlantCog"><img src="/img/plantcog-icon.png?v=3" alt="PlantCog" /></span>
  </div>`;
}

function bottomNav(active) {
  const tabs = [
    ['plant', icon.garden, '植物'],
    ['upload', icon.capture, '拍照'],
    ['activity', icon.plan, '活动'],
    ['review', icon.note, '确认'],
    ['routed', icon.report, '交接']
  ];
  return `<nav class="bottom-nav" aria-label="底部导航">${tabs.map(([id, ico, name]) => `
    <button class="nav-item ${active === id ? 'is-active' : ''}" data-nav="${id}"><b>${ico}</b><span>${name}</span></button>`).join('')}</nav>`;
}

function layout(content, active, extraClass = '', actionsHtml = '') {
  const actions = actionsHtml
    ? `<div class="screen-actions">${actionsHtml}</div>`
    : '';
  const padClass = actionsHtml ? 'garden-hub' : '';
  return `<section class="screen ${extraClass} ${padClass}"><main class="screen-content">${topStatus()}${content}</main>${actions}${bottomNav(active)}</section>`;
}

function banner(kind, text) {
  return text ? `<div class="state-banner ${kind}">${text}</div>` : '';
}

function supportLabel(level) {
  return ['开放提问', '聚焦提示', '选项支持', '护工协助'][level] || `L${level}`;
}

async function refreshPlant() {
  state.plantBundle = await gardenPlantsApi.get(PLANT_ID);
}

async function ensureSession() {
  if (state.session?.session_id && state.session.status === 'in_progress') {
    return state.session;
  }
  const plant = state.plantBundle?.plant;
  const created = await gardenSessionsApi.create({
    plant_id: PLANT_ID,
    elder_id: plant?.elder_id,
    caregiver_id: plant?.caregiver_id
  });
  state.session = created.session || await gardenSessionsApi.get(created.session_id);
  state.plan = null;
  state.step = 0;
  state.supportLevel = 0;
  state.stageSupport = null;
  state.choice = null;
  state.uploadStatus = 'idle';
  state.uploadedPhoto = null;
  state.aiStatus = 'not_requested';
  state.comparison = null;
  state.selectedCandidateId = null;
  state.review = null;
  state.routed = { task: null, handover: null, hook: null };
  return state.session;
}

function defaultPromptFor(block) {
  if (block.prompt) return block.prompt;
  if (block.type === 'sense') {
    if (block.task === 'smell_leaf') return '轻轻闻一闻叶子，味道怎么样？';
    return '摸摸土壤表面，感觉怎么样？';
  }
  if (block.type === 'decide') return '今天你想怎么照料它？';
  if (block.type === 'act') return '好，我们一起完成照料动作。';
  return '请继续这一步。';
}

function careNeedsAttention() {
  const overall = state.plan?.care_overall
    || state.comparison?.care_assessment?.overall
    || state.session?.care_assessment?.overall;
  const label = state.plan?.care_summary
    || state.comparison?.care_assessment?.overall_label
    || state.session?.care_assessment?.overall_label
    || '';
  return overall === 'needs_attention' || /蔫|黄|下垂|干枯|萎/.test(label);
}

function optionsForBlock(block) {
  if (block.type === 'observe' || block.type === 'sense' || block.type === 'predict' || block.type === 'recall') return [];
  if (block.type === 'decide') return carePlanOptions();
  if (Array.isArray(block.options) && block.options.length) return block.options;
  const pack = careNeedsAttention() ? BLOCK_OPTIONS_ATTENTION : BLOCK_OPTIONS;
  return pack[block.type] || BLOCK_OPTIONS[block.type] || ['继续', '跳过'];
}

function careSnapshot() {
  return state.comparison?.care_assessment
    || state.session?.care_assessment
    || {};
}

function phraseFromCandidates(dimension, fallback) {
  const list = state.comparison?.candidate_observations || [];
  const hit = list.find((c) => c.dimension === dimension && c.text);
  if (!hit) return fallback;
  const text = String(hit.text).replace(/^看看/, '').trim();
  return text.length > 22 ? fallback : text;
}

function observeDimensions() {
  const attention = careNeedsAttention();
  const care = careSnapshot();
  const rows = attention
    ? [
      ['leaf_color', '叶色', '有些叶子发黄了'],
      ['leaf_posture', '叶姿', '叶子有点软、耷拉下来了'],
      ['soil_moisture', '土壤', '土面看起来偏干'],
      ['light', '光照', '窗边光要留意，别太晒']
    ]
    : [
      ['leaf_color', '叶色', '叶子颜色还绿'],
      ['leaf_posture', '叶姿', '叶子还挺着'],
      ['leaf_growth', '叶片', '新叶好像打开了一点'],
      ['light', '光照', care.light_hint || '窗边光还合适']
    ];
  return rows.map(([key, label, fallback]) => {
    const phrase = phraseFromCandidates(key, fallback);
    return { key, label, phrase, value: `${label}：${phrase}` };
  });
}

function senseDimensions() {
  const attention = careNeedsAttention();
  const rows = attention
    ? [
      ['moisture', '干湿', '摸起来有一点干'],
      ['touch', '触感', '叶子摸起来软软的'],
      ['smell', '气味', '味道淡了一点'],
      ['warmth', '盆温', '盆土不烫']
    ]
    : [
      ['moisture', '干湿', '土面感觉刚好'],
      ['touch', '触感', '叶子摸起来还挺'],
      ['smell', '气味', '味道还清'],
      ['warmth', '盆温', '盆土不烫']
    ];
  return rows.map(([key, label, phrase]) => ({
    key, label, phrase, value: `${label}：${phrase}`
  }));
}

function careActions() {
  return [
    { icon: '💧', label: '浇水' },
    { icon: '🌱', label: '松土' },
    { icon: '✂️', label: '修剪' },
    { icon: '🌿', label: '施肥' },
    { icon: '☀️', label: '日照' },
    { icon: '🪴', label: '换盆' },
    { icon: '🐛', label: '除虫' },
    { icon: '👀', label: '观察' }
  ];
}

function carePlanOptions() {
  return careActions().map((item) => item.label);
}

function revisitParts(value) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return null;
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][d.getDay()];
  const today = startOfDay(new Date());
  const diff = Math.round((startOfDay(d) - today) / 86400000);
  const when = diff === 0 ? '今天' : diff === 1 ? '明天' : diff === 2 ? '后天' : '';
  const pad = (n) => String(n).padStart(2, '0');
  return {
    month: `${d.getMonth() + 1}月`,
    day: String(d.getDate()),
    week,
    time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
    when
  };
}

function startOfDay(date) {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  return d;
}

function isRevisitOverdue(value) {
  const d = new Date(value);
  return !Number.isNaN(d.getTime()) && d.getTime() < Date.now();
}

function toRevisitIso(dateIso, time) {
  const [hours, minutes] = String(time || '15:00').split(':');
  const hh = String(hours || '15').padStart(2, '0');
  const mm = String(minutes || '00').padStart(2, '0');
  return `${dateIso}T${hh}:${mm}:00+08:00`;
}

function defaultPostponeDateIso() {
  const d = startOfDay(new Date());
  d.setDate(d.getDate() + 1);
  return albumDateKey(d);
}

function postponeTimes(preferred) {
  const times = ['09:00', '10:00', '11:00', '14:00', '15:00', '16:00'];
  if (preferred && !times.includes(preferred)) times.unshift(preferred);
  return times;
}

function postponeCalendarHtml() {
  const today = startOfDay(new Date());
  const year = state.postponeYear ?? today.getFullYear();
  const month = state.postponeMonth ?? today.getMonth();
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells = [];
  for (let i = 0; i < firstWeekday; i += 1) cells.push(null);
  for (let day = 1; day <= daysInMonth; day += 1) cells.push(new Date(year, month, day));
  while (cells.length % 7) cells.push(null);
  const weeks = ['日', '一', '二', '三', '四', '五', '六'];
  return `<section class="ios-cal" aria-label="选择新的复看日期">
    <div class="ios-cal-head">
      <button type="button" data-defer-nav="-1" aria-label="上个月">‹</button>
      <strong>${year}年${month + 1}月</strong>
      <button type="button" data-defer-nav="1" aria-label="下个月">›</button>
    </div>
    <div class="ios-cal-week">${weeks.map((w) => `<span>${w}</span>`).join('')}</div>
    <div class="ios-cal-grid">
      ${cells.map((date) => {
        if (!date) return '<span class="ios-cal-empty"></span>';
        const day = startOfDay(date);
        const key = albumDateKey(day);
        const selected = state.postponeDateIso === key;
        const isToday = day.getTime() === today.getTime();
        const past = day < today;
        return `<button type="button" class="ios-cal-day${selected ? ' is-selected' : ''}${isToday ? ' is-today' : ''}" data-defer-day="${key}" ${past ? 'disabled' : ''}>${day.getDate()}</button>`;
      }).join('')}
    </div>
  </section>`;
}

function postponePanelHtml() {
  if (!state.postponeOpen) return '';
  const times = postponeTimes(state.postponeTime);
  return `<div class="defer-panel">
    <p class="defer-panel-label">选择新的复看时间</p>
    <div class="chip-row defer-times">
      ${times.map((time) => `<button type="button" class="filter${state.postponeTime === time ? ' selected' : ''}" data-defer-time="${time}">${time}</button>`).join('')}
    </div>
    ${postponeCalendarHtml()}
  </div>`;
}

function formatCareDate(date) {
  const d = startOfDay(date);
  const today = startOfDay(new Date());
  const diff = Math.round((d - today) / 86400000);
  const dateText = `${d.getMonth() + 1}月${d.getDate()}日`;
  if (diff === 0) return `今天 · ${dateText}`;
  if (diff === 1) return `明天 · ${dateText}`;
  if (diff === 2) return `后天 · ${dateText}`;
  return `${d.getFullYear()}年${dateText}`;
}

function calendarCursor() {
  const today = new Date();
  return {
    year: state.calYear ?? today.getFullYear(),
    month: state.calMonth ?? today.getMonth()
  };
}

function iosCalendarHtml() {
  const { year, month } = calendarCursor();
  const today = startOfDay(new Date());
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells = [];
  for (let i = 0; i < firstWeekday; i += 1) cells.push(null);
  for (let day = 1; day <= daysInMonth; day += 1) cells.push(new Date(year, month, day));
  while (cells.length % 7) cells.push(null);
  const weeks = ['日', '一', '二', '三', '四', '五', '六'];
  return `<section class="ios-cal" aria-label="选择日期">
    <div class="ios-cal-head">
      <button type="button" data-cal-nav="-1" aria-label="上个月">‹</button>
      <strong>${year}年${month + 1}月</strong>
      <button type="button" data-cal-nav="1" aria-label="下个月">›</button>
    </div>
    <div class="ios-cal-week">${weeks.map((w) => `<span>${w}</span>`).join('')}</div>
    <div class="ios-cal-grid">
      ${cells.map((date) => {
        if (!date) return '<span class="ios-cal-empty"></span>';
        const day = startOfDay(date);
        const iso = `${day.getFullYear()}-${day.getMonth() + 1}-${day.getDate()}`;
        const label = formatCareDate(day);
        const selected = state.careDate === label;
        const isToday = day.getTime() === today.getTime();
        const past = day < today;
        return `<button type="button" class="ios-cal-day${selected ? ' is-selected' : ''}${isToday ? ' is-today' : ''}" data-cal-day="${iso}" ${past ? 'disabled' : ''}>${day.getDate()}</button>`;
      }).join('')}
    </div>
  </section>`;
}

function albumDateKey(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function albumCalendarHtml(days) {
  const today = new Date();
  const year = state.albumYear ?? today.getFullYear();
  const month = state.albumMonth ?? today.getMonth();
  const marked = new Set((days || []).map((d) => d.date));
  const firstWeekday = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const cells = [];
  for (let i = 0; i < firstWeekday; i += 1) cells.push(null);
  for (let day = 1; day <= daysInMonth; day += 1) cells.push(new Date(year, month, day));
  while (cells.length % 7) cells.push(null);
  const weeks = ['日', '一', '二', '三', '四', '五', '六'];
  return `<section class="ios-cal" aria-label="活动相册">
    <div class="ios-cal-head">
      <button type="button" data-album-nav="-1" aria-label="上个月">‹</button>
      <strong>${year}年${month + 1}月</strong>
      <button type="button" data-album-nav="1" aria-label="下个月">›</button>
    </div>
    <div class="ios-cal-week">${weeks.map((w) => `<span>${w}</span>`).join('')}</div>
    <div class="ios-cal-grid">
      ${cells.map((date) => {
        if (!date) return '<span class="ios-cal-empty"></span>';
        const key = albumDateKey(date);
        const selected = state.albumDate === key;
        const hasPhoto = marked.has(key);
        return `<button type="button" class="ios-cal-day${selected ? ' is-selected' : ''}${hasPhoto ? ' has-photo' : ''}" data-album-day="${key}">${date.getDate()}</button>`;
      }).join('')}
    </div>
  </section>`;
}

function albumPanel() {
  if (!state.albumOpen) return '';
  if (!state.album) {
    return `<article class="card album-panel"><div class="loading-block"><div class="spinner"></div>正在打开相册…</div></article>`;
  }
  const days = state.album.days || [];
  const day = days.find((item) => item.date === state.albumDate);
  const photos = day?.photos || [];
  const heading = state.albumDate
    ? `${Number(state.albumDate.slice(5, 7))}月${Number(state.albumDate.slice(8, 10))}日`
    : '点有标记的日期';
  return `<article class="card album-panel">
    <div class="section-heading"><h3>活动相册</h3><button type="button" class="text-button" data-action="close-album">收起</button></div>
    ${albumCalendarHtml(days)}
    <p class="muted album-day-label">${heading}</p>
    ${photos.length ? `<figure class="album-one">
      <img src="${photos[0].url}" alt="活动照片"/>
    </figure>` : `<p class="muted">${state.albumDate ? '这一天还没有活动照片' : '有圆点的日期有照片记录'}</p>`}
  </article>`;
}

function syncDecideChoice() {
  if (!state.carePlan) {
    state.choice = state.careDate || null;
    return;
  }
  state.choice = state.careDate ? `${state.carePlan} · ${state.careDate}` : state.carePlan;
}

function previousObservePhotoUrl() {
  return state.session?.previous_photo?.url
    || state.plantBundle?.previous_session?.current_photo?.url
    || '';
}

function caregiverObserveScript() {
  const plant = state.comparison?.care_assessment?.plant_name
    || state.plantBundle?.plant?.plant_name
    || '植物';
  const aspects = observeDimensions().map((d) => d.label).join('、');
  return `你可以这样说：我们来看看这盆${plant}。你可以留意${aspects}。看到什么，就直接说给我听。`;
}

function recallDimensions() {
  const hook = state.plantBundle?.next_hook || {};
  const shorten = (text) => {
    const value = String(text || '').trim();
    return value.length > 22 ? `${value.slice(0, 22)}…` : value;
  };
  return [
    {
      key: 'state',
      label: '状态',
      phrase: hook.revisit_target
        ? `上次的样子：${shorten(hook.revisit_target)}`
        : '上次这盆植物看起来怎么样'
    },
    {
      key: 'action',
      label: '做过的事',
      phrase: '上次对它做了什么，比如浇水、修剪'
    }
  ];
}

function caregiverRecallScript() {
  const plant = state.comparison?.care_assessment?.plant_name
    || state.plantBundle?.plant?.plant_name
    || '植物';
  return `你可以这样说：我们回忆一下上次这盆${plant}。它当时是什么状态，我们又对它做了什么。还记得的，就直接说给我听。`;
}
function caregiverSenseScript() {
  const plant = state.comparison?.care_assessment?.plant_name
    || state.plantBundle?.plant?.plant_name
    || '植物';
  const aspects = senseDimensions().map((d) => d.label).join('、');
  return `你可以这样说：我们来感受一下这盆${plant}。你可以留意${aspects}。感受到什么，就直接说给我听。`;
}

function activityPromptFor(block) {
  if (block.type === 'observe') return caregiverObserveScript();
  if (block.type === 'recall') return caregiverRecallScript();
  if (block.type === 'sense') return caregiverSenseScript();
  if (block.type === 'decide') return '点一项养护，也可以让老人自己说。要定日子再点日历。';
  if (block.type === 'predict') return '你觉得到了那天，这盆植物会怎么样？直接说就好。';
  return defaultPromptFor(block);
}

async function ensurePlan(force = false) {
  if (state.plan && !force) return state.plan;
  await ensureSession();
  state.plan = await gardenSessionsApi.getActivityPlan(state.session.session_id, {
    available_blocks: ['observe', 'recall', 'sense', 'decide', 'act', 'predict'],
    constraints: { max_blocks: 5, duration_minutes: 15 }
  });
  state.step = 0;
  state.supportLevel = 0;
  state.stageSupport = null;
  state.currentPrompt = defaultPromptFor(state.plan.blocks[0]);
  state.choice = null;
  return state.plan;
}

/* —— Screens —— */

function screenRole() {
  const content = `
    ${header('园艺共护')}
    <article class="capture-hero card"><h3>真实数据路径优先</h3></article>
    <div class="role-grid">
      <button class="role-card elder" data-role="elder"><h3>长者 / 现场活动</h3><p>打开植物 → 拍照 → 确认观察 → 引导活动</p></button>
      <button class="role-card care" data-role="caregiver"><h3>护工确认端</h3><p>审核 AI 草稿 → 确认事实 → 分流任务与交接</p></button>
    </div>
    <aside class="notice" style="margin-top:14px"><b>❧</b><span>前端不直连模型；图片经上传 API 入库；AI 结果须人工确认后才能分流。</span></aside>`;
  return layout(content, 'plant');
}

function screenPlant() {
  const b = state.plantBundle;
  if (!b) {
    return layout(`${header('植物主页')}<div class="loading-block"><div class="spinner"></div>正在加载植物信息…</div>`, 'plant');
  }
  const plant = b.plant;
  const hook = b.next_hook;
  const prev = b.previous_session;
  const when = hook ? revisitParts(hook.revisit_at) : null;
  const overdue = hook ? isRevisitOverdue(hook.revisit_at) : false;
  const revisitHtml = when ? `
    <div class="revisit-card${overdue ? ' is-overdue' : ''}">
      <div class="revisit-date"><span>${when.month}</span><b>${when.day}</b></div>
      <div class="revisit-copy">
        <em>${overdue ? '已过期 · ' : when.when ? when.when + ' · ' : ''}复看</em>
        <strong>${when.week} ${when.time}</strong>
      </div>
      ${overdue ? `<button type="button" class="revisit-defer" data-action="${state.postponeOpen ? 'cancel-postpone' : 'open-postpone'}">${state.postponeOpen ? '收起' : '延期'}</button>` : ''}
    </div>
    ${postponePanelHtml()}
    ${state.postponeOpen ? '' : `<p class="revisit-predict"><span>上次预测</span>${hook.previous_prediction || '—'}</p>`}` : '';
  const content = `
    ${header('植物主页', `${plant.elder_name} · 园艺接续`)}
    ${banner('err', state.error)}
    ${state.postponeOpen ? '' : `
    <article class="garden-hero card">
      <div class="garden-hero-top"><span class="hero-plant-photo"><img src="/img/plant-mint-thumb.jpg" alt="${plant.plant_name}" /></span><div><p>今日植物</p><h3>${plant.plant_name}</h3></div><button type="button" class="hero-album" data-action="open-album">相册</button></div>
      <p>${plant.plant_location}</p>
      <div class="garden-goal"><strong>安全约束</strong><span>${(plant.safety_constraints || []).join('；')}</span></div>
    </article>
    ${albumPanel()}`}
    ${hook ? `
      <article class="hook-banner card">
        <p class="hook-kicker">${state.postponeOpen ? '延期复看' : '下次接续'}</p>
        <h4>${hook.revisit_target}</h4>
        ${state.postponeOpen ? '' : `<p>「${tidyOpening(hook.opening_prompt)}」</p>`}
        ${revisitHtml}
        ${state.postponeOpen ? '' : `<button class="button primary hook-start" data-action="start-session">开始会话并拍照</button>`}
      </article>` : `${banner('warn', '暂无下次接续安排')}${state.postponeOpen ? '' : `<button class="button primary hook-start" data-action="start-session" style="width:100%;margin-top:12px">开始会话并拍照</button>`}`}
    ${state.postponeOpen ? '' : `
    ${prev ? `
      <article class="prev-card card">
        <h4>上次活动</h4>
        <p>${prev.summary || '已完成'}</p>
        <figure class="photo-frame prev-photo"><img src="${prev.current_photo?.url || ''}" alt="上次活动照片"/></figure>
      </article>` : ''}`}`;
  return layout(content, 'plant', '', state.postponeOpen ? `
    <button class="button" data-action="cancel-postpone">取消</button>
    <button class="button primary" data-action="save-postpone">确认延期</button>
  ` : '');
}

function screenUpload() {
  const prevUrl = state.session?.previous_photo?.url
    || state.plantBundle?.previous_session?.current_photo?.url
    || '';
  const statusMap = {
    idle: ['info', '选择或拍摄植物特写（尽量不含人脸）'],
    uploading: ['info', '正在上传到对象存储（本地 uploads）…'],
    uploaded: ['ok', ''],
    failed: ['err', state.error || '上传失败，请重试']
  };
  const [kind, msg] = statusMap[state.uploadStatus] || statusMap.idle;
  const content = `
    ${header('拍照上传', '为本次活动拍一张植物照片', 'plant')}
    ${banner(kind, msg)}
    <div class="photo-compare">
      <figure class="photo-frame"><img src="${prevUrl}" alt="上次"/></figure>
      <figure class="photo-frame">${state.uploadedPhoto?.url
        ? `<img src="${state.uploadedPhoto.url}" alt="本次"/>`
        : `<div class="loading-block photo-wait">等待本次照片</div>`}</figure>
    </div>
    <div class="upload-box">
      <strong>上传真实图片</strong>
      <input id="photoInput" type="file" accept="image/*" capture="environment" />
      <button class="button primary" data-action="pick-photo" ${state.uploadStatus === 'uploading' ? 'disabled' : ''}>选择 / 拍摄</button>
    </div>
    <aside class="notice"><b>✦</b><span>隐私：原型优先植物特写；AI key 仅在服务端。</span></aside>`;
  return layout(content, 'upload', '', `
    <button class="button" data-nav="plant">返回</button>
    <button class="button primary" data-action="goto-compare" ${state.uploadStatus === 'uploaded' ? '' : 'disabled'}>对比观察</button>
  `);
}

function screenCompare() {
  const prevUrl = state.session?.previous_photo?.url
    || state.plantBundle?.previous_session?.current_photo?.url
    || '';
  const nowUrl = state.uploadedPhoto?.url || '';
  let body = '';
  if (state.aiStatus === 'loading') {
    body = `<div class="loading-block"><div class="spinner"></div>正在识别植物并分析养护情况…</div>`;
  } else if (state.aiStatus === 'failed') {
    body = `
      ${banner('warn', `识别失败 — 活动仍可继续。${state.error ? `（${state.error}）` : ''}`)}
      <div class="choice-list">
        ${(BLOCK_OPTIONS_ATTENTION.observe).map((opt) => `
          <button class="choice-btn ${state.choice === opt ? 'selected' : ''}" data-manual-obs="${encodeURIComponent(opt)}">${opt}</button>
        `).join('')}
      </div>`;
  } else if (state.aiStatus === 'candidate_ready') {
    const careA = state.comparison?.care_assessment;
    const prep = careA?.activity_prep || state.comparison?.activity_plan_draft;
    const top = state.comparison?.plant_identifications?.current?.results?.[0];
    body = `
      ${banner('info', '养护情况为候选，开始活动后由长者在引导中确认')}
      ${careA ? `<article class="route-card card" style="margin-top:10px">
        <div class="route-top"><h3>养护情况</h3>${tag('ai', '待确认')}</div>
        <h4>${careA.plant_name || top?.name || '植物'}</h4>
        <p>${careA.overall_label || ''}</p>
        <p class="muted">叶片关注：${careA.leaf_focus || '—'}</p>
        <p class="muted">浇水提示：${careA.watering_hint || '—'}</p>
        <p class="muted">光照提示：${careA.light_hint || '—'}</p>
      </article>` : ''}
      ${prep ? `<article class="route-card card">
        <div class="route-top"><h3>本次活动准备</h3>${tag('confirmed', '已生成')}</div>
        <p class="opening-quote">「${tidyOpening(prep.opening_prompt || '')}」</p>
      </article>` : ''}`;
  } else {
    body = '';
  }

  const content = `
    ${header('养护分析', '识别 · 养护 · 活动准备', 'upload')}
    <div class="photo-compare">
      <figure class="photo-frame"><img src="${prevUrl}" alt="上次"/><figcaption>上次</figcaption></figure>
      <figure class="photo-frame"><img src="${nowUrl}" alt="本次"/><figcaption>本次</figcaption></figure>
    </div>
    ${body}`;
  const canStart = state.aiStatus === 'candidate_ready'
    || (state.aiStatus === 'failed' && state.choice);
  return layout(content, 'upload', '', `
    <button class="button" data-action="run-compare" ${state.aiStatus === 'loading' ? 'disabled' : ''}>${state.aiStatus === 'candidate_ready' ? '重新分析' : '分析养护情况'}</button>
    <button class="button primary" data-action="confirm-obs" ${canStart ? '' : 'disabled'}>确认并开始活动</button>
  `);
}

function escapeHtml(text) {
  return String(text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function speechCapture(placeholder, value) {
  const text = value !== undefined ? value : (state.choice || '');
  return `
    <label class="speak-edit">
      <span>识别结果，可以改</span>
      <textarea id="spokenEdit" rows="3" placeholder="${escapeHtml(placeholder)}">${escapeHtml(text)}</textarea>
    </label>
    <div class="scaffold-row">
      <button class="button primary" data-action="voice-input">${state.voiceListening ? '结束识别' : '开始说'}</button>
      <span>${state.voiceHint || '说完可以在上面改字，再保存'}</span>
    </div>`;
}

function screenActivity() {
  if (!state.plan) {
    return layout(`${header('引导式活动')}<div class="loading-block"><div class="spinner"></div>加载 activity-plan…</div>`, 'activity');
  }
  const blocks = state.plan.blocks;
  const step = Math.min(state.step, blocks.length - 1);
  const block = blocks[step];
  const careHint = state.comparison?.care_assessment?.overall_label
    || state.session?.care_assessment?.overall_label
    || state.plan?.care_summary
    || '';
  const progress = blocks.map((b, i) =>
    `<span class="step-dot ${i < step ? 'done' : ''} ${i === step ? 'current' : ''}">${BLOCK_LABEL[b.type] || b.type}</span>`
  ).join('');
  const plantName = state.comparison?.care_assessment?.plant_name
    || state.plantBundle?.plant?.plant_name
    || '植物';
  const prompt = activityPromptFor(block);

  let body = '';
  if (block.type === 'observe') {
    body = `
      <div class="section-heading"><h3>可以提示这些方面</h3><span>给护工</span></div>
      <ul class="aspect-hints">
        ${observeDimensions().map((row) => `<li><b>${row.label}</b><span>${row.phrase}</span></li>`).join('')}
      </ul>
      <div class="section-heading"><h3>老人说的</h3><span>语音记录</span></div>
      ${speechCapture('请老人直接说看到了什么。识别后可以在这里改。')}`;
  } else if (block.type === 'recall') {
    const prevUrl = previousObservePhotoUrl();
    body = `
      <figure class="recall-photo photo-frame">
        ${prevUrl ? `<img src="${prevUrl}" alt="上次观察照片"/>` : `<div class="loading-block">还没有上次照片</div>`}
        <figcaption>上次观察的照片</figcaption>
      </figure>
      <div class="section-heading"><h3>可以回忆这些方面</h3><span>给护工</span></div>
      <ul class="aspect-hints">
        ${recallDimensions().map((row) => `<li><b>${row.label}</b><span>${row.phrase}</span></li>`).join('')}
      </ul>
      <div class="section-heading"><h3>老人说的</h3><span>语音记录</span></div>
      ${speechCapture('请老人直接说还记得什么。识别后可以在这里改。')}`;
  } else if (block.type === 'sense') {
    body = `
      <div class="section-heading"><h3>可以提示这些方面</h3><span>给护工</span></div>
      <ul class="aspect-hints">
        ${senseDimensions().map((row) => `<li><b>${row.label}</b><span>${row.phrase}</span></li>`).join('')}
      </ul>
      <div class="section-heading"><h3>老人说的</h3><span>语音记录</span></div>
      ${speechCapture('请老人直接说感受到了什么。识别后可以在这里改。')}`;
  } else if (block.type === 'decide') {
    const pickedDate = state.careDate ? `已选 ${state.careDate}` : '点开选择日期';
    body = `
      <div class="section-heading"><h3>养护计划</h3><span>点选</span></div>
      <section class="care-grid">
        ${careActions().map((item) => `
          <button class="care-action ${state.carePlan === item.label ? 'selected' : ''}" data-care="${encodeURIComponent(item.label)}">
            <i aria-hidden="true">${item.icon}</i>
            <span>${item.label}</span>
          </button>`).join('')}
      </section>
      <button class="button calendar-toggle" data-action="toggle-calendar">${state.calendarOpen ? '收起日历' : '日历'} · ${pickedDate}</button>
      ${state.calendarOpen ? iosCalendarHtml() : ''}
      <div class="section-heading"><h3>老人说的</h3><span>语音记录</span></div>
      ${speechCapture('也可以直接说，比如浇水。识别后可以改。', state.careSpoken || '')}`;
  } else if (block.type === 'predict') {
    body = `
      <div class="section-heading"><h3>长者来说</h3><span>语音</span></div>
      ${speechCapture('请直接说出预测。识别后可以在这里改。')}`;
  } else {
    const options = optionsForBlock(block);
    body = `
      <div class="section-heading"><h3>长者回应</h3><span>点选</span></div>
      <section class="choice-list">
        ${options.map((opt) => `
          <button class="choice-btn ${state.choice === opt ? 'selected' : ''}" data-choice="${encodeURIComponent(opt)}">${opt}</button>
        `).join('')}
      </section>`;
  }

  const voiceRow = (block.type === 'predict' || block.type === 'observe' || block.type === 'sense' || block.type === 'recall' || block.type === 'decide')
    ? ''
    : `<div class="scaffold-row">
        <button class="button" data-action="voice-input">${state.voiceListening ? '结束识别' : '语音识别'}</button>
        <span>${state.voiceHint || '也可以说话，识别后会对应到上面的用语'}</span>
      </div>`;

  const content = `
    ${header('引导式活动', `${step + 1}/${blocks.length} · ${BLOCK_LABEL[block.type] || block.type}`, 'compare')}
    ${careHint ? banner(careNeedsAttention() ? 'warn' : 'info', `基于养护分析：${careHint}`) : ''}
    <div class="step-rail">${progress}</div>
    <article class="prompt-card card">
      <div class="prompt-meta"><strong>${BLOCK_LABEL[block.type] || block.type}</strong>${block.type === 'observe' || block.type === 'sense' || block.type === 'recall' ? tag('confirmed', '护工提示') : tag('ai', plantName)}</div>
      <h3>${prompt}</h3>
    </article>
    ${body}
    ${voiceRow}
    <div class="support-pick">
      <p>这一段需要多少帮助</p>
      <div class="support-pick-grid">
        <button type="button" class="${state.stageSupport === 2 ? 'is-selected' : ''}" data-support="2">独立完成</button>
        <button type="button" class="${state.stageSupport === 1 ? 'is-selected' : ''}" data-support="1">引导后完成</button>
        <button type="button" class="${state.stageSupport === 0 ? 'is-selected' : ''}" data-support="0">需要较多协助 / 未完成</button>
      </div>
    </div>`;
  return layout(content, 'activity', 'garden-flow', `
    <button class="button" data-action="act-prev" ${step === 0 ? 'disabled' : ''}>上一步</button>
    <button class="button primary" data-action="act-next">${step >= blocks.length - 1 ? '完成会话' : '保存并下一步'}</button>
  `);
}

function dimensionLabelCn(dimension) {
  return ({
    leaf_growth: '叶片',
    leaf_color: '叶色',
    leaf_posture: '叶姿',
    soil_moisture: '土壤',
    watering: '浇水',
    light: '光照',
    light_exposure: '光照',
    pest_check: '病虫',
    sensory: '感知',
    species: '种类',
    compare: '对比',
    observe_prompt: '开场',
    observe: '观察',
    elder_observe: '观察',
    other: '其他'
  })[dimension] || dimension || '观察';
}

function sessionStatusLabel(status) {
  return ({
    in_progress: '进行中',
    awaiting_review: '待护工确认',
    completed: '已完成',
    confirmed: '已确认'
  })[status] || status || '—';
}

function friendlySessionId(id) {
  if (!id) return '—';
  // GA_20260820_011 → 8月20日 · 第11次
  const m = String(id).match(/GA[_-]?(\d{4})(\d{2})(\d{2})[_-]?(\d+)/i);
  if (m) {
    return `${Number(m[2])}月${Number(m[3])}日 · 第${Number(m[4])}次`;
  }
  return id;
}

function screenReview() {
  const review = state.review;
  if (!review) {
    return layout(`${header('护工确认')}${banner('warn', '请先完成活动会话')}<button class="button" data-nav="activity" style="margin-top:12px;width:100%">去活动</button>`, 'review');
  }
  const facts = review.confirmed_activity_facts || [];
  const content = `
    ${header('护工确认', '草稿审核 · 确认后可交接', 'activity')}
    ${banner(review.status === 'confirmed' ? 'ok' : 'info', review.status === 'confirmed' ? '已确认，可交接' : '确认前不会写入任务与交接')}
    <article class="source-preview card garden-confirm">
      <div class="photo-pair">
        <div><span>本次活动</span><b>${friendlySessionId(state.session?.session_id)}</b></div>
        <div><span>当前状态</span><b>${sessionStatusLabel(state.session?.status || review.status)}</b></div>
      </div>
      <div class="source-copy"><h4>AI 草稿摘要</h4><p>${review.ai_draft_summary || '—'}</p>${tag('ai', '待确认')}</div>
    </article>
    <div class="section-heading"><h3>确认事实</h3>${tag('confirmed', '可勾选')}</div>
    <article class="field-list card">
      ${facts.map((f) => `
        <div class="fact-check">
          <input type="checkbox" data-fact="${f.fact_id}" ${state.selectedFactIds.includes(f.fact_id) ? 'checked' : ''}/>
          <label>${f.text}</label>
        </div>
      `).join('') || '<div class="field-row"><span>暂无候选事实</span></div>'}
    </article>
    <div class="section-heading"><h3>本次活动参与情况</h3></div>
    <article class="card participation-card">
      ${(review.participation?.blocks || []).map((item) => `
        <div class="participation-row"><span>${BLOCK_LABEL[item.block] || item.block}</span><b>${item.label_cn || ''}</b></div>
      `).join('') || '<div class="participation-row"><span>本轮尚未记录帮助程度</span></div>'}
      ${review.participation?.summary ? `<p class="participation-summary">${review.participation.summary}</p>` : ''}
    </article>
    <div class="section-heading"><h3>编辑摘要</h3></div>
    <textarea id="summaryEdit" style="width:100%;min-height:88px;padding:12px;border:1px solid #e3ebea;border-radius:14px;font:inherit;font-size:12px;line-height:1.5;color:#35595c">${state.editedSummary || review.ai_draft_summary || ''}</textarea>`;
  return layout(content, 'review', 'draft-screen', `
    <button class="button" data-nav="activity">返回</button>
    <button class="button primary" data-action="confirm-review" ${review.status === 'confirmed' ? 'disabled' : ''}>确认并保存下次接续</button>
  `);
}

function formatDateTimeCn(value) {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getMonth() + 1}月${d.getDate()}日 ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function blockLabelCn(type) {
  return BLOCK_LABEL[type] || type || '步骤';
}

function formatScaffoldTrace(trace) {
  if (!trace?.length) return '本轮未使用额外提示';
  return trace.map((t) => `${blockLabelCn(t.block)} · ${supportLabel(t.support_level)}`).join('；');
}

function screenRouted() {
  const { task, handover, hook } = state.routed;
  const taskBody = task?.task || task;
  const hand = handover?.handover || handover;
  const content = `
    ${header('交接', '任务 · 院内交接 · 下次接续', 'review')}
    ${!task && !handover
      ? banner('warn', '确认护工审核后，即可生成任务与院内交接')
      : banner('ok', '已生成，其他模块可直接读取')}
    ${hook ? `
      <article class="route-card card">
        <div class="route-top"><h3>下次接续</h3>${tag('confirmed', '已保存')}</div>
        <h4>${hook.revisit_target || '继续观察植物变化'}</h4>
        <p class="opening-quote">「${tidyOpening(hook.opening_prompt || '')}」</p>
        <p class="muted">建议时间：${formatDateTimeCn(hook.revisit_at)}</p>
      </article>` : ''}
    ${taskBody ? `
      <article class="route-card card">
        <div class="route-top"><h3>护工任务</h3>${tag('attention', '待执行')}</div>
        <h4>${taskBody.title || '两天后陪同复看'}</h4>
        <p class="muted">截止：${formatDateTimeCn(taskBody.due_time || taskBody.due_at)}</p>
        <p class="muted">准备：${taskBody.support_needed || '准备上次照片'}</p>
      </article>` : ''}
    ${hand ? `
      <article class="route-card card">
        <div class="route-top"><h3>院内交接</h3>${tag('neutral', '仅院内')}</div>
        <p>${hand.participation_summary || ''}</p>
        <p>${friendlyHandoverDetail(hand.interaction_summary)}</p>
        <p><b>${hand.completed_action || ''}</b> ${hand.next_step || ''}</p>
      </article>` : ''}
    ${state.review?.status === 'confirmed' && state.review?.participation?.human_confirmed ? `
      <article class="route-card card">
        <div class="route-top"><h3>送给健康计划</h3>${tag('confirmed', '本次已更新')}</div>
        <p>${state.review.participation.summary || ''}</p>
        <p class="muted">${(state.review.participation.blocks || []).map((b) => `${BLOCK_LABEL[b.block] || b.block}：${b.label_cn}`).join(' · ')}</p>
      </article>` : ''}
    <aside class="notice"><b>❧</b><span>护工确认后，本次参与情况会直接给健康计划。</span></aside>`;
  return layout(content, 'routed', '', `
    <button class="button" data-action="route-all" ${state.review?.status === 'confirmed' && !task ? '' : 'disabled'}>生成任务与交接</button>
    <button class="button primary" data-action="reload-plant">回到植物主页</button>
  `);
}

function friendlyHandoverDetail(text) {
  if (!text) return '';
  // observe:L0; recall:L1 → 观察 · 开放提问；回忆 · 聚焦提示
  if (/:\s*L\d/i.test(text)) {
    return text.split(/[;；]/).map((part) => {
      const m = part.trim().match(/^([a-z_]+)\s*:\s*L?(\d+)/i);
      if (!m) return part.trim();
      return `${blockLabelCn(m[1])} · ${supportLabel(Number(m[2]))}`;
    }).filter(Boolean).join('；');
  }
  return text;
}

const renderers = {
  role: screenRole,
  plant: screenPlant,
  upload: screenUpload,
  compare: screenCompare,
  activity: screenActivity,
  review: screenReview,
  routed: screenRouted
};

function matchVoiceToOption(transcript, options) {
  const text = String(transcript || '').trim();
  if (!text) return null;
  const exact = options.find((opt) => text === opt || text.includes(opt) || opt.includes(text));
  if (exact) return exact;
  const keywords = [
    [['软', '耷拉', '下垂', '蔫'], options.find((o) => /软|耷拉|下垂|蔫/.test(o))],
    [['黄'], options.find((o) => /黄/.test(o))],
    [['干'], options.find((o) => /干/.test(o))],
    [['湿'], options.find((o) => /湿/.test(o))],
    [['浇'], options.find((o) => /浇/.test(o) && !/不浇/.test(o))],
    [['不浇', '先不'], options.find((o) => /不浇|先不/.test(o))],
    [['护工', '检查'], options.find((o) => /护工|检查/.test(o))],
    [['不确定', '说不准', '还好'], options.find((o) => /不确定|说不准|还好/.test(o))]
  ];
  for (const [keys, opt] of keywords) {
    if (opt && keys.some((k) => text.includes(k))) return opt;
  }
  return null;
}

function applyVoiceTranscript(transcript) {
  const block = state.plan?.blocks?.[state.step];
  if (block?.type === 'decide') {
    const text = String(transcript || '').trim();
    state.careSpoken = text;
    const matched = carePlanOptions().find((opt) => text.includes(opt));
    if (matched) state.carePlan = matched;
    syncDecideChoice();
    state.voiceHint = text ? '已识别，可以在框里改' : '没听清，请再试一次';
    state.voiceListening = false;
    render();
    return;
  }
  if (block?.type === 'predict' || block?.type === 'observe' || block?.type === 'sense' || block?.type === 'recall') {
    state.choice = String(transcript || '').trim();
    state.voiceHint = state.choice ? '已识别，可以在框里改' : '没听清，请再试一次';
    state.voiceListening = false;
    render();
    return;
  }
  const options = block ? optionsForBlock(block) : [];
  const matched = matchVoiceToOption(transcript, options);
  if (matched) {
    state.choice = matched;
    if (block?.type === 'decide') {
      state.carePlan = matched;
      syncDecideChoice();
    }
    state.voiceHint = `已识别：${transcript}`;
  } else if (transcript) {
    state.choice = transcript;
    state.voiceHint = `已录入语音：${transcript}`;
  } else {
    state.voiceHint = '没听清，请再试一次';
  }
  state.voiceListening = false;
  render();
}

function floatTo16BitPCM(float32Array) {
  const out = new Int16Array(float32Array.length);
  for (let i = 0; i < float32Array.length; i += 1) {
    const s = Math.max(-1, Math.min(1, float32Array[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  return out;
}

function downsampleTo16k(float32Array, inputSampleRate) {
  if (inputSampleRate === 16000) return float32Array;
  const ratio = inputSampleRate / 16000;
  const newLen = Math.floor(float32Array.length / ratio);
  const result = new Float32Array(newLen);
  for (let i = 0; i < newLen; i += 1) {
    const start = Math.floor(i * ratio);
    const end = Math.floor((i + 1) * ratio);
    let sum = 0;
    let count = 0;
    for (let j = start; j < end && j < float32Array.length; j += 1) {
      sum += float32Array[j];
      count += 1;
    }
    result[i] = count ? sum / count : 0;
  }
  return result;
}

function bufferToBase64(int16Array) {
  const bytes = new Uint8Array(int16Array.buffer);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

async function stopXfyunRecordingAndRecognize() {
  const rec = state._voiceRec;
  if (!rec) return;
  try {
    rec.processor.onaudioprocess = null;
    rec.processor.disconnect();
    rec.source.disconnect();
    await rec.audioCtx.close();
    rec.stream.getTracks().forEach((t) => t.stop());
  } catch { /* ignore */ }

  const chunks = rec.chunks || [];
  state._voiceRec = null;
  if (!chunks.length) {
    state.voiceListening = false;
    state.voiceHint = '未录到声音，请重试';
    render();
    return;
  }

  const total = chunks.reduce((n, c) => n + c.length, 0);
  const merged = new Float32Array(total);
  let offset = 0;
  for (const c of chunks) {
    merged.set(c, offset);
    offset += c.length;
  }
  const down = downsampleTo16k(merged, rec.sampleRate);
  const pcm = floatTo16BitPCM(down);
  const audioBase64 = bufferToBase64(pcm);

  state.voiceHint = '正在识别…';
  render();
  try {
    const result = await gardenSpeechApi.iat(audioBase64);
    applyVoiceTranscript(result.text || '');
  } catch (err) {
    state.voiceListening = false;
    state.voiceHint = err.data?.message || err.message || '语音识别失败，请重试或直接点选';
    render();
  }
}

async function startXfyunVoiceInput() {
  if (state.voiceListening && state._voiceRec) {
    await stopXfyunRecordingAndRecognize();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    state.voiceHint = '当前环境无法使用麦克风';
    render();
    return;
  }

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true
      }
    });
    const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const source = audioCtx.createMediaStreamSource(stream);
    const processor = audioCtx.createScriptProcessor(4096, 1, 1);
    const chunks = [];
    processor.onaudioprocess = (e) => {
      const input = e.inputBuffer.getChannelData(0);
      chunks.push(new Float32Array(input));
    };
    source.connect(processor);
    processor.connect(audioCtx.destination);

    state._voiceRec = { stream, audioCtx, source, processor, chunks, sampleRate: audioCtx.sampleRate };
    state.voiceListening = true;
    state.voiceHint = '请说话…说完再点「结束识别」';
    render();

    // Auto-stop after 8s to avoid overlong clips
    state._voiceTimer = setTimeout(() => {
      if (state.voiceListening && state._voiceRec) {
        stopXfyunRecordingAndRecognize();
      }
    }, 8000);
  } catch {
    state.voiceListening = false;
    state.voiceHint = '无法启动麦克风，请检查权限';
    render();
  }
}

function startBrowserSpeechFallback() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    state.voiceHint = '当前浏览器不支持语音识别';
    render();
    return;
  }
  if (state.voiceListening) return;

  const recognition = new SpeechRecognition();
  recognition.lang = 'zh-CN';
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  state.voiceListening = true;
  state.voiceHint = '请说话…（浏览器识别）';
  render();

  recognition.onresult = (event) => {
    applyVoiceTranscript(event.results?.[0]?.[0]?.transcript || '');
  };
  recognition.onerror = () => {
    state.voiceListening = false;
    state.voiceHint = '语音识别失败，请重试或直接点选';
    render();
  };
  recognition.onend = () => {
    if (state.voiceListening) {
      state.voiceListening = false;
      if (!state.voiceHint || state.voiceHint.includes('请说话')) {
        state.voiceHint = '未识别到内容，请重试';
      }
      render();
    }
  };
  try {
    recognition.start();
  } catch {
    state.voiceListening = false;
    state.voiceHint = '无法启动麦克风，请检查权限';
    render();
  }
}

async function startVoiceInput() {
  if (state._voiceTimer) {
    clearTimeout(state._voiceTimer);
    state._voiceTimer = null;
  }
  // Prefer Xunfei IAT via backend; fall back to browser speech API
  try {
    const health = await GardenHttp.request('/api/v1/garden/meta/health');
    if (health.xfyun_iat_configured) {
      await startXfyunVoiceInput();
      return;
    }
  } catch { /* fall through */ }
  startBrowserSpeechFallback();
}

function render() {
  app.innerHTML = renderers[state.screen]();
  if (catalog) {
    catalog.innerHTML = SCREENS.map(([name, id]) =>
      `<button class="catalog-button ${state.screen === id ? 'is-active' : ''}" data-nav="${id}">${name}</button>`
    ).join('');
  }
  const scroll = app.querySelector('.screen-content');
  if (scroll) scroll.scrollTop = 0;
}

async function loadIntegrationBundle() {
  try {
    state.exportBundle = await gardenRoutingApi.exportBundle();
  } catch {
    state.exportBundle = state.exportBundle || null;
  }
}

async function withBusy(fn) {
  if (state.busy) return;
  state.busy = true;
  state.error = null;
  try {
    await fn();
  } catch (err) {
    console.error(err);
    state.error = err.message || String(err);
  } finally {
    state.busy = false;
    render();
  }
}

async function navigate(id) {
  if (id === 'role') id = 'plant';
  state.screen = id;
  if (id === 'plant' && !state.plantBundle) {
    render();
    await withBusy(async () => { await refreshPlant(); });
    return;
  }
  if (id === 'activity' && !state.plan && state.session) {
    render();
    await withBusy(async () => { await ensurePlan(); });
    return;
  }
  if (id === 'routed') {
    await loadIntegrationBundle();
  }
  if (id === 'review' && state.session && !state.review) {
    try {
      state.review = await gardenReviewApi.getReview(state.session.session_id);
      state.selectedFactIds = (state.review.confirmed_activity_facts || []).map((f) => f.fact_id);
      state.editedSummary = state.review.ai_draft_summary || '';
    } catch {
      /* review may not exist yet */
    }
  }
  render();
}

document.addEventListener('change', (e) => {
  const fact = e.target.closest('[data-fact]');
  if (fact) {
    const id = fact.dataset.fact;
    if (fact.checked) {
      if (!state.selectedFactIds.includes(id)) state.selectedFactIds.push(id);
    } else {
      state.selectedFactIds = state.selectedFactIds.filter((x) => x !== id);
    }
  }
  if (e.target.id === 'summaryEdit') {
    state.editedSummary = e.target.value;
  }
  if (e.target.id === 'simFail') {
    state._simFail = e.target.checked;
  }
  if (e.target.id === 'photoInput' && e.target.files?.[0]) {
    uploadPhoto(e.target.files[0]);
  }
});

document.addEventListener('input', (e) => {
  if (e.target.id === 'summaryEdit') state.editedSummary = e.target.value;
});

async function uploadPhoto(file) {
  state.uploadStatus = 'uploading';
  state.error = null;
  render();
  try {
    await ensureSession();
    state.session = await gardenSessionsApi.get(state.session.session_id);
    const photo = await gardenPhotosApi.upload({
      file,
      plant_id: PLANT_ID,
      activity_id: state.session.session_id,
      purpose: 'now'
    });
    state.uploadedPhoto = photo;
    state.uploadStatus = 'uploaded';
    state.aiStatus = 'not_requested';
    state.comparison = null;
    state.selectedCandidateId = null;
    state.session = await gardenSessionsApi.get(state.session.session_id);
  } catch (err) {
    console.error(err);
    state.uploadStatus = 'failed';
    state.error = err.message || String(err);
  } finally {
    render();
  }
}

document.addEventListener('input', (e) => {
  if (e.target?.id === 'spokenEdit') {
    const block = state.plan?.blocks?.[state.step];
    if (block?.type === 'decide') state.careSpoken = e.target.value;
    else state.choice = e.target.value;
  }
});

document.addEventListener('click', async (e) => {
  const roleBtn = e.target.closest('[data-role]');
  if (roleBtn) {
    state.role = roleBtn.dataset.role;
    if (roleBtn.dataset.role === 'caregiver') {
      await navigate('review');
    } else {
      await withBusy(async () => { await refreshPlant(); state.screen = 'plant'; });
    }
    return;
  }

  const nav = e.target.closest('[data-nav]');
  if (nav) {
    await navigate(nav.dataset.nav);
    return;
  }

  const choice = e.target.closest('[data-choice]');
  if (choice) {
    state.choice = decodeURIComponent(choice.dataset.choice);
    render();
    return;
  }

  const care = e.target.closest('[data-care]');
  if (care && !care.dataset.careDate) {
    state.carePlan = decodeURIComponent(care.dataset.care);
    syncDecideChoice();
    render();
    return;
  }

  const calNav = e.target.closest('[data-cal-nav]');
  if (calNav) {
    const cursor = calendarCursor();
    const next = new Date(cursor.year, cursor.month + Number(calNav.dataset.calNav), 1);
    state.calYear = next.getFullYear();
    state.calMonth = next.getMonth();
    render();
    return;
  }

  const albumNav = e.target.closest('[data-album-nav]');
  if (albumNav) {
    const today = new Date();
    const year = state.albumYear ?? today.getFullYear();
    const month = state.albumMonth ?? today.getMonth();
    const next = new Date(year, month + Number(albumNav.dataset.albumNav), 1);
    state.albumYear = next.getFullYear();
    state.albumMonth = next.getMonth();
    render();
    return;
  }

  const albumDay = e.target.closest('[data-album-day]');
  if (albumDay) {
    state.albumDate = albumDay.dataset.albumDay;
    render();
    return;
  }

  const deferNav = e.target.closest('[data-defer-nav]');
  if (deferNav) {
    const today = new Date();
    const year = state.postponeYear ?? today.getFullYear();
    const month = state.postponeMonth ?? today.getMonth();
    const next = new Date(year, month + Number(deferNav.dataset.deferNav), 1);
    state.postponeYear = next.getFullYear();
    state.postponeMonth = next.getMonth();
    render();
    return;
  }

  const deferDay = e.target.closest('[data-defer-day]');
  if (deferDay && !deferDay.disabled) {
    state.postponeDateIso = deferDay.dataset.deferDay;
    render();
    return;
  }

  const deferTime = e.target.closest('[data-defer-time]');
  if (deferTime) {
    state.postponeTime = deferTime.dataset.deferTime;
    render();
    return;
  }

  const calDay = e.target.closest('[data-cal-day]');
  if (calDay && !calDay.disabled) {
    const [y, m, d] = calDay.dataset.calDay.split('-').map(Number);
    state.careDate = formatCareDate(new Date(y, m - 1, d));
    state.careDateIso = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
    syncDecideChoice();
    render();
    return;
  }

  const cand = e.target.closest('[data-cand]');
  if (cand) {
    state.selectedCandidateId = cand.dataset.cand;
    render();
    return;
  }

  const manual = e.target.closest('[data-manual-obs]');
  if (manual) {
    state.choice = decodeURIComponent(manual.dataset.manualObs);
    render();
    return;
  }

  const supportBtn = e.target.closest('[data-support]');
  if (supportBtn) {
    state.stageSupport = Number(supportBtn.dataset.support);
    state.voiceHint = '';
    render();
    return;
  }

  const actionEl = e.target.closest('[data-action]');
  if (!actionEl) return;
  const action = actionEl.dataset.action;

  if (action === 'pick-photo') {
    document.getElementById('photoInput')?.click();
    return;
  }

  if (action === 'open-album') {
    state.albumOpen = true;
    await withBusy(async () => {
      state.album = await gardenPlantsApi.album(PLANT_ID);
      const latest = state.album?.days?.[0];
      if (latest?.date && !state.albumDate) {
        const [y, m] = latest.date.split('-').map(Number);
        state.albumYear = y;
        state.albumMonth = m - 1;
        state.albumDate = latest.date;
      }
    });
    return;
  }

  if (action === 'close-album') {
    state.albumOpen = false;
    render();
    return;
  }

  if (action === 'open-postpone') {
    const hook = state.plantBundle?.next_hook;
    const parts = hook ? revisitParts(hook.revisit_at) : null;
    state.postponeOpen = true;
    state.postponeTime = parts?.time || '15:00';
    state.postponeDateIso = defaultPostponeDateIso();
    const [y, m] = state.postponeDateIso.split('-').map(Number);
    state.postponeYear = y;
    state.postponeMonth = m - 1;
    render();
    return;
  }

  if (action === 'cancel-postpone') {
    state.postponeOpen = false;
    render();
    return;
  }

  if (action === 'save-postpone') {
    if (!state.postponeDateIso || !state.postponeTime) {
      state.error = '请先选择新的日期和时间';
      render();
      return;
    }
    const revisitAt = toRevisitIso(state.postponeDateIso, state.postponeTime);
    if (Date.parse(revisitAt) <= Date.now()) {
      state.error = '新的复看时间需要晚于现在';
      render();
      return;
    }
    await withBusy(async () => {
      const updated = await gardenPlantsApi.updateNextHook(PLANT_ID, { revisit_at: revisitAt });
      if (state.plantBundle) state.plantBundle.next_hook = updated.hook;
      else await refreshPlant();
      state.postponeOpen = false;
    });
    return;
  }

  if (action === 'start-session') {
    await withBusy(async () => {
      await ensureSession();
      state.session = await gardenSessionsApi.get(state.session.session_id);
      state.screen = 'upload';
    });
    return;
  }

  if (action === 'goto-compare') {
    state.screen = 'compare';
    render();
    return;
  }

  if (action === 'run-compare') {
    await withBusy(async () => {
      state.aiStatus = 'loading';
      render();
      const previousId = state.session.previous_photo_id
        || state.plantBundle?.previous_session?.current_photo?.photo_id;
      try {
        state.comparison = await gardenAiApi.comparePhotos({
          plant_id: PLANT_ID,
          previous_photo_id: previousId,
          current_photo_id: state.uploadedPhoto.photo_id,
          session_id: state.session.session_id,
          context: {
            previous_observation: state.plantBundle?.next_hook?.revisit_target
              || '上次注意到一片新叶尚未完全展开'
          },
          simulate_failure: !!state._simFail
        });
        // Drop stale confirm options from previous analysis
        state.aiStatus = 'candidate_ready';
        state.selectedCandidateId = state.comparison.candidate_observations?.[0]?.candidate_id || null;
        state.choice = null;
        // refresh session so activity-plan can use care draft
        state.session = await gardenSessionsApi.get(state.session.session_id);
        // Always replace guided activity with care-adapted plan from this analysis
        state.plan = state.comparison.activity_plan_draft || null;
        state.step = 0;
        state.supportLevel = 0;
        state.stageSupport = null;
        state.choice = null;
        if (state.plan?.blocks?.length) {
          state.currentPrompt = defaultPromptFor(state.plan.blocks[0]);
        } else {
          state.currentPrompt = '';
        }
      } catch (err) {
        state.aiStatus = 'failed';
        state.error = err.data?.message || err.message;
        state.choice = null;
      }
    });
    return;
  }

  if (action === 'confirm-obs') {
    await withBusy(async () => {
      if (state.aiStatus === 'candidate_ready') {
        const careLabel = state.comparison?.care_assessment?.overall_label
          || state.comparison?.candidate_observations?.[0]?.text
          || '已查看养护分析，进入引导活动';
        await gardenSessionsApi.addEvent(state.session.session_id, {
          block: 'observe',
          event_type: 'observation_confirmed',
          payload: {
            confirmed_text: `基于养护分析进入活动：${careLabel}`,
            support_level_used: 0,
            source: 'care_analysis_skip_candidate_pick'
          }
        });
      } else if (state.aiStatus === 'failed' && state.choice) {
        await gardenSessionsApi.addEvent(state.session.session_id, {
          block: 'observe',
          event_type: 'observation_confirmed',
          payload: {
            confirmed_text: `人工对比确认：${state.choice}`,
            support_level_used: 0,
            fallback: 'manual_compare'
          }
        });
      }
      await ensurePlan(true);
      state.screen = 'activity';
      state.choice = null;
    });
    return;
  }

  if (action === 'voice-input') {
    await startVoiceInput();
    return;
  }

  if (action === 'toggle-calendar') {
    state.calendarOpen = !state.calendarOpen;
    render();
    return;
  }

  if (action === 'scaffold') {
    await withBusy(async () => {
      const block = state.plan.blocks[state.step];
      const sug = await gardenSessionsApi.scaffold(state.session.session_id, {
        block: block.type,
        current_support_level: state.supportLevel,
        previous_prompt: state.currentPrompt,
        elder_response: state.choice || '不记得了'
      });
      state.supportLevel = sug.next_support_level;
      state.currentPrompt = sug.suggested_prompt;
    });
    return;
  }

  if (action === 'act-prev') {
    state.step = Math.max(0, state.step - 1);
    const block = state.plan.blocks[state.step];
    state.currentPrompt = activityPromptFor(block);
    state.supportLevel = 0;
    state.stageSupport = null;
    state.choice = null;
    state.voiceHint = '';
    state.carePlan = null;
    state.careSpoken = '';
    state.careDate = null;
    state.careDateIso = null;
    state.calendarOpen = false;
    render();
    return;
  }

  if (action === 'act-next') {
    await withBusy(async () => {
      const blocks = state.plan.blocks;
      const block = blocks[state.step];
      const spokenEl = document.getElementById('spokenEdit');
      if (state.stageSupport !== 0 && state.stageSupport !== 1 && state.stageSupport !== 2) {
        state.voiceHint = '请先选择这一段需要多少帮助';
        return;
      }
      if (block.type === 'decide') {
        const spoken = (spokenEl?.value || '').trim();
        state.careSpoken = spoken;
        if (!state.carePlan && !spoken && state.stageSupport !== 0) {
          state.voiceHint = '请点一项，或让老人说出来';
          return;
        }
        const parts = [];
        if (state.carePlan) parts.push(state.carePlan);
        if (spoken && spoken !== state.carePlan) parts.push(spoken);
        if (state.careDate) parts.push(state.careDate);
        state.choice = parts.join(' · ');
      } else if (spokenEl) {
        state.choice = spokenEl.value.trim();
      }
      if (!state.choice && state.stageSupport !== 0) {
        state.voiceHint = block.type === 'predict'
          ? '请先说出你的预测'
          : (block.type === 'observe'
            ? '请先让老人说出看到了什么'
            : (block.type === 'sense'
              ? '请先让老人说出感受到了什么'
              : (block.type === 'recall' ? '请先让老人说出还记得什么' : '请先点选一项')));
        return;
      }
      const response = state.choice || (state.stageSupport === 0 ? '未能独立完成' : '');
      const payload = {
        response,
        response_text: response,
        support_level: state.stageSupport
      };
      if (block.type === 'decide') {
        payload.choice = response;
        if (state.careDateIso) payload.care_date = state.careDateIso;
        if (state.carePlan) payload.care_action = state.carePlan;
      }
      if (block.type === 'act') {
        payload.action = 'water';
        payload.completion = 'completed_with_caregiver_supervision';
      }
      if (block.type === 'sense' && response.includes('干')) {
        payload.confirmed_text = '长者判断表层土偏干';
      }
      if (block.type === 'observe') {
        payload.confirmed_text = `长者观察：${response}`;
      }

      await gardenSessionsApi.addEvent(state.session.session_id, {
        block: block.type,
        event_type: 'response',
        payload
      });

      if (state.step >= blocks.length - 1) {
        const completed = await gardenSessionsApi.complete(state.session.session_id);
        state.review = completed.review;
        state.session.status = completed.status;
        state.selectedFactIds = (state.review.confirmed_activity_facts || []).map((f) => f.fact_id);
        state.editedSummary = state.review.ai_draft_summary || '';
        state.screen = 'review';
      } else {
        state.step += 1;
        state.choice = null;
        state.voiceHint = '';
        state.carePlan = null;
        state.careSpoken = '';
        state.careDate = null;
        state.careDateIso = null;
        state.calendarOpen = false;
        state.supportLevel = 0;
        state.stageSupport = null;
        state.currentPrompt = activityPromptFor(blocks[state.step]);
      }
    });
    return;
  }

  if (action === 'confirm-review') {
    await withBusy(async () => {
      const confirmed = await gardenReviewApi.confirm(state.session.session_id, {
        edited_summary: state.editedSummary || state.review.ai_draft_summary,
        confirmed_fact_ids: state.selectedFactIds,
        confirmed_by: state.session.caregiver_id,
        revisit_at: state.review?.hook_draft?.revisit_at || state.careDateIso,
        opening_prompt: state.review?.hook_draft?.opening_prompt,
        revisit_target: state.review?.hook_draft?.revisit_target,
        previous_prediction: state.review?.hook_draft?.previous_prediction
      });
      state.review = confirmed;
      state.routed.hook = confirmed.hook || null;
      state.routed.task = confirmed.task || null;
      state.routed.handover = confirmed.handover || null;
      await loadIntegrationBundle();
      state.screen = 'routed';
    });
    return;
  }

  if (action === 'route-all') {
    await withBusy(async () => {
      state.routed.task = await gardenRoutingApi.routeTask(state.session.session_id, {});
      state.routed.handover = await gardenRoutingApi.routeHandover(state.session.session_id, {});
      await loadIntegrationBundle();
    });
    return;
  }

  if (action === 'reload-plant') {
    await withBusy(async () => {
      state.session = null;
      state.plan = null;
      await refreshPlant();
      state.screen = 'plant';
    });
  }
});

(async function boot() {
  try {
    const health = await GardenHttp.request('/api/v1/garden/meta/health');
    if (apiHealth) {
      apiHealth.textContent = `API OK · ${health.module} ${health.version} · AI=${health.ai_provider}${health.ai_model ? `/${health.ai_model}` : ''}${health.openai_configured === true ? ' · 密钥已加载' : health.openai_configured === false ? ' · 密钥缺失' : ''}`;
      apiHealth.className = 'api-hint ok';
    }
  } catch (err) {
    if (apiHealth) {
      apiHealth.textContent = `API 未连接：${err.message}`;
      apiHealth.className = 'api-hint bad';
    }
  }
  state.screen = 'plant';
  state.role = 'elder';
  render();
  try {
    await refreshPlant();
  } catch (err) {
    state.error = err.message || String(err);
  }
  render();
})();
