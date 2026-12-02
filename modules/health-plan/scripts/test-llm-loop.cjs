// 默认使用本地假网关；--live 使用项目 .env，发起两次真实 LLM 请求。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const http = require("node:http");
const vm = require("node:vm");
const { once } = require("node:events");
const CarePolicy = require("../care-policy.js");

const root = path.resolve(__dirname, "..");
const live = process.argv.includes("--live");
const daily = process.argv.includes("--daily");
const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "wang-llm-loop-"));
process.env.HEALTH_PLAN_DATA_FILE = path.join(tempDir, "state.json");
const savedOriginal = fs.readFileSync(path.join(root, "health-plan-data.json"));
const snapshot = JSON.parse(fs.readFileSync(path.join(root, "mock-data/wang-grandma/05_health_plan/health_plan_snapshots.json"), "utf8")).at(-1);
const report = { mode: live ? "live" : "stub", daily, residentId: 1001, startedAt: new Date().toISOString(), tempDir, checks: [] };
let gateway;
let server;
let gatewayMode = "valid";
let requestCount = 0;
let ctx;

async function listen(instance) {
  instance.listen(0, "127.0.0.1");
  await once(instance, "listening");
  return `http://127.0.0.1:${instance.address().port}`;
}

async function main() {
  if (!live) {
    gateway = http.createServer(async (req, res) => {
      let body = "";
      for await (const chunk of req) body += chunk;
      const request = JSON.parse(body);
      requestCount++;
      const input = JSON.parse(request.messages[1].content);
      assert.equal(input.resident.id, 1001);
      if (daily) { assert.match(input.planDate, /^\d{4}-\d{2}-\d{2}$/); assert.equal(input.dateContext.mode, 'live'); }
      assert.equal(request.response_format.type, "json_object");
      if (gatewayMode === "error") { res.writeHead(401); res.end("private upstream error"); return; }
      const tasks = structuredClone(snapshot.output.generated_daily_tasks);
      if (input.recentFeedbacks.some((feedback) => feedback.note.includes("测试闭环"))) {
        assert.match(input.careMemory.activityTolerance, /降低强度/);
        const activity = tasks.find((task) => task.type === "身体活动");
        activity.title = "短时坐姿活动";
        activity.detail = "活动缩短至 3 分钟，增加休息；疲劳时停止。";
        activity.durationMinutes = 3;
        activity.feedbackIds = [input.recentFeedbacks.at(-1).id];
        activity.reason = "护工反馈活动后疲劳，因此缩短活动，按确认上限增加休息。";
        if (gatewayMode === "unchanged") activity.detail = input.recentTasks.find((task) => task.type === "身体活动").detail;
        if (gatewayMode === "overlimit") { activity.durationMinutes = 10; activity.detail = "活动缩短至 10 分钟，增加休息。"; }
      }
      if (gatewayMode === "invalid") tasks[0].time = "29:99";
      res.setHeader("Content-Type", "application/json");
      res.end(JSON.stringify({ model: "test-gateway", choices: [{ finish_reason: "stop", message: { content: JSON.stringify({ dailyTasks: tasks }) } }] }));
    });
    process.env.OPENAI_BASE_URL = await listen(gateway);
    process.env.OPENAI_API_KEY = "local-test-only";
    process.env.OPENAI_MODEL = "test-gateway";
  }
  ({ server } = require(path.join(root, "server.js")));
  const base = await listen(server);
  const health = await fetch(`${base}/api/health`).then((r) => r.json());
  assert.equal(health.aiConfigured, true, "没有可用的 API Key，请在 .env 中配置");
  report.config = { model: health.model, baseUrl: health.baseUrl, timeoutMs: health.timeoutMs };
  for (const resource of ["/.env", "/server.js", "/health-plan-data.json"]) {
    assert.equal((await fetch(base + resource)).status, 404);
  }
  report.checks.push("私密文件不可通过静态服务下载");
  const post = (url, data) => fetch(base + url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  assert.equal((await post("/api/state", { residents: [snapshot.input.resident], tasks: snapshot.output.generated_daily_tasks, feedbacks: [] })).status, 200);

  const events = {};
  const element = { addEventListener() {}, classList: { add() {}, remove() {} }, textContent: "", innerHTML: "" };
  const document = {
    addEventListener(type, handler) { events[type] = handler; },
    querySelector(selector) {
      if (selector === "#feedback-note") return { value: "测试闭环：活动 5 分钟后疲劳，休息后缓解；下次请缩短活动、增加休息。" };
      if (selector === "#feedback-limit") return { value: "3" };
      if (selector.includes('data-option-group="completion"')) return { textContent: "部分完成" };
      if (selector.includes('data-option-group="condition"')) return { textContent: "需要关注" };
      return element;
    },
    querySelectorAll() { return []; },
  };
  ctx = vm.createContext({ console, CarePolicy, AbortController, AbortSignal, setTimeout, clearTimeout, Intl, Date, location: { protocol: "http:" }, document, window: {}, fetch: (url, options) => fetch(base + url, options) });
  const code = fs.readFileSync(path.join(root, "app.js"), "utf8").replace(/initializeApp\(\);\s*$/, "");
  vm.runInContext(code, ctx);
  if (daily) {
    await vm.runInContext("refreshCalendar();", ctx);
    // All subsequent reloads use the same API as the runtime page, not /api/state.
    vm.runInContext("loadPersistedState = () => loadDay('live', calendarInfo.today)", ctx);
  }
  await vm.runInContext("loadPersistedState()", ctx);
  if (daily) {
    assert.equal(vm.runInContext('state.tasks.length', ctx), 0);
    assert.equal(vm.runInContext('state.feedbacks.length', ctx), 0);
    assert.equal(vm.runInContext('residentById(1001).metrics[0].value', ctx), '待记录');
    report.planDate = vm.runInContext('dayContext.date', ctx);
  }
  vm.runInContext("state.selectedResidentId=1001;state.page='resident-detail';render=()=>{};closeModal=()=>{};", ctx);
  const first = await vm.runInContext("generatePlanDraft(1001)", ctx);
  assert.equal(first.source, "ai", `首轮不是 AI：${first.fallbackReason}`);
  report.firstGeneration = first;
  console.log("首轮 AI 生成通过", first.model, first.latencyMs, "ms");
  ctx.generatedTasks = first.tasks;
  const originalTasks = vm.runInContext("JSON.stringify(state.tasks)", ctx);
  vm.runInContext("applyGeneratedTasks(1001, generatedTasks)", ctx);
  assert.equal(vm.runInContext("JSON.stringify(state.tasks)", ctx), originalTasks);
  assert.equal(await vm.runInContext("saveStateNow()", ctx), true);
  await vm.runInContext("loadPersistedState()", ctx);
  assert.equal(vm.runInContext("state.planDrafts.length", ctx), 1);
  vm.runInContext("approvePlan(1001)", ctx);
  const taskId = vm.runInContext("state.tasks.find(t=>t.type==='身体活动')?.id", ctx);
  assert.ok(taskId, "首轮缺少身体活动任务，无法执行本测试的疲劳反馈场景");
  // 调用实际前端点击处理函数，DOM 仅提供表单选项和备注；不声称视觉/UI 自动化覆盖。
  await events.click({ target: { closest(selector) { return selector === "[data-action]" ? { dataset: { action: "submit-feedback", taskId: String(taskId) } } : null; } } });
  vm.runInContext("clearTimeout(saveStateTimer)", ctx);
  assert.equal(await vm.runInContext("saveStateNow()", ctx), true);
  const feedback = vm.runInContext("state.feedbacks.at(-1)", ctx);
  if (daily) assert.equal(feedback.planDate, report.planDate);
  assert.equal(feedback.taskId, taskId);
  assert.ok(feedback.taskTitle);
  assert.match(vm.runInContext("residentById(1001).careMemory.activityTolerance", ctx), /降低强度/);
  report.feedback = feedback;
  report.checks.push("真实前端反馈处理函数更新任务状态、反馈和照护记忆");
  vm.runInContext("residents=[];state.tasks=[];state.feedbacks=[]", ctx);
  await vm.runInContext("loadPersistedState()", ctx);
  assert.equal(vm.runInContext("state.feedbacks.length", ctx), 1);
  assert.equal(vm.runInContext(`state.tasks.find(t=>t.id===${taskId}).status`, ctx), "completed");
  report.checks.push("API 保存并重新加载反馈和记忆");
  const second = await vm.runInContext("generatePlanDraft(1001)", ctx);
  assert.equal(second.source, "ai", `第二轮不是 AI：${second.fallbackReason}`);
  report.secondGeneration = second;
  console.log("反馈后 AI 再生成通过", second.model, second.latencyMs, "ms");
  const policyErrors = CarePolicy.validateFeedbackResponse(second.tasks, [feedback], first.tasks);
  assert.deepEqual(policyErrors, [], `反馈约束未满足：${policyErrors.join("；")}`);
  assert.ok(second.tasks.find((task) => task.type === "身体活动").durationMinutes <= 3);
  const executedRecord = vm.runInContext(`JSON.stringify(state.tasks.find(t=>t.id===${taskId}))`, ctx);
  ctx.generatedTasks = second.tasks;
  vm.runInContext("applyGeneratedTasks(1001, generatedTasks)", ctx);
  assert.equal(await vm.runInContext("saveStateNow()", ctx), true);
  await vm.runInContext("loadPersistedState()", ctx);
  assert.equal(vm.runInContext(`JSON.stringify(state.tasks.find(t=>t.id===${taskId}))`, ctx), executedRecord);
  const remainingCount = vm.runInContext("state.planDrafts[0].tasks.length", ctx);
  vm.runInContext("approvePlan(1001)", ctx);
  assert.equal(await vm.runInContext("saveStateNow()", ctx), true);
  await vm.runInContext("loadPersistedState()", ctx);
  assert.equal(vm.runInContext("state.tasks.length", ctx), remainingCount + 1);
  assert.equal(vm.runInContext(`JSON.stringify(state.tasks.find(t=>t.id===${taskId}))`, ctx), executedRecord);
  assert.equal(vm.runInContext("state.planHistory.length", ctx), 2);
  assert.equal(vm.runInContext("state.feedbacks[0].taskTitle", ctx), feedback.taskTitle);
  report.checks.push("两轮均为 AI；第二轮引用反馈、改变安排且遵守护工确认的 3 分钟上限（仅合成测试约束）", "草案保存重载及真实审核转换通过", "两次审核后已执行记录完全不变，旧版本和反馈保留");
  if (daily) {
    await vm.runInContext("switchDay('mock', '2026-08-23')", ctx);
    assert.equal(vm.runInContext('dayContext.mode', ctx), 'mock');
    assert.equal(vm.runInContext('residentById(1001).metrics[0].value', ctx), '5.9 小时');
    assert.equal(vm.runInContext('residentById(1001).gardenContext.length', ctx), 0);
    await vm.runInContext("switchDay('live')", ctx);
    assert.equal(vm.runInContext('dayContext.date', ctx), report.planDate);
    assert.equal(vm.runInContext('state.planHistory.length', ctx), 2);
    assert.equal(vm.runInContext('state.feedbacks.length', ctx), 1);
    report.checks.push('服务端当天从空任务开始；日期写入计划和反馈；mock 切换后正式记录不丢失');
  }
  if (!live) {
    for (const mode of ["invalid", "error", "unchanged", "overlimit"]) {
      gatewayMode = mode;
      const fallback = await vm.runInContext("generatePlanDraft(1001)", ctx);
      assert.equal(fallback.source, "offline");
      assert.ok(fallback.fallbackReason);
      assert.ok(!fallback.fallbackReason.includes("private upstream error"));
      assert.deepEqual(CarePolicy.validateFeedbackResponse(fallback.tasks, [feedback], first.tasks), []);
    }
    report.checks.push("非法任务和网关错误显式降级，不泄露上游错误体");
    assert.equal(requestCount, 6);
  }
  assert.deepEqual(fs.readFileSync(path.join(root, "health-plan-data.json")), savedOriginal);
  report.checks.push("项目原有数据账本保持不变");
  report.passed = true;
}

main().catch((error) => {
  report.passed = false;
  report.error = error.message;
  console.error(error.message);
  process.exitCode = 1;
}).finally(async () => {
  if (ctx) vm.runInContext("clearTimeout(saveStateTimer);clearTimeout(showToast.timer)", ctx);
  for (const instance of [server, gateway]) {
    if (instance?.listening) { instance.closeAllConnections(); await new Promise((resolve) => instance.close(resolve)); }
  }
  const outputDir = path.join(root, "test-results");
  fs.mkdirSync(outputDir, { recursive: true });
  const output = path.join(outputDir, `llm-loop-${daily ? 'daily-' : ''}${live ? "live" : "stub"}.json`);
  fs.writeFileSync(output, JSON.stringify(report, null, 2) + "\n");
  console.log(report.passed ? "PASS" : "FAIL", output);
});
