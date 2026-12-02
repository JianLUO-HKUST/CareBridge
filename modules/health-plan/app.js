const state = {
  page: "home",
  selectedResidentId: 1,
  residentFilter: "全部",
  planFilter: "待执行",
  search: "",
  feedbacks: [],
  planDrafts: [],
  planHistory: [],
  tasks: [
    {
      id: 101,
      residentId: 1,
      time: "08:30",
      type: "翻身护理",
      title: "右侧卧位调整",
      detail: "协助翻身至右侧，重点观察左侧髋部皮肤颜色与温度。",
      reason: "昨夜翻身次数偏少，且长期记忆提示左侧髋部需重点观察。",
      risk: "重点",
      status: "pending",
    },
    {
      id: 102,
      residentId: 1,
      time: "10:00",
      type: "身体活动",
      title: "坐姿伸展训练",
      detail: "在扶手椅完成 8 分钟上肢与踝泵训练，强度以无明显疲劳为宜。",
      reason: "老人行动需协助，适合安排低风险、可随时停止的轻度活动。",
      risk: "轻度",
      status: "pending",
    },
    {
      id: 103,
      residentId: 1,
      time: "15:00",
      type: "认知训练",
      title: "节奏手愈 · 同步训练",
      detail: "完成 1 组轻度双手同步训练，若连续失误 3 次则降低节奏。",
      reason: "训练完成度近期稳定，适合保持轻度认知和手部互动训练。",
      risk: "10分钟",
      status: "pending",
    },
    {
      id: 104,
      residentId: 1,
      time: "19:30",
      type: "情绪陪伴",
      title: "怀旧音乐陪伴",
      detail: "播放老人偏好的越剧选段，陪伴交谈并记录情绪反应。",
      reason: "老人偏好越剧，晚间陪伴更容易引发交流和情绪反馈。",
      risk: "偏好项",
      status: "pending",
    },
    {
      id: 105,
      residentId: 2,
      time: "09:00",
      type: "身体活动",
      title: "走廊轻度步行",
      detail: "使用助行器步行 10 分钟，途中留意呼吸与疲劳程度。",
      reason: "老人可在陪同下活动，但长期记录提示训练后易疲劳。",
      risk: "需陪同",
      status: "pending",
    },
    {
      id: 106,
      residentId: 3,
      time: "09:30",
      type: "认知训练",
      title: "节奏手愈 · 反应练习",
      detail: "完成 1 组基础节奏跟随，记录正确率与参与意愿。",
      reason: "老人近期认知训练参与积极，可维持基础反应练习。",
      risk: "基础",
      status: "completed",
    },
    {
      id: 107,
      residentId: 4,
      time: "14:30",
      type: "情绪陪伴",
      title: "手工小组活动",
      detail: "邀请参加花叶拼贴小组，若不愿参与可改为一对一聊天。",
      reason: "老人近三日活动参与偏低，先用熟悉、压力较小的活动增加陪伴。",
      risk: "小组",
      status: "pending",
    },
    {
      id: 8281,
      residentId: 1001,
      time: "08:30",
      type: "状态观察",
      title: "恢复期晨间观察",
      detail: "记录早餐摄入、精神和离房意愿，确认改善是否持续。",
      reason: "王奶奶在 8 月 23 日前后出现低谷，近期开始回升，今日先确认恢复是否稳定。",
      risk: "观察",
      status: "pending",
    },
    {
      id: 8282,
      residentId: 1001,
      time: "10:00",
      type: "身体活动",
      title: "渐进恢复轻度活动",
      detail: "安排 15-25 分钟轻活动，根据腿酸和疲劳情况及时休息。",
      reason: "最近活动参与已回升，但长期记忆提示连续活动过久容易腿酸，适合渐进恢复。",
      risk: "渐进",
      status: "pending",
    },
    {
      id: 8283,
      residentId: 1001,
      time: "15:00",
      type: "认知训练",
      title: "节奏手愈恢复训练",
      detail: "目标 8-10 分钟，保持本次固定难度，记录整体准确率和节拍偏差。",
      reason: "节奏手愈近期表现改善，可恢复常规短时训练，但仍需按当次状态调整。",
      risk: "常规",
      status: "pending",
    },
    {
      id: 8284,
      residentId: 1001,
      time: "19:30",
      type: "情绪陪伴",
      title: "粤曲与聊天",
      detail: "结合熟悉粤曲/粤剧选段和家常话题进行短时陪伴，记录情绪和主动交流。",
      reason: "长期偏好显示粤曲、熟悉护工聊天和女儿语音通常能提高王奶奶参与意愿。",
      risk: "偏好项",
      status: "pending",
    },
  ],
};

let residents = [
  {
    id: 1,
    name: "周桂兰",
    age: 82,
    room: "2号楼 203室",
    care: "二级护理",
    avatarClass: "",
    risk: "重点关注",
    riskClass: "risk-high",
    summary: "昨夜翻身次数减少，左侧髋部受压时长偏高；晨间精神状态平稳，适合安排轻度训练。",
    note: "左侧髋部需重点观察",
    tags: ["高血压", "行动需协助", "喜爱越剧", "女儿每周联系"],
    metrics: [
      { label: "昨夜睡眠", value: "6.2 小时", trend: "较7日均值 -0.6h", kind: "bad" },
      { label: "夜间醒来", value: "3 次", trend: "较昨日 +1次", kind: "bad" },
      { label: "翻身次数", value: "2 次", trend: "建议加强提醒", kind: "bad" },
      { label: "训练完成度", value: "78%", trend: "近7日稳步提升", kind: "good" },
    ],
  },
  {
    id: 2,
    name: "陈建国",
    age: 76,
    room: "2号楼 205室",
    care: "三级护理",
    avatarClass: "orange",
    risk: "需要关注",
    riskClass: "risk-medium",
    summary: "睡眠状态稳定，昨日步行训练后略有疲劳，今日建议保持轻度并增加休息。",
    note: "步行训练后易疲劳",
    tags: ["糖尿病", "使用助行器", "喜爱象棋", "儿子常发语音"],
    metrics: [
      { label: "昨夜睡眠", value: "7.1 小时", trend: "达到个人目标", kind: "good" },
      { label: "夜间醒来", value: "1 次", trend: "较昨日 -1次", kind: "good" },
      { label: "昨日步行", value: "820 步", trend: "训练后反馈疲劳", kind: "bad" },
      { label: "训练完成度", value: "84%", trend: "本周完成 3 次", kind: "good" },
    ],
  },
  {
    id: 3,
    name: "李秀珍",
    age: 79,
    room: "3号楼 108室",
    care: "三级护理",
    avatarClass: "blue",
    risk: "状态平稳",
    riskClass: "risk-stable",
    summary: "睡眠与活动状态平稳，认知训练参与积极，可尝试小幅提高节奏难度。",
    note: "认知训练参与积极",
    tags: ["轻度认知障碍", "可独立行走", "喜爱老歌", "偏好上午活动"],
    metrics: [
      { label: "昨夜睡眠", value: "7.5 小时", trend: "状态稳定", kind: "good" },
      { label: "夜间醒来", value: "1 次", trend: "处于正常波动", kind: "good" },
      { label: "昨日活动", value: "36 分钟", trend: "达到个人目标", kind: "good" },
      { label: "训练正确率", value: "86%", trend: "较上周 +7%", kind: "good" },
    ],
  },
  {
    id: 4,
    name: "王德福",
    age: 85,
    room: "3号楼 112室",
    care: "二级护理",
    avatarClass: "purple",
    risk: "需要关注",
    riskClass: "risk-medium",
    summary: "近三日活动参与意愿偏低，身体指标无明显异常，建议增加熟悉主题的陪伴互动。",
    note: "近三日情绪偏低",
    tags: ["冠心病", "行动需协助", "喜爱书法", "家属互动较少"],
    metrics: [
      { label: "昨夜睡眠", value: "6.8 小时", trend: "较7日均值 -0.2h", kind: "good" },
      { label: "夜间醒来", value: "2 次", trend: "处于个人范围", kind: "good" },
      { label: "活动参与", value: "1 / 3", trend: "连续3日偏低", kind: "bad" },
      { label: "情绪记录", value: "偏低", trend: "建议增加陪伴", kind: "bad" },
    ],
  },
  {
    id: 1001,
    name: "王奶奶",
    age: 82,
    room: "2号楼 207室",
    care: "二级护理",
    avatarClass: "blue",
    risk: "需要关注",
    riskClass: "risk-medium",
    summary: "较 8 月 23 日前后的低谷已有明显回升，进食、出房和社交逐步接近个人常态；活动强度可谨慎恢复。",
    note: "恢复期，继续观察是否稳定回到个人常态",
    tags: ["高血压既往记录", "行动需协助", "轻度认知功能下降", "喜欢粤曲/粤剧选段", "喜欢植物", "粤语优先", "女儿每周联系"],
    metrics: [
      { label: "昨夜睡眠", value: "6.8 小时", trend: "7日均值 6.4h", kind: "good" },
      { label: "今日进食", value: "80%", trend: "7日均值 71%", kind: "good" },
      { label: "今日活动", value: "25 分钟", trend: "7日均值 20min", kind: "good" },
      { label: "节奏手愈", value: "83%", trend: "最近一次整体准确率", kind: "good" },
    ],
    careMemory: {
      activityTolerance: "8月27日起活动参与回升，8月28日已可完成约25分钟；但连续活动过久容易腿酸，建议渐进恢复。",
      cognitiveTraining: "节奏手愈整体准确率较6月提高，适合 auto/slow 起步，并根据当次状态保持固定档位。",
      emotionalPreference: "粤曲/粤剧选段、女儿语音、熟悉护工聊天和植物照料通常能提高参与意愿。",
      riskPattern: "8月21日至24日曾出现进食、活动和社交下降；低谷后正在恢复，仍需确认改善能否持续。",
      familyInteraction: "女儿通常每周联系约2次，晚饭后语音更贴近日常习惯；8月27日晚通话后仅记录到时间关联，不声称因果。",
      updatedAt: "2026-08-28T20:00:00+08:00",
    },
  },
];

const WANG_GRANDMA_ID = 1001;
const WANG_GRANDMA_DEFAULT_RESIDENT = residents.find((resident) => resident.id === WANG_GRANDMA_ID);
const WANG_GRANDMA_DEFAULT_TASKS = state.tasks.filter((task) => task.residentId === WANG_GRANDMA_ID);

