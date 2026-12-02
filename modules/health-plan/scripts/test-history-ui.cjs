const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const CarePolicy = require('../care-policy.js');
const code = fs.readFileSync(path.join(__dirname, '../app.js'), 'utf8').replace(/initializeApp\(\);\s*$/, '');
const nodes = new Map();
const node = (key) => { if (!nodes.has(key)) nodes.set(key, { innerHTML: '', addEventListener() {}, classList: { add() {}, remove() {} } }); return nodes.get(key); };
let requests = [];
const ctx = vm.createContext({ CarePolicy, console, setTimeout, clearTimeout, AbortSignal,
  document: { querySelector: node, querySelectorAll: () => [], addEventListener() {} }, window: { scrollTo() {} }, location: { protocol: 'http:' },
  fetch: async (url, options) => {
    requests.push({ url, method: options?.method || 'GET' });
    if (url === '/api/date') return { ok: true, json: async () => ({ today: '2026-09-04', mockDates: ['2026-08-23'], recordedDates: ['2026-09-03'] }) };
    return { ok: true, json: async () => JSON.parse(vm.runInContext(`JSON.stringify({ date:'2026-09-03',mode:'live',residents:[residentById(1001)],tasks:[{...state.tasks.find(t=>t.residentId===1001),planDate:'2026-09-03', title:'王奶奶历史测试任务'}],planHistory:[],feedbacks:[] })`,ctx)) };
  },
});
async function main() {
  vm.runInContext(code, ctx);
  vm.runInContext(`calendarInfo={today:'2026-09-04',mockDates:['2026-08-23'],recordedDates:['2026-09-03']};dayContext={date:'2026-09-04',mode:'live'};`, ctx);
  const before = vm.runInContext('JSON.stringify({residents,tasks:state.tasks,feedbacks:state.feedbacks,dayContext})', ctx);
  for (const page of ['home','residents','profile','plans','resident-detail']) {
    vm.runInContext(`state.page='${page}';renderDateControls()`,ctx);
    assert.equal(node('#plans-calendar').hidden, !['plans','resident-detail'].includes(page));
  }
  vm.runInContext(`state.page='plans'`,ctx);
  await vm.runInContext(`selectPlanHistoryDate('2026-09-03')`,ctx);
  assert.match(node('#app').innerHTML, /王奶奶历史测试任务/);
  assert.doesNotMatch(node('#app').innerHTML, /data-action="complete-task"/);
  vm.runInContext(`state.page='resident-detail';state.selectedResidentId=1001`,ctx);
  await vm.runInContext(`selectPlanHistoryDate('2026-09-03')`,ctx);
  assert.match(node('#app').innerHTML, /王奶奶历史测试任务/);
  assert.doesNotMatch(node('#app').innerHTML, /data-action="regenerate"|data-action="complete-task"/);
  assert.match(node('#app').innerHTML, /data-action="show-care-memory"/);
  assert.doesNotMatch(node('#app').innerHTML, /记录说明|演示画像摘要|活动耐受/);
  vm.runInContext(`residentHistoryViews.get(1001).residents[0].careMemory.activityTolerance='历史耐受测试';openCareMemory()`,ctx);
  assert.match(node('#modal-root').innerHTML, /王奶奶 · 2026-09-03/);
  assert.match(node('#modal-root').innerHTML, /历史耐受测试/);
  assert.equal(await vm.runInContext('canMutateDay()',ctx), false);
  vm.runInContext(`state.selectedResidentId=1`,ctx);
  assert.equal(vm.runInContext('visibleHistoryView()',ctx), null);
  await vm.runInContext(`selectPlanHistoryDate('2026-09-03')`,ctx);
  assert.match(node('#app').innerHTML, /暂无这位老人的照护记录/);
  vm.runInContext(`state.selectedResidentId=1001`,ctx);
  await vm.runInContext(`selectPlanHistoryDate('2026-09-04')`,ctx);
  assert.match(node('#app').innerHTML, /data-action="regenerate"/);
  assert.doesNotMatch(node('#app').innerHTML, /记录说明|演示画像摘要|活动耐受/);
  vm.runInContext('openCareMemory()',ctx);
  assert.match(node('#modal-root').innerHTML, /王奶奶 · 2026-09-04/);
  assert.doesNotMatch(node('#modal-root').innerHTML, /历史耐受测试/);
  assert.equal(vm.runInContext('JSON.stringify({residents,tasks:state.tasks,feedbacks:state.feedbacks,dayContext})', ctx), before);
  assert.ok(requests.every((r) => r.method === 'GET'));
  vm.runInContext('clearTimeout(showToast.timer)', ctx);
  console.log('PASS 日历入口范围、计划历史、每位老人独立日期、只读保护、空记录提示、回到今天、历史查看不改当天数据');
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
