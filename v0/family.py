"""Confirmed daily facts for a caregiver-reviewed family preview."""
from nursing import RESIDENT_ID


def family_summary(nursing, day, master):
    # Reuse the same provenance and human-confirmation boundary as CareMemory.
    memory = nursing.memory(day, day_only=True)
    items = []
    for event in memory['events']:
        if event['occurred_at'][:10] != day or not event['sources']:
            continue
        items.append(dict(id=event['memory_id'], title=event['predicate'], text=event['value'],
                          occurred_at=event['occurred_at'], category=event['category'],
                          evidence=event['source_excerpt'],
                          source_ids=[s['observation_id'] for s in event['sources'] if s.get('module')!='plantcog'],
                          confirmed_by=sorted({s['caregiver_label'] for s in event['sources']})))
    return dict(resident_id=RESIDENT_ID, display_name=master['display_name'],day=day,items=items,
                synthetic=True,review_required=True,
                notice='仅汇总已确认观察；未记录不代表未照护。共享历史与待核对材料不纳入。',
                coverage='当日已归档并具备确认来源的记录')