const app = document.querySelector("#app");
const title = document.querySelector("#page-title");
const modalRoot = document.querySelector("#modal-root");
const toast = document.querySelector("#toast");
let activeRecognition = null;
let saveStateTimer = null;
let saveQueue = Promise.resolve();
let isGenerating = false;
let calendarInfo = null;
let dayContext = null;
let isSwitchingDay = false;
let dayDirty = false;
let backendLoadFailed = false;
let dateRolledOver = false;
let planHistoryView = null;
const residentHistoryViews = new Map();
let isLoadingPlanHistory = false;

function visibleHistoryView() {
  return state.page === 'resident-detail' ? residentHistoryViews.get(state.selectedResidentId) || null : planHistoryView;
}

function renderDateControls() {
  const button = document.querySelector('#plans-calendar');
  const notification = document.querySelector('.notification-button');
  const showCalendar = ['plans', 'resident-detail'].includes(state.page);
  if (button) button.hidden = !showCalendar;
  if (notification) notification.hidden = showCalendar;
}

async function openPlanCalendar() {
  if (!canUseLocalBackend()) { showToast('查看历史记录需要通过本地服务打开'); return; }
  try {
    await refreshCalendar();
    const selected = visibleHistoryView()?.date || dayContext?.date || calendarInfo.today;
    const dates = [...new Set([...calendarInfo.recordedDates, ...calendarInfo.mockDates])].sort().reverse();
    openModal(`<h2>${state.page === 'resident-detail' ? `${escapeHtml(residentById(state.selectedResidentId)?.name || '老人')} · 选择记录日期` : '选择计划日期'}</h2>
      <div class="form-group"><label for="plan-history-date">查看日期</label><input class="form-control" id="plan-history-date" type="date" value="${selected}" max="${calendarInfo.today}" /></div>
      ${dates.length ? `<p class="section-note">已有记录</p><div class="history-date-list">${dates.map((date) => `<button class="filter-chip" data-history-date="${date}">${date}${calendarInfo.recordedDates.includes(date) ? '' : ' · 样例'}</button>`).join('')}</div>` : ''}
      <div class="modal-actions"><button class="secondary-button" data-action="close-modal">取消</button><button class="primary-button" data-history-date="${calendarInfo.today}">查看今天</button></div>`);
  } catch (error) { showToast(error.message); }
}

async function selectPlanHistoryDate(date) {
  if (isLoadingPlanHistory) return;
  isLoadingPlanHistory = true;
  const targetPage = state.page;
  const targetResidentId = state.selectedResidentId;
  try {
    await refreshCalendar();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date > calendarInfo.today) throw new Error('请选择有效日期，不能查看未来记录');
    if (date === calendarInfo.today && dayContext?.date !== date) {
      await switchDay('live', date);
      if (dayContext?.date !== date) throw new Error('尚未切换到今天，请先保存当前记录');
    }
    let view = null;
    if (date === dayContext?.date && dayContext.mode === 'live') {
      view = null;
    } else {
      const mode = !calendarInfo.recordedDates.includes(date) && calendarInfo.mockDates.includes(date) ? 'mock' : 'live';
      const response = await fetch(`/api/day?mode=${mode}&date=${date}`, { cache: 'no-store' });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || '历史计划读取失败');
      view = data;
    }
    if (targetPage === 'resident-detail') residentHistoryViews.set(targetResidentId, view);
    else planHistoryView = view;
    state.planFilter = '全部任务';
    closeModal();
    if (state.page === targetPage && (targetPage !== 'resident-detail' || targetResidentId === state.selectedResidentId)) render();
  } catch (error) { showToast(error.message); }
  finally { isLoadingPlanHistory = false; }
}

async function refreshCalendar() {
  const response = await fetch('/api/date', { cache: 'no-store', signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error('服务端日期不可用，不能确认记录日期');
  const next = await response.json();
  if (calendarInfo && calendarInfo.today !== next.today) dateRolledOver = true;
  calendarInfo = next;
  return calendarInfo;
}

async function loadDay(mode, date) {
  const response = await fetch(`/api/day?mode=${mode}&date=${date || ''}`, { cache: 'no-store' });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '读取按日记录失败');
  dayContext = data;
  residents = data.residents.map(normalizeResident);
  for (const field of ['tasks', 'feedbacks', 'planDrafts', 'planHistory']) state[field] = data[field] || [];
  state.tasks = state.tasks.map(normalizeTask);
  if (!residentById(state.selectedResidentId)) state.selectedResidentId = residents[0]?.id;
  dayDirty = false;
  dateRolledOver = false;
  backendLoadFailed = false;
  setSaveStatus(data.updatedAt ? '已加载保存记录' : data.mode === 'legacy' ? '旧账本只读' : '尚未记录');
}

async function switchDay(mode, date) {
  if (isGenerating || isSwitchingDay) { showToast('正在生成或切换，请稍后'); renderDateControls(); return; }
  isSwitchingDay = true;
  try {
    clearTimeout(saveStateTimer);
    await saveQueue;
    if (dayDirty && !(await saveStateNow())) throw new Error('当前日期尚未保存成功，不能切换');
    await refreshCalendar();
    await loadDay(mode, date || (mode === 'mock' ? calendarInfo.mockDates.at(-1) : calendarInfo.today));
    closeModal(); render();
  } catch (error) { showToast(error.message); }
  finally { isSwitchingDay = false; renderDateControls(); }
}

async function canMutateDay() {
  if (state.page === 'resident-detail' && visibleHistoryView()) { showToast('历史记录只读，请在日历中选择今天后操作'); return false; }
  if (backendLoadFailed) { showToast('数据加载失败，请刷新页面重试；禁止覆盖现有数据'); return false; }
  if (!dayContext) return true;
  if (isSwitchingDay || dayContext.readOnly) { showToast('当前记录只读或正在切换'); return false; }
  // Keep the chosen business date stable across midnight; never silently move edits.
  try {
    const selected = dayContext;
    await refreshCalendar();
    renderDateControls();
    if (selected !== dayContext || isSwitchingDay) return false;
    if (dateRolledOver) { dateRolledOver = false; showToast('北京时间已跨日，请确认日期，或点击“回到今天”后继续'); return false; }
    return true;
  } catch (error) { showToast(error.message); return false; }
}

function residentById(id) {
  return residents.find((resident) => resident.id === Number(id));
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function buildDefaultCareMemory(resident = {}) {
  const preferenceTags = Array.isArray(resident.tags)
    ? resident.tags.filter((tag) => /喜爱|偏好|家属|女儿|儿子|语音|联系/.test(tag)).join("、")
    : "";

  return {
    activityTolerance: resident.note ? `初始观察：${resident.note}` : "待通过执行反馈积累活动耐受规律。",
    cognitiveTraining: "待通过认知训练反馈积累适合的节奏和难度。",
    emotionalPreference: preferenceTags ? `可优先参考：${preferenceTags}。` : "待通过陪伴反馈积累情绪偏好。",
    riskPattern: resident.risk ? `当前风险状态：${resident.risk}。` : "待通过照护反馈积累风险观察规律。",
    familyInteraction: preferenceTags.includes("家属") || preferenceTags.includes("女儿") || preferenceTags.includes("儿子")
      ? `家属互动线索：${preferenceTags}。`
      : "待通过家属互动反馈积累有效方式。",
    updatedAt: null,
  };
}

function normalizeCareMemory(resident) {
  return {
    ...buildDefaultCareMemory(resident),
    ...(resident.careMemory || {}),
  };
}

function normalizeResident(resident) {
  return {
    ...resident,
    baselineCareMemory: resident.baselineCareMemory || normalizeCareMemory(resident),
    careObservations: Array.isArray(resident.careObservations) ? resident.careObservations : [],
    careMemory: normalizeCareMemory(resident),
  };
}

function defaultTaskReason(task) {
  if (task.reason) return task.reason;
  if (task.type === "状态观察") return "基于老人近期状态变化和长期照护记忆生成。";
  if (task.type === "翻身护理") return "基于老人受压风险和体位观察需求生成。";
  if (task.type === "身体活动") return "基于老人行动能力和近期活动耐受情况生成。";
  if (task.type === "认知训练") return "基于训练表现和当前推荐难度生成。";
  if (task.type === "情绪陪伴") return "基于老人偏好和情绪陪伴需求生成。";
  if (task.type === "家属互动") return "基于家属互动偏好和陪伴需求生成。";
  return "基于老人画像、近期状态和护工反馈生成。";
}

function normalizeTask(task) {
  return {
    ...task,
    reason: defaultTaskReason(task),
  };
}

function cloneDemoData(value) {
  return JSON.parse(JSON.stringify(value));
}

function ensureWangGrandmaDemoData() {
  if (WANG_GRANDMA_DEFAULT_RESIDENT && !residents.some((resident) => resident.id === WANG_GRANDMA_ID)) {
    residents.push(normalizeResident(cloneDemoData(WANG_GRANDMA_DEFAULT_RESIDENT)));
  }

  if (!state.tasks.some((task) => task.residentId === WANG_GRANDMA_ID)) {
    state.tasks.push(...WANG_GRANDMA_DEFAULT_TASKS.map((task) => normalizeTask(cloneDemoData(task))));
    state.tasks.sort((a, b) => a.time.localeCompare(b.time));
  }
}

function careMemoryItems(careMemory) {
  return [
    ["活动耐受", careMemory.activityTolerance],
    ["认知训练", careMemory.cognitiveTraining],
    ["情绪偏好", careMemory.emotionalPreference],
    ["风险观察", careMemory.riskPattern],
    ["家属互动", careMemory.familyInteraction],
  ];
}

function memoryUpdateSummary(task, feedback) {
  if (CarePolicy.analyzeFeedback(feedback).concern) {
    if (task.type === "身体活动") return "已更新长期记忆：后续活动将优先降低强度";
    if (task.type === "认知训练") return "已更新长期记忆：后续训练将降低节奏";
    if (task.type === "翻身护理") return "已更新长期记忆：后续加强风险观察";
    return "已更新长期记忆：后续计划会更保守";
  }
  if (feedback.completion === "顺利完成" && feedback.condition === "状态良好") {
    return "已更新长期记忆：该计划形式适配度较好";
  }
  return "反馈已记录，将用于更新后续计划";
}

function updateCareMemoryFromFeedback(task, feedback) {
  const resident = residentById(task.residentId);
  if (!resident) return;
  resident.baselineCareMemory ||= normalizeCareMemory(resident);
  const careMemory = { ...resident.baselineCareMemory };
  const feedbackText = CarePolicy.positiveConcernText(feedback.note);
  const { concern: hasConcern, completedWell } = CarePolicy.analyzeFeedback(feedback);
  const noteSuffix = feedback.note ? `护工记录：${feedback.note}` : `任务反馈：${feedback.completion}，${feedback.condition}`;

  if (task.type === "身体活动") {
    careMemory.activityTolerance = hasConcern
      ? `${task.title}反馈需关注，后续优先降低强度并增加休息观察；具体表现以原始记录为准。${noteSuffix}`
      : completedWell
        ? `${task.title}本次配合良好；是否调整强度仍需护工审核。${noteSuffix}`
        : `${task.title}完成情况一般，后续保持轻度并继续观察耐受。${noteSuffix}`;
  }

  if (task.type === "认知训练") {
    careMemory.cognitiveTraining = hasConcern
      ? `${task.title}反馈提示难度或节奏可能偏高，后续降低节奏并缩短训练时长。${noteSuffix}`
      : completedWell
        ? `${task.title}参与顺利，可维持当前难度并记录正确率变化。${noteSuffix}`
        : `${task.title}需继续观察参与意愿和失误情况。${noteSuffix}`;
  }

  if (task.type === "情绪陪伴") {
    careMemory.emotionalPreference = completedWell
      ? `${task.title}互动效果较好，后续可优先采用类似主题或方式。${noteSuffix}`
      : `${task.title}参与度有限，后续尝试更熟悉的话题或一对一陪伴。${noteSuffix}`;
  }

  if (task.type === "翻身护理" || /髋部|受压|皮肤|疼|痛|不适/.test(feedbackText)) {
    careMemory.riskPattern = hasConcern
      ? `近期照护反馈提示受压、疼痛或不适风险，后续计划需加强观察并降低活动负荷。${noteSuffix}`
      : `近期受压相关观察未见明显异常，继续按计划观察皮肤颜色、温度和不适反馈。${noteSuffix}`;
  }

  if (task.type === "家属互动" || /家属|女儿|儿子|语音|视频|联系/.test(feedbackText)) {
    careMemory.familyInteraction = completedWell
      ? `家属互动反馈较好，后续可继续安排类似语音、视频或熟悉话题。${noteSuffix}`
      : `家属互动效果待观察，后续需调整联系时间、方式或话题。${noteSuffix}`;
  }

  // Preserve the original long-term profile and every raw observation separately.
  resident.careObservations ||= [];
  resident.careObservations.push({ feedbackId: feedback.id, taskId: task.id, type: task.type, ...feedback, concern: hasConcern });
  if (Number.isFinite(feedback.activityLimitMinutes) && feedback.activityLimitMinutes > 0) {
    resident.careLimits ||= {};
    resident.careLimits[task.type] = { maxDurationMinutes: feedback.activityLimitMinutes, feedbackId: feedback.id, note: feedback.note };
  }
  const current = normalizeCareMemory(resident);
  for (const key of ["activityTolerance", "cognitiveTraining", "emotionalPreference", "riskPattern", "familyInteraction"]) {
    if (careMemory[key] !== resident.baselineCareMemory[key]) {
      current[key] = `${resident.baselineCareMemory[key]} 近期观察（${feedback.createdAt}）：${careMemory[key]}`;
    }
  }
  current.updatedAt = feedback.createdAt;
  resident.careMemory = current;
}

function taskTagClass(type) {
  if (type === "翻身护理") return "red";
  if (type === "身体活动") return "green";
  if (type === "认知训练") return "orange";
  return "";
}

function todayText() {
  if (dayContext) return dayContext.date ? `${dayContext.date} · ${dayContext.mode === 'mock' ? '合成回放' : '按日记录'}` : '旧账本 · 日期未归属';
  return new Intl.DateTimeFormat("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
  }).format(new Date());
}

function canUseLocalBackend() {
  return location.protocol === "http:" || location.protocol === "https:";
}

async function loadPersistedState() {
  if (!canUseLocalBackend()) return;

  try {
    const response = await fetch("/api/state", { cache: "no-store" });
    if (!response.ok) throw new Error(`读取本地数据失败：${response.status}`);

    const data = await response.json();
    if (!data.hasSavedData) return;

    if (Array.isArray(data.residents)) residents = data.residents.map(normalizeResident);
    if (Array.isArray(data.tasks)) state.tasks = data.tasks.map(normalizeTask);
    if (Array.isArray(data.feedbacks)) state.feedbacks = data.feedbacks;
    state.planDrafts = Array.isArray(data.planDrafts) ? data.planDrafts : [];
    state.planHistory = Array.isArray(data.planHistory) ? data.planHistory : [];
  } catch (error) {
    console.warn("无法读取本地保存数据，已使用内置演示数据：", error);
  }
}

async function saveStateNow() {
  if (!canUseLocalBackend()) return;
  if (backendLoadFailed || dayContext?.readOnly) return false;
  const context = dayContext;
  const snapshot = cloneDemoData({ residents, tasks: state.tasks, feedbacks: state.feedbacks, planDrafts: state.planDrafts, planHistory: state.planHistory });
  const url = context ? `/api/day?mode=${context.mode}&date=${context.date}` : '/api/state';
  const save = async () => { try {
    setSaveStatus("保存中…");
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...snapshot, ...(context ? { revision: context.revision } : {}) }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `保存失败：HTTP ${response.status}`);
    if (context) {
      context.revision = result.revision;
      context.updatedAt = result.updatedAt;
      if (context.mode === 'live' && !calendarInfo.recordedDates.includes(context.date)) calendarInfo.recordedDates.push(context.date);
      const current = JSON.stringify({ residents, tasks: state.tasks, feedbacks: state.feedbacks, planDrafts: state.planDrafts, planHistory: state.planHistory });
      if (context === dayContext && current === JSON.stringify(snapshot)) dayDirty = false;
      renderDateControls();
    }
    setSaveStatus("已保存");
    return true;
  } catch (error) {
    console.warn("本地数据保存失败：", error);
    dayDirty = true;
    showToast(error.message || "本地数据保存失败，请确认服务仍在运行");
    setSaveStatus("保存失败 · 点击重试", true);
    return false;
  }};
  saveQueue = saveQueue.then(save, save);
  return saveQueue;
}

