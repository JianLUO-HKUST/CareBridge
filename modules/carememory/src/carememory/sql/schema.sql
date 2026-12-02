PRAGMA foreign_keys = ON;

-- 约定：每张业务表同时有
--   id            物理主键（INTEGER 自增，仅库内行标识，外键不引用它）
--   业务 UUID 列   业务主键（UNIQUE，应用层 / JSON / 证据链使用）

-- 表：meta
-- 整库一行的处理进度，不是护理业务。用于断点续跑，替代原 run_manifest.json。
CREATE TABLE IF NOT EXISTS meta (
  id INTEGER PRIMARY KEY CHECK (id = 1), -- 物理主键；固定为 1，全库只有一行
  pipeline TEXT,             -- 最近一次写入用的流水线：llm / interactive
  source_data TEXT,          -- 数据从哪来，如 generated demo
  status TEXT,               -- 最近一次处理：running / success / failed
  started_at TEXT,           -- 最近一次处理开始时间（ISO，含时区）
  finished_at TEXT,          -- 最近一次处理结束时间；未结束为空
  stages_json TEXT,          -- 各阶段进度 JSON（mention/event/fact/trend 等）
  error TEXT                 -- 失败时的错误信息
);

-- 表：residents
-- 长者基本档案。姓名用真实姓名；年龄不落库，由出生日期推算。
CREATE TABLE IF NOT EXISTS residents (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  resident_id TEXT NOT NULL,     -- 业务主键，UUID
  full_name TEXT NOT NULL,       -- 真实姓名，如 王秀兰（档案主显示名，不是「王奶奶」）
  sex TEXT,                      -- 性别：女 / 男
  birth_date TEXT NOT NULL,      -- 出生日期 YYYY-MM-DD
  admission_date TEXT,           -- 入院日期 YYYY-MM-DD
  room TEXT,                     -- 房间，如 201
  bed TEXT,                      -- 床位，如 1
  form_of_address TEXT,          -- 院内称呼，如 王奶奶；护工笔记常用，指认时与姓名一并匹配
  mobility TEXT,                 -- 行动能力的自然语言描述，不是量表分
  preferences_json TEXT,         -- 偏好列表 JSON，如 ["手工活动"]
  usual_json TEXT,               -- 个人常态 JSON（activity/eating/social 等短句）
  care_plan_json TEXT,           -- 照护计划任务 JSON（task_id/name/schedule）
  UNIQUE (resident_id)
);

-- 表：intakes
-- 护工交班/巡检原文。一行 = 一次记录。不含 resident_id，尚未指认是谁。
-- 不设 source_kind：无论交班、巡检还是家属沟通，都是一段自然语言，走同一条记忆处理。
CREATE TABLE IF NOT EXISTS intakes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  observation_id TEXT NOT NULL,  -- 业务主键，UUID
  observed_at TEXT NOT NULL,     -- 记录发生时间（ISO，含时区）
  caregiver_id TEXT,             -- 记录人（护工）业务 UUID
  note TEXT NOT NULL,            -- 自然语言原文；记忆层只引用摘录，不改这里
  synthetic INTEGER NOT NULL DEFAULT 0,   -- 1=合成演示数据，0=交互输入
  interactive INTEGER NOT NULL DEFAULT 0, -- 1=交互演示写入
  resolve_status TEXT NOT NULL DEFAULT 'pending',
                                 -- 指认状态：pending / resolved / unresolved
                                 -- 一段话点到多人并拆分成功也算 resolved
  unresolved_reason TEXT,        -- 对不上名册时的原因，如 no_roster_name_in_note
  UNIQUE (observation_id)
);

