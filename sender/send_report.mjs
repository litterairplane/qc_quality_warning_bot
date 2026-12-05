import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

import AiBot from '@wecom/aibot-node-sdk';
import dotenv from 'dotenv';

const senderDir = path.dirname(fileURLToPath(import.meta.url));
const projectDir = path.resolve(senderDir, '..');
dotenv.config({ path: path.join(projectDir, '.env') });

const [markdownPath, ...attachmentPaths] = process.argv.slice(2);
if (!markdownPath) {
  throw new Error('用法：node send_report.mjs <markdown文件> [附件...]');
}

const botId = process.env.WECOM_BOT_ID?.trim();
const botSecret = process.env.WECOM_BOT_SECRET?.trim();
if (!botId || !botSecret) {
  throw new Error('缺少 WECOM_BOT_ID 或 WECOM_BOT_SECRET');
}

const configuredChatId = process.env.WECOM_CHAT_ID?.trim();
const chatIdFile = process.env.WECOM_CHAT_ID_FILE?.trim()
  || path.join(projectDir, 'state', 'chatid.txt');
const chatId = configuredChatId
  || (fs.existsSync(chatIdFile) ? fs.readFileSync(chatIdFile, 'utf8').trim() : '');
if (!chatId) {
  throw new Error(`缺少群 chatid，请检查 ${chatIdFile}`);
}

if (!fs.existsSync(markdownPath)) {
  throw new Error(`Markdown文件不存在：${markdownPath}`);
}
const markdown = fs.readFileSync(markdownPath, 'utf8').trim();
if (!markdown) {
  throw new Error(`Markdown文件为空：${markdownPath}`);
}
if (Buffer.byteLength(markdown, 'utf8') > 20000) {
  throw new Error('Markdown消息超过20000字节，请先生成简短消息');
}

for (const filePath of attachmentPaths) {
  if (!fs.existsSync(filePath)) {
    throw new Error(`附件不存在：${filePath}`);
  }
  const size = fs.statSync(filePath).size;
  if (size <= 0 || size > 50 * 1024 * 1024) {
    throw new Error(`附件为空或超过约50MB：${filePath}`);
  }
}

const client = new AiBot.WSClient({
  botId,
  secret: botSecret,
  maxReconnectAttempts: 3,
});

let started = false;
let timeoutId;

const completion = new Promise((resolve, reject) => {
  client.on('authenticated', async () => {
    if (started) return;
    started = true;
    try {
      await client.sendMessage(chatId, {
        msgtype: 'markdown',
        markdown: { content: markdown },
      });
      console.log('Markdown摘要已发送');

      for (const filePath of attachmentPaths) {
        const filename = path.basename(filePath);
        const fileBuffer = fs.readFileSync(filePath);
        console.log(`开始上传附件：${filename}`);
        const uploaded = await client.uploadMedia(fileBuffer, {
          type: 'file',
          filename,
        });
        await client.sendMediaMessage(chatId, 'file', uploaded.media_id);
        console.log(`附件已发送：${filename}`);
      }
      resolve();
    } catch (error) {
      reject(error);
    } finally {
      client.disconnect();
    }
  });

  client.on('error', (error) => {
    if (!started) reject(error);
  });
});

timeoutId = setTimeout(() => {
  client.disconnect();
  console.error('企微推送超时');
  process.exit(1);
}, Number(process.env.WECOM_CONNECTION_TIMEOUT_MS || 600000));

try {
  client.connect();
  await completion;
  clearTimeout(timeoutId);
  console.log('企微推送完成');
} catch (error) {
  clearTimeout(timeoutId);
  client.disconnect();
  console.error(`企微推送失败：${error?.message || error}`);
  process.exitCode = 1;
}