function setSaveStatus(message, retry = false) {
  const node = document.querySelector("#save-status");
  if (!node) return;
  node.textContent = message;
  node.onclick = retry ? () => saveStateNow() : null;
}

function scheduleStateSave() {
  if (!canUseLocalBackend()) return;
  dayDirty = true;
  setSaveStatus("待保存…");
  clearTimeout(saveStateTimer);
  saveStateTimer = setTimeout(saveStateNow, 250);
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("show");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => toast.classList.remove("show"), 2200);
}

function stopVoiceInput() {
  if (activeRecognition) {
    activeRecognition.stop();
    activeRecognition = null;
  }
  document.querySelectorAll(".voice-button.listening").forEach((button) => {
    button.classList.remove("listening");
    button.textContent = "语音输入";
  });
}

function startVoiceInput(targetId, button) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const target = document.querySelector(`#${targetId}`);

  if (!target) return;
  if (!Recognition) {
    showToast("当前浏览器不支持直接识别，可使用手机键盘的语音输入");
    return;
  }

  if (activeRecognition) stopVoiceInput();

  const recognition = new Recognition();
  const originalValue = target.value.trimEnd();
  const separator = originalValue ? " " : "";
  activeRecognition = recognition;
  recognition.lang = "zh-CN";
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.maxAlternatives = 1;

  recognition.onstart = () => {
    button.classList.add("listening");
    button.textContent = "聆听中...";
    showToast("请开始说话，识别结果会自动写入");
  };

  recognition.onresult = (event) => {
    let transcript = "";
    for (let index = 0; index < event.results.length; index += 1) {
      transcript += event.results[index][0].transcript;
    }
    target.value = `${originalValue}${separator}${transcript}`;
    target.dispatchEvent(new Event("input", { bubbles: true }));
  };

  recognition.onerror = (event) => {
    const messages = {
      "not-allowed": "未获得麦克风权限，请在浏览器设置中允许使用",
      "audio-capture": "未检测到可用麦克风",
      "no-speech": "没有听清，请靠近设备后重试",
      network: "语音识别服务暂时不可用",
    };
    showToast(messages[event.error] || "语音识别未完成，请重试");
  };

  recognition.onend = () => {
    button.classList.remove("listening");
    button.textContent = "语音输入";
    activeRecognition = null;
    target.focus();
  };

  try {
    recognition.start();
  } catch (error) {
    stopVoiceInput();
    showToast("语音输入启动失败，请稍后重试");
  }
}

function updateNav() {
  document.querySelectorAll(".nav-item").forEach((item) => {
    const isDetail = state.page === "resident-detail" && item.dataset.page === "residents";
    item.classList.toggle("active", item.dataset.page === state.page || isDetail);
  });
}

function renderResidentCard(resident) {
  return `
    <article class="resident-card" data-resident-id="${resident.id}">
      <div class="avatar ${resident.avatarClass}">${resident.name.slice(-2)}</div>
      <div class="resident-info">
        <strong>${resident.name} <span style="font-weight:400;color:var(--muted);font-size:11px">${resident.age}岁</span></strong>
        <p>${resident.note}</p>
      </div>
      <span class="risk-badge ${resident.riskClass}">${resident.risk}</span>
    </article>
  `;
}

function renderTaskCard(task, includeResident = false, history = null) {
  const resident = history?.residents.find((r) => r.id === task.residentId) || residentById(task.residentId) || { name: '未知老人', room: '' };
  return `
    <article class="task-card ${task.status === "completed" ? "completed" : ""}" data-task-id="${task.id}">
      <div class="task-main">
        <div class="task-time">${task.time}</div>
        <div class="task-content">
          <div class="task-title">
            <strong>${task.title}</strong>
            <span class="tag ${taskTagClass(task.type)}">${task.risk}</span>
          </div>
          ${includeResident ? `<p style="margin-bottom:4px;color:var(--primary);font-weight:700">${resident.name} · ${resident.room}</p>` : ""}
          <p>${task.detail}</p>
          ${dayContext ? `<p class="section-note">所属日期：${escapeHtml(task.planDate || dayContext.date || '未归属')} · 来源：${escapeHtml(({ ai: 'LLM', offline: '本地规则', 'mock-example': '合成样例' })[task.source] || '已有记录')}</p>` : ''}
          ${task.feedback ? `<details class="task-reason"><summary>查看执行反馈</summary><p>${escapeHtml(task.feedback.completion || '')} · ${escapeHtml(task.feedback.condition || '')}</p><p>${task.feedback.note || '无补充备注'}</p><p>录入时间：${escapeHtml(task.feedback.recordedAt || task.feedback.createdAt || '未记录')}</p></details>` : ''}
          ${
            task.reason
              ? `<div class="task-reason"><strong>生成依据：</strong>${task.reason}</div>`
              : ""
          }
        </div>
      </div>
      ${history ? '<p class="section-note">历史记录 · 只读</p>' : `<div class="task-actions">
        <button data-action="edit-task" ${task.status === "completed" || task.feedback ? "disabled" : ""}>调整</button>
        <button class="primary-action" data-action="complete-task" ${task.status === "completed" ? "disabled" : ""}>
          ${task.status === "completed" ? "已完成" : "完成并反馈"}
        </button>
      </div>`}
    </article>
  `;
}

