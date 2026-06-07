# DynamoDB connection

import boto3
import os

def get_dynamodb():
    # Prefer AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY (common),
    # but keep backward compatibility with AWS_ACCESS_KEY / AWS_SECRET_KEY.
    aws_access_key_id = (
        os.getenv("AWS_ACCESS_KEY_ID")
        or os.getenv("AWS_ACCESS_KEY")
    )
    aws_secret_access_key = (
        os.getenv("AWS_SECRET_ACCESS_KEY")
        or os.getenv("AWS_SECRET_KEY")
    )

    region_name = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
        or "ap-southeast-5"
    )

    if not aws_access_key_id or not aws_secret_access_key:
        raise RuntimeError(
            "Missing AWS DynamoDB credentials. Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY (or legacy AWS_ACCESS_KEY/AWS_SECRET_KEY) in your environment/.env."
        )

    return boto3.resource(
        "dynamodb",
        region_name=region_name,
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key
    )



