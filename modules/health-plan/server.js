const http = require("node:http");
const fs = require("node:fs");
const fsp = require("node:fs/promises");
const path = require("node:path");
const { URL } = require("node:url");
const CarePolicy = require("./care-policy.js");
const { createDailyStore, validDate } = require("./daily-store.js");

const ROOT = __dirname;
loadDotEnv();
const PORT = Number(process.env.PORT) || 4173;
const HOST = process.env.HOST || "127.0.0.1";
const DATA_FILE = process.env.HEALTH_PLAN_DATA_FILE || path.join(ROOT, "health-plan-data.json");
const AI_TIMEOUT_MS = Math.min(120000, Math.max(1000, Number(process.env.OPENAI_TIMEOUT_MS) || 45000));
const TASK_TYPES = ["状态观察", "翻身护理", "身体活动", "认知训练", "情绪陪伴", "饮食关注", "家属互动"];
let stateWriteQueue = Promise.resolve();
const dailyStore = createDailyStore({ root: ROOT, dataFile: DATA_FILE, readLegacy: readStateFile });

function loadDotEnv() {
  const envPath = path.join(ROOT, ".env");
  if (!fs.existsSync(envPath)) return;

  const lines = fs.readFileSync(envPath, "utf8").split(/\r?\n/);
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
    const [key, ...parts] = trimmed.split("=");
    if (!process.env[key]) {
      process.env[key] = parts.join("=").replace(/^["']|["']$/g, "");
    }
  }
}

function sendJson(res, status, payload) {
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(JSON.stringify(payload));
}

async function readStateFile() {
  try {
    const raw = await fsp.readFile(DATA_FILE, "utf8");
    const data = JSON.parse(raw);
    return {
      hasSavedData: true,
      residents: Array.isArray(data.residents) ? data.residents : [],
      tasks: Array.isArray(data.tasks) ? data.tasks : [],
      feedbacks: Array.isArray(data.feedbacks) ? data.feedbacks : [],
      planDrafts: Array.isArray(data.planDrafts) ? data.planDrafts : [],
      planHistory: Array.isArray(data.planHistory) ? data.planHistory : [],
      updatedAt: data.updatedAt || null,
    };
  } catch (error) {
    if (error.code === "ENOENT") {
      return {
        hasSavedData: false,
        residents: [],
        tasks: [],
        feedbacks: [],
        updatedAt: null,
      };
    }
    throw error;
  }
}

async function writeStateFile(payload) {
  if (!payload || !["residents", "tasks", "feedbacks"].every((key) => Array.isArray(payload[key]))) {
    const error = new Error("账本必须包含 residents、tasks、feedbacks 数组");
    error.status = 400;
    throw error;
  }
  const data = {
    residents: Array.isArray(payload.residents) ? payload.residents : [],
    tasks: Array.isArray(payload.tasks) ? payload.tasks : [],
    feedbacks: Array.isArray(payload.feedbacks) ? payload.feedbacks : [],
    planDrafts: Array.isArray(payload.planDrafts) ? payload.planDrafts : [],
    planHistory: Array.isArray(payload.planHistory) ? payload.planHistory : [],
    updatedAt: new Date().toISOString(),
  };
  const write = async () => {
    const tempFile = `${DATA_FILE}.tmp`;
    await fsp.writeFile(tempFile, `${JSON.stringify(data, null, 2)}\n`, "utf8");
    await fsp.rename(tempFile, DATA_FILE);
    return data;
  };
  stateWriteQueue = stateWriteQueue.then(write, write);
  return stateWriteQueue;
}

async function readJson(req) {
  let body = "";
  for await (const chunk of req) {
    body += chunk;
    if (body.length > 1024 * 1024) {
      throw new Error("请求体过大");
    }
  }
  return body ? JSON.parse(body) : {};
}

function stripJsonFence(text) {
  return text
    .trim()
    .replace(/^```json\s*/i, "")
    .replace(/^```\s*/i, "")
    .replace(/```$/i, "")
    .trim();
}

function modelFormatError(message) {
  const error = new Error(message);
  error.status = 422;
  return error;
}

function validateDailyTasks(tasks) {
  if (!Array.isArray(tasks) || tasks.length < 3 || tasks.length > 5) {
    throw modelFormatError("模型必须返回 3-5 条 dailyTasks");
  }
  return tasks.map((task) => {
    if (!task || !TASK_TYPES.includes(task.type) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(task.time)) {
      throw modelFormatError("模型任务的类型或时间格式无效");
    }
    const result = {};
    for (const key of ["time", "type", "title", "detail", "risk", "reason"]) {
      if (typeof task[key] !== "string" || !task[key].trim() || task[key].length > 2000) {
        throw modelFormatError(`模型任务字段 ${key} 无效`);
      }
      result[key] = task[key].trim();
    }
    result.evidenceIds = Array.isArray(task.evidenceIds) ? task.evidenceIds.filter(id => typeof id === 'string') : [];
    result.module = task.module === 'plantcog' ? 'plantcog' : null;
    result.feedbackIds = Array.isArray(task.feedbackIds) ? task.feedbackIds.filter((id) => typeof id === "number" || typeof id === "string") : [];
    if (task.durationMinutes != null && (!Number.isFinite(task.durationMinutes) || task.durationMinutes <= 0 || task.durationMinutes > 120)) {
      throw modelFormatError("模型任务时长无效：durationMinutes 必须是 1–120 的数字或 null");
    }
    result.durationMinutes = task.durationMinutes ?? null;
    return result;
  });
}

async function callLanguageModel(payload) {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) {
    const error = new Error("未配置 OPENAI_API_KEY");
    error.status = 503;
    throw error;
  }

  const baseUrl = (process.env.OPENAI_BASE_URL || "https://api.openai.com/v1").replace(/\/$/, "");
  const model = process.env.OPENAI_MODEL || "gpt-4o-mini";
  const resident = payload.resident || {};
  const careMemory = payload.careMemory || resident.careMemory || {};
  const recentTasks = payload.recentTasks || [];
  const recentFeedbacks = payload.recentFeedbacks || [];

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), AI_TIMEOUT_MS);
  const startedAt = Date.now();

  try {
    const response = await fetch(`${baseUrl}/chat/completions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model,
        temperature: 0.2,
        max_tokens: 2800, thinking: { type: 'disabled' },
        ...(process.env.OPENAI_JSON_MODE === "off" ? {} : { response_format: { type: "json_object" } }),
        messages: [
          {
            role: "system",
            content:
              "你是养老院智慧照护系统中的健康计划生成助手。只生成日常照护安排，不做医疗诊断、处方、用药调整或紧急处置建议。输出必须是严格 JSON，不要 Markdown。最高优先级：输入 feedbackRequirements 是护工确认的硬约束，每个 taskType 必须有对应任务；feedbackIds 必须包含原 feedbackId（原值原类型），durationMinutes 及 detail 中的时长必须不超过 maxDurationMinutes。档案、旧任务和样例中的较大时长不得覆盖硬约束。输出前逐项检查引用和时长。",
          },
          {
            role: "user",
            content: JSON.stringify({
              task:
                "请基于老人画像、长期照护记忆、近期任务和护工执行反馈，生成 3-5 条护工可执行的今日健康计划。字段为 dailyTasks，每项包含 time、type、title、detail、risk、reason。reason 用一句简短中文说明生成依据，不要输出 source_fields、评分或调试字段。type 只能从 状态观察、翻身护理、身体活动、认知训练、情绪陪伴、饮食关注、家属互动 中选择。长期照护记忆代表系统从历史计划和执行反馈中沉淀出的规律，应优先用于判断活动强度、训练难度、情绪陪伴方式、风险观察重点和家属互动方式。若反馈显示疲劳、不适、拒绝或完成困难，应降低强度、增加观察或改为更温和的活动；若反馈显示配合良好且状态稳定，可保持或小幅进阶。不要做医疗诊断、处方、用药调整或紧急处置建议。",
              resident,
              planDate: payload.planDate || null,
              dateContext: payload.dateContext || null,
              dateRule: "若提供 planDate，它是本次计划所属日期。历史反馈保留原日期，仅作为背景；待记录的指标不得编造为当日事实。mock-profile 与历史合成样例不是实时设备测量。",
              careMemory,
              integrationRule: "若careMemory.evidence_events存在：每项任务必须带evidenceIds数组，引用该列表的memory_id（禁止编造）；至少一项任务标module=plantcog，其余module=null。园艺任务是坐姿轻量观察，durationMinutes为1–15分钟，服从反馈硬上限。没有实时训练模块时不要求执行节奏摄像头训练。careMemory.session_support是已经确认的单次园艺支持情况，2独立/1引导/0较多协助或未完成，不是长期模式或认知分。存在session_support时至少一项园艺任务的evidenceIds必须引用最新园艺事件，reason明确结合本次观察/回忆等支持情况作出调整。不能把历史记录说成当天测量。暂停/疲劳时只建议低负担观察，具体执行仍由护工审核。",
              recentTasks,
              recentFeedbacks,
              feedbackRequirements: CarePolicy.requirements(recentFeedbacks, resident),
              outputContract: "每条任务还需 feedbackIds 数组（引用输入中相关反馈的 id，无则 []）和 durationMinutes（活动/训练的分钟数，不适用则 null）。对 feedbackRequirements 中每个类型必须给出一条回应任务，feedbackIds 引用该 feedbackId；reason 必须以【根据护工反馈】这六个字开头，接着说明该条反馈内容及本次调整依据，不得复用旧 reason。detail 不得照抄旧安排，需体现缩短、分段、休息或暂停等调整。若 maxDurationMinutes 非 null，它是护工确认的硬上限，durationMinutes 和 detail 中任何时长都不得超过它，不得擅自放宽；没给上限时不要自称已获护工确认。合成历史日期仅作资料来源，不要把旧日期描述为今天或昨天。",
              outputExample: {
                dailyTasks: [
                  {
                    time: "08:30",
                    type: "状态观察",
                    title: "晨间状态记录",
                    detail: "记录本次精神、进食和参与意愿，交由护工核对。",
                    risk: "观察",
                    reason: "根据已有画像安排常规观察，不把历史记录当作当日事实。",
                    durationMinutes: null,
                    feedbackIds: [],
                  },
                ],
              },
              feedbackResponseExamples: CarePolicy.requirements(recentFeedbacks, resident).map((item) => ({
                type: item.taskType,
                feedbackIds: [item.feedbackId],
                durationMinutes: item.maxDurationMinutes,
                reason: `根据护工反馈：${item.note}；本次缩短活动、增加休息，待护工审核。`,
                detail: item.maxDurationMinutes ? `缩短至不超过 ${item.maxDurationMinutes} 分钟，增加休息。` : "改为短时、低负担互动，具体时长待护工确认。",
              })),
            }),
          },
        ],
      }),
      signal: controller.signal,
    });

    if (!response.ok) {
      // 不把网关原始错误体回传前端，避免意外泄露凭据或内部信息。
      await response.body?.cancel();
      const error = new Error(`模型接口请求失败（HTTP ${response.status}），请检查网关、密钥、模型权限或额度`);
      error.status = 502;
      throw error;
    }

    const data = await response.json();
    if (data.choices?.[0]?.finish_reason && data.choices[0].finish_reason !== "stop") {
      throw modelFormatError("模型未完整生成计划，请重试");
    }
    const content = data.choices?.[0]?.message?.content;
    if (!content) throw modelFormatError("模型没有返回计划内容");

    const parsed = JSON.parse(stripJsonFence(content));
    const dailyTasks = validateDailyTasks(parsed.dailyTasks);
    const policyErrors = CarePolicy.validateFeedbackResponse(dailyTasks, recentFeedbacks, recentTasks, resident);
    if (policyErrors.length) {
      const error = new Error(`计划未通过反馈约束检查：${policyErrors.join("；")}`);
      error.status = 422;
      throw error;
    }

    return {
      source: "ai",
      model: data.model || model,
      latencyMs: Date.now() - startedAt,
      dailyTasks,
    };
  } catch (error) {
    if (error.name === "AbortError") {
      const timeoutError = new Error(`模型请求超时（${AI_TIMEOUT_MS / 1000}秒）`);
      timeoutError.status = 504;
      throw timeoutError;
    }
    if (error.status) throw error;
    const networkMessages = {
      UND_ERR_CONNECT_TIMEOUT: "无法连接模型网关（连接超时），请检查网络或稍后重试",
      ENOTFOUND: "模型网关域名无法解析，请检查网络和配置",
      ECONNREFUSED: "模型网关拒绝连接，请检查服务地址",
      ECONNRESET: "模型网关连接被中断，请稍后重试",
    };
    const safeError = new Error(error instanceof SyntaxError ? "模型返回的 JSON 无法解析" : networkMessages[error.cause?.code] || "模型连接失败或计划格式无效，请检查配置后重试");
    safeError.status = 502;
    throw safeError;
  } finally {
    clearTimeout(timeout);
  }
}