function renderHome() {
  const completed = state.tasks.filter((task) => task.status === "completed").length;
  const pending = state.tasks.length - completed;
  const focusCount = residents.filter((resident) => resident.risk !== "状态平稳").length;
  title.textContent = "今日照护";
  app.innerHTML = `
    <section class="hero-card">
      <div class="hero-top">
        <div>
          <p class="hero-kicker">${todayText()}</p>
          <h2>早上好，张护工</h2>
        </div>
        <span class="shift-chip">白班 · 08:00-17:00</span>
      </div>
      <div class="hero-stats">
        <div class="hero-stat"><strong>${residents.length}</strong><span>负责老人</span></div>
        <div class="hero-stat"><strong>${pending}</strong><span>待执行任务</span></div>
        <div class="hero-stat"><strong>${focusCount}</strong><span>需关注老人</span></div>
      </div>
    </section>

    ${!dayContext ? `<button class="alert-strip" data-resident-id="1">
      <span class="alert-icon">!</span>
      <span>
        <strong>周桂兰 · 压疮风险上升</strong>
        <p>昨夜翻身仅 2 次，左侧髋部连续受压时间偏长</p>
      </span>
      <span class="chevron">›</span>
    </button>` : ''}

    <section class="section">
      <div class="section-heading">
        <h2>快捷工作台</h2>
      </div>
      <div class="quick-grid">
        <button class="quick-card" data-quick="generate">
          <span class="quick-icon">✦</span>
          <strong>生成今日计划</strong>
          <p>基于最新数据形成待审核草案</p>
        </button>
        <button class="quick-card" data-quick="groups">
          <span class="quick-icon">♙</span>
          <strong>分组照护</strong>
          <p>相近需求老人合并安排训练</p>
        </button>
      </div>
    </section>

    <section class="section">
      <div class="section-heading">
        <h2>今日关注</h2>
        <button data-page-link="residents">查看全部</button>
      </div>
      <div class="resident-list">
        ${residents.slice(0, 3).map(renderResidentCard).join("")}
      </div>
    </section>

    <section class="section">
      <div class="section-heading">
        <h2>接下来 2 项</h2>
        <button data-page-link="plans">${completed}/${state.tasks.length} 已完成</button>
      </div>
      <p class="section-note">从“计划”页自动筛选最近未完成任务，方便护工打开首页就知道下一步先做什么。</p>
      <div class="task-list">
        ${state.tasks
          .filter((task) => task.status === "pending")
          .slice(0, 2)
          .map((task) => renderTaskCard(task, true))
          .join("")}
      </div>
    </section>
  `;
}

function renderResidents() {
  title.textContent = "老人档案";
  const filtered = residents.filter((resident) => {
    const matchesSearch =
      !state.search ||
      resident.name.includes(state.search) ||
      resident.room.includes(state.search) ||
      resident.tags.some((tag) => tag.includes(state.search));
    const matchesFilter =
      state.residentFilter === "全部" ||
      (state.residentFilter === "重点关注" && resident.risk === "重点关注") ||
      (state.residentFilter === "需要关注" && resident.risk === "需要关注") ||
      (state.residentFilter === "状态平稳" && resident.risk === "状态平稳");
    return matchesSearch && matchesFilter;
  });

  app.innerHTML = `
    <div class="plan-toolbar">
      <button class="primary-button" data-action="open-add-resident">添加老人信息</button>
      <button class="secondary-button" data-action="show-import-tip">批量导入</button>
    </div>
    <div class="search-wrap">
      <span class="search-symbol">⌕</span>
      <input class="search-input" id="resident-search" value="${state.search}" placeholder="搜索姓名、房间或健康标签" />
    </div>
    <div class="filter-row">
      ${["全部", "重点关注", "需要关注", "状态平稳"]
        .map(
          (filter) =>
            `<button class="filter-chip ${state.residentFilter === filter ? "active" : ""}" data-resident-filter="${filter}">${filter}</button>`,
        )
        .join("")}
    </div>
    <div class="resident-list">
      ${filtered.length ? filtered.map(renderResidentCard).join("") : '<div class="empty-state">没有找到符合条件的老人</div>'}
    </div>
  `;
}

function renderResidentDetail() {
  const recordView = residentHistoryViews.get(state.selectedResidentId) || null;
  const resident = recordView ? recordView.residents.find((r) => r.id === state.selectedResidentId) : residentById(state.selectedResidentId);
  const date = recordView?.date || dayContext?.date;
  if (!resident) {
    title.textContent = '健康计划';
    app.innerHTML = `<button class="back-button" data-page-link="residents">‹ 返回老人列表</button><p class="plan-date-caption">${escapeHtml(date || '')} · 历史记录</p><h2>${escapeHtml(residentById(state.selectedResidentId)?.name || '老人')}</h2><div class="empty-state">该日期暂无这位老人的照护记录</div>`;
    return;
  }
  resident.careMemory = normalizeCareMemory(resident);
  const residentTasks = (recordView?.tasks || state.tasks).filter((task) => task.residentId === resident.id);
  const completed = residentTasks.filter((task) => task.status === "completed").length;
  const progress = residentTasks.length ? Math.round((completed / residentTasks.length) * 100) : 0;
  const draft = !recordView && state.planDrafts.find((item) => item.residentId === resident.id);
  const history = (recordView?.planHistory || state.planHistory).filter((item) => item.residentId === resident.id);
  title.textContent = "健康计划";

  app.innerHTML = `
    <button class="back-button" data-page-link="residents">‹ 返回老人列表</button>
    ${date ? `<p class="plan-date-caption">${escapeHtml(date)} · ${recordView ? '历史记录 · 只读' : '当天计划'}${recordView?.mode === 'mock' ? ' · 合成样例' : ''}</p>` : ''}
    <section class="detail-header">
      <div class="detail-person">
        <div class="avatar ${resident.avatarClass}">${resident.name.slice(-2)}</div>
        <div>
          <h2>${resident.name}</h2>
          <p>${resident.age}岁 · ${resident.room} · ${resident.care}</p>
        </div>
      </div>
      <div class="profile-tags">
        ${resident.tags.map((tag) => `<span class="tag">${tag}</span>`).join("")}
      </div>
      <button class="secondary-button care-memory-button" data-action="show-care-memory" aria-haspopup="dialog">长期照护记忆</button>
    </section>

    <section class="section">
      <div class="section-heading">
        <h2>关键状态</h2>
        <button data-action="show-source">数据来源</button>
      </div>
      <div class="metric-grid">
        ${resident.metrics
          .map(
            (metric) => `
              <div class="metric-card">
                <span class="metric-label">${metric.label}</span>
                <strong class="metric-value">${metric.value}</strong>
                <span class="trend ${metric.kind}">${metric.trend}</span>
              </div>`,
          )
          .join("")}
      </div>
    </section>

    <section class="section">
      <div class="section-heading">
        <h2>已确认计划与执行记录</h2>
        ${!recordView ? '<button data-action="open-family">家属摘要</button>' : ''}
      </div>
      <div class="plan-toolbar">
        ${!recordView ? '<button class="secondary-button" data-action="regenerate">重新生成</button>' : ''}
        <button class="secondary-button" data-action="plan-history">查看历史（${history.length}）</button>
      </div>
      ${draft ? `<div class="panel" style="margin:12px 0">
        <h3>待审核草案 · 第 ${draft.version} 版</h3>
        <p>来源：${escapeHtml(draft.source || "offline")} ${escapeHtml(draft.model || "")}。确认前不会替换当前计划；已完成记录始终保留。同类型、同时段的已执行任务不会重复安排。</p>
        ${draft.tasks.map((task) => `<div class="week-goal"><strong>${task.time} ${task.title}</strong><p>${task.detail}</p><p>生成依据：${task.reason}</p></div>`).join("")}
        <div class="plan-toolbar"><button class="primary-button" data-action="approve-plan">确认草案并替换未执行任务</button><button class="secondary-button" data-action="discard-draft">放弃草案</button></div>
      </div>` : ""}
      <div class="panel" style="margin-bottom:10px">
        <div class="row-between">
          <strong style="font-size:13px">执行进度</strong>
          <span style="font-size:12px;color:var(--muted)">${completed}/${residentTasks.length} 项</span>
        </div>
        <div class="progress-wrap">
          <div class="progress-bar"><span style="width:${progress}%"></span></div>
        </div>
      </div>
      <div class="task-list">
        ${
          residentTasks.length
            ? residentTasks.map((task) => renderTaskCard(task, false, recordView)).join("")
            : `<div class="empty-state">${recordView ? '该日期暂无这位老人的照护计划记录' : '今日暂无计划，可点击“重新生成”创建草案'}</div>`
        }
      </div>
    </section>

    ${!dayContext ? `<section class="section">
      <div class="section-heading"><h2>本周目标</h2></div>
      <div class="panel">
        <div class="week-goal">
          <div class="row-between"><strong>压疮预防</strong><span class="status-chip risk-medium">进行中</span></div>
          <p>持续观察高压部位，单次连续受压不超过 2 小时</p>
          <div class="progress-wrap"><div class="progress-bar"><span style="width:58%"></span></div></div>
        </div>
        <div class="week-goal">
          <div class="row-between"><strong>活动保持</strong><span class="status-chip risk-stable">2 / 3 次</span></div>
          <p>每周完成 3 次轻度身体活动</p>
          <div class="progress-wrap"><div class="progress-bar"><span style="width:67%"></span></div></div>
        </div>
        <div class="week-goal">
          <div class="row-between"><strong>家属互动</strong><span class="status-chip risk-stable">1 / 2 次</span></div>
          <p>围绕熟悉话题完成语音或视频互动</p>
          <div class="progress-wrap"><div class="progress-bar"><span style="width:50%"></span></div></div>
        </div>
      </div>
    </section>` : ''}
    <div class="safety-note">
      系统建议仅用于辅助日常照护安排，不替代医生诊断、处方或紧急处置。发现明显异常时，请按机构流程联系医护人员。
    </div>
  `;
}

