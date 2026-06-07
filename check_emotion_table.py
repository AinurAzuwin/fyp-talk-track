import boto3
import os
from datetime import datetime

print("Checking Emotion table...")

dynamodb = boto3.resource(
    "dynamodb",
    region_name="ap-southeast-1",
    aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY")
)

table = dynamodb.Table("Emotion")
table.load()
print("✅ Table connected")

resp = table.scan(Limit=10)
items = resp.get("Items", [])

print(f"\n📊 Found {len(items)} recent items:")
if items:
    for i, item in enumerate(items, 1):
        ts = item.get('timestamp', 'N/A')
        print(f"  {i}. session_id='{item.get('session_id')}',\n     emotion='{item.get('emotion')}',\n     timestamp='{ts}',\n     age={(datetime.now() - datetime.fromisoformat(ts.replace('Z','+00:00')[:19])).total_seconds() if 'T' in ts else 'N/A'}s ago")
else:
    print("✅ Table is EMPTY - dashboard should show 'No Data'")

print("\nRun: python check_emotion_table.py")
