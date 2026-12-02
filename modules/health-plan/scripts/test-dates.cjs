const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { createDailyStore, clock, validDate } = require('../daily-store.js');

async function main() {
  const root = path.resolve(__dirname, '..');
  const temp = await fs.mkdtemp(path.join(os.tmpdir(), 'care-dates-'));
  const original = await fs.readFile(path.join(root, 'health-plan-data.json'));
  const legacy = JSON.parse(original);
  let time = new Date('2026-09-04T15:59:59Z');
  const store = createDailyStore({ root, dataFile: path.join(temp, 'state.json'), now: () => time, readLegacy: async () => ({ ...legacy, hasSavedData: true }) });
  assert.equal(clock(time).today, '2026-09-04');
  assert.equal(clock(new Date('2026-09-04T16:00:00Z')).today, '2026-09-05');
  assert.ok(validDate('2024-02-29'));
  for (const date of ['2026-02-29', '2026-02-30', '2026-13-01', '../x', '', null]) assert.equal(validDate(date), false);
  const calendar = await store.calendar();
  assert.deepEqual(calendar.mockDates, ['2026-08-18', '2026-08-23', '2026-08-28']);
  for (const date of calendar.mockDates) {
    const day = await store.get('mock', date);
    assert.equal(day.tasks.length, 4);
    assert.equal(day.tasks.filter((t) => t.status === 'completed').length, 1);
    assert.equal(day.tasks[0].type, '状态观察');
    assert.equal(day.residents[0].gardenContext.length, date === '2026-08-28' ? 1 : 0);
    if (date === '2026-08-23') { assert.deepEqual(day.provenance.excludedFields, ['careMemory.activityTolerance']); assert.ok(!day.residents[0].careMemory.activityTolerance.includes('24日')); }
  }
  await assert.rejects(store.get('mock', '2026-08-19'), /没有 mock/);
  await assert.rejects(store.get('live', '2026-09-05'), /未来/);
  const day = await store.get('live', calendar.today);
  assert.equal(day.tasks.length, 0);
  assert.equal(day.feedbacks.length, 0);
  assert.equal(day.residents.length, new Set([...legacy.residents.map((r) => r.id), 1001]).size);
  day.tasks.push({ id: 1, residentId: 1001, title: '测试任务', detail: '测试', time: '10:00', type: '身体活动', status: 'completed' });
  day.feedbacks.push({ id: 2, residentId: 1001, taskId: 1, note: '仅测试', createdAt: '1990-01-01' });
  day.residents.find((r) => r.id === 1001).careLimits = { 身体活动: { maxDurationMinutes: 3, feedbackId: 2 } };
  await store.save('live', calendar.today, day);
  await assert.rejects(store.save('live', calendar.today, day), /其他页面更新/);
  const saved = await store.get('live', calendar.today);
  assert.equal(saved.feedbacks[0].planDate, calendar.today);
  assert.equal(saved.feedbacks[0].createdAt, time.toISOString());
  assert.equal(saved.tasks[0].planDate, calendar.today);
  const bad = structuredClone(saved); bad.tasks[0].title = '覆盖执行记录';
  await assert.rejects(store.save('live', calendar.today, bad), /已执行任务/);
  const wrongDate = structuredClone(saved); wrongDate.feedbacks[0].planDate = '2026-09-03';
  await assert.rejects(store.save('live', calendar.today, wrongDate), /所属日期/);
  const mock = await store.get('mock', '2026-08-28');
  mock.residents[0].careMemory.activityTolerance = '不得进入真实日期';
  await store.save('mock', mock.date, mock);
  time = new Date('2026-09-04T16:00:00Z');
  const tomorrow = await store.get('live', '2026-09-05');
  assert.equal(tomorrow.tasks.length, 0);
  assert.equal(tomorrow.feedbacks.length, 0);
  assert.equal(tomorrow.priorFeedbacks.length, 1);
  assert.equal(tomorrow.residents.find((r) => r.id === 1001).careLimits.身体活动.maxDurationMinutes, 3);
  assert.notEqual(tomorrow.residents.find((r) => r.id === 1001).careMemory.activityTolerance, '不得进入真实日期');
  assert.equal(tomorrow.residents[0].metrics[0].value, '待记录');
  const before = await store.get('live', '2026-09-03');
  assert.equal(before.priorFeedbacks.length, 0);
  assert.equal(before.residents.find((r) => r.id === 1001).careLimits, undefined);
  await store.save('live', '2026-09-05', tomorrow);
  const reopened = createDailyStore({ root, dataFile: path.join(temp, 'state.json'), now: () => time, readLegacy: async () => legacy });
  assert.equal((await reopened.get('live', '2026-09-04')).feedbacks.length, 1);
  assert.deepEqual((await reopened.calendar()).recordedDates, ['2026-09-04', '2026-09-05']);
  await assert.rejects(store.save('legacy', null, {}), /只读/);
  assert.deepEqual(await fs.readFile(path.join(root, 'health-plan-data.json')), original);
  console.log('PASS 日期校验、北京时间跨日、四源 mock 映射、未来隔离、按日继承、模式隔离、冲突拒绝、执行保护、重启持久化及原账本不变');
}
main().catch((error) => { console.error(error); process.exitCode = 1; });