function renderGroupCareSection() {
  const lightGroup = residents.slice(0, Math.min(3, residents.length));
  const companionshipGroup = residents.slice(0, Math.min(4, residents.length));

  return `
    <section class="section" id="group-care-section">
      <div class="section-heading">
        <h2>分组照护建议</h2>
        <button data-action="group-info">分组原则</button>
      </div>
      <article class="group-card">
        <div class="row-between">
          <div>
            <h3>轻度活动组</h3>
            <p>行动能力接近 · 需要护工陪同</p>
          </div>
          <span class="risk-badge risk-stable">${lightGroup.length}人</span>
        </div>
        <div class="avatar-stack">
          ${lightGroup.map((r) => `<span class="avatar ${r.avatarClass}">${r.name.slice(-2)}</span>`).join("")}
        </div>
        <div class="group-task-line"><strong>10:00</strong><span>坐姿伸展与踝泵训练 · 活动室 A</span></div>
      </article>
      <article class="group-card">
        <div class="row-between">
          <div>
            <h3>怀旧陪伴组</h3>
            <p>共同偏好老歌、戏曲与熟悉话题</p>
          </div>
          <span class="risk-badge risk-medium">${companionshipGroup.length}人</span>
        </div>
        <div class="avatar-stack">
          ${companionshipGroup.map((r) => `<span class="avatar ${r.avatarClass}">${r.name.slice(-2)}</span>`).join("")}
        </div>
        <div class="group-task-line"><strong>19:00</strong><span>怀旧音乐茶话活动 · 多功能厅</span></div>
      </article>
    </section>
  `;
}

function renderPlans() {
  title.textContent = "照护计划";
  const history = planHistoryView;
  const tasks = history ? history.tasks : state.tasks;
  const date = history?.date || dayContext?.date;
  const filteredTasks = tasks.filter((task) => {
    if (state.planFilter === "待执行") return task.status === "pending";
    if (state.planFilter === "已完成") return task.status === "completed";
    return true;
  });
  app.innerHTML = `
    ${date ? `<p class="plan-date-caption">${escapeHtml(date)}${date === calendarInfo?.today ? ' · 今天' : ' · 历史计划'}${history?.mode === 'mock' ? ' · 合成样例' : ''}</p>` : ''}
    <div class="filter-row">
      ${["待执行", "已完成", "全部任务"]
        .map(
          (filter) =>
            `<button class="filter-chip ${state.planFilter === filter ? "active" : ""}" data-plan-filter="${filter}">${filter}</button>`,
        )
        .join("")}
    </div>
    <div class="panel" style="margin-bottom:14px">
      <div class="row-between">
        <div>
          <strong style="display:block;font-size:15px">${history ? '历史执行概况' : '白班执行概况'}</strong>
          <span style="color:var(--muted);font-size:11px">${history ? '查看所选日期的计划与执行反馈' : '计划随反馈实时更新'}</span>
        </div>
        <strong style="color:var(--primary);font-size:22px">${tasks.filter((task) => task.status === "completed").length}/${tasks.length}</strong>
      </div>
      <div class="progress-wrap">
        <div class="progress-bar"><span style="width:${tasks.length ? (tasks.filter((task) => task.status === "completed").length / tasks.length) * 100 : 0}%"></span></div>
      </div>
    </div>
    <div class="task-list">
      ${filteredTasks.length ? filteredTasks.map((task) => renderTaskCard(task, true, history)).join("") : `<div class="empty-state">${tasks.length ? '这个分类下暂时没有任务' : '该日期暂无照护计划记录'}</div>`}
    </div>
    ${history?.planHistory?.length ? `<section class="section"><div class="section-heading"><h2>计划版本记录</h2></div>${history.planHistory.slice().reverse().map((entry) => `<details class="panel"><summary>${escapeHtml(history.residents.find((r) => r.id === entry.residentId)?.name || '')} · 第 ${entry.version} 版 · ${escapeHtml(({approved: '已确认', discarded: '已放弃', 'superseded-draft': '已替代'})[entry.status] || entry.status)}</summary>${(entry.tasks || []).map((task) => `<p>${task.time} ${task.title}：${task.detail}</p>`).join('')}</details>`).join('')}</section>` : ''}
    ${!history ? renderGroupCareSection() : ''}
  `;
}

function renderProfile() {
  title.textContent = "我的";
  app.innerHTML = `
    <section class="profile-card">
      <div class="avatar">张敏</div>
      <h2>张敏</h2>
      <p>高级养老护理员 · 白班 · 今日负责 ${residents.length} 位老人</p>
    </section>
    <section class="section">
      <div class="menu-list">
        <button class="menu-item" data-action="show-shift"><span>◷</span><span>我的班次与交接</span><span>›</span></button>
        <button class="menu-item" data-action="show-stats"><span>✓</span><span>照护执行统计</span><span>›</span></button>
        <button class="menu-item" data-action="show-ai-settings"><span>✦</span><span>AI 生成设置</span><span>›</span></button>
        <button class="menu-item" data-action="show-feedback"><span>◇</span><span>Demo 体验反馈</span><span>›</span></button>
        <button class="menu-item" data-action="show-settings"><span>⚙</span><span>提醒与偏好设置</span><span>›</span></button>
      </div>
    </section>
    <div class="safety-note">
      
      
    </div>
  `;
}

