'use strict';

/**
 * OpenAI-compatible Chat Completions client (vision + JSON).
 *
 * Env:
 *   AI_API_BASE_URL / AI_API_KEY
 *   AI_MODEL                 — default chat model
 *   AI_VISION_MODEL          — preferred for photo analysis (required if AI_MODEL strips images)
 *
 * Also accepts GARDEN_AI_* aliases.
 */

function config() {
  const base = (process.env.AI_API_BASE_URL || process.env.GARDEN_AI_API_BASE_URL || '')
    .replace(/\/$/, '');
  const key = process.env.AI_API_KEY || process.env.GARDEN_AI_API_KEY;
  const model = process.env.AI_MODEL || process.env.GARDEN_AI_MODEL || 'deepseek-v4-pro';
  const visionModel = process.env.AI_VISION_MODEL
    || process.env.GARDEN_AI_VISION_MODEL
    || model;
  if (!base || !key) {
    const err = new Error('缺少 AI_API_BASE_URL / AI_API_KEY');
    err.code = 'AI_CREDENTIALS_MISSING';
    throw err;
  }
  return { base, key, model, visionModel };
}

function mimeFromPath(filePath) {
  const lower = String(filePath || '').toLowerCase();
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.webp')) return 'image/webp';
  if (lower.endsWith('.gif')) return 'image/gif';
  return 'image/jpeg';
}

function toDataUrl(buffer, mime) {
  return `data:${mime};base64,${buffer.toString('base64')}`;
}

function sanitizeJsonText(text) {
  let s = String(text || '').trim();
  const fence = s.match(/```(?:json)?\s*([\s\S]*?)```/i);
  if (fence) s = fence[1].trim();
  const start = s.indexOf('{');
  const end = s.lastIndexOf('}');
  if (start >= 0 && end > start) s = s.slice(start, end + 1);
  s = s.replace(/,\s*([}\]])/g, '$1');
  s = s.replace(/[\u201c\u201d]/g, '"');
  s = s.replace(/[\u2018\u2019]/g, "'");
  return s;
}

function extractJson(text) {
  if (!text) throw new Error('模型返回为空');
  const attempts = [String(text).trim(), sanitizeJsonText(text)];
  let lastErr;
  for (const candidate of attempts) {
    try {
      return JSON.parse(candidate);
    } catch (err) {
      lastErr = err;
    }
  }
  const err = new Error(lastErr?.message || '无法从模型输出解析 JSON');
  err.code = 'AI_JSON_PARSE';
  err.raw_snippet = String(text).slice(0, 800);
  throw err;
}

function messageHasImages(messages) {
  return messages.some((m) => Array.isArray(m.content)
    && m.content.some((p) => p?.type === 'image_url' || p?.image_url));
}

function pickContent(message = {}) {
  if (message.content && String(message.content).trim()) return String(message.content);
  // reasoning-only models sometimes dump JSON at the end of reasoning_content
  const reasoning = message.reasoning_content || message.reasoning || '';
  if (!reasoning) return '';
  const start = reasoning.lastIndexOf('{');
  const end = reasoning.lastIndexOf('}');
  if (start >= 0 && end > start) return reasoning.slice(start, end + 1);
  return '';
}

