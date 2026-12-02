/* Shared deterministic checks. These are workflow constraints, not medical judgement. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.CarePolicy = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  function positiveConcernText(text) {
    return String(text || "").split(/[，,。；;！!？?\n]/).map((clause) => {
      if (/^(若|如果|注意|预防|避免|担心|留意|观察是否|是否)/.test(clause.trim())) return "";
      return clause.replace(/(?:无|未见|没有(?:感到|出现)?|未出现|未感到|否认|不感到|并无|并不是|不是)(?:明显|任何|持续|新的)?\s*(?:疲劳|乏力|不适|疼痛|疼|痛|拒绝|困难)(?:(?:和|及|或|、)(?:疲劳|乏力|不适|疼痛|疼|痛|拒绝|困难))*/g, "");
    }).join(" ");
  }

  function analyzeFeedback(feedback = {}) {
    // Task titles and historical memory are deliberately excluded from symptom detection.
    const text = positiveConcernText(feedback.note);
    const symptoms = [...new Set(text.match(/疲劳|乏力|不适|疼痛|疼|痛|拒绝|困难/g) || [])];
    const concern = ["略有疲劳", "需要关注", "容易疲劳"].includes(feedback.condition)
      || ["未完成", "部分完成"].includes(feedback.completion) || symptoms.length > 0;
    return { concern, symptoms, completedWell: !concern && feedback.completion === "顺利完成" && feedback.condition === "状态良好" };
  }

  function durationFromTask(task = {}) {
    if (Number.isFinite(task.durationMinutes) && task.durationMinutes > 0) return task.durationMinutes;
    const values = [...String(task.detail || "").matchAll(/(\d+(?:\.\d+)?)\s*(?:[-–—~至到]\s*(\d+(?:\.\d+)?))?\s*分钟/g)];
    return values.length ? Math.max(...values.map((m) => Number(m[2] || m[1]))) : null;
  }

  function requirements(feedbacks = [], resident = {}) {
    const latest = new Map();
    const limits = { ...(resident.careLimits || {}) };
    for (const feedback of feedbacks) {
      if (["身体活动", "认知训练"].includes(feedback.taskType)) {
        latest.set(feedback.taskType, feedback);
        if (Number.isFinite(feedback.activityLimitMinutes) && feedback.activityLimitMinutes > 0) limits[feedback.taskType] = { maxDurationMinutes: feedback.activityLimitMinutes, feedbackId: feedback.id, note: feedback.note };
      }
    }
    const types = new Set([...latest.keys(), ...Object.keys(limits)]);
    return [...types].filter((type) => ["身体活动", "认知训练"].includes(type)).flatMap((type) => {
      const feedback = latest.get(type);
      const concern = feedback && analyzeFeedback(feedback).concern;
      const limit = limits[type];
      if (!concern && !limit) return [];
      return [{ feedbackId: concern ? feedback.id : limit.feedbackId, taskType: type,
        note: concern ? feedback.note || `${feedback.completion}，${feedback.condition}` : limit.note || "护工确认的时长上限",
        concern: Boolean(concern), maxDurationMinutes: limit?.maxDurationMinutes || null }];
    });
  }

  function validateFeedbackResponse(tasks, feedbacks = [], previousTasks = [], resident = {}) {
    const errors = [];
    for (const requirement of requirements(feedbacks, resident)) {
      const matching = tasks.filter((task) => task.type === requirement.taskType);
      if (!matching.length) { errors.push(`缺少回应${requirement.taskType}反馈的任务`); continue; }
      for (const task of matching) {
        if (!Array.isArray(task.feedbackIds) || !task.feedbackIds.some((id) => String(id) === String(requirement.feedbackId))) {
          errors.push("任务未引用对应反馈 ID");
        }
        if (!/反馈|护工记录/.test(task.reason || "")) errors.push("生成依据未说明反馈来源");
        const prior = previousTasks.filter((old) => old.type === task.type);
        if (requirement.concern && prior.some((old) => old.detail === task.detail)) errors.push("任务照抄旧安排，未体现反馈调整");
        if (requirement.concern && !/缩短|降低|减轻|减量|分段|暂停|休息|短时/.test(`${task.detail} ${task.reason}`)) errors.push("任务缺少可观察的减负方式");
        const duration = durationFromTask(task);
        if (requirement.maxDurationMinutes !== null) {
          if (!Number.isFinite(task.durationMinutes) || task.durationMinutes <= 0) errors.push("受时长限制的任务必须给出结构化 durationMinutes");
          if (duration === null || duration > requirement.maxDurationMinutes) errors.push("任务时长超过护工确认上限或未给出时长");
          const mentioned = [...String(task.detail).matchAll(/(\d+(?:\.\d+)?)\s*(?:[-–—~至到]\s*(\d+(?:\.\d+)?))?\s*分钟/g)];
          if (mentioned.some((m) => Number(m[2] || m[1]) > requirement.maxDurationMinutes)) errors.push("任务正文时长与护工上限冲突");
        }
      }
    }
    return [...new Set(errors)];
  }
  return { positiveConcernText, analyzeFeedback, durationFromTask, requirements, validateFeedbackResponse };
});