function render() {
  renderDateControls();
  updateNav();
  if (state.page === "home") renderHome();
  if (state.page === "residents") renderResidents();
  if (state.page === "resident-detail") renderResidentDetail();
  if (state.page === "plans") renderPlans();
  if (state.page === "profile") renderProfile();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function openCareMemory() {
  const history = residentHistoryViews.get(state.selectedResidentId);
  const resident = history ? history.residents.find((r) => r.id === state.selectedResidentId) : residentById(state.selectedResidentId);
  if (!resident) { showToast('该日期暂无这位老人的照护记忆'); return; }
  const date = history?.date || dayContext?.date;
  openModal(`<h2>长期照护记忆</h2>
    <p class="modal-subtitle">${escapeHtml(resident.name)}${date ? ` · ${escapeHtml(date)}` : ''}${history ? ' · 历史记录' : ''}</p>
    <div class="panel">${careMemoryItems(normalizeCareMemory(resident)).map(([label, value]) => `<div class="week-goal"><strong>${escapeHtml(label)}</strong><p>${escapeHtml(value || '暂无记录')}</p></div>`).join('')}</div>
    <div class="modal-actions"><button class="primary-button" data-action="close-modal">关闭</button></div>`);
}

function openModal(content) {
  modalRoot.innerHTML = `
    <div class="modal-backdrop" data-action="close-modal">
      <section class="modal-sheet" role="dialog" aria-modal="true">
        <div class="modal-handle"></div>
        ${content}
      </section>
    </div>
  `;
}

function closeModal() {
  stopVoiceInput();
  modalRoot.innerHTML = "";
}

function openTaskFeedback(taskId) {
  const task = state.tasks.find((item) => item.id === Number(taskId));
  const resident = residentById(task.residentId);
  openModal(`
    <h2>完成任务并反馈</h2>
    <p class="modal-subtitle">${resident.name} · ${task.time} ${task.title}</p>
    <div class="form-group">
      <label>老人完成情况</label>
      <div class="option-grid" data-option-group="completion">
        <button class="option-button selected">顺利完成</button>
        <button class="option-button">部分完成</button>
        <button class="option-button">未完成</button>
      </div>
    </div>
    <div class="form-group">
      <label>老人状态</label>
      <div class="option-grid" data-option-group="condition">
        <button class="option-button selected">状态良好</button>
        <button class="option-button">略有疲劳</button>
        <button class="option-button">需要关注</button>
      </div>
    </div>
    <div class="form-group">
      <div class="form-label-row">
        <label for="feedback-note">补充记录（选填）</label>
        <button class="voice-button" data-action="start-voice" data-target="feedback-note">语音输入</button>
      </div>
      <textarea id="feedback-note" class="form-control" placeholder="例如：左侧髋部皮肤颜色正常，老人配合良好"></textarea>
      <p class="voice-hint">首次使用需要允许麦克风权限，也可以继续使用键盘输入。</p>
    </div>
    ${["身体活动", "认知训练"].includes(task.type) ? `<div class="form-group">
      <label for="feedback-limit">护工确认的下次活动时长上限（分钟，可选）</label>
      <input id="feedback-limit" class="form-control" type="number" min="1" max="120" step="1" placeholder="不填则不设置时长硬约束" />
      <p>仅填写已由护工确认的限制；系统不会从“疲劳”一词自动推断安全时长。</p>
    </div>` : ""}
    <div class="modal-actions">
      <button class="secondary-button" data-action="close-modal">取消</button>
      <button class="primary-button" data-action="submit-feedback" data-task-id="${task.id}">提交反馈</button>
    </div>
  `);
}

function openTaskEdit(taskId) {
  const task = state.tasks.find((item) => item.id === Number(taskId));
  openModal(`
    <h2>调整照护计划</h2>
    <p class="modal-subtitle">修改后将保留为人工调整记录</p>
    <div class="form-group">
      <label for="edit-time">执行时间</label>
      <input id="edit-time" class="form-control" type="time" value="${task.time}" />
    </div>
    <div class="form-group">
      <div class="form-label-row">
        <label for="edit-title">任务名称</label>
        <button class="voice-button" data-action="start-voice" data-target="edit-title">语音输入</button>
      </div>
      <input id="edit-title" class="form-control" value="${task.title}" />
    </div>
    <div class="form-group">
      <div class="form-label-row">
        <label for="edit-detail">执行说明</label>
        <button class="voice-button" data-action="start-voice" data-target="edit-detail">语音输入</button>
      </div>
      <textarea id="edit-detail" class="form-control">${task.detail}</textarea>
      <p class="voice-hint">识别内容会追加到已有文字后，可在保存前继续修改。</p>
    </div>
    <div class="modal-actions">
      <button class="danger-button" data-action="delete-task" data-task-id="${task.id}">删除</button>
      <button class="primary-button" data-action="save-task" data-task-id="${task.id}">保存调整</button>
    </div>
  `);
}

function openAddResidentModal() {
  openModal(`
    <h2>添加老人信息</h2>
    <p class="modal-subtitle">用于新老人入住后快速建立健康画像，后续可继续补充传感器和训练数据。</p>
    <div class="form-group">
      <label for="new-name">姓名</label>
      <input id="new-name" class="form-control" placeholder="例如：赵玉梅" />
    </div>
    <div class="form-group">
      <label for="new-age">年龄</label>
      <input id="new-age" class="form-control" type="number" min="60" max="110" placeholder="例如：80" />
    </div>
    <div class="form-group">
      <label for="new-room">房间</label>
      <input id="new-room" class="form-control" placeholder="例如：1号楼 206室" />
    </div>
    <div class="form-group">
      <label for="new-care">护理等级</label>
      <select id="new-care" class="form-control">
        <option>二级护理</option>
        <option>三级护理</option>
        <option>一级护理</option>
      </select>
    </div>
    <div class="form-group">
      <label for="new-risk">初始关注状态</label>
      <select id="new-risk" class="form-control">
        <option>状态平稳</option>
        <option>需要关注</option>
        <option>重点关注</option>
      </select>
    </div>
    <div class="form-group">
      <label for="new-note">重点备注</label>
      <textarea id="new-note" class="form-control" placeholder="例如：刚入住，需观察睡眠与活动适应情况"></textarea>
    </div>
    <div class="form-group">
      <label for="new-tags">健康标签 / 偏好</label>
      <input id="new-tags" class="form-control" placeholder="例如：高血压、行动需协助、喜爱粤剧" />
      <p class="voice-hint">多个标签可用顿号、逗号或空格分隔。</p>
    </div>
    <div class="modal-actions">
      <button class="secondary-button" data-action="close-modal">取消</button>
      <button class="primary-button" data-action="save-resident">保存档案</button>
    </div>
  `);
}

function openFamilyPreview() {
  const resident = residentById(state.selectedResidentId);
  const isWangGrandma = resident.id === WANG_GRANDMA_ID;
  const musicPreference = isWangGrandma ? "粤曲/粤剧选段" : resident.tags.find((tag) => /越剧|粤曲|粤剧|老歌|音乐/.test(tag)) || "熟悉音乐";
  const familyTopic = isWangGrandma ? "家中近况、最近听的粤曲或照料植物的话题" : "家中近况或老人近期喜欢的话题";
  openModal(`
    <h2>家属端今日摘要</h2>
    <p class="modal-subtitle">已自动隐藏护理专业细节与内部备注</p>
    <div class="family-preview">
      <strong>${resident.name}今日照护小记</strong>
      <p>${resident.name}今日整体状态${isWangGrandma ? "正在恢复" : "平稳"}。上午将安排轻度活动，下午进行一次手部互动训练，晚间会结合${musicPreference}陪伴交流。护理人员会持续关注休息、活动耐受和情绪反应，请您放心。</p>
    </div>
    <div class="form-group" style="margin-top:16px">
      <label>建议家属互动</label>
      <div class="family-preview">
        <p style="margin:0">可以发送一段 1 分钟左右的语音，聊聊${familyTopic}。</p>
      </div>
    </div>
    <div class="modal-actions">
      <button class="secondary-button" data-action="close-modal">返回</button>
      <button class="primary-button" data-action="send-family">模拟同步（未接真实接口）</button>
    </div>
  `);
}

function nextTaskId() {
  return Math.max(0, ...state.tasks.map((task) => task.id)) + 1;
}

function buildOfflineGeneratedTasks(resident, recentFeedbacks = []) {
  const careMemory = normalizeCareMemory(resident);
  const pressureRisk = /髋部|受压|压疮/.test(CarePolicy.positiveConcernText(resident.note));
  const feedbackText = recentFeedbacks
    .map((feedback) => [feedback.completion, feedback.condition, feedback.note].filter(Boolean).join(" "))
    .join(" ");
  const memoryText = Object.values(careMemory).filter(Boolean).join(" ");
  const combinedText = CarePolicy.positiveConcernText(`${feedbackText} ${memoryText}`);
  const latestActivityFeedback = recentFeedbacks.filter((item) => item.taskType === "身体活动").at(-1);
  const latestCognitiveFeedback = recentFeedbacks.filter((item) => item.taskType === "认知训练").at(-1);
  const needsLowerIntensity = latestActivityFeedback ? CarePolicy.analyzeFeedback(latestActivityFeedback).concern : /疲劳|不适|疼|痛|拒绝|未完成|困难|波动|偏低|降低强度/.test(combinedText);
  const cognitiveNeedsLower = latestCognitiveFeedback ? CarePolicy.analyzeFeedback(latestCognitiveFeedback).concern : /认知|训练|节奏/.test(combinedText) && /疲劳|困难|降低|缩短/.test(combinedText);
  const needsStatusObservation = !pressureRisk && /恢复|低谷|观察|进食|社交|参与|回升|下降/.test(`${resident.summary} ${resident.note} ${memoryText}`);
  const emotionalPreferred = careMemory.emotionalPreference || resident.tags.join("、");
  const tasks = [
    {
      time: "08:30",
      type: pressureRisk ? "翻身护理" : needsStatusObservation ? "状态观察" : "身体活动",
      title: pressureRisk ? "翻身护理与受压观察" : needsStatusObservation ? "晨间状态观察" : "晨间活动适配观察",
      detail: pressureRisk
        ? `协助${resident.name}完成体位调整，重点观察受压部位皮肤颜色、温度和不适反馈。`
        : needsStatusObservation
          ? `记录${resident.name}早餐摄入、精神状态、离房意愿和主动交流情况，判断今日计划是否需要继续保守。`
          : `确认${resident.name}晨间精神状态和活动意愿，记录是否适合参加轻度训练。`,
      reason: pressureRisk
        ? "健康画像和长期记忆提示存在受压关注点，今日优先安排翻身观察。"
        : needsStatusObservation
          ? "基于照护背景安排状态观察，当天耐受与参与情况需实际记录确认。"
        : "当前风险状态较平稳，先用晨间观察确认当天活动适配度。",
      risk: pressureRisk ? "重点" : "观察",
    },
    {
      time: "10:00",
      type: "身体活动",
      title: needsLowerIntensity ? "低强度身体活动" : "轻度身体活动",
      detail: needsLowerIntensity
        ? "近期反馈提示可能存在疲劳、不适或完成困难，安排 5-8 分钟坐姿伸展，过程中增加休息与状态观察。"
        : "安排 8-10 分钟坐姿伸展或陪同步行，强度以无明显疲劳为宜。",
      reason: needsLowerIntensity
        ? "护工反馈或长期照护记忆提示活动耐受偏低，因此降低训练强度。"
        : "暂缺需调整的活动反馈；先提供轻度活动草案，执行前需核对当天耐受。",
      risk: needsLowerIntensity ? "降强度" : "轻度",
    },
    {
      time: "15:00",
      type: "认知训练",
      title: cognitiveNeedsLower || needsLowerIntensity ? "节奏手愈低节奏训练" : "节奏手愈训练",
      detail: cognitiveNeedsLower || needsLowerIntensity
        ? "进行 1 组低节奏认知互动，若出现疲劳、抗拒或连续失误则及时停止并记录原因。"
        : "进行 1 组轻度节奏同步训练，若连续失误或疲劳明显则降低难度。",
      reason: cognitiveNeedsLower || needsLowerIntensity
        ? "近期反馈或长期记忆提示训练节奏需更温和，避免增加挫败感。"
        : "依据档案提供轻度认知互动草案，当天表现和适配度待护工确认。",
      risk: "10分钟",
    },
    {
      time: "19:30",
      type: "情绪陪伴",
      title: "偏好陪伴活动",
      detail: `结合老人偏好开展音乐、聊天或手工互动，并记录情绪反应。偏好参考：${resident.tags.join("、")}。`,
      reason: `长期照护记忆显示可参考的陪伴线索：${emotionalPreferred}`,
      risk: "偏好项",
    },
  ];
  for (const requirement of CarePolicy.requirements(recentFeedbacks, resident)) {
    const task = tasks.find((item) => item.type === requirement.taskType);
    if (!task) continue;
    task.feedbackIds = [requirement.feedbackId];
    task.reason = `根据护工反馈调整：${requirement.note}；缩短活动、增加休息，执行前需审核。`;
    task.durationMinutes = requirement.maxDurationMinutes || null;
    task.detail = requirement.maxDurationMinutes
      ? `本次${task.type}不超过 ${requirement.maxDurationMinutes} 分钟；采用低负担短时互动，增加休息，出现不适则停止并记录。`
      : "暂停原有连续活动安排，改为短时、低负担互动，增加休息；具体时长由护工结合本次状态确认。";
  }
  return tasks;
}

function normalizeGeneratedTasks(tasks) {
  const allowedTypes = ["状态观察", "翻身护理", "身体活动", "认知训练", "情绪陪伴", "饮食关注", "家属互动"];
  return tasks
    .filter((task) => task && task.title && task.detail)
    .slice(0, 5)
    .map((task, index) => ({
      time: escapeHtml(task.time || ["08:30", "10:00", "15:00", "19:30", "20:00"][index] || "10:00"),
      type: allowedTypes.includes(task.type) ? task.type : "身体活动",
      title: escapeHtml(task.title),
      detail: escapeHtml(task.detail),
      reason: escapeHtml(task.reason || "基于老人画像、近期状态和护工反馈生成。"),
      risk: escapeHtml(task.risk || "建议"),
      durationMinutes: task.durationMinutes ?? null,
      feedbackIds: Array.isArray(task.feedbackIds) ? task.feedbackIds : [],
    }));
}

function planFingerprint(residentId) {
  return JSON.stringify({ date: dayContext?.date, mode: dayContext?.mode, tasks: state.tasks.filter((task) => task.residentId === residentId), feedbacks: state.feedbacks.filter((item) => item.residentId === residentId) }, (key, value) => ['createdAt', 'recordedAt', 'source'].includes(key) ? undefined : value);
}

function applyGeneratedTasks(residentId, generatedTasks, metadata = {}) {
  const executed = state.tasks.filter((task) => task.residentId === residentId && (task.status === "completed" || task.feedback));
  const remaining = generatedTasks.filter((task) => !executed.some((old) => old.time === task.time && old.type === task.type));
  if (!remaining.length) throw new Error("新建议均对应已执行时段，没有需要替换的任务");
  const previousDraft = state.planDrafts.find((draft) => draft.residentId === residentId);
  if (previousDraft) state.planHistory.push({ ...cloneDemoData(previousDraft), status: "superseded-draft" });
  const version = 1 + Math.max(0, ...state.planHistory.filter((item) => item.residentId === residentId).map((item) => item.version || 0));
  state.planDrafts = state.planDrafts.filter((draft) => draft.residentId !== residentId);
  state.planDrafts.push({ residentId, planDate: dayContext?.date, version, tasks: cloneDemoData(remaining), status: "draft", createdAt: new Date().toISOString(), baseFingerprint: planFingerprint(residentId), source: metadata.source || "offline", model: metadata.model || "" });
}

function approvePlan(residentId) {
  const draft = state.planDrafts.find((item) => item.residentId === residentId);
  if (!draft) throw new Error("没有待审核草案，请先生成");
  if (draft.baseFingerprint !== planFingerprint(residentId)) throw new Error("生成后执行记录或反馈已变化，请重新生成后审核");
  const previous = state.tasks.filter((task) => task.residentId === residentId);
  state.planHistory.push({ residentId, planDate: dayContext?.date, version: draft.version, status: "approved", createdAt: new Date().toISOString(), previousTasks: cloneDemoData(previous), tasks: cloneDemoData(draft.tasks), source: draft.source, model: draft.model });
  for (const feedback of state.feedbacks.filter((item) => item.residentId === residentId)) {
    const old = previous.find((task) => task.id === feedback.taskId);
    if (old) { feedback.taskTitle ||= old.title; feedback.taskType ||= old.type; }
  }
  let id = nextTaskId();
  state.tasks = state.tasks.filter((task) => task.residentId !== residentId || task.status === "completed" || task.feedback);
  state.tasks.push(...draft.tasks.map((task) => ({ ...task, id: id++, residentId, planDate: dayContext?.date, source: draft.source, status: "pending", planVersion: draft.version })));
  state.tasks.sort((a, b) => a.time.localeCompare(b.time));
  state.planDrafts = state.planDrafts.filter((item) => item.residentId !== residentId);
}

async function generatePlanDraft(residentId) {
  const resident = residentById(residentId);
  resident.careMemory = normalizeCareMemory(resident);
  const recentTasks = state.tasks.filter((task) => task.residentId === residentId);
  const recentFeedbacks = [...(dayContext?.priorFeedbacks || []), ...state.feedbacks]
    .filter((feedback) => feedback.residentId === residentId)
    .slice(-10)
    .map((feedback) => {
      const task = state.tasks.find((item) => item.id === feedback.taskId);
      return {
        id: feedback.id,
        taskTitle: feedback.taskTitle || task?.title || "",
        taskType: feedback.taskType || task?.type || "",
        completion: feedback.completion,
        condition: feedback.condition,
        note: feedback.note,
        createdAt: feedback.createdAt,
        planDate: feedback.planDate,
        activityLimitMinutes: feedback.activityLimitMinutes ?? null,
      };
    });

  let fallbackReason = "未连接本地服务";
  if (location.protocol.startsWith("http")) {
    let timeoutMs = 45000;
    try {
      const health = await fetch("/api/health", { signal: AbortSignal.timeout(3000) });
      if (health.ok) timeoutMs = (await health.json()).timeoutMs || timeoutMs;
    } catch { /* 健康检查失败时继续尝试生成接口。 */ }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs + 5000);
    try {
      const response = await fetch("/api/generate-plan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ resident, careMemory: resident.careMemory, recentTasks, recentFeedbacks, planDate: dayContext?.date, dateContext: dayContext ? { mode: dayContext.mode, timeZone: calendarInfo.timeZone, provenance: dayContext.provenance } : null }),
        signal: controller.signal,
      });
      const data = await response.json();
      if (response.ok && data.source === "ai") {
        const dailyTasks = normalizeGeneratedTasks(data.dailyTasks || []);
        if (dailyTasks.length) {
          return { source: "ai", model: data.model, latencyMs: data.latencyMs, tasks: dailyTasks };
        }
      }
      fallbackReason = data.error || "模型未返回有效计划";
    } catch (error) {
      fallbackReason = error.name === "AbortError" ? "模型请求超时" : "模型服务连接失败";
      console.warn("AI 生成不可用，已切换本地规则：", error);
    } finally {
      clearTimeout(timer);
    }
  }

  return { source: "offline", fallbackReason, tasks: normalizeGeneratedTasks(buildOfflineGeneratedTasks(resident, recentFeedbacks)) };
}

