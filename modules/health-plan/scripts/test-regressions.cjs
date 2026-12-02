const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const CarePolicy = require("../care-policy.js");
const root = path.resolve(__dirname, "..");
const source = fs.readFileSync(path.join(root, "app.js"), "utf8").replace(/initializeApp\(\);\s*$/, "");
let count = 0;
function test(name, run) { run(); count++; console.log(`PASS ${name}`); }
function context() {
  const element = { addEventListener() {}, classList: { add() {}, remove() {} } };
  const ctx = vm.createContext({ CarePolicy, console, setTimeout, clearTimeout, document: { querySelector: () => element, querySelectorAll: () => [], addEventListener() {} }, location: { protocol: "file:" } });
  vm.runInContext(source, ctx);
  return ctx;
}
test("否定词不反转为异常；混合表达保留真正异常", () => {
  for (const note of ["无疲劳，无不适", "未见明显疲劳和不适", "没有疼痛", "否认疼痛", "预防疲劳", "若出现疲劳则停止"]) {
    assert.equal(CarePolicy.analyzeFeedback({ note, completion: "顺利完成", condition: "状态良好" }).concern, false, note);
  }
  for (const note of ["无疲劳，但膝痛", "有点疲劳", "活动后不适，休息后缓解"]) assert.equal(CarePolicy.analyzeFeedback({ note }).concern, true, note);
  assert.equal(CarePolicy.analyzeFeedback({ note: "无不适", condition: "略有疲劳" }).concern, true);
});
test("原始长期画像和全部观察保留，正常反馈不会写成降低强度", () => {
  const ctx = context();
  const result = vm.runInContext(`(() => {
    const r=residentById(1001);const t=state.tasks.find(t=>t.residentId===1001&&t.type==='身体活动');
    const original=JSON.stringify(r.careMemory);
    updateCareMemoryFromFeedback(t,{id:1,completion:'顺利完成',condition:'状态良好',note:'无疲劳，无不适',createdAt:'2026-09-04'});
    const positive=r.careMemory.activityTolerance;
    updateCareMemoryFromFeedback(t,{id:2,completion:'部分完成',condition:'略有疲劳',note:'活动后疲劳',createdAt:'2026-09-05'});
    return {original,baseline:JSON.stringify(r.baselineCareMemory),positive,count:r.careObservations.length};
  })()`, ctx);
  assert.equal(result.baseline, result.original);assert.equal(result.count, 2);assert.ok(!result.positive.includes("降低强度"));
});
test("草案不改任务；审批保留执行记录和其他老人任务；历史可追溯", () => {
  const ctx = context();
  vm.runInContext(`state.tasks.find(t=>t.id===8281).status='completed';`, ctx);
  const initial = vm.runInContext("JSON.stringify(state.tasks)", ctx);
  vm.runInContext("applyGeneratedTasks(1001,buildOfflineGeneratedTasks(residentById(1001)))", ctx);
  assert.equal(vm.runInContext("JSON.stringify(state.tasks)", ctx), initial);
  vm.runInContext("approvePlan(1001)", ctx);
  assert.equal(vm.runInContext("state.tasks.find(t=>t.id===8281).status", ctx), "completed");
  assert.equal(vm.runInContext("state.tasks.filter(t=>t.residentId===1001&&t.time==='08:30'&&t.type==='状态观察').length", ctx), 1);
  assert.equal(vm.runInContext("state.tasks.filter(t=>t.residentId!==1001).length", ctx), 7);
  assert.equal(vm.runInContext("state.planHistory[0].previousTasks.length", ctx), 4);
  assert.throws(() => vm.runInContext("approvePlan(1001)", ctx), /没有待审核/);
});
test("草案生成后反馈变动，拒绝审批过期结果", () => {
  const ctx=context();
  vm.runInContext("applyGeneratedTasks(1001,buildOfflineGeneratedTasks(residentById(1001)));state.feedbacks.push({id:1,residentId:1001,note:'新增反馈'})",ctx);
  assert.throws(()=>vm.runInContext("approvePlan(1001)",ctx),/已变化/);
});
test("重点关注不会被自动解释为受压风险", () => {
  const ctx=context();
  const snapshots=JSON.parse(fs.readFileSync(path.join(root,"mock-data/wang-grandma/05_health_plan/health_plan_snapshots.json"),"utf8"));
  ctx.resident=snapshots[1].input.resident;
  assert.equal(vm.runInContext("buildOfflineGeneratedTasks(resident)[0].type",ctx),"状态观察");
});
test("照抄旧计划、缺失反馈引用、超限数字及正文冲突都被拒绝", () => {
  const feedback={id:77,taskType:"身体活动",completion:"部分完成",condition:"略有疲劳",note:"五分钟后疲劳",activityLimitMinutes:3};
  const good={type:"身体活动",detail:"活动缩短至 3 分钟，增加休息。",durationMinutes:3,feedbackIds:[77],reason:"根据护工反馈疲劳，缩短活动。"};
  const old={...good,detail:"安排 15-25 分钟活动，疲劳时休息。"};
  assert.deepEqual(CarePolicy.validateFeedbackResponse([good],[feedback],[old]),[]);
  for(const bad of [{...good,detail:old.detail},{...good,feedbackIds:[]},{...good,durationMinutes:10},{...good,detail:"活动缩短至 3-10 分钟，增加休息。"}]) assert.ok(CarePolicy.validateFeedbackResponse([bad],[feedback],[old]).length);
});
test("护工确认上限跨正常反馈和近期窗口保留", () => {
  const resident={careLimits:{"身体活动":{maxDurationMinutes:3,feedbackId:77,note:"确认上限"}}};
  const req=CarePolicy.requirements([{id:78,taskType:"身体活动",completion:"顺利完成",condition:"状态良好",note:"无疲劳"}],resident);
  assert.equal(req[0].maxDurationMinutes,3);assert.equal(req[0].feedbackId,77);
  assert.equal(CarePolicy.requirements([],resident)[0].maxDurationMinutes,3);
});
test("离线兜底同样满足显式反馈约束", () => {
  const ctx=context();ctx.feedback={id:77,taskType:"身体活动",completion:"部分完成",condition:"略有疲劳",note:"活动后疲劳",activityLimitMinutes:3};
  const tasks=vm.runInContext("buildOfflineGeneratedTasks(residentById(1001),[feedback])",ctx);
  assert.deepEqual(CarePolicy.validateFeedbackResponse(tasks,[ctx.feedback],[]),[]);
});
console.log(`${count} regression groups passed.`);
