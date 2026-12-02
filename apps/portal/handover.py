"""Read-through handover board; receipt never changes clinical/task state."""
import json
from nursing import RESIDENT_ID, WorkflowError, now


class HandoverService:
    def __init__(self, nursing, loop):
        self.nursing, self.loop = nursing, loop
        with nursing.store() as store:
            store.execute('''CREATE TABLE IF NOT EXISTS v0_handover_receipts (
              day TEXT NOT NULL,item_key TEXT NOT NULL,actor TEXT NOT NULL,
              received_at TEXT NOT NULL,PRIMARY KEY(day,item_key))''')
            store.commit()

    def board(self, day):
        items = []
        with self.nursing.store() as store:
            days = {day} | {r[0] for r in store.execute('''SELECT DISTINCT substr(i.observed_at,1,10)
                FROM v0_nursing n JOIN intakes i USING(observation_id)
                WHERE n.resident_id=? AND n.stage!='confirmed' AND substr(i.observed_at,1,10)<=?''',(RESIDENT_ID,day))}
            plan_dates = [r[0] for r in store.execute('''SELECT DISTINCT plan_date FROM v0_loop_plans
                WHERE resident_id=? AND stage='approved' AND plan_date<?''',(RESIDENT_ID,day))] if store.execute("SELECT 1 FROM sqlite_master WHERE name='v0_loop_plans'").fetchone() else []
            captures = store.execute('''SELECT c.*, (SELECT count(*) FROM v0_capture_media m WHERE m.capture_id=c.capture_id) AS media_count
                FROM v0_captures c WHERE c.resident_id=? AND c.stage!='committed' ''',(RESIDENT_ID,)).fetchall() if store.execute("SELECT 1 FROM sqlite_master WHERE name='v0_captures'").fetchone() else []
        for capture in captures:
            draft = json.loads(capture['draft_json'])
            observed = draft.get('observed_at') or capture['created_at']
            meaningful = capture['media_count'] or draft.get('note','').strip() or any(v not in ('',None) for v in draft.get('quick',{}).values())
            if meaningful and observed[:10]<=day:
                items.append(dict(key='capture:'+capture['capture_id'],kind='capture',title='采集材料尚未提交',
                    text=draft.get('note') or f"已保存{capture['media_count']}份附件，请核对后提交",time=observed,source_day=observed[:10],href='#compose'))
        for row in [r for source_day in sorted(days) for r in self.nursing.list(source_day)['items']]:
            if row['stage'] != 'confirmed':
                items.append(dict(key='intake:'+row['observation_id'],kind='review',title='护理记录待核对',
                    text=row['note'],time=row['observed_at'],source_day=row['observed_at'][:10],href='#review/'+row['observation_id']))
        # Read the native task ledger, never the stale generation snapshot.
        error = None
        for plan_day in sorted(set(plan_dates+[day])):
            try:
                ledger = self.loop.rpc('health', '/api/day?mode=live&date='+plan_day)
                for task in ledger['tasks']:
                    if task.get('residentId') == 1001 and task.get('status') != 'completed':
                        items.append(dict(key='task:'+plan_day+':'+str(task['id']),kind='task',title=task['title'],
                            text=task.get('description') or task.get('reason') or '请在健康计划中核对执行情况',
                            time=plan_day+' '+task.get('time',''),source_day=plan_day,href='/workbench/health-plan?live=1&as_of='+plan_day))
            except (WorkflowError, OSError, KeyError, ValueError):
                error = '健康计划暂时无法读取，待办列表可能不完整，请恢复连接后重试。'
        memory = self.nursing.memory(day)
        for event in memory['events']:
            if event['occurred_at'][:10] == day:
                items.append(dict(key='event:'+event['memory_id'],kind='observation',
                    title=event.get('predicate') or '已确认照护观察',text=str(event.get('value','')),
                    time=event['occurred_at'],href='#memory'))
        with self.nursing.store() as store:
            receipts = {r['item_key']:dict(r) for r in store.execute(
                'SELECT * FROM v0_handover_receipts WHERE day=?',(day,))}
        for item in items:
            item['receipt'] = receipts.get(item['key'])
        return dict(resident_id=RESIDENT_ID,day=day,items=items,error=error,
                    pending=sum(not i['receipt'] for i in items),synthetic=True)

    def receive(self, day, payload):
        key, actor = payload.get('key'), payload.get('actor')
        if not isinstance(actor,str) or not actor.strip() or len(actor)>40:
            raise WorkflowError('请填写接班人（最多40字）',422)
        board = self.board(day)
        if key not in {i['key'] for i in board['items']}:
            raise WorkflowError('事项已变化，请刷新后核对',409)
        with self.nursing.store() as store:
            store.execute('INSERT OR IGNORE INTO v0_handover_receipts VALUES(?,?,?,?)',
                          (day,key,actor.strip(),now()))
            store.commit()
        return self.board(day)
