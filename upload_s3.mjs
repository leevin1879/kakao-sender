import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { S3Client, PutObjectCommand, HeadObjectCommand } from '@aws-sdk/client-s3';

// Load AWS credentials from members-1879/.env.local or .env
const membersDir = 'D:/Claude-code/members-1879';
for (const envFile of ['.env.local', '.env']) {
  const p = path.join(membersDir, envFile);
  if (fs.existsSync(p)) {
    const lines = fs.readFileSync(p, 'utf8').split(/\r?\n/);
    for (const line of lines) {
      const match = line.match(/^\s*(AWS_ACCESS_KEY_ID|AWS_SECRET_ACCESS_KEY|AWS_SESSION_TOKEN)\s*=\s*(.*?)\s*$/);
      if (match && !process.env[match[1]]) {
        process.env[match[1]] = match[2].replace(/^["']|["']$/g, '');
      }
    }
  }
}

if (!process.env.AWS_ACCESS_KEY_ID || !process.env.AWS_SECRET_ACCESS_KEY) {
  throw new Error('AWS credentials could not be loaded from members-1879');
}

const Bucket = '1879aws';
const Region = 'us-west-1';
const Prefix = 'kakao-sender';
const client = new S3Client({
  region: Region,
  credentials: {
    accessKeyId: process.env.AWS_ACCESS_KEY_ID,
    secretAccessKey: process.env.AWS_SECRET_ACCESS_KEY,
    ...(process.env.AWS_SESSION_TOKEN ? { sessionToken: process.env.AWS_SESSION_TOKEN } : {})
  }
});

const filesToUpload = [
  {
    localPath: 'D:/Claude-code/kakao_sender/dist/KakaoSender.exe',
    s3Key: `${Prefix}/KakaoSender.exe`,
    contentType: 'application/x-msdownload'
  },
  {
    localPath: 'D:/Claude-code/kakao_sender/dist_installer/KakaoSenderSetup.exe',
    s3Key: `${Prefix}/KakaoSenderSetup.exe`,
    contentType: 'application/x-msdownload'
  }
];

async function uploadFile(item) {
  console.log(`Reading ${item.localPath}...`);
  const bytes = fs.readFileSync(item.localPath);
  const hash = crypto.createHash('sha256').update(bytes).digest('hex');
  console.log(`Uploading ${item.s3Key} (${(bytes.length / 1024 / 1024).toFixed(2)} MB, SHA256: ${hash})...`);
  
  await client.send(new PutObjectCommand({
    Bucket,
    Key: item.s3Key,
    Body: bytes,
    ContentType: item.contentType,
    CacheControl: 'public, max-age=60',
    Metadata: { sha256: hash }
  }));

  console.log(`Verifying ${item.s3Key} on S3...`);
  const head = await client.send(new HeadObjectCommand({ Bucket, Key: item.s3Key }));
  console.log(`Success! S3 ETag: ${head.ETag}, ContentLength: ${head.ContentLength}`);
  
  const publicUrl = `https://${Bucket}.s3.${Region}.amazonaws.com/${item.s3Key}`;
  console.log(`Public URL: ${publicUrl}`);
}

async function main() {
  for (const item of filesToUpload) {
    await uploadFile(item);
  }
  console.log('ALL S3 UPLOADS COMPLETED SUCCESSFULLY!');
}

main().catch(err => {
  console.error('Upload failed:', err);
  process.exit(1);
});
