const fs = require('node:fs/promises');
const path = require('node:path');

const TIME_ZONE = 'Asia/Shanghai';
const fields = ['residents', 'tasks', 'feedbacks', 'planDrafts', 'planHistory'];
const clone = (value) => JSON.parse(JSON.stringify(value));
function fail(message, status = 400) { throw Object.assign(new Error(message), { status }); }
function clock(now = new Date()) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA', {
    timeZone: TIME_ZONE, year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(now).map((part) => [part.type, part.value]));
  return { today: `${parts.year}-${parts.month}-${parts.day}`, serverNow: now.toISOString(), timeZone: TIME_ZONE, source: 'server-clock' };
}
function validDate(date) {
  if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
  const parsed = new Date(`${date}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === date;
}

function createDailyStore({ root, dataFile, readLegacy, now = () => new Date() }) {
  const file = `${dataFile}.days.json`;
  let queue = Promise.resolve();
  async function read() {
    try {
      const db = JSON.parse(await fs.readFile(file, 'utf8'));
      if (db.schemaVersion !== 1 || !db.days || typeof db.days !== 'object' || Array.isArray(db.days)) fail('按日账本格式损坏，请恢复备份', 500);
      return db;
    } catch (error) {
      if (error.code === 'ENOENT') return { schemaVersion: 1, days: {} };
      throw error;
    }
  }
  async function resolveDatasetBase() {
    const injected = (process.env.CAREBRIDGE_DATASET_DIR || '').trim();
    if (injected) {
      const withSource = path.join(injected, 'source');
      try {
        await fs.access(path.join(withSource, '01_core_profile/resident_master.json'));
        return withSource;
      } catch (_) {
        return injected;
      }
    }
    return path.join(root, 'mock-data/wang-grandma');
  }
  async function sources() {
    const base = await resolveDatasetBase();
    const names = ['01_core_profile/resident_master.json', '04_carememory/profiles.json', '05_health_plan/health_plan_snapshots.json', '07_garden_care/downstream_interface_exports.json'];
    const [master, profiles, snapshots, garden] = await Promise.all(names.map(async (name) => JSON.parse(await fs.readFile(path.join(base, name), 'utf8'))));
    if (!Number.isInteger(master.legacy_numeric_id) || !Array.isArray(snapshots) || !snapshots.length || !profiles.some((p) => p.resident_id === master.resident_id)) fail('mock 档案关联不完整', 500);
    const dates = snapshots.map((s) => s.input?.resident?.careMemory?.updatedAt?.slice(0, 10));
    if (dates.some((d) => !validDate(d)) || new Set(dates).size !== dates.length || snapshots.some((s) => s.input.resident.id !== master.legacy_numeric_id || !Array.isArray(s.output?.generated_daily_tasks))) fail('mock 快照日期或居民关联无效', 500);
    return { master, profile: profiles.find((p) => p.resident_id === master.resident_id), snapshots, garden, dates: dates.sort(), files: names.map((n) => path.join(base, n)) };
  }
  function validateTarget(mode, date, source) {
    if (!['live', 'mock', 'legacy'].includes(mode)) fail('未知记录模式');
    if (mode === 'legacy') return;
    if (!validDate(date)) fail('日期必须是有效的 YYYY-MM-DD');
    if (date > clock(now()).today) fail('不能记录未来日期的执行情况');
    if (mode === 'mock' && !source.dates.includes(date)) fail('该日期没有 mock 快照', 404);
  }
  function wang(source, date) {
    const { master: m, profile: p } = source;
    const birth = m.birth_date;
    const age = Number(date.slice(0, 4)) - Number(birth.slice(0, 4)) - (date.slice(5) < birth.slice(5) ? 1 : 0);
    return {
      id: m.legacy_numeric_id, sourceResidentId: m.resident_id, name: m.display_name, age,
      room: m.room, care: m.care_level, avatarClass: 'blue', tags: m.preferences,
      risk: '待观察', riskClass: 'risk-medium', note: '当天状态待护工记录',
      careMemory: {
        activityTolerance: `合成长期档案（非当日测量）：${m.usual.activity}；照护档案补充：${p.usual.activity}`,
        cognitiveTraining: '合成偏好：喜欢简单手部节奏互动；当天表现待记录。',
        emotionalPreference: p.preferences.join('；'),
        riskPattern: '当天风险未评估；请结合实际观察，勿将历史样例作为当天事实。',
        familyInteraction: m.emergency_contact.usual_contact_pattern,
        updatedAt: null,
      },
      dataSource: { kind: 'mock-profile', synthetic: true, datasetVersion: m.dataset_version },
    };
  }
  function gardenContext(source, date, ids) {
    return source.garden.to_care_plan_co_creation.filter((p) => p.human_confirmed === true && p.time_range.split('/')[1] <= date && (!ids || ids.includes(p.pattern_id)));
  }
  async function build(mode, date, db, source) {
    validateTarget(mode, date, source);
    const legacy = await readLegacy();
    if (mode === 'legacy') return { ...legacy, mode, date: null, revision: 0, readOnly: true, provenance: { note: '旧账本日期未归属，原样保留；不算作今天的记录。' } };
    const key = `${mode}:${date}`;
    if (db.days[key]) return clone(db.days[key]);
    const result = { mode, date, revision: 0, residents: [], tasks: [], feedbacks: [], planDrafts: [], planHistory: [], priorFeedbacks: [], updatedAt: null };
    if (mode === 'mock') {
      const snapshot = source.snapshots.find((s) => s.input.resident.careMemory.updatedAt.startsWith(date));
      const resident = { ...wang(source, date), ...clone(snapshot.input.resident) };
      const excludedFields = [];
      // A supplied 8/23 narrative mentions 8/21–24. Exclude that whole claim;
      // never rewrite it as a supposedly known 8/23 observation.
      for (const [key, value] of Object.entries(resident.careMemory)) {
        const ranges = typeof value === 'string' ? [...value.matchAll(/(\d{1,2})月\d{1,2}\s*[-–至]\s*(?:(\d{1,2})月)?(\d{1,2})日/g)] : [];
        if (ranges.some((m) => `${date.slice(0, 4)}-${(m[2] || m[1]).padStart(2, '0')}-${m[3].padStart(2, '0')}` > date)) {
          resident.careMemory[key] = '原字段包含场景日期之后的描述，已排除；以本日可用反馈为准。';
          excludedFields.push(`careMemory.${key}`);
        }
      }
      const patterns = gardenContext(source, date, snapshot.integration_context?.garden_care?.confirmed_pattern_ids || []);
      resident.gardenContext = patterns;
      result.residents = [resident];
      result.tasks = snapshot.output.generated_daily_tasks.map((t) => ({ ...clone(t), sourceType: t.type, type: t.type === '生命体征' ? '状态观察' : t.type, source: 'mock-example', planDate: date, status: 'pending' }));
      const feedback = clone(snapshot.input.feedback);
      const task = result.tasks.find((t) => t.id === feedback.taskId);
      if (task) {
        Object.assign(feedback, { taskTitle: task.title, taskType: task.type, planDate: date, source: 'mock-example' });
        result.feedbacks = [feedback];
        task.status = 'completed'; task.feedback = feedback;
      }
      result.provenance = { synthetic: true, note: '历史合成场景；初始任务为样例输出，不是本次 AI 生成。进度按关联反馈计算。', files: source.files, snapshotDate: date, excludedFields };
    } else {
      const previous = Object.values(db.days).filter((d) => d.mode === 'live' && d.date < date).sort((a, b) => a.date.localeCompare(b.date));
      // Replay edits never enter daily records. Use the newest earlier formal resident profile.
      const people = new Map((legacy.residents || []).map((r) => [r.id, clone(r)]));
      people.set(source.master.legacy_numeric_id, wang(source, date));
      for (const day of previous) for (const r of day.residents) people.set(r.id, clone(r));
      result.residents = [...people.values()].map((r) => ({
        ...r, metrics: [{ label: '当日状态', value: '待记录', trend: '尚未接入当天设备测量', kind: '' }],
        summary: '当天尚无状态测量。档案和历史反馈仅作背景，请记录本日执行情况。',
        risk: '待观察', riskClass: 'risk-medium',
      }));
      const resident = result.residents.find((r) => r.id === source.master.legacy_numeric_id);
      resident.age = wang(source, date).age;
      resident.gardenContext = gardenContext(source, date);
      result.priorFeedbacks = previous.flatMap((d) => d.feedbacks.map((f) => ({ ...f, planDate: d.date }))).slice(-200);
      result.provenance = { syntheticProfile: true, note: '按真实日期记录操作；王奶奶基础档案为合成数据，当天指标待采集。历史反馈不代表今天已经执行。', files: source.files, inheritedFromDate: previous.at(-1)?.date || null };
    }
    return result;
  }
  async function get(mode, date) { return build(mode, date, await read(), await sources()); }
  async function calendar() {
    const [db, source] = await Promise.all([read(), sources()]);
    return { ...clock(now()), mockDates: source.dates, recordedDates: Object.values(db.days).filter((d) => d.mode === 'live').map((d) => d.date).sort(), legacyAvailable: Boolean((await readLegacy()).hasSavedData) };
  }
  async function save(mode, date, payload) {
    const write = async () => {
      const [db, source] = await Promise.all([read(), sources()]);
      validateTarget(mode, date, source);
      if (mode === 'legacy') fail('旧账本只读，请使用按日记录', 403);
      const previous = await build(mode, date, db, source);
      if (!payload || typeof payload !== 'object') fail('按日记录必须是 JSON 对象');
      if (payload.revision !== previous.revision) fail('该日期已被其他页面更新，请重新加载后再修改（未覆盖已有记录）', 409);
      if (!fields.every((f) => Array.isArray(payload[f]))) fail('按日记录字段不完整');
      const ids = new Set(payload.residents.map((r) => r.id));
      if (ids.size !== payload.residents.length || [...ids].some((id) => !Number.isInteger(id))) fail('居民 ID 无效或重复');
      for (const f of fields.slice(1)) {
        if (payload[f].some((item) => !item || !ids.has(item.residentId) || (item.planDate && item.planDate !== date))) fail('记录的居民或所属日期不匹配');
      }
      if (new Set(payload.tasks.map((t) => t.id)).size !== payload.tasks.length) fail('任务 ID 重复');
      if (new Set(payload.feedbacks.map((f) => f.id)).size !== payload.feedbacks.length || new Set(payload.feedbacks.map((f) => f.taskId)).size !== payload.feedbacks.length) fail('反馈 ID 或任务关联重复');
      const taskIds = new Set(payload.tasks.map((t) => t.id));
      if (payload.feedbacks.some((f) => !taskIds.has(f.taskId) || payload.tasks.find((t) => t.id === f.taskId).residentId !== f.residentId)) fail('反馈必须关联本日同一居民的任务');
      const timestamp = now().toISOString();
      const next = { ...previous, revision: previous.revision + 1, updatedAt: timestamp };
      for (const f of fields) next[f] = clone(payload[f]);
      for (const f of fields.slice(1)) next[f] = next[f].map((item, index) => {
        const old = previous[f].find((p, oldIndex) => item.id != null ? p.id === item.id : f === 'planDrafts' ? p.residentId === item.residentId && p.version === item.version : oldIndex === index);
        return { ...item, planDate: date, recordedAt: old?.recordedAt || timestamp };
      });
      next.feedbacks = next.feedbacks.map((item) => {
        const old = previous.feedbacks.find((f) => f.id === item.id);
        return { ...item, createdAt: old?.createdAt || timestamp, recordedAt: old?.recordedAt || timestamp, source: old?.source || (mode === 'mock' ? 'mock-replay-entry' : 'caregiver-entry') };
      });
      for (const t of next.tasks) { const feedback = next.feedbacks.find((f) => f.taskId === t.id); if (feedback) { t.feedback = feedback; t.status = 'completed'; } }
      // Completed records are append-only through this API as well as in the UI.
      for (const old of previous.feedbacks) if (!next.feedbacks.some((f) => f.id === old.id && f.note === old.note && f.taskId === old.taskId && f.completion === old.completion && f.condition === old.condition && f.activityLimitMinutes === old.activityLimitMinutes)) fail('已提交反馈不能删除或覆盖');
      for (const old of previous.tasks.filter((t) => t.status === 'completed' || t.feedback)) {
        const task = next.tasks.find((t) => t.id === old.id);
        if (!task || ['title', 'detail', 'type', 'time', 'residentId', 'status'].some((f) => task[f] !== old[f])) fail('已执行任务不能删除或改写');
      }
      db.days[`${mode}:${date}`] = next;
      const temp = `${file}.tmp`;
      await fs.writeFile(temp, JSON.stringify(db, null, 2) + '\n', 'utf8');
      await fs.rename(temp, file);
      return { ok: true, revision: next.revision, updatedAt: timestamp };
    };
    queue = queue.then(write, write);
    return queue;
  }
  return { get, save, calendar };
}
module.exports = { createDailyStore, clock, validDate };
