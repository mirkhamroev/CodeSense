import io
import os

import boto3
from botocore.exceptions import ClientError


def storage():
    return boto3.client(
        "s3",
        endpoint_url="http://minio:9000",
        region_name="us-east-1",
        aws_access_key_id="codesense",
        aws_secret_access_key=os.environ["MINIO_PASSWORD"],
    )


def put(key, data):
    return put_stream(key, io.BytesIO(data))


def put_stream(key, stream):
    client = storage()
    try:
        client.create_bucket(Bucket="codesense")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
            raise
    client.upload_fileobj(stream, "codesense", key)


def get(key):
    return storage().get_object(Bucket="codesense", Key=key)["Body"].read()
