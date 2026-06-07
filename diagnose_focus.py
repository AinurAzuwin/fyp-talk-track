import boto3
from nlp.nlp import get_focus_summary
from database.nlp import get_nlp_result

dynamodb = boto3.resource("dynamodb", region_name="ap-southeast-1")
table_focus = dynamodb.Table("FocusSummaries")

def diagnose_session(session_id):
    print(f"Diagnosing session: {session_id}")
    
    # 1. Check raw FocusSummaries record
    resp = table_focus.get_item(Key={'session_id': session_id})
    item = resp.get("Item")
    print("Raw FocusSummaries item:", item)
    
    # 2. Check get_focus_summary()
    focus_pct = get_focus_summary(session_id)
    print("get_focus_summary() result:", focus_pct)
    
    # 3. Check NLP result
    nlp_data = get_nlp_result(session_id)
    print("NLP focus_percent:", nlp_data.get('focus_percent') if nlp_data else None)
    
    # 4. List recent sessions (first 5)
    table_sess = dynamodb.Table("sessions")
    resp_sess = table_sess.scan(Limit=5)
    print("Recent sessions:", [s.get('session_id') for s in resp_sess.get('Items', [])])

if __name__ == "__main__":
    session_id = input("Enter session_id (or press Enter for auto-test): ").strip()
    if not session_id:
        # Auto-find recent session
        table_sess = dynamodb.Table("sessions")
        resp = table_sess.scan(Limit=10)
        session_ids = [s['session_id'] for s in resp.get('Items', [])]
        if session_ids:
            session_id = session_ids[0]
            print(f"Using recent session: {session_id}")
        else:
            print("No sessions found!")
            exit(1)
    diagnose_session(session_id)