async function openGenerateModal() {
  if (isGenerating) { showToast("已有生成请求进行中，请等待完成"); return; }
  if (!(await canMutateDay())) return;
  if (isGenerating || isSwitchingDay) return;
  isGenerating = true;
  const resident = residentById(state.selectedResidentId) || residents[0];
  if (!resident) { isGenerating = false; showToast("请先添加老人档案"); return; }
  const targetResidentId = resident.id;
  const generationFingerprint = planFingerprint(targetResidentId);
  openModal(`
    <div class="generating">
      <div class="spinner"></div>
      <h2>正在生成今日计划</h2>
      <p id="generate-status">读取${resident.name}的睡眠、受压、活动、训练与照护反馈...</p>
    </div>
  `);

  try {
    const result = await generatePlanDraft(targetResidentId);
    if (generationFingerprint !== planFingerprint(targetResidentId)) {
      closeModal(); showToast("生成期间任务或反馈已变化，本次结果未应用，请重新生成"); return;
    }
    applyGeneratedTasks(targetResidentId, result.tasks, result);
    scheduleStateSave();
    closeModal();
    state.selectedResidentId = targetResidentId;
    state.page = "resident-detail";
    render();
    showToast(result.source === "ai" ? `AI（${result.model}）已生成计划草案，请护工审核` : `已使用本地规则：${result.fallbackReason}`);
  } catch (error) {
    closeModal();
    showToast(error.message || "生成失败，请稍后重试");
  } finally {
    isGenerating = false;
  }
}