async function chatCompletions({
  messages,
  temperature = 0.2,
  max_tokens = 4096,
  jsonMode = false,
  model: modelOverride
}) {
  const { base, key, model } = config();
  const usedModel = modelOverride || model;
  const body = {
    model: usedModel,
    temperature,
    max_tokens,
    messages
  };
  if (jsonMode) body.response_format = { type: 'json_object' };

  const res = await fetch(`${base}/chat/completions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${key}`
    },
    body: JSON.stringify(body)
  });

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (jsonMode && (res.status === 400 || res.status === 422)) {
      return chatCompletions({
        messages, temperature, max_tokens, jsonMode: false, model: usedModel
      });
    }
    const err = new Error(data.error?.message || data.message || `AI HTTP ${res.status}`);
    err.code = 'AI_HTTP_FAILED';
    err.detail = data;
    throw err;
  }

  const msg = data.choices?.[0]?.message || {};
  const content = pickContent(msg);
  if (!content) {
    const err = new Error('模型未返回 content');
    err.code = 'AI_EMPTY';
    err.detail = data;
    throw err;
  }

  const promptTokens = data.usage?.prompt_tokens;
  const imagesSent = messageHasImages(messages);
  // Gateways that strip images keep prompt_tokens near plain-text size (~100–400)
  const imagesLikelyDropped = imagesSent
    && typeof promptTokens === 'number'
    && promptTokens < 800;

  return {
    content,
    raw: data,
    model: usedModel,
    prompt_tokens: promptTokens,
    images_likely_dropped: imagesLikelyDropped
  };
}

async function repairJson(brokenText, model) {
  const result = await chatCompletions({
    temperature: 0,
    max_tokens: 2200,
    jsonMode: true,
    model,
    messages: [
      {
        role: 'system',
        content: '你只输出合法 JSON 对象。不要 markdown，不要解释。修复语法错误，保留原有字段含义。'
      },
      {
        role: 'user',
        content: `把下面内容修复成合法 JSON：\n\n${String(brokenText).slice(0, 6000)}`
      }
    ]
  });
  return extractJson(result.content);
}

/**
 * Analyze before/after plant photos for care condition + activity prep.
 */