-- 表：intake_mentions
-- 指认结果：这条原文对上了哪位长者。一段话点两人就两行；对不上则零行。
CREATE TABLE IF NOT EXISTS intake_mentions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  observation_id TEXT NOT NULL,  -- 业务外键 → intakes.observation_id
  resident_id TEXT NOT NULL,     -- 业务外键 → residents.resident_id
  display_name TEXT,             -- 命中时原文里出现的字符串（真实姓名或院内称呼）
  source_excerpt TEXT,           -- 原文中命中姓名的短摘录
  note_slice TEXT,               -- 拆给该长者的句子片段；单人时等于全文
  confidence REAL,               -- 指认把握 0-1
  UNIQUE (observation_id, resident_id),
  FOREIGN KEY (observation_id) REFERENCES intakes(observation_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：events
-- 原子事件：从已指认原文抽出的一条可追溯摘录，挂到具体长者。
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  memory_id TEXT NOT NULL,       -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 该事件所属长者（业务 UUID）
  category TEXT NOT NULL,        -- 类别：activity / health / social / mood_signal / care_delivery / context
  predicate TEXT NOT NULL,       -- 断言名，如 reported_fatigue
  value TEXT NOT NULL,           -- 断言取值，如 true / group_activity
  occurred_at TEXT NOT NULL,     -- 发生时间（ISO）；日期部分用于归入哪一天
  source_excerpt TEXT NOT NULL,  -- 必须能在原文中找到的摘录
  importance REAL,               -- 照护关注度 0-1，不是诊断权重
  confidence REAL,               -- 对该摘录/抽取的把握 0-1
  polarity TEXT,                 -- 极性：concerning / positive / care_gap / neutral
  status TEXT NOT NULL DEFAULT 'active', -- 事件状态，默认 active
  UNIQUE (memory_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：daily_states
-- 日记忆：一人 × 一天的包。当天的原文/事件用 evidence_link 挂上来。
-- 不是指数、不是 Trend。Trend 读的是「连续多天的日记忆」。
CREATE TABLE IF NOT EXISTS daily_states (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  state_id TEXT NOT NULL,        -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  date TEXT NOT NULL,            -- 业务日 YYYY-MM-DD
  summary_text TEXT,             -- 当天活动总结（可观察事实，非诊断）
  UNIQUE (state_id),
  UNIQUE (resident_id, date),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：daily_state_signals
-- daily_states 的子表，不是另一种日记忆。对应现有 JSON 里的 state.signals[]。
-- 关系：一个日记忆 0..N 条信号。把当天非中性事件按 (维度, 极性) 归堆。
-- 例：8/21 王秀兰 → 一行日记忆；signals 可能有 activity+concerning、health+concerning 两行。
-- 中性事件只留在当天 event 列表里，不进 signals。Trend 按「哪几天 activity=concerning」查这张子表。
CREATE TABLE IF NOT EXISTS daily_state_signals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  state_id TEXT NOT NULL,        -- 所属日记忆，业务外键 → daily_states.state_id
  dimension TEXT NOT NULL,       -- 维度：activity / health / sleep / social / mood_signal / care_delivery
  polarity TEXT NOT NULL,        -- 极性：concerning / positive / care_gap（不含 neutral）
  UNIQUE (state_id, dimension, polarity),
  FOREIGN KEY (state_id) REFERENCES daily_states(state_id)
);

-- 表：fact_clusters
-- 事实证据簇：同一人、同一 predicate/value 的多日事件攒在一起，够格才生成 Fact。
CREATE TABLE IF NOT EXISTS fact_clusters (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  cluster_id TEXT NOT NULL,      -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  category TEXT,                 -- 来自事件的类别
  predicate TEXT NOT NULL,       -- 主题断言
  value TEXT NOT NULL,           -- 主题取值
  normalized_predicate TEXT,     -- 归一化后的 predicate，用于槽位匹配
  normalized_value TEXT,         -- 归一化后的 value
  first_date TEXT,               -- 簇内最早业务日 YYYY-MM-DD
  last_date TEXT,                -- 簇内最晚业务日 YYYY-MM-DD
  dates_json TEXT,               -- 簇覆盖日期列表 JSON，如 ["2026-08-01","2026-08-03"]
  support_count INTEGER NOT NULL DEFAULT 0, -- 簇内事件条数
  status TEXT NOT NULL,          -- 簇状态：active / absorbed / contested
  role TEXT NOT NULL,            -- 相对事实槽位：none / current / historical
  fact_id TEXT,                  -- 若已生成事实，指向 facts.memory_id
  absorbed_into TEXT,            -- 若被吸收，指向主簇 cluster_id
  llm_generated INTEGER NOT NULL DEFAULT 0, -- 1=LLM 写过该簇对应事实
  UNIQUE (cluster_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：facts
-- 长期稳定事实（偏好、常态等）。valid_from/valid_to 决定 as_of 检索是否仍有效。
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  memory_id TEXT NOT NULL,       -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  predicate TEXT NOT NULL,       -- 主题，如 prefers_handicraft
  value TEXT NOT NULL,           -- 取值
  fact_type TEXT NOT NULL,       -- preference / routine / baseline_context / care_preference
  valid_from TEXT NOT NULL,      -- 生效日起 YYYY-MM-DD
  valid_to TEXT,                 -- 失效日 YYYY-MM-DD；空表示仍有效
  support_count INTEGER,         -- 支持该结论的事件数
  confidence REAL,               -- 对「长期结论」的把握 0-1，不是单条笔记把握
  relation TEXT,                 -- 相对旧事实：new / reinforces / supersedes / contradicts
  status TEXT NOT NULL,          -- candidate / confirmed / contested / rejected / superseded
  as_of TEXT,                    -- 生成该候选时的截止日期
  cluster_id TEXT,               -- 来源证据簇（语义巩固路径可为 null）
  topic_key TEXT,                -- 规范主题键，画像投影与同槽对齐用
  supersedes TEXT,               -- 若取代旧事实，旧 facts.memory_id
  review_status TEXT,            -- 复核状态；事实默认不自动确认
  UNIQUE (memory_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：trend_clusters
-- 趋势证据簇：同一人、同一维度与方向，按「天数」攒日记忆，够格才生成 Trend。
CREATE TABLE IF NOT EXISTS trend_clusters (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  cluster_id TEXT NOT NULL,      -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  dimension TEXT NOT NULL,       -- 维度，同 daily_state_signals
  direction TEXT NOT NULL,       -- 方向：down / positive / up
  first_date TEXT,               -- 簇内最早业务日
  last_date TEXT,                -- 簇内最晚业务日
  dates_json TEXT,               -- 簇覆盖日期列表 JSON
  support_count INTEGER NOT NULL DEFAULT 0, -- 簇内日记忆条数（按天计，不按事件条数）
  status TEXT NOT NULL,          -- active / absorbed / contested
  role TEXT NOT NULL,            -- none / current / historical
  trend_id TEXT,                 -- 若已生成趋势，指向 trends.memory_id
  llm_generated INTEGER NOT NULL DEFAULT 0, -- 1=LLM 写过该簇对应趋势
  UNIQUE (cluster_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：trends
-- 跨日风险/变化记忆。由多日 daily_state 巩固而成，可强化、好转、消退。
CREATE TABLE IF NOT EXISTS trends (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  memory_id TEXT NOT NULL,       -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  dimension TEXT NOT NULL,       -- 维度
  direction TEXT NOT NULL,       -- 方向
  window_start TEXT NOT NULL,    -- 证据窗口起 YYYY-MM-DD
  window_end TEXT NOT NULL,      -- 证据窗口止 YYYY-MM-DD
  detected_on TEXT NOT NULL,     -- 检出日 YYYY-MM-DD
  severity TEXT,                 -- low / medium / high / positive
  status TEXT NOT NULL,          -- candidate / active / improving / stable / resolved / contested
  content TEXT,                  -- 紧贴证据的中文说明（LLM 侧原字段 explanation）
  confidence REAL,               -- 对该趋势的把握 0-1
  algorithm_version TEXT,        -- 生成算法版本，如 llm-reflection-v1
  review_status TEXT,            -- 复核状态
  cluster_id TEXT,               -- 来源趋势簇
  UNIQUE (memory_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：follow_ups
-- 下一班建议动作，不是诊断。由趋势或记录缺口事件触发。
CREATE TABLE IF NOT EXISTS follow_ups (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  follow_up_id TEXT NOT NULL,    -- 业务主键，UUID
  resident_id TEXT NOT NULL,     -- 长者业务 UUID
  title TEXT NOT NULL,           -- 中文标题
  priority TEXT NOT NULL,        -- low / medium / high
  question_to_confirm TEXT,      -- 下一班需要确认的问题
  suggested_action TEXT,         -- 建议动作；记录缺口只能写核实完整性，不能写「未执行」
  due_date TEXT,                 -- 到期日 YYYY-MM-DD
  created_at TEXT NOT NULL,      -- 创建时间 ISO
  closed_at TEXT,                -- 关闭时间；未关闭为空
  status TEXT NOT NULL,          -- pending_review / open / done / dismissed 等
  review_status TEXT,            -- 复核状态
  UNIQUE (follow_up_id),
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

-- 表：evidence_link
-- 统一证据链。替代各实体上的 *_ids 数组，避免为每种关系建一张 junction。
-- rel 取值：
--   source          事件 ← 原文
--   member_event    日记忆/簇 ← 事件
--   member_state    趋势簇 ← 日记忆
--   member_intake   日记忆 ← 原文
--   evidence_event  事实/趋势 ← 作为证据的事件
--   evidence_state  趋势 ← 作为证据的日记忆
--   trigger         跟进 ← 触发它的趋势或事件
CREATE TABLE IF NOT EXISTS evidence_link (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  src_kind TEXT NOT NULL,        -- 源实体类型：event / daily_state / fact_cluster / fact / trend_cluster / trend / follow_up
  src_id TEXT NOT NULL,          -- 源实体业务 UUID
  rel TEXT NOT NULL,             -- 关系类型，见上
  dst_kind TEXT NOT NULL,        -- 目标实体类型：intake / event / daily_state / trend
  dst_id TEXT NOT NULL,          -- 目标实体业务 UUID
  UNIQUE (src_kind, src_id, rel, dst_kind, dst_id)
);

-- 表：errors
-- 合并原 llm_*_errors.jsonl：某阶段某条失败记录。
CREATE TABLE IF NOT EXISTS errors (
  id INTEGER PRIMARY KEY AUTOINCREMENT, -- 物理主键，仅库内行标识
  stage TEXT NOT NULL,           -- 阶段名，如 mention / event / fact / trend / follow_up
  seq INTEGER NOT NULL,          -- 同一阶段内序号
  payload_json TEXT NOT NULL,    -- 失败详情 JSON
  UNIQUE (stage, seq)
);

-- Agent 运行审计。Graph checkpoint 只负责恢复执行，这些表负责业务可追溯。
CREATE TABLE IF NOT EXISTS agent_runs (
  run_id TEXT PRIMARY KEY,
  thread_id TEXT NOT NULL,
  resident_id TEXT,
  input_text TEXT NOT NULL,
  operation TEXT NOT NULL,
  status TEXT NOT NULL,
  created_by TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT,
  result_json TEXT,
  error TEXT,
  FOREIGN KEY (resident_id) REFERENCES residents(resident_id)
);

CREATE TABLE IF NOT EXISTS agent_steps (
  step_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  node_name TEXT NOT NULL,
  status TEXT NOT NULL,
  input_json TEXT,
  output_json TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  finished_at TEXT,
  FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
);

CREATE TABLE IF NOT EXISTS tool_calls (
  tool_call_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  tool_name TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  status TEXT NOT NULL,
  input_json TEXT,
  output_json TEXT,
  error TEXT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  UNIQUE (run_id, idempotency_key),
  FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
);

CREATE TABLE IF NOT EXISTS approval_requests (
  approval_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL UNIQUE,
  risk_level TEXT NOT NULL,
  action_json TEXT NOT NULL,
  status TEXT NOT NULL,
  requested_at TEXT NOT NULL,
  decided_at TEXT,
  decided_by TEXT,
  decision_note TEXT,
  FOREIGN KEY (run_id) REFERENCES agent_runs(run_id)
);

CREATE INDEX IF NOT EXISTS idx_intakes_time ON intakes(observed_at);
CREATE INDEX IF NOT EXISTS idx_mentions_resident ON intake_mentions(resident_id);
CREATE INDEX IF NOT EXISTS idx_events_resident_time ON events(resident_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_daily_states_resident_date ON daily_states(resident_id, date);
CREATE INDEX IF NOT EXISTS idx_signals_dim ON daily_state_signals(dimension, polarity);
CREATE INDEX IF NOT EXISTS idx_facts_resident ON facts(resident_id, status, valid_from);
CREATE INDEX IF NOT EXISTS idx_trends_resident ON trends(resident_id, detected_on, status);
CREATE INDEX IF NOT EXISTS idx_follow_ups_resident ON follow_ups(resident_id, status);
CREATE INDEX IF NOT EXISTS idx_evidence_src ON evidence_link(src_kind, src_id);
CREATE INDEX IF NOT EXISTS idx_evidence_dst ON evidence_link(dst_kind, dst_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs(status, updated_at);
CREATE INDEX IF NOT EXISTS idx_agent_runs_thread ON agent_runs(thread_id, created_at);
CREATE INDEX IF NOT EXISTS idx_agent_steps_run ON agent_steps(run_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tool_calls_run ON tool_calls(run_id, started_at);
