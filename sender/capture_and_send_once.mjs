import fs from 'node:fs';
import path from 'node:path';
import process from 'node:process';
import { fileURLToPath } from 'node:url';

import AiBot from '@wecom/aibot-node-sdk';
import dotenv from 'dotenv';

const senderDir = path.dirname(fileURLToPath(import.meta.url));
const projectDir = path.resolve(senderDir, '..');
dotenv.config({ path: path.join(projectDir, '.env') });

const [markdownPath, attachmentPath] = process.argv.slice(2);
const trigger = process.env.NEW_GROUP_TRIGGER?.trim() || '同步测试报告';
const botId = process.env.WECOM_BOT_ID?.trim();
const botSecret = process.env.WECOM_BOT_SECRET?.trim();
const capturedChatIdPath = path.join(projectDir, 'state', 'new_group_chatid.txt');

if (!botId || !botSecret) {
  throw new Error('缺少 WECOM_BOT_ID 或 WECOM_BOT_SECRET');
}
if (!markdownPath || !fs.existsSync(markdownPath)) {
  throw new Error(`Markdown文件不存在：${markdownPath || '(未提供)'}`);
}
if (!attachmentPath || !fs.existsSync(attachmentPath)) {
  throw new Error(`Excel附件不存在：${attachmentPath || '(未提供)'}`);
}

const markdown = fs.readFileSync(markdownPath, 'utf8').trim();
if (!markdown || Buffer.byteLength(markdown, 'utf8') > 20000) {
  throw new Error('Markdown为空或超过20000字节');
}

const client = new AiBot.WSClient({
  botId,
  secret: botSecret,
  maxReconnectAttempts: 3,
});

let sending = false;
let finished = false;

const timeoutId = setTimeout(() => {
  if (finished) return;
  console.error(`等待新群消息超时。请重新运行后在新群发送：@机器人 ${trigger}`);
  client.disconnect();
  process.exit(2);
}, 10 * 60 * 1000);

client.on('authenticated', () => {
  console.log('机器人监听已就绪。');
  console.log(`请在新群发送：@机器人 ${trigger}`);
});

client.on('message.text', async (frame) => {
  const body = frame.body ?? {};
  const content = body.text?.content?.trim() ?? '';
  console.log(
    `收到文本消息：chattype=${body.chattype || '(空)'}，`
      + `chatid=${body.chatid ? '(已提供)' : '(未提供)'}，content=${content}`,
  );
  if (sending || finished || body.chattype !== 'group' || !body.chatid) return;
  const matchesTrigger = content.includes(trigger)
    || (content.includes('同步') && content.includes('测试'));
  if (!matchesTrigger) return;

  sending = true;
  const chatId = body.chatid;
  try {
    await client.sendMessage(chatId, {
      msgtype: 'markdown',
      markdown: { content: markdown },
    });
    console.log('Markdown摘要已发送到新群');

    const fileBuffer = fs.readFileSync(attachmentPath);
    const filename = path.basename(attachmentPath);
    const uploaded = await client.uploadMedia(fileBuffer, {
      type: 'file',
      filename,
    });
    await client.sendMediaMessage(chatId, 'file', uploaded.media_id);
    console.log(`Excel附件已发送到新群：${filename}`);

    fs.writeFileSync(capturedChatIdPath, `${chatId}\n`, {
      encoding: 'utf8',
      mode: 0o600,
    });
    fs.chmodSync(capturedChatIdPath, 0o600);
    console.log(`新群chatid已保存：${capturedChatIdPath}`);
    finished = true;
    clearTimeout(timeoutId);
    client.disconnect();
    process.exit(0);
  } catch (error) {
    console.error(`新群同步发送失败：${error?.message || error}`);
    finished = true;
    clearTimeout(timeoutId);
    client.disconnect();
    process.exit(1);
  }
});

client.on('error', (error) => {
  console.error(`机器人监听错误：${error?.message || error}`);
});

client.connect();