async function analyzeGardenCare({
  previousImage,
  currentImage,
  previousMime = 'image/jpeg',
  currentMime = 'image/jpeg',
  context = {}
}) {
  const { model, visionModel } = config();
  const system = `你是养老院「园艺共护」模块的视觉分析助手。
你必须先看两张照片的真实画面，再写养护候选与活动准备。

硬性规则：
1. 以照片为准。文字上下文只是接续线索，不能覆盖肉眼可见的蔫软、下垂、发黄、干枯。
2. 若本次叶子明显蔫软/下垂/发黄，overall 必须用 needs_attention，overall_label 必须直接写出来。
3. 只输出一个合法 JSON 对象，不要 markdown，不要注释，不要尾随逗号。
4. 所有判断都是候选（unconfirmed），不是已确认事实。
5. activity_prep.blocks 只能含 observe/recall/sense/decide/act/predict，共 4–5 个。
6. 语言用简体中文，口语、温和、适合长者。
7. care_candidates 最多 4 条，必须是长者能点选确认的「看见了什么」口语句（例如「有些叶子发黄了」），禁止写成「检查土壤湿度」「确认光照」「检查虫害」这类护工任务句。`;

  const userText = `上下文（仅供接续，不可覆盖照片）：
- 植物档案名：${context.plant_name || '未知'}
- 上次观察摘要：${context.previous_observation || '无'}
- 上次决定：${context.last_decision || '无'}
- 上次预测：${context.last_prediction || '无'}
- 下次开场草稿：${context.opening_prompt || '无'}
- 复看目标：${context.revisit_target || '无'}

请先对比【更早照片】与【本次照片】，再输出 JSON：
{
  "plant_name": "识别出的植物名",
  "species_confidence": 0.0,
  "overall": "needs_attention",
  "overall_label": "一句话养护状态（如实描述蔫软/发黄等）",
  "visual_findings": {
    "leaf_posture": "挺立|略软|明显下垂蔫软",
    "leaf_color": "正常绿|局部发黄|明显发黄",
    "compared_to_previous": "比上次更好|差不多|比上次更蔫/更差"
  },
  "leaf_focus": "叶片观察重点",
  "watering_code": "check_then_decide",
  "watering_hint": "浇水建议",
  "light_hint": "光照建议",
  "care_candidates": [
    {"dimension": "leaf_color", "text": "有些叶子发黄了", "confidence": 0.8},
    {"dimension": "leaf_posture", "text": "叶子有点软、耷拉下来了", "confidence": 0.8},
    {"dimension": "compare", "text": "这盆薄荷比上次看起来没精神", "confidence": 0.7}
  ],
  "activity_prep": {
    "summary": "本次活动怎么接续",
    "opening_prompt": "护工开场白（若叶子蔫了，开场应引导观察蔫软/发黄，而不是假装还在长）",
    "focus": "本次焦点",
    "blocks": [
      {"type": "observe", "prompt": "你觉得叶子现在是挺着的，还是有点软、耷拉下来了？", "options": ["叶子有点软、耷拉下来了", "有些叶子发黄了", "好像还好，不太确定"]},
      {"type": "recall", "prompt": "还记得上次叶子是什么样子吗？"},
      {"type": "sense", "prompt": "用手轻轻摸摸土面干不干？", "task": "check_soil"},
      {"type": "decide", "prompt": "今天你想怎么照顾它？", "options": ["今天浇一点水", "今天先不浇", "请护工一起再检查"]},
      {"type": "predict", "prompt": "你觉得浇水后过两天叶子会怎样？"}
    ],
    "decide_options": ["今天浇一点水", "今天先不浇", "请护工一起再检查"],
    "caregiver_prep": ["准备前后照片", "引导长者看叶子姿态与颜色"]
  }
}`;

  const contentParts = [
    { type: 'image_url', image_url: { url: toDataUrl(previousImage, previousMime) } },
    { type: 'image_url', image_url: { url: toDataUrl(currentImage, currentMime) } },
    { type: 'text', text: `【第一张=更早照片】【第二张=本次照片】\n${userText}` }
  ];

  const messages = [
    { role: 'system', content: system },
    { role: 'user', content: contentParts }
  ];

  const modelChain = [...new Set([visionModel, model, 'gpt-4o-mini', 'qwen-vl-max'])];
  let result = null;
  let usedModel = null;
  let lastDrop = null;

  for (const candidate of modelChain) {
    try {
      result = await chatCompletions({
        jsonMode: true,
        max_tokens: 4096,
        model: candidate,
        messages
      });
      usedModel = candidate;
      if (!result.images_likely_dropped) break;
      lastDrop = candidate;
      console.warn(`[openaiCompatible] ${candidate} likely dropped images (prompt_tokens=${result.prompt_tokens}), trying next vision model`);
    } catch (err) {
      lastDrop = candidate;
      console.warn(`[openaiCompatible] ${candidate} failed: ${err.message}`);
    }
  }

  if (!result) {
    const err = new Error('视觉分析失败：当前模型/网关无法读取植物照片');
    err.code = 'AI_VISION_UNAVAILABLE';
    throw err;
  }

  if (result.images_likely_dropped) {
    const err = new Error(
      `视觉分析失败：${usedModel || lastDrop || '模型'}未实际接收图片（prompt_tokens=${result.prompt_tokens}）。请设置 AI_VISION_MODEL=gpt-4o-mini 或 qwen-vl-max`
    );
    err.code = 'AI_VISION_DROPPED';
    err.detail = result.raw;
    throw err;
  }

  // Reject hallucinated "healthy" answers that admit no image
  if (/无法查看|未提供图片|看不到图片|没有图片/i.test(result.content)) {
    const err = new Error('模型回报未看到图片，已中止以免误判养护状态');
    err.code = 'AI_VISION_DROPPED';
    err.detail = { content: result.content };
    throw err;
  }

  let parsed;
  try {
    parsed = extractJson(result.content);
  } catch {
    parsed = await repairJson(result.content, usedModel);
  }

  return {
    provider: 'openai_compatible',
    model: usedModel || result.model,
    vision_fallback: false,
    analysis: parsed,
    raw_content: result.content,
    prompt_tokens: result.prompt_tokens
  };
}

module.exports = {
  config,
  chatCompletions,
  analyzeGardenCare,
  mimeFromPath,
  toDataUrl,
  extractJson
};
