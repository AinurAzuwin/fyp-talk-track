import boto3
import os

dynamodb = boto3.resource(
    'dynamodb',
    region_name='ap-southeast-1',
    aws_access_key_id=os.getenv('AWS_ACCESS_KEY_ID'),
    aws_secret_access_key=os.getenv('AWS_SECRET_ACCESS_KEY')
)

table = dynamodb.Table('Emotion')

# Delete ALL items safely (one by one, correct key)
resp = table.scan()
deleted = 0

for item in resp.get('Items', []):
    key = {
        'session_id': item['session_id'],
        'timestamp': item['timestamp']  # DynamoDB composite key? session_id + timestamp
    }
    try:
        table.delete_item(Key=key)
        deleted += 1
        print(f'Deleted: {key}')
    except Exception as e:
        print(f'Failed {key}: {e}')

print(f'\n✅ Deleted {deleted} items total')

# Verify empty
resp = table.scan(Limit=1)
print('Table now empty:', len(resp.get('Items', [])) == 0)
