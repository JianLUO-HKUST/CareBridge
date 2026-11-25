"""Small reviewed overlays applied only to copies of the pinned modules."""
from pathlib import Path


def replace_once(code, needle, replacement):
    if code.count(needle) != 1:
        raise ValueError('锁定模块代码不匹配，停止应用适配')
    return code.replace(needle, replacement)


def adapt_modules(modules: Path):
    ui = modules / 'health_plan/app.js'
    view = ui.read_text(encoding='utf-8')
    view = view.replace('演示版本 · v0.1<br />', '').replace('当前数据均为模拟数据，用于养老院工作人员体验流程和收集产品反馈。', '')
    ui.write_text(view, encoding='utf-8')

    file = modules / 'health_plan/server.js'
    code = file.read_text(encoding='utf-8')
    code = replace_once(code, '    result.feedbackIds =', '''    result.evidenceIds = Array.isArray(task.evidenceIds) ? task.evidenceIds.filter(id => typeof id === 'string') : [];
    result.module = task.module === 'plantcog' ? 'plantcog' : null;
    result.feedbackIds =''')
    code = replace_once(code, '        temperature: 0.35,', "        temperature: 0.2,\n        max_tokens: 2800, thinking: { type: 'disabled' },")
    needle = '              careMemory,\n              recentTasks,'
    code = replace_once(code, needle, '''              careMemory,
              integrationRule: "若careMemory.evidence_events存在：每项任务必须带evidenceIds数组，引用该列表的memory_id（禁止编造）；至少一项任务标module=plantcog，其余module=null。园艺任务是坐姿轻量观察，durationMinutes为1–15分钟，服从反馈硬上限。没有实时训练模块时不要求执行节奏摄像头训练。careMemory.session_support是已经确认的单次园艺支持情况，2独立/1引导/0较多协助或未完成，不是长期模式或认知分。存在session_support时至少一项园艺任务的evidenceIds必须引用最新园艺事件，reason明确结合本次观察/回忆等支持情况作出调整。不能把历史记录说成当天测量。暂停/疲劳时只建议低负担观察，具体执行仍由护工审核。",
              recentTasks,''')
    needle = '    if (req.method === "POST" && url.pathname === "/api/generate-plan") {'
    code = replace_once(code, needle, '''    if (req.method === "POST" && url.pathname === "/api/carebridge/validate-plan") {
      const payload = await readJson(req);
      const dailyTasks = validateDailyTasks(payload.dailyTasks);
      const errors = CarePolicy.validateFeedbackResponse(dailyTasks, payload.recentFeedbacks || [], payload.recentTasks || [], payload.resident || {});
      if (errors.length) throw modelFormatError(errors.join("；"));
      sendJson(res, 200, {dailyTasks}); return;
    }
''' + needle)
    file.write_text(code, encoding='utf-8')

    file = modules / 'plantcog/server/index.js'
    code = file.read_text(encoding='utf-8')
    code = replace_once(code, "return new Date().toISOString().replace(/\\.\\d{3}Z$/, '+08:00');", "return new Date(Date.now() + 8*3600000).toISOString().replace(/\\.\\d{3}Z$/, '+08:00');")
    code = replace_once(code, "s.plant_id === plant_id && s.status === 'completed'", "s.plant_id === plant_id && ['completed', 'confirmed'].includes(s.status)")
    needle = "    const prev = Object.values(store.sessions)"
    code = replace_once(code, needle, '''    const externalId = req.body?.external_request_id;
    if (externalId) {
      const old = Object.values(store.sessions).find(s => s.external_request_id === externalId);
      if (old) {
        if (old.plant_id !== plant_id || old.elder_id !== elder_id) return {error:'request identity conflict',status:409};
        return {status:200,body:{session_id:old.session_id,status:old.status,session:old}};
      }
    }
''' + needle)
    code = replace_once(code, '      session_id: sessionId,', '      session_id: sessionId,\n      external_request_id: externalId || null,')
    needle = "    const event = {\n      event_id:"
    code = replace_once(code, needle, '''    const externalEventId = req.body?.external_event_id;
    if (externalEventId) {
      const old = session.events.find(e => e.external_event_id === externalEventId);
      if (old) {
        if (JSON.stringify(old.payload) !== JSON.stringify(req.body?.payload || {}) || old.block !== req.body?.block) return {error:'event retry conflict',status:409};
        return {body:{ok:true,event:old}};
      }
    }
    const event = {
      external_event_id: externalEventId || null,
      event_id:''')
    needle = "    session.status = 'awaiting_review';"
    code = replace_once(code, needle, '''    if (session.review && ['awaiting_review','confirmed'].includes(session.status)) return {body:{session_id:session.session_id,status:session.status,review:session.review}};
''' + needle)
    needle = "    const {\n      edited_summary,"
    code = replace_once(code, needle, '''    if (session.review.status === 'confirmed') return {body:session.review};
''' + needle)
    file.write_text(code, encoding='utf-8')
