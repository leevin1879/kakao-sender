import os
import re
from pathlib import Path
import boto3
from botocore.config import Config

members_dir = Path(r"D:\Claude-code\members-1879")
env_files = [members_dir / ".env.local", members_dir / ".env"]

for env_file in env_files:
    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                m = re.match(r'^\s*(AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN)\s*=\s*(.*?)\s*$', line)
                if m and not os.environ.get(m.group(1)):
                    val = m.group(2).strip("'\"")
                    os.environ[m.group(1)] = val

key_id = os.environ.get("AWS_ACCESS_KEY_ID")
secret = os.environ.get("AWS_SECRET_ACCESS_KEY")
token = os.environ.get("AWS_SESSION_TOKEN")

if not key_id or not secret:
    raise RuntimeError("AWS credentials not found in members-1879 .env files")

bucket_name = "1879aws"
region = "us-west-1"

s3 = boto3.client(
    "s3",
    region_name=region,
    aws_access_key_id=key_id,
    aws_secret_access_key=secret,
    aws_session_token=token,
    config=Config(signature_version="s3v4")
)

files = [
    {
        "local": r"D:\Claude-code\kakao_sender\dist\KakaoSender.exe",
        "key": "kakao-sender/KakaoSender.exe",
    },
    {
        "local": r"D:\Claude-code\kakao_sender\dist_installer\KakaoSenderSetup.exe",
        "key": "kakao-sender/KakaoSenderSetup.exe",
    }
]

for item in files:
    local_path = item["local"]
    s3_key = item["key"]
    size_mb = os.path.getsize(local_path) / (1024 * 1024)
    print(f"Uploading {local_path} ({size_mb:.2f} MB) -> s3://{bucket_name}/{s3_key}...")
    
    extra_args = {
        "ContentType": "application/x-msdownload",
        "CacheControl": "public, max-age=60"
    }
    
    s3.upload_file(local_path, bucket_name, s3_key, ExtraArgs=extra_args)
    print(f"Uploaded successfully: s3://{bucket_name}/{s3_key}")

print("ALL FILES UPLOADED TO S3 SUCCESSFULLY!")
