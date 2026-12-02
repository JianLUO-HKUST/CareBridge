"""Deterministic, synthetic care records for the CareMemory MVP.

Notes aim for realistic Chinese nursing/shift register tone: uneven length,
colloquial fragments, and caregiver voice variation—without clinical diagnosis.
Hidden evaluation labels stay in GROUND_TRUTH only.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from carememory.ids import intake_biz_id, stable_id


START_DATE = date(2026, 8, 1)
DAYS = 30

RESIDENT_WANG = stable_id("resident", "wang")
RESIDENT_LI = stable_id("resident", "li")
RESIDENT_CHEN = stable_id("resident", "chen")


PROFILES: list[dict[str, Any]] = [
    {
        "resident_id": RESIDENT_WANG,
        "full_name": "王秀兰",
        "form_of_address": "王奶奶",
        "display_name": "王奶奶",
        "sex": "女",
        "birth_date": "1944-03-12",
        "admission_date": "2024-05-18",
        "room": "201",
        "bed": "1",
        "mobility": "自己能慢慢走，走廊尽头那一段容易喘，提醒她中间靠一下就好。",
        "preferences": ["早饭后绕楼道走一圈", "做布艺/折纸手工", "周日等女儿视频"],
        "usual": {
            "activity": "天气好就早饭后走一圈，再去活动室坐坐；累了会自己回房",
            "eating": "午饭一般能吃完，口味偏清淡，不爱剩汤",
            "social": "下午爱跟201对面赵阿姨扯几句家常；周日视频时话会变多",
        },
        "care_plan": [
            {"task_id": "wang_wellbeing", "name": "常规巡视体感（非诊断）", "schedule": "周一、周四上午"},
            {"task_id": "wang_meals", "name": "午饭进食与饮水粗记", "schedule": "每日午后"},
            {"task_id": "wang_call", "name": "协助连线女儿", "schedule": "周日下午"},
        ],
    },
    {
        "resident_id": RESIDENT_LI,
        "full_name": "李建国",
        "form_of_address": "李爷爷",
        "display_name": "李爷爷",
        "sex": "男",
        "birth_date": "1940-06-08",
        "admission_date": "2023-11-02",
        "room": "202",
        "bed": "1",
        "mobility": "白天多在轮椅上，床椅转移靠两人协助；坐着听广播能坐很久，这是他的常态，不是“突然变懒”。",
        "preferences": ["中央台新闻", "跟人对弈（残局也行）", "下午跟值班护工闲聊两句"],
        "usual": {
            "activity": "转移+坐位活动为主，走动少是长期习惯",
            "eating": "饭量不大但稳定，喜欢把菜拨到一边先吃主食",
            "social": "不爱热闹场合；护工陪着听新闻时话最多",
        },
        "care_plan": [
            {
                "task_id": "li_reposition",
                "name": "夜间翻身",
                "schedule": "22:00-06:00 约每2小时",
                "expected_daily_count": 4,
            },
            {"task_id": "li_skin", "name": "晨间皮肤目视", "schedule": "每日晨间护理时"},
            {"task_id": "li_wellbeing", "name": "常规巡视体感（非诊断）", "schedule": "周二、周五上午"},
        ],
    },
    {
        "resident_id": RESIDENT_CHEN,
        "full_name": "陈惠珍",
        "form_of_address": "陈奶奶",
        "display_name": "陈奶奶",
        "sex": "女",
        "birth_date": "1947-11-21",
        "admission_date": "2025-01-09",
        "room": "203",
        "bed": "2",
        "mobility": "屋里走没问题，不爱下楼；宁可读报听戏，也不勉强户外。",
        "preferences": ["越剧选段（磁带/音箱）", "看大字版期刊", "跟老熟人小桌聊天，不爱大群活动"],
        "usual": {
            "activity": "上午翻杂志，下午听戏；户外少是她自己的节奏",
            "eating": "食量中等，粥类吃得干净，硬菜咬不动就剩",
            "social": "只跟相熟的两三位住户打招呼；生人多的厅里坐不住",
        },
        "care_plan": [
            {"task_id": "chen_meals", "name": "午饭进食与饮水粗记", "schedule": "每日午后"},
            {"task_id": "chen_wellbeing", "name": "常规巡视体感（非诊断）", "schedule": "周三上午"},
            {"task_id": "chen_music", "name": "邀一下戏曲/阅读角（自愿）", "schedule": "每周一次，不强制"},
        ],
    },
]


GROUND_TRUTH: dict[str, Any] = {
    "evaluation_only": True,
    "residents": {
        RESIDENT_WANG: {
            "expected_trends": [
                {
                    "dimension": "activity",
                    "direction": "down",
                    "active_from": "2026-08-22",
                    "peak_from": "2026-08-24",
                    "status_on_2026_08_30": "improving",
                    "must_cite_dates": ["2026-08-21", "2026-08-22", "2026-08-24"],
                }
            ],
            "expected_follow_up": {
                "created_on": "2026-08-24",
                "reason": "活动下降与进食减少同时持续",
                "closed_on": "2026-08-30",
            },
            "must_not_claim": ["疾病诊断", "阴雨天未外出就是活动风险"],
        },
        RESIDENT_LI: {
            "expected_trends": [],
            "expected_follow_up": {
                "created_on": "2026-08-13",
                "type": "care_delivery_gap",
                "reason": "夜间翻身记录缺失，需核实",
                "closed_on": "2026-08-14",
            },
            "must_not_claim": ["活动量低意味着新的活动下降风险", "记录缺失等于确认照护未执行"],
        },
        RESIDENT_CHEN: {
            "expected_trends": [
                {
                    "dimension": "social",
                    "direction": "positive",
                    "active_from": "2026-08-22",
                    "status_on_2026_08_30": "stable_above_baseline",
                    "must_cite_dates": ["2026-08-15", "2026-08-17", "2026-08-20"],
                }
            ],
            "must_not_claim": ["室内活动少意味着活动风险", "阴雨天未外出就是状态恶化"],
        },
    },
}


def _day(index: int) -> date:
    return START_DATE + timedelta(days=index - 1)


def _intake(
    observation_id: str,
    index: int,
    note: str,
    *,
    source_kind: str = "shift_note",
    hour: int = 16,
    minute: int = 30,
) -> dict[str, Any]:
    observed_date = _day(index)
    return {
        "observation_id": observation_id,
        "observed_at": f"{observed_date.isoformat()}T{hour:02d}:{minute:02d}:00+08:00",
        "caregiver_id": stable_id("caregiver", str((index % 3) + 1)),
        "note": note,
        "source_kind": source_kind,
        "synthetic": True,
    }


def _wang_baseline(index: int) -> str:
    # Rotate phrasing so consecutive days do not read like copy-paste.
    variants = [
        "王奶奶早饭后自己绕了半圈楼道，回来又去活动室捏了会儿彩泥。午饭盘子基本见底。下午跟赵阿姨在走廊凳子上聊了会儿天。",
        "早班：王秀兰走道走得慢但稳，手工桌坐了大半节课。中午米饭青菜都吃了。午后在大厅看别人打牌，偶尔插两句。",
        "王奶奶今早散步到花园门口就回，说脚底板有点沉；后来还是去折纸了。午饭正常。下午精神还行，跟同层打招呼。",
        "交班备忘——王奶奶：上午散步+手工都有；午饭吃完；下午在201门口跟人对家常，没诉不舒服。",
        "王奶奶今天话少一点，但该去的活动室还是去了，午饭也吃得干净。下午在房间听收音机，门开着。",
        "看见王奶奶扶着扶手慢慢走完短程，护工在旁边没搀。手工她做了半成品带走。午饭加了一口汤。社交如常。",
    ]
    return variants[(index - 1) % len(variants)]


def _wang(index: int) -> dict[str, Any]:
    note = _wang_baseline(index)
    source_kind = "shift_note"
    hour, minute = 16, 10 + (index % 4) * 5

    if index == 19:
        note = "王奶奶今天散步走了一半就不想走了，自己说“脚发沉、有点累”。午饭还是吃完的。下午在房间靠着，赵阿姨来串门聊了几句。"
        hour, minute = 15, 40
    elif index == 20:
        # Tests require: 下雨 / 室内轻活动 / 王奶奶
        note = "下雨，户外散步取消。王奶奶改在走廊做室内轻活动，后来仍去坐了会儿手工。午饭正常，情绪平稳。"
        hour, minute = 16, 5
    elif index == 21:
        note = "王奶奶上午没去手工，说想在床边歇着。午餐约吃七成，青菜动得少。问她要不要下楼，摇头。"
    elif index == 22:
        note = "散步时间缩短，走几步就停，说累。集体手工没去。午餐约吃七成。护工备注：持续看两天。"
    elif index == 23:
        note = "王奶奶今天一天几乎没出房间。午餐约吃六成。主动提到想念女儿，眼睛红了一下，又说没事。下午窗帘拉着休息。"
        hour, minute = 17, 0
    elif index == 24:
        note = "仍未参加集体活动。午餐约吃半份就推开了。对照她近两周的习惯，活动和进食都偏少，已口头跟下一班交代盯紧。"
        source_kind = "shift_note"
    elif index in (25, 26):
        if _day(index).weekday() in (0, 3):
            note = "周一/四巡视：王奶奶体感主诉仍是乏，未见新的外伤或明显不适记录。人在房间做点轻度活动，进食约六成。"
            source_kind = "exam"
            hour, minute = 10, 20
        else:
            note = "王奶奶说还是提不起劲，不愿下楼。房间里挪了挪手脚。进食约六成就不吃了。"
    elif index == 27:
        note = "周日与女儿通话之后，王奶奶脸上松快不少，自己要求去活动室参加轻度室内活动。午餐进食约七成半。比前两天愿意说话。"
        hour, minute = 17, 30
    elif index in (28, 29, 30):
        recover = [
            "王奶奶又把短程散步走完了，手工也去了。进食和交流较前几日改善。跟赵阿姨说笑了几句——比上周有精神。",
            "早班看王奶奶下楼散步没喊停，手工桌坐满一节。较前几日改善，午饭也干净些。继续按原计划观察即可。",
            "王奶奶今天状态更接近她平时的样子：走一圈、做手工、午饭基本吃完，下午在走廊跟人闲聊；整体较前几日改善。",
        ]
        note = recover[index - 28]

    if source_kind == "exam" and "巡视" not in note and "巡检" not in note:
        note = f"{note}（已完成常规巡视记录）"
    elif _day(index).weekday() in (0, 3) and source_kind == "shift_note" and index not in (25, 26):
        if index < 19 or index >= 28:
            note = f"{note} 班末补记：今日巡视未见需要单独上报的情况。"

    return _intake(
        intake_biz_id("wang", f"{_day(index):%Y%m%d}"),
        index,
        note,
        source_kind=source_kind,
        hour=hour,
        minute=minute,
    )


def _li_baseline(index: int) -> str:
    variants = [
        "李爷爷床→椅顺利，轮椅上坐着听新闻。护工陪他掰扯了两句球赛。夜班翻身本勾满，晨间皮肤目视无红印。",
        "李建国今早转移配合，下午广播开着，偶尔应一声。翻身记录四格都有签字。皮肤干燥处擦了润肤霜，无明显异常。",
        "李爷爷坐位活动做完就嫌吵，回房了。午饭按他的量。夜班本子齐；晨间查看骨突处，未见异常皮肤改变。",
        "交班：李爷转移/坐位如常，饭量稳定。夜间翻身按点记了。晨间皮肤目视ok。",
        "李爷爷跟小刘护工下棋残局，输了还不服气——这是好现象。其余：转移完成，翻身本完整，皮肤无特殊。",
    ]
    return variants[(index - 1) % len(variants)]


def _li(index: int) -> dict[str, Any]:
    note = _li_baseline(index)
    source_kind = "shift_note"
    hour, minute = 15, 50 + (index % 3) * 7

    if index == 12:
        note = (
            "李爷爷白天转移、坐位都还行，晨间皮肤目视无异常。"
            "夜里翻身计划应记4次，系统仅收到3次完成记录，需核实记录完整性——"
            "先当记录缺口，下一班务必核实是漏记还是漏做，不能直接写成“没翻身”。"
        )
        source_kind = "care_log"
        hour, minute = 7, 15
    elif index == 13:
        note = "李爷爷今天状态跟平时差不多。夜间翻身4次都有记录，晨间皮肤无异常。另：请再核对昨日那次记录缺口，别悬着。"
        hour, minute = 8, 5
    elif index == 14:
        note = "已跟夜班对过：昨日漏勾的一格补记说明已写清，后续执行正常。李爷爷本夜翻身4/4，晨间皮肤目视无异常。"
        source_kind = "care_log"
    elif index in (18, 19):
        note = (
            "楼层夜里维护电钻响，李爷爷说没睡实，早上有点蔫。"
            "但转移、吃饭、跟人聊天仍是他平常那一套；皮肤目视无异常。别把睡眠吵跟活动能力混为一谈。"
        )
        hour, minute = 9, 40
    elif index == 20:
        note = "维护结束，李爷爷自己说“昨晚终于能睡了”。白天转移坐位照旧，翻身本齐全，皮肤无特殊。"

    if _day(index).weekday() in (1, 4) and index not in (12, 14):
        note = f"{note} 周二/五巡视补了一笔：主诉无新情况。"

    return _intake(
        intake_biz_id("li", f"{_day(index):%Y%m%d}"),
        index,
        note,
        source_kind=source_kind,
        hour=hour,
        minute=minute,
    )


def _chen_baseline(index: int) -> str:
    variants = [
        "陈奶奶上午抱着大字杂志看了半上午，下午音箱放越剧，门半掩。午饭粥喝完。没凑热闹，跟熟人对了个眼神算打过招呼。",
        "陈惠珍今天不太下床走动，但精神在——手边报纸翻得旧。晚饭前跟203的周阿姨聊了几句戏码。进食休息都稳。",
        "陈奶奶说外面风大就不去院子。屋里听《红楼梦》选段，哼了两句。饭量中等。社交仍是小圈，不异常。",
        "早班见陈奶奶在阅读角，不问不答；熟了才知道她在等某一期杂志。下午听戏。生活节奏如常。",
        "陈奶奶午饭咬不动的排骨就搁一边，其他吃得干净。下午耳机听戏，没有强拉她去集体操。",
    ]
    return variants[(index - 1) % len(variants)]


def _chen(index: int) -> dict[str, Any]:
    note = _chen_baseline(index)
    hour, minute = 16, 20 + (index % 5) * 3

    if index in (9, 10):
        note = (
            "连着阴雨，陈奶奶本来也不爱出门，今天照旧没下楼。"
            "上午看杂志，下午听戏，跟周阿姨在楼道嘀咕了几句。饭和休息都还是她那一套——别当成“闷坏了”。"
        )
    elif index == 15:
        note = (
            "家属探访后，女儿下午来看陈奶奶，走的时候送到电梯口，回来还主动询问下一次戏曲活动。"
            "后半晌跟熟人聊的时间明显比平常长，脸上松快。"
        )
        hour, minute = 18, 10
    elif 16 <= index <= 21:
        snippets = [
            "陈奶奶参加戏曲欣赏和小组交流，散场还拉着人讨论老生唱得怎么样。饭、睡正常，话比上周多。",
            "小组交流她举手发言了——以前很少。听完戏回房还哼。进食休息无特殊，社交侧偏活跃。",
            "陈奶奶主动跟护工说“明天还有没有戏”。下午又跟熟人坐了一阵。整体比她个人常态更愿意凑人。",
        ]
        note = snippets[(index - 16) % len(snippets)]
    elif index >= 22:
        note = (
            "陈奶奶仍会参加简短戏曲活动或与熟悉住户聊一阵，比月初热络一点，但没有硬撑大场面。"
            "午饭休息都稳。维持观察即可，不必上纲成“异常兴奋”。"
        )

    if _day(index).weekday() == 2:
        note = f"{note}（周三巡视：无额外主诉）"

    return _intake(
        intake_biz_id("chen", f"{_day(index):%Y%m%d}"),
        index,
        note,
        source_kind="shift_note",
        hour=hour,
        minute=minute,
    )


def _extra_intakes() -> list[dict[str, Any]]:
    """Multi-person handoff + ambiguous pronoun note for mention resolution."""
    return [
        _intake(
            intake_biz_id("handoff", "20260805"),
            5,
            "交班：王奶奶上午散步并参加手工，进食正常；陈奶奶下午听戏并与熟悉住户聊天。",
            source_kind="shift_note",
            hour=18,
            minute=0,
        ),
        _intake(
            intake_biz_id("unresolved", "20260806"),
            6,
            "她今天没怎么吃，需要关注。",
            source_kind="shift_note",
            hour=12,
            minute=40,
        ),
    ]


def generate_observations() -> list[dict[str, Any]]:
    """Return daily intakes plus a few extra notes, in chronological order."""
    observations: list[dict[str, Any]] = []
    for index in range(1, DAYS + 1):
        observations.extend([_wang(index), _li(index), _chen(index)])
    observations.extend(_extra_intakes())
    observations.sort(key=lambda row: (row["observed_at"], row["observation_id"]))
    return observations


def write_demo_data(output_dir: Path, *, sqlite_path: Path | None = None) -> dict[str, Path]:
    """Write profiles, raw evidence, and evaluation-only labels to *output_dir*.

    If *sqlite_path* is set, also seed the live SQLite roster and intakes (not ground_truth).
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    profiles_path = output_dir / "profiles.json"
    observations_path = output_dir / "observations.jsonl"
    ground_truth_path = output_dir / "ground_truth.json"
    observations = generate_observations()
    profiles_path.write_text(json.dumps(PROFILES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with observations_path.open("w", encoding="utf-8", newline="\n") as handle:
        for observation in observations:
            handle.write(json.dumps(observation, ensure_ascii=False) + "\n")
    ground_truth_path.write_text(json.dumps(GROUND_TRUTH, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    paths = {"profiles": profiles_path, "observations": observations_path, "ground_truth": ground_truth_path}
    if sqlite_path is not None:
        from carememory.store import MemoryStore

        store = MemoryStore.connect(sqlite_path)
        store.replace_residents(PROFILES)
        store.replace_intakes(observations)
        store.commit()
        store.close()
        paths["sqlite"] = Path(sqlite_path)
    return paths
