# CRUD for messages

from config.aws_config import get_dynamodb
from boto3.dynamodb.conditions import Attr

dynamodb = get_dynamodb()
messages_table = dynamodb.Table("messages")

def create_message(message_id, session_id, sender, text, timestamp):
    return messages_table.put_item(
        Item={
            "MessageID": message_id,
            "SessionID": session_id,
            "Sender": sender,  # e.g., "patient" or "ai_agent"
            "Text": text,
            "Timestamp": timestamp
        }
    )

def get_messages_by_session(session_id):
    """Fetch and normalize messages for a given session.

    Expected current schema:
      - PK: session_id
      - SK: Timestamp

    This function is defensive and normalizes multiple possible attribute names
    into a common format:
      - role/content/timestamp (lowercase keys)
    """
    try:
        # Preferred access pattern for PK+SK.
        # If the table only has partition key `session_id`, query will work.
        response = messages_table.query(
            KeyConditionExpression=Attr('session_id').eq(session_id),
        )
        items = response.get('Items', [])


    except Exception:
        # Fallback: scan if query fails (permissions/schema drift)
        response = messages_table.scan(
            FilterExpression=Attr('session_id').eq(session_id)
        )
        items = response.get('Items', [])

    def _pick(*keys, default=None):
        for k in keys:
            if k in item:
                return item.get(k)
        return default

    normalized = []
    for item in items:
        # Determine role/text/timestamp based on common variants
        role = item.get('role') or item.get('Role') or item.get('sender') or item.get('Sender') or item.get('message_sender')
        content = item.get('content') or item.get('Content') or item.get('text') or item.get('Text') or item.get('message') or item.get('Message')
        ts = item.get('Timestamp') or item.get('timestamp') or item.get('Time') or item.get('time')

        if content is None:
            continue
        if str(content).strip() == '':
            continue

        # Normalize timestamp for sorting
        ts_str = ts if isinstance(ts, str) else str(ts or '')

        normalized.append({
            'role': str(role or '').lower(),
            'content': str(content),
            'timestamp': ts_str,
            # also keep original fields for callers that rely on them
            'Timestamp': ts_str,
            'Sender': role,
            'Text': content,
        })

    # Sort by normalized timestamp string
    normalized.sort(key=lambda m: m.get('timestamp') or '')
    return normalized


def get_messages_by_child(child_id):
    # This might require joining with sessions, but for simplicity, assuming we can get session_ids first
    # For now, return empty or implement later if needed
    return []

def get_recent_messages_by_therapist(therapist_id, limit=10):
    from database.sessions import get_sessions_by_therapist
    sessions = get_sessions_by_therapist(therapist_id)
    all_messages = []
    for session in sessions:
        messages = get_messages_by_session(session['session_id'])
        all_messages.extend(messages)
    # Sort by timestamp descending and limit
    all_messages.sort(key=lambda x: x['Timestamp'], reverse=True)
    return all_messages[:limit]