document.addEventListener("click", async (event) => {
  const historyDate = event.target.closest('[data-history-date]');
  if (historyDate) { await selectPlanHistoryDate(historyDate.dataset.historyDate); return; }
  const nav = event.target.closest(".nav-item");
  if (nav) {
    state.page = nav.dataset.page;
    render();
    return;
  }

  const pageLink = event.target.closest("[data-page-link]");
  if (pageLink) {
    state.page = pageLink.dataset.pageLink;
    render();
    return;
  }

  const residentCard = event.target.closest("[data-resident-id]");
  if (residentCard && !event.target.closest(".task-card")) {
    state.selectedResidentId = Number(residentCard.dataset.residentId);
    state.page = "resident-detail";
    render();
    return;
  }

  const residentFilter = event.target.closest("[data-resident-filter]");
  if (residentFilter) {
    state.residentFilter = residentFilter.dataset.residentFilter;
    renderResidents();
    return;
  }

  const planFilter = event.target.closest("[data-plan-filter]");
  if (planFilter) {
    state.planFilter = planFilter.dataset.planFilter;
    renderPlans();
    return;
  }

  const quick = event.target.closest("[data-quick]");
  if (quick?.dataset.quick === "generate") openGenerateModal();
  if (quick?.dataset.quick === "groups") {
    state.page = "plans";
    render();
    setTimeout(() => document.querySelector("#group-care-section")?.scrollIntoView({ behavior: "smooth" }), 100);
  }

  const actionButton = event.target.closest("[data-action]");
  if (!actionButton) return;
  const action = actionButton.dataset.action;
  if (action === 'show-care-memory') { openCareMemory(); return; }
  if (action === 'open-plan-calendar') { await openPlanCalendar(); return; }
  const taskId = actionButton.dataset.taskId || actionButton.closest(".task-card")?.dataset.taskId;
  if (action === 'go-today') { await switchDay('live'); return; }
  if (['open-add-resident', 'save-resident', 'add-resident', 'complete-task', 'edit-task', 'submit-feedback', 'save-task', 'delete-task', 'approve-plan', 'discard-draft'].includes(action) && !(await canMutateDay())) return;

  if (action === "close-modal") {
    if (event.target === actionButton || actionButton.tagName === "BUTTON") closeModal();
  }
  if (action === "open-add-resident") {
    openAddResidentModal();
  }
  if (action === "show-import-tip") {
    showToast("批量导入可后续对接院内表格或管理系统");
  }
  if (action === "start-voice") {
    startVoiceInput(actionButton.dataset.target, actionButton);
  }
  if (action === "complete-task") {
    const task = state.tasks.find((item) => item.id === Number(taskId));
    if (task.status === "completed") {
      showToast("该任务已经完成");
    } else {
      openTaskFeedback(taskId);
    }
  }
  if (action === "edit-task") openTaskEdit(taskId);
  if (action === "submit-feedback") {
    const task = state.tasks.find((item) => item.id === Number(taskId));
    if (!task || task.status === "completed") { showToast("任务不存在或反馈已提交"); return; }
    const completion = document.querySelector('[data-option-group="completion"] .option-button.selected')?.textContent || "";
    const condition = document.querySelector('[data-option-group="condition"] .option-button.selected')?.textContent || "";
    const note = document.querySelector("#feedback-note")?.value.trim() || "";
    const rawLimit = document.querySelector("#feedback-limit")?.value?.trim() || "";
    const activityLimitMinutes = rawLimit ? Number(rawLimit) : null;
    if (activityLimitMinutes !== null && (!Number.isInteger(activityLimitMinutes) || activityLimitMinutes < 1 || activityLimitMinutes > 120)) {
      showToast("请填写 1–120 的整数分钟，或留空"); return;
    }
    const feedback = {
      id: Date.now(),
      taskId: task.id,
      residentId: task.residentId,
      taskTitle: task.title,
      taskType: task.type,
      completion,
      condition,
      activityLimitMinutes,
      note: escapeHtml(note),
      createdAt: new Date().toISOString(),
      planDate: dayContext?.date,
    };
    task.status = "completed";
    task.feedback = feedback;
    state.feedbacks.push(feedback);
    updateCareMemoryFromFeedback(task, feedback);
    const memorySummary = memoryUpdateSummary(task, feedback);
    scheduleStateSave();
    closeModal();
    render();
    showToast(memorySummary);
  }
  if (action === "save-task") {
    const task = state.tasks.find((item) => item.id === Number(taskId));
    if (!task || task.status === "completed" || task.feedback) { showToast("已有执行记录的任务不可改写"); return; }
    task.time = escapeHtml(document.querySelector("#edit-time").value);
    task.title = escapeHtml(document.querySelector("#edit-title").value.trim()) || task.title;
    task.detail = escapeHtml(document.querySelector("#edit-detail").value.trim()) || task.detail;
    scheduleStateSave();
    closeModal();
    render();
    showToast("计划已按护工意见调整");
  }
  if (action === "delete-task") {
    const target = state.tasks.find((task) => task.id === Number(taskId));
    if (target?.status === "completed" || target?.feedback) { showToast("已有执行记录的任务不可删除"); return; }
    state.tasks = state.tasks.filter((item) => item.id !== Number(taskId));
    state.feedbacks = state.feedbacks.filter((feedback) => feedback.taskId !== Number(taskId));
    scheduleStateSave();
    closeModal();
    render();
    showToast("已删除不适合的计划项");
  }
  if (action === "save-resident") {
    const name = document.querySelector("#new-name").value.trim();
    const age = Number(document.querySelector("#new-age").value) || 80;
    const room = document.querySelector("#new-room").value.trim() || "未分配房间";
    const care = document.querySelector("#new-care").value;
    const risk = document.querySelector("#new-risk").value;
    const note = document.querySelector("#new-note").value.trim() || "新入住，待补充照护观察记录";
    const rawTags = document.querySelector("#new-tags").value.trim();

    if (!name) {
      showToast("请先填写老人姓名");
      return;
    }

    const riskClassMap = {
      重点关注: "risk-high",
      需要关注: "risk-medium",
      状态平稳: "risk-stable",
    };
    const avatarClasses = ["", "orange", "blue", "purple"];
    const newId = Math.max(...residents.map((resident) => resident.id)) + 1;
    const tags = rawTags
      ? rawTags.split(/[、，,\s]+/).filter(Boolean).map(escapeHtml)
      : ["新入住", care, "待补充偏好"];

    residents.push({
      id: newId,
      name: escapeHtml(name),
      age,
      room: escapeHtml(room),
      care,
      avatarClass: avatarClasses[(newId - 1) % avatarClasses.length],
      risk,
      riskClass: riskClassMap[risk],
      summary: "新入住老人档案已建立，建议先观察 3 天睡眠、活动、情绪和护理反馈，再生成更稳定的个性化计划。",
      note: escapeHtml(note),
      tags,
      careMemory: buildDefaultCareMemory({ risk, note, tags }),
      metrics: [
        { label: "昨夜睡眠", value: "待采集", trend: "等待床垫数据", kind: "good" },
        { label: "夜间醒来", value: "待采集", trend: "入住后自动记录", kind: "good" },
        { label: "活动参与", value: "待观察", trend: "护工反馈补充", kind: "good" },
        { label: "训练完成度", value: "未开始", trend: "可安排初始评估", kind: "good" },
      ],
    });

    closeModal();
    state.search = "";
    state.residentFilter = "全部";
    state.selectedResidentId = newId;
    state.page = "resident-detail";
    scheduleStateSave();
    render();
    showToast("老人档案已添加，可继续补充健康计划");
  }
  if (action === "open-family") openFamilyPreview();
  if (action === "send-family") {
    closeModal();
    showToast("仅模拟同步，未向任何家属发送消息");
  }
  if (action === "regenerate") openGenerateModal();
  if (action === "approve-plan") {
    try {
      approvePlan(state.selectedResidentId);
      clearTimeout(saveStateTimer);
      const saved = await saveStateNow();
      render();
      showToast(saved === false ? "已确认但保存失败，请点击保存状态重试" : "草案已确认，已完成记录保留");
    } catch (error) { showToast(error.message); }
  }
  if (action === "discard-draft") {
    const draft = state.planDrafts.find((item) => item.residentId === state.selectedResidentId);
    if (draft) state.planHistory.push({ ...cloneDemoData(draft), status: "discarded" });
    state.planDrafts = state.planDrafts.filter((item) => item.residentId !== state.selectedResidentId);
    scheduleStateSave(); render();
  }
  if (action === "plan-history") {
    const entries = (visibleHistoryView()?.planHistory || state.planHistory).filter((item) => item.residentId === state.selectedResidentId);
    const labels = { approved: "已确认", "superseded-draft": "已被新草案替代", discarded: "已放弃" };
    openModal(`<h2>计划版本历史</h2>${entries.length ? entries.slice().reverse().map((entry) => `
      <div class="panel"><strong>第 ${entry.version} 版 · ${labels[entry.status] || escapeHtml(entry.status)} · ${escapeHtml(entry.createdAt)}</strong>
        ${(entry.tasks || []).map((task) => `<p>${task.time} ${task.title}：${task.detail}</p>`).join("")}
        ${entry.previousTasks ? `<details><summary>替换前的计划与执行快照</summary>${entry.previousTasks.map((task) => `<p>${task.time} ${task.title} · ${task.status === "completed" ? "已执行" : "未执行"}<br>${task.detail}</p>`).join("")}</details>` : ""}
      </div>`).join("") : "<p>暂无历史版本</p>"}<button class="secondary-button" data-action="close-modal">返回</button>`);
  }
  if (action === "show-source") {
    const sourceContext = visibleHistoryView() || dayContext;
    if (sourceContext) {
      openModal(`<h2>数据来源 · ${escapeHtml(sourceContext.date || '旧账本')}</h2><p>${escapeHtml(sourceContext.provenance?.note || '')}</p>
        <div class="panel">${(sourceContext.provenance?.files || []).map((file) => `<p>${escapeHtml(file)}</p>`).join('')}
        <p>当前模式：${escapeHtml(sourceContext.mode)}；记录时间：${escapeHtml(sourceContext.updatedAt || '尚未保存')}。</p>
        ${(sourceContext.provenance?.excludedFields || []).length ? `<p>已排除包含未来日期描述的字段：${escapeHtml(sourceContext.provenance.excludedFields.join('、'))}</p>` : ''}
        <p>按日模式不复制样例任务或样例反馈；已确认园艺偏好按来源日期筛选，仅作为背景，不自动下发任务。</p></div><button class="secondary-button" data-action="close-modal">关闭</button>`);
      return;
    }
    openModal(`
      <h2>数据来源</h2>
      <p class="modal-subtitle">状态摘要生成于今日 07:45</p>
      <div class="panel">
        <div class="week-goal"><strong>智能床垫</strong><p>睡眠时长、夜间醒来、翻身与受压趋势</p></div>
        <div class="week-goal"><strong>节奏手愈训练系统</strong><p>完成度、正确率、反应速度与训练强度</p></div>
        <div class="week-goal"><strong>护工照护记录</strong><p>活动参与、情绪观察、异常事件与人工备注</p></div>
        <div class="week-goal"><strong>老人历史档案</strong><p>护理等级、健康标签、作息与个人偏好</p></div>
      </div>
      <div class="modal-actions"><button class="primary-button" data-action="close-modal">知道了</button></div>
    `);
  }
  if (action === "group-info") {
    openModal(`
      <h2>分组原则</h2>
      <p class="modal-subtitle">提高执行效率，同时保留个体差异</p>
      <div class="family-preview">
        <p style="margin:0">系统仅合并活动能力、训练强度和时间需求相近的任务。翻身护理、异常观察等个体风险任务不会合并。护工可随时将老人移出分组。</p>
      </div>
      <div class="modal-actions"><button class="primary-button" data-action="close-modal">知道了</button></div>
    `);
  }
  if (action === "show-ai-settings") {
    openModal(`
      <h2>AI 生成设置</h2>
      <p class="modal-subtitle">Demo 默认离线可运行；配置本地服务后可调用大语言模型。</p>
      <div class="family-preview">
        <strong>推荐方式</strong>
        <p>不要把 API Key 写进前端页面。复制 <code>.env.example</code> 为 <code>.env</code>，填入 <code>OPENAI_API_KEY</code>，再运行 <code>node server.js</code>。</p>
      </div>
      <div class="family-preview" style="margin-top:12px">
        <strong>无网络时</strong>
        <p>系统会自动使用本地规则引擎生成计划，仍然可以完整演示“数据采集—计划生成—执行反馈—计划更新”的流程。</p>
      </div>
      <div class="modal-actions"><button class="primary-button" data-action="close-modal">知道了</button></div>
    `);
  }
  if (action === "show-feedback") {
    openModal(`
      <h2>Demo 体验反馈</h2>
      <p class="modal-subtitle">您的意见会帮助我们优化真实工作流程</p>
      <div class="form-group">
        <label>您认为最有帮助的功能</label>
        <select class="form-control"><option>今日任务汇总</option><option>老人风险提醒</option><option>分组照护</option><option>家属摘要</option></select>
      </div>
      <div class="form-group">
        <label>实际使用中最担心的问题</label>
        <textarea class="form-control" placeholder="例如：录入是否太繁琐、提醒是否过多..."></textarea>
      </div>
      <div class="modal-actions">
        <button class="secondary-button" data-action="close-modal">取消</button>
        <button class="primary-button" data-action="submit-demo-feedback">提交反馈</button>
      </div>
    `);
  }
  if (action === "submit-demo-feedback") {
    closeModal();
    showToast("感谢反馈，已记录");
  }
  if (["show-shift", "show-stats", "show-settings"].includes(action)) showToast("该功能将在下一版开放");
});

document.addEventListener("input", (event) => {
  if (event.target.id === "resident-search") {
    state.search = event.target.value.trim();
    renderResidents();
    const input = document.querySelector("#resident-search");
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
  }
});

document.addEventListener('change', (event) => {
  if (event.target.id === 'plan-history-date' && event.target.value) selectPlanHistoryDate(event.target.value);
});

modalRoot.addEventListener("click", (event) => {
  const option = event.target.closest(".option-button");
  if (option) {
    option.parentElement.querySelectorAll(".option-button").forEach((button) => button.classList.remove("selected"));
    option.classList.add("selected");
  }
  if (event.target.classList.contains("modal-backdrop")) closeModal();
});

async function initializeApp() {
  if (canUseLocalBackend()) {
    try {
      await refreshCalendar();
      const query = new URLSearchParams(location.search); const requested = query.get('carebridge_date'); const live = query.get('carebridge_mode') === 'live';
      await loadDay(live ? 'live' : calendarInfo.mockDates.includes(requested) ? 'mock' : 'live', live ? requested || calendarInfo.today : calendarInfo.mockDates.includes(requested) ? requested : calendarInfo.today);
      state.page = 'plans';
      state.selectedResidentId = residents.some((r) => r.id === 1001) ? 1001 : residents[0]?.id;
      render();
      window.addEventListener?.('beforeunload', (event) => { if (dayDirty) { event.preventDefault(); event.returnValue = ''; } });
      window.addEventListener?.('focus', () => { refreshCalendar().then(renderDateControls).catch(() => setSaveStatus('日期服务不可用，请检查连接')); });
    } catch (error) {
      backendLoadFailed = true;
      app.innerHTML = `<div class="empty-state">加载失败：${escapeHtml(error.message)}。请检查服务后刷新；未加载或覆盖任何账本。</div>`;
      setSaveStatus('加载失败 · 请刷新重试');
    }
    return;
  }
  await loadPersistedState();
  ensureWangGrandmaDemoData();
  residents = residents.map(normalizeResident);
  state.tasks = state.tasks.map(normalizeTask);
  render();
}

initializeApp();
