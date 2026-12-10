import os
import re
from pathlib import Path
import boto3

members_dir = Path(r"D:\Claude-code\members-1879")
for env_file in [members_dir / ".env.local", members_dir / ".env"]:
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                m = re.match(r'^\s*(AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN)\s*=\s*(.*?)\s*$', line)
                if m and not os.environ.get(m.group(1)):
                    os.environ[m.group(1)] = m.group(2).strip("'\"")

s3 = boto3.client(
    "s3",
    region_name="us-west-1",
    aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
    aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
    aws_session_token=os.environ.get("AWS_SESSION_TOKEN")
)

version_json = r"D:\Claude-code\members-1879\public\download\kakao-sender\version.json"
s3.upload_file(
    version_json,
    "1879aws",
    "kakao-sender/version.json",
    ExtraArgs={"ContentType": "application/json", "CacheControl": "no-cache"}
)
print("Uploaded kakao-sender/version.json to S3 successfully!")
