import boto3
import os
from datetime import datetime, timedelta

dynamodb = boto3.resource(
    'dynamodb',
    region_name='ap-southeast-1',
    aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
    aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
)

table = dynamodb.Table('Emotion')

# Delete ALL old data (>1 hour)
cutoff = (datetime.now() - timedelta(hours=1)).isoformat()

resp = table.scan()
deleted = 0

with table.batch_writer() as batch:
    for item in resp['Items']:
        if item.get('timestamp', '') < cutoff:
            batch.delete_item(Key={'session_id': item['session_id']})
            deleted += 1

print(f'🧹 Deleted {deleted} old emotion records')

# Verify
resp = table.scan(Limit=3)
print('Remaining:', len(resp['Items']))
