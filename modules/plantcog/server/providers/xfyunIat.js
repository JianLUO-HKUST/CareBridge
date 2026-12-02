'use strict';

/**
 * 讯飞语音听写（流式版）IAT — 服务端 WebSocket 调用
 * Docs: https://www.xfyun.cn/doc/asr/voicedictation/API.html
 *
 * Env:
 *   XFYUN_APP_ID
 *   XFYUN_API_KEY
 *   XFYUN_API_SECRET
 */

const crypto = require('crypto');
const { URL } = require('url');
const WebSocket = require('ws');

const HOST = 'iat-api.xfyun.cn';
const PATH = '/v2/iat';
const WS_URL = `wss://${HOST}${PATH}`;

function config() {
  const appId = process.env.XFYUN_APP_ID;
  const apiKey = process.env.XFYUN_API_KEY;
  const apiSecret = process.env.XFYUN_API_SECRET;
  if (!appId || !apiKey || !apiSecret) {
    const err = new Error('缺少讯飞语音配置：XFYUN_APP_ID / XFYUN_API_KEY / XFYUN_API_SECRET');
    err.code = 'XFYUN_CREDENTIALS_MISSING';
    throw err;
  }
  return { appId, apiKey, apiSecret };
}

function isConfigured() {
  return Boolean(
    process.env.XFYUN_APP_ID
    && process.env.XFYUN_API_KEY
    && process.env.XFYUN_API_SECRET
  );
}

function rfc1123Date() {
  return new Date().toUTCString();
}

function buildAuthUrl() {
  const { apiKey, apiSecret } = config();
  const date = rfc1123Date();
  const signatureOrigin = `host: ${HOST}\ndate: ${date}\nGET ${PATH} HTTP/1.1`;
  const signature = crypto
    .createHmac('sha256', apiSecret)
    .update(signatureOrigin)
    .digest('base64');
  const authorizationOrigin = `api_key="${apiKey}", algorithm="hmac-sha256", headers="host date request-line", signature="${signature}"`;
  const authorization = Buffer.from(authorizationOrigin).toString('base64');
  const u = new URL(WS_URL);
  u.searchParams.set('authorization', authorization);
  u.searchParams.set('date', date);
  u.searchParams.set('host', HOST);
  return u.toString();
}

function extractText(result) {
  if (!result?.ws) return '';
  return result.ws
    .map((item) => (item.cw || []).map((c) => c.w || '').join(''))
    .join('');
}

/**
 * Recognize 16k PCM (mono, 16-bit little-endian) buffer.
 * @param {Buffer} pcmBuffer
 * @returns {Promise<{ text: string, sid?: string }>}
 */
function recognizePcm(pcmBuffer) {
  const { appId } = config();
  if (!pcmBuffer || !pcmBuffer.length) {
    const err = new Error('音频为空');
    err.code = 'XFYUN_EMPTY_AUDIO';
    throw err;
  }

  const authUrl = buildAuthUrl();
  const frameSize = 1280;
  const intervalMs = 40;

  return new Promise((resolve, reject) => {
    let settled = false;
    let sid;
    let text = '';
    const ws = new WebSocket(authUrl);

    const fail = (err) => {
      if (settled) return;
      settled = true;
      try { ws.close(); } catch { /* ignore */ }
      reject(err);
    };

    const done = (payload) => {
      if (settled) return;
      settled = true;
      try { ws.close(); } catch { /* ignore */ }
      resolve(payload);
    };

    const timer = setTimeout(() => {
      fail(Object.assign(new Error('讯飞语音识别超时'), { code: 'XFYUN_TIMEOUT' }));
    }, 25000);

    ws.on('open', async () => {
      try {
        let offset = 0;
        let first = true;
        let sentLast = false;
        while (offset < pcmBuffer.length) {
          const end = Math.min(offset + frameSize, pcmBuffer.length);
          const chunk = pcmBuffer.subarray(offset, end);
          const isLast = end >= pcmBuffer.length;
          const status = first ? 0 : (isLast ? 2 : 1);
          const frame = {
            data: {
              status,
              format: 'audio/L16;rate=16000',
              encoding: 'raw',
              audio: chunk.toString('base64')
            }
          };
          if (first) {
            frame.common = { app_id: appId };
            frame.business = {
              language: 'zh_cn',
              domain: 'iat',
              accent: 'mandarin',
              eos: 2000,
              ptt: 1
            };
            first = false;
          }
          if (ws.readyState !== WebSocket.OPEN) break;
          ws.send(JSON.stringify(frame));
          if (status === 2) sentLast = true;
          offset = end;
          if (!isLast) await new Promise((r) => setTimeout(r, intervalMs));
        }
        if (!sentLast && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({
            data: {
              status: 2,
              format: 'audio/L16;rate=16000',
              encoding: 'raw',
              audio: ''
            }
          }));
        }
      } catch (err) {
        clearTimeout(timer);
        fail(err);
      }
    });

    ws.on('message', (raw) => {
      let msg;
      try {
        msg = JSON.parse(String(raw));
      } catch {
        return;
      }
      if (msg.code !== 0) {
        clearTimeout(timer);
        const err = new Error(msg.message || `讯飞错误码 ${msg.code}`);
        err.code = 'XFYUN_API_ERROR';
        err.detail = msg;
        fail(err);
        return;
      }
      if (msg.sid) sid = msg.sid;
      const piece = extractText(msg.data?.result);
      if (piece) text += piece;
      if (msg.data?.status === 2) {
        clearTimeout(timer);
        done({ text: text.trim(), sid, provider: 'xfyun_iat' });
      }
    });

    ws.on('error', (err) => {
      clearTimeout(timer);
      fail(Object.assign(err, { code: err.code || 'XFYUN_WS_ERROR' }));
    });

    ws.on('close', () => {
      clearTimeout(timer);
      if (!settled) {
        if (text.trim()) done({ text: text.trim(), sid, provider: 'xfyun_iat' });
        else fail(Object.assign(new Error('讯飞连接已关闭且无结果'), { code: 'XFYUN_CLOSED' }));
      }
    });
  });
}

module.exports = {
  isConfigured,
  config,
  recognizePcm,
  buildAuthUrl
};