async function serveStatic(req, res, pathname) {
  const safePath = pathname === "/" ? "/index.html" : decodeURIComponent(pathname);
  // 仅发布页面资源；.env、服务端代码和本地数据账本不属于静态资源。
  if (!["/index.html", "/app.js", "/care-policy.js", "/styles.css"].includes(safePath)) {
    res.writeHead(404);
    res.end("Not found");
    return;
  }
  const filePath = path.normalize(path.join(ROOT, safePath));
  if (!filePath.startsWith(ROOT)) {
    res.writeHead(403);
    res.end("Forbidden");
    return;
  }

  try {
    const stat = await fsp.stat(filePath);
    if (!stat.isFile()) throw new Error("Not a file");
    const ext = path.extname(filePath);
    const typeMap = {
      ".html": "text/html; charset=utf-8",
      ".css": "text/css; charset=utf-8",
      ".js": "text/javascript; charset=utf-8",
      ".md": "text/markdown; charset=utf-8",
    };
    res.writeHead(200, {
      "Content-Type": typeMap[ext] || "application/octet-stream",
      "Cache-Control": "no-store",
    });
    fs.createReadStream(filePath).pipe(res);
  } catch {
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    res.end("Not found");
  }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);

  try {
    if (req.method === "GET" && url.pathname === "/api/date") {
      sendJson(res, 200, await dailyStore.calendar());
      return;
    }
    if (url.pathname === "/api/day" && ["GET", "POST"].includes(req.method)) {
      const mode = url.searchParams.get("mode") || "live";
      const date = url.searchParams.get("date");
      const data = req.method === "GET" ? await dailyStore.get(mode, date) : await dailyStore.save(mode, date, await readJson(req));
      sendJson(res, 200, data);
      return;
    }
    if (req.method === "GET" && url.pathname === "/api/health") {
      sendJson(res, 200, {
        ok: true,
        aiConfigured: Boolean(process.env.OPENAI_API_KEY),
        model: process.env.OPENAI_MODEL || "gpt-4o-mini",
        baseUrl: process.env.OPENAI_BASE_URL || "https://api.openai.com/v1",
        timeoutMs: AI_TIMEOUT_MS,
      });
      return;
    }

    if (req.method === "GET" && url.pathname === "/api/state") {
      sendJson(res, 200, await readStateFile());
      return;
    }

    if (req.method === "POST" && url.pathname === "/api/state") {
      const payload = await readJson(req);
      const data = await writeStateFile(payload);
      sendJson(res, 200, { ok: true, ...data });
      return;
    }

    if (req.method === "POST" && url.pathname === "/api/carebridge/validate-plan") {
      const payload = await readJson(req);
      const dailyTasks = validateDailyTasks(payload.dailyTasks);
      const errors = CarePolicy.validateFeedbackResponse(dailyTasks, payload.recentFeedbacks || [], payload.recentTasks || [], payload.resident || {});
      if (errors.length) throw modelFormatError(errors.join("；"));
      sendJson(res, 200, {dailyTasks}); return;
    }
    if (req.method === "POST" && url.pathname === "/api/generate-plan") {
      const payload = await readJson(req);
      if (payload.planDate != null && !validDate(payload.planDate)) throw Object.assign(new Error("计划日期无效"), { status: 400 });
      const result = await callLanguageModel(payload);
      sendJson(res, 200, result);
      return;
    }

    if (req.method === "GET" || req.method === "HEAD") {
      await serveStatic(req, res, url.pathname);
      return;
    }

    sendJson(res, 405, { error: "Method not allowed" });
  } catch (error) {
    sendJson(res, error.status || 500, {
      error: error.message || "服务器错误",
      source: "server",
    });
  }
});

if (require.main === module) {
  server.listen(PORT, HOST, () => {
    console.log(`健康计划 Demo 已启动：http://${HOST}:${PORT}`);
    console.log("离线模式可直接使用；配置 OPENAI_API_KEY 后可启用 AI 生成计划。");
  });
}

module.exports = { server, validateDailyTasks };
