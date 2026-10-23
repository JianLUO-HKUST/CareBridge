"""Import the team's v2.1 mock package without changing source workbooks or repos.

Run with the bundled Python runtime (openpyxl is used read-only).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import stat
import warnings
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'integration-fixtures' / 'shared-mock-v2.1'
ARCHIVE_ROOT = 'Wang_Grandma_Mock_Dataset_Final_v2.1'
UUID = '9b3d0a6e-1c5f-4a3f-93f0-8a1d6c7e5b21'
INPUT_FIELDS = {'user_id', 'user_age', 'cognitive_level', 'motor_ability', 'difficulty_level', 'target_duration'}
OUTPUT_FIELDS = {'training_duration_s', 'left_hand_accuracy', 'right_hand_accuracy', 'overall_accuracy', 'async_task_accuracy', 'average_rhythm_deviation_ms'}


def sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def dump(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def preserve(path: Path, blob: bytes) -> None:
    if path.exists():
        if path.read_bytes() != blob:
            raise ValueError(f'Refusing to overwrite a different source: {path}')
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)


def workbook_values(blob: bytes) -> dict:
    # Never save: native workbook features and original bytes remain intact.
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', UserWarning)
        book = load_workbook(io.BytesIO(blob), read_only=True, data_only=False)
        try:
            return {s.title: list(s.iter_rows(values_only=True)) for s in book.worksheets}
        finally:
            book.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, default=DEST / 'originals' / f'{ARCHIVE_ROOT}.zip')
    parser.add_argument('--workbook', type=Path, default=DEST / 'originals' / f'{ARCHIVE_ROOT}.xlsx')
    args = parser.parse_args()
    archive, workbook = args.archive.read_bytes(), args.workbook.read_bytes()
    files = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for item in z.infolist():
            name = PurePosixPath(item.filename)
            if name.is_absolute() or '..' in name.parts or '\\' in item.filename:
                raise ValueError(f'Unsafe ZIP entry: {item.filename}')
            if name.parts[0] != ARCHIVE_ROOT or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError(f'Unexpected ZIP entry: {item.filename}')
            if item.is_dir():
                continue
            rel = PurePosixPath(*name.parts[1:]).as_posix()
            if rel in files:
                raise ValueError(f'Duplicate ZIP path: {rel}')
            files[rel] = z.read(item)

    def text(rel): return files[rel].decode('utf-8-sig')
    def js(rel): return json.loads(text(rel))
    def rows(rel):
        if rel.endswith('.csv'):
            return list(csv.DictReader(io.StringIO(text(rel))))
        if rel.endswith('.jsonl'):
            return [json.loads(line) for line in text(rel).splitlines() if line.strip()]
        value = js(rel)
        return value if isinstance(value, list) else [value]

    checks = []
    def check(name, valid, detail=None):
        checks.append({'check': name, 'passed': bool(valid), 'detail': detail})

    manifest = js('FILE_MANIFEST.json')
    manifest_errors = [e['path'] for e in manifest if e['path'] not in files or sha(files[e['path']]) != e['sha256'] or len(files[e['path']]) != e['bytes']]
    check('archive_manifest_hashes', not manifest_errors, {'entries': len(manifest), 'mismatches': manifest_errors})
    attached_book, archived_book = workbook_values(workbook), workbook_values(files[f'{ARCHIVE_ROOT}.xlsx'])
    check('two_workbooks_cell_values_and_formulas_equal', attached_book == archived_book)
    master = js('01_core_profile/resident_master.json')
    profiles = js('04_carememory/profiles.json')
    check('canonical_master_identity', master['resident_id'] == UUID and master['legacy_numeric_id'] == 1001 and master['full_name'] == '王桂芳' and master['synthetic'] is True)
    check('carememory_profile_identity', len(profiles) == 1 and all(profiles[0][key] == master[key] for key in ['resident_id', 'full_name', 'birth_date', 'form_of_address', 'room', 'bed']))
    tables = {rel: rows(rel) for rel in files if rel.endswith(('.csv', '.jsonl'))}
    for entry in js('00_DATA_DICTIONARY.json')['files']:
        rel = entry['path']
        if 'rows' not in entry:
            continue
        values = tables.get(rel)
        if values is None:
            obj = js(rel)
            values = obj['patterns'] if isinstance(obj, dict) and 'patterns' in obj else obj
        check(f"row_count:{rel}", len(values) == entry['rows'], {'actual': len(values), 'expected': entry['rows']})

    daily = tables['02_longitudinal/daily_health_summary.csv']
    expected_dates = [(date(2026, 6, 1) + timedelta(days=n)).isoformat() for n in range(91)]
    check('daily_dates_continuous_91', [r['date'] for r in daily] == expected_dates)
    observations = tables['04_carememory/observations.jsonl']
    check('carememory_notes_do_not_invent_resident_id', all('resident_id' not in r for r in observations))
    check('carememory_notes_resolvable_from_names', all(master['full_name'] in r['note'] or master['form_of_address'] in r['note'] for r in observations))
    check('carememory_august_30_dates', [r['observed_at'][:10] for r in observations] == [(date(2026, 8, 1) + timedelta(days=n)).isoformat() for n in range(30)])
    rain_note = next(r for r in observations if r['observed_at'].startswith('2026-08-20'))['note']
    check('rain_context_anchor_present', '下雨' in rain_note and '室内轻活动' in rain_note)

    wrong_ids, bad_times = [], []
    def inspect(value, location):
        if isinstance(value, dict):
            for key, child in value.items():
                loc = f'{location}/{key}'
                if key in {'resident_id', 'elder_id', 'user_id', 'sourceResidentId'} and child is not None and child != UUID:
                    wrong_ids.append(loc)
                if isinstance(child, str) and len(child) > 18 and child[4:5] == '-' and child[10:11] == 'T':
                    try:
                        if datetime.fromisoformat(child.replace('Z', '+00:00')).utcoffset() is None:
                            bad_times.append(loc)
                    except ValueError:
                        bad_times.append(loc)
                inspect(child, loc)
        elif isinstance(value, list):
            for n, child in enumerate(value): inspect(child, f'{location}/{n}')
    for rel in files:
        if rel.endswith('.json') and rel not in {'FILE_MANIFEST.json', '00_DATA_DICTIONARY.json'}:
            inspect(js(rel), rel)
        elif rel.endswith(('.jsonl', '.csv')):
            inspect(tables[rel], rel)
    check('all_explicit_resident_aliases_match', not wrong_ids, wrong_ids)
    check('iso_timestamps_have_offsets', not bad_times, bad_times)

    raw = tables['03_situated_ui_intake/raw_multimodal_intakes.jsonl']
    drafts = tables['03_situated_ui_intake/ai_structured_drafts.jsonl']
    raw_ids = {r['input_id'] for r in raw}
    check('intake_draft_links_one_to_one', len(raw_ids) == len(raw) == len(drafts) and {r['source_input_id'] for r in drafts} == raw_ids)
    pending = [r for r in drafts if r['review_status'] == 'pending_review']
    confirmed = [r for r in drafts if r['review_status'] in {'confirmed_without_edit', 'edited_then_confirmed'}]
    check('pending_drafts_unconfirmed', len(pending) == 2 and all(r['confirmed_at'] is None and r['confirmed_by'] is None for r in pending))
    check('confirmed_drafts_have_review_evidence', all(r['confirmed_at'] and r['confirmed_by'] for r in confirmed))
    turns = tables['02_longitudinal/night_repositioning.csv']
    missing_turn = [r for r in turns if r['scheduled_at'].startswith('2026-07-13T04:00')]
    check('missing_turn_stays_unknown', len(missing_turn) == 1 and missing_turn[0]['performed_status'] == 'unknown' and missing_turn[0]['documented'].lower() == 'false')

    rhythm = js('06_rhythm_hand_heal/rhythm_hand_heal_sessions.json')
    rhythm_io = tables['06_rhythm_hand_heal/rhythm_hand_heal_io_records.jsonl']
    check('rhythm_json_and_jsonl_equal', rhythm == rhythm_io)
    check('rhythm_exact_six_input_six_output_fields', all(set(r['input']) == INPUT_FIELDS and set(r['output']) == OUTPUT_FIELDS for r in rhythm))
    check('rhythm_accuracies_are_ratios', all(isinstance(r['output'][key], (float, int)) and 0 <= r['output'][key] <= 1 for r in rhythm for key in ['left_hand_accuracy', 'right_hand_accuracy', 'overall_accuracy', 'async_task_accuracy']))
    garden = js('07_garden_care/garden_sessions.json')
    garden_ids = {r['activity_id'] for r in garden}
    activities = {r['activity_id'] for r in tables['02_longitudinal/activities.csv']}
    unlinked_garden = [{'activity_id': r['activity_id'], 'source_note': r.get('longitudinal_consistency_note')} for r in garden if r['linked_longitudinal_activity_id'] is None]
    check('non_null_garden_links_resolve', all(r['linked_longitudinal_activity_id'] in activities for r in garden if r['linked_longitudinal_activity_id'] is not None))
    check('garden_subactivities_without_links_are_explained', all(r['source_note'] for r in unlinked_garden))
    check('garden_minutes_already_in_daily_totals', all(r['included_in_daily_activity_minutes'] is True for r in garden))
    patterns = js('07_garden_care/pattern_summaries.json')['patterns']
    export = js('07_garden_care/downstream_interface_exports.json')
    pattern_ids = {r['pattern_id'] for r in patterns if r['human_confirmed'] is True}
    check('only_confirmed_patterns_exported', {r['pattern_id'] for r in export['to_care_plan_co_creation']} == pattern_ids and all(r['human_confirmed'] is True for r in export['to_care_plan_co_creation']))
    check('garden_pattern_evidence_exists', all(set(p['supporting_activity_ids']) <= garden_ids for p in patterns))
    event_log = tables['02_longitudinal/unified_event_log.jsonl']
    event_garden = [r for r in event_log if r['event_type'] == 'garden_guided_activity']
    check('unified_event_ids_unique', len({r['event_id'] for r in event_log}) == len(event_log))
    check('garden_in_unified_log_exactly_nine', len(event_garden) == 9)
    snapshots = js('05_health_plan/health_plan_snapshots.json')
    snapshot_dates = [s['input']['resident']['careMemory']['updatedAt'][:10] for s in snapshots]
    check('health_plan_three_scenarios', snapshot_dates == ['2026-08-18', '2026-08-23', '2026-08-28'])
    check('health_plan_numeric_identity', all(s['input']['resident']['id'] == master['legacy_numeric_id'] for s in snapshots))

    # Verify source tables against every corresponding exported workbook column.
    def scalar(value):
        if value is None or value == '': return None
        if isinstance(value, str):
            if value.lower() in {'true','false'}: return value.lower() == 'true'
            try: return float(value)
            except ValueError: return value
        return value
    for sheet, rel in [('Daily_91d','02_longitudinal/daily_health_summary.csv'),('Vitals_182','02_longitudinal/vitals.csv'),('NightTurns_364','02_longitudinal/night_repositioning.csv'),('Meals_273','02_longitudinal/meals.csv'),('Activities_91','02_longitudinal/activities.csv'),('CareMemory_30','04_carememory/observations.jsonl')]:
        header, *body = attached_book[sheet]
        expected = [[row.get(key) for key in header] for row in tables[rel]]
        differences = []
        if len(body) != len(expected): differences.append({'rows':len(body),'expected_rows':len(expected)})
        for n,(actual_row, expected_row) in enumerate(zip(body, expected),start=2):
            for key, actual, expected_value in zip(header, actual_row, expected_row):
                if isinstance(expected_value,str) and len(expected_value)>18 and expected_value[10]=='T' and isinstance(actual,(int,float)):
                    # The source workbook serials encode UTC instants. The CSV retains +08:00.
                    actual_time = from_excel(actual).replace(tzinfo=timezone.utc)
                    matched = abs((actual_time-datetime.fromisoformat(expected_value)).total_seconds()) < 0.001
                else:
                    matched = scalar(actual) == scalar(expected_value)
                if not matched: differences.append({'row':n,'column':key})
        check(f'workbook_matches_source:{sheet}', not differences, {'timestamp_interpretation':'UTC serial compared to offset-aware source','differences':differences[:20]})

    repo_root = ROOT / 'tmp/integration-audit-2026-10-23/health-plan/mock-data/wang-grandma'
    repo_comparison = {rel: (json.loads((repo_root / rel).read_text(encoding='utf-8')) == js(rel)) if (repo_root / rel).exists() else None for rel in ['01_core_profile/resident_master.json','04_carememory/profiles.json','05_health_plan/health_plan_snapshots.json','07_garden_care/downstream_interface_exports.json']}
    report = {'dataset_version': '2.1.0', 'synthetic': True, 'source_archive_sha256': sha(archive), 'attached_workbook_sha256': sha(workbook), 'archive_workbook_sha256': sha(files[f'{ARCHIVE_ROOT}.xlsx']), 'workbook_sheet_count': len(attached_book), 'checks': checks, 'passed': all(c['passed'] for c in checks), 'review_status_counts': dict(Counter(r['review_status'] for r in drafts)), 'health_plan_repository_matches': repo_comparison,
              'warnings': [{'code':'WORKBOOK_TIMESTAMP_SERIALS_UTC','message':'Some workbook timestamps use General-format numeric UTC serials. Offset-aware JSON/CSV is authoritative for display.'},{'code':'GARDEN_SUBACTIVITY_NO_PRIMARY_ID','records':unlinked_garden},{'code':'HISTORICAL_GARDEN_CONTRACT','message':'Historical pattern/scaffolding 0..3 must not be equated to live PlantCog0.4 session_support 0..2.'}],
              'limitations': ['Structural/data reconciliation only; not all 17 narrative QA assertions are proven.', 'Mock training data does not prove a running Rhythm service.', 'Historical garden patterns are not PlantCog live contract 0.4 session_support.', 'target_duration unit and rhythm deviation sign/statistic require module confirmation.']}
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / 'validation.json', report)
    if not report['passed']:
        print(json.dumps({'passed': False, 'failed_checks': [c for c in checks if not c['passed']]}, ensure_ascii=False, indent=2))
        return 1

    preserve(DEST / 'originals' / f'{ARCHIVE_ROOT}.zip', archive)
    preserve(DEST / 'originals' / f'{ARCHIVE_ROOT}.xlsx', workbook)
    for rel, blob in files.items(): preserve(DEST / 'source' / rel, blob)
    for rel in ['01_core_profile/resident_master.json','04_carememory/profiles.json','04_carememory/observations.jsonl']:
        preserve(DEST / 'canonical' / rel, files[rel])
    dump(DEST / 'source-manifest.json', {'dataset_version':'2.1.0','archive_sha256':sha(archive),'attached_workbook_sha256':sha(workbook),'files':[{'path':rel,'bytes':len(blob),'sha256':sha(blob)} for rel,blob in sorted(files.items())]})
    dump(DEST / 'canonical/identity-map.json', {'scope':'shared_mock_replay_only','basis':'User-designated team dataset v2.1','canonical_resident_id':UUID,'full_name':master['full_name'],'aliases':{'carememory.resident_id':UUID,'health_plan.id':1001,'plantcog.elder_id':UUID,'rhythm_hand_heal.user_id':UUID},'excluded_upstream_fixture':{'carememory_resident_id':'956cb40b-f537-52ea-afbf-78ecd114a1d8','reason':'Different synthetic resident 王秀兰; do not merge or rename.'},'live_service_mappings_applied':False})
    dump(DEST / 'canonical/scenarios.json', {'default_as_of':'2026-08-28','timezone':'Asia/Shanghai','mode':'historical_synthetic_replay','date_range':{'start':'2026-06-01','end':'2026-08-30'},'scenarios':[{'date':day,'phase':phase,'health_plan_snapshot_index':n} for n,(day,phase) in enumerate(zip(snapshot_dates,['stable','low_participation','recovering']))]+[{'date':'2026-08-30','phase':'pending_review_demo','pending_draft_ids':[r['draft_id'] for r in pending]}],'as_of_rule':'Filter all observations, events, training sessions and pattern evidence to <= selected as_of; never shift historical timestamps to today.'})
    dump(DEST / 'module-inputs.json', {'dataset_version':'2.1.0','synthetic':True,'root':'source','portal':{'raw_intakes':'03_situated_ui_intake/raw_multimodal_intakes.jsonl','drafts':'03_situated_ui_intake/ai_structured_drafts.jsonl','accepted_review_statuses':['confirmed_without_edit','edited_then_confirmed'],'pending_review_count':len(pending)},'carememory':{'profiles':'04_carememory/profiles.json','observations':'04_carememory/observations.jsonl','evaluation_only':['04_carememory/ground_truth.json','08_analytics_qa/qa_ground_truth_and_join_keys.json']},'health_plan':{'master':'01_core_profile/resident_master.json','profiles':'04_carememory/profiles.json','snapshots':'05_health_plan/health_plan_snapshots.json','garden_historical_patterns':'07_garden_care/downstream_interface_exports.json'},'plantcog':{'historical_sessions':'07_garden_care/garden_sessions.json','historical_export':'07_garden_care/downstream_interface_exports.json','historical_scaffolding_scale':'0..3: prompting support used','live_contract':'0.4','live_session_support_scale':'2 independent / 1 guided / 0 assisted_or_incomplete','automatic_scale_conversion':False},'rhythm_hand_heal':{'sessions':'06_rhythm_hand_heal/rhythm_hand_heal_sessions.json','io_records':'06_rhythm_hand_heal/rhythm_hand_heal_io_records.jsonl','mock_data_available':True,'runtime_connected':False},'analytics':{'event_log':'02_longitudinal/unified_event_log.jsonl','daily_summary':'02_longitudinal/daily_health_summary.jsonl','garden_minutes_already_counted':True}})
    print(json.dumps({'passed':True,'checks':len(checks),'source_files':len(files),'dataset':str(DEST),'live_services_modified':False},ensure_ascii=False,indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
