#!/usr/bin/env python3
"""
MIGRATION: Rekey FocusSummaries from UUID PKs to session_XXXXX PKs using child_id + session_number mapping.
BACKUP FIRST! Run diagnose_focus_fixed.py to preview mappings.
"""
import boto3
from boto3.dynamodb.conditions import Key, Attr
import json

dynamodb = boto3.resource("dynamodb", region_name="ap-southeast-1")
table_focus = dynamodb.Table("FocusSummaries")
table_sess = dynamodb.Table("sessions")

def get_session_mapping():
    """Build dict: (child_id, session_number) -> session_id"""
    print("🔄 Building session mapping...")
    resp = table_sess.scan(Limit=100)  # Adjust limit as needed
    sessions = resp.get('Items', [])
    mapping = {}
    for s in sessions:
        cid = s.get('child_id')
        num = s.get('session_number')
        if cid and num is not None:
            mapping[(cid, num)] = s['session_id']
    print(f"📊 Loaded {len(mapping)} session mappings")
    return mapping

def migrate_focus_records(dry_run=True):
    """Scan FocusSummaries, rekey matching records"""
    print(f"🚀 Starting {'DRY-RUN' if dry_run else 'LIVE'} migration...")
    
    resp = table_focus.scan(Limit=200)  # Adjust for full scan
    focus_items = resp.get('Items', [])
    
    session_map = get_session_mapping()
    migrated = 0
    errors = 0
    
    for item in focus_items:
        f_cid = item.get('child_id')
        f_num = item.get('session_number')
        if not f_cid or f_num is None:
            print(f"⏭️ Skip {item.get('session_id')[:8]}... (no child_id/num)")
            continue
        
        key = (f_cid, f_num)
        if key not in session_map:
            print(f"⏭️ Skip {item.get('session_id')[:8]}... (no matching session)")
            continue
        
        new_pk = session_map[key]
        old_pk = item['session_id']
        
        if old_pk == new_pk:
            print(f"✅ Already correct: {new_pk}")
            continue
        
        try:
            if dry_run:
                print(f"📝 WOULD migrate '{old_pk[:8]}...' → '{new_pk}' | focus: {item.get('percent_focused', 'N/A')}")
            else:
                # Delete old
                table_focus.delete_item(Key={'session_id': old_pk})
                # Put new (preserve all attributes)
                table_focus.put_item(Item=item.copy())
                item['session_id'] = new_pk  # Update PK in item for logging
                print(f"✅ Migrated '{old_pk[:8]}...' → '{new_pk}'")
            
            migrated += 1
            
        except Exception as e:
            print(f"❌ ERROR migrating {old_pk[:8]}... : {e}")
            errors += 1
    
    print(f"\n🎉 Migration complete: {migrated} records processed, {errors} errors")
    if dry_run:
        print("💡 Rerun with dry_run=False for LIVE migration")

if __name__ == "__main__":
    import sys
    dry_run = len(sys.argv) < 2 or sys.argv[1] != '--live'
    print(f"Mode: {'DRY-RUN (safe)' if dry_run else 'LIVE (destructive!)'}")
    input("Press Enter to continue (Ctrl+C to abort)...")
    migrate_focus_records(dry_run=dry_run)

