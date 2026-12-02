'use strict';

/**
 * Baidu Image Recognition — Plant API
 * Docs: https://ai.baidu.com/ai-doc/IMAGERECOGNITION/Mk3bcxe9i
 *
 * Env:
 *   BAIDU_API_KEY
 *   BAIDU_SECRET_KEY
 */

const TOKEN_URL = 'https://aip.baidubce.com/oauth/2.0/token';
const PLANT_URL = 'https://aip.baidubce.com/rest/2.0/image-classify/v1/plant';

let cachedToken = null;
let cachedExpireAt = 0;

function assertCredentials() {
  const apiKey = process.env.BAIDU_API_KEY;
  const secretKey = process.env.BAIDU_SECRET_KEY;
  if (!apiKey || !secretKey) {
    const err = new Error('缺少 BAIDU_API_KEY / BAIDU_SECRET_KEY，请在 .env 中配置');
    err.code = 'BAIDU_CREDENTIALS_MISSING';
    throw err;
  }
  return { apiKey, secretKey };
}

async function getAccessToken(force = false) {
  const { apiKey, secretKey } = assertCredentials();
  const now = Date.now();
  if (!force && cachedToken && now < cachedExpireAt - 60_000) {
    return cachedToken;
  }

  const url = new URL(TOKEN_URL);
  url.searchParams.set('grant_type', 'client_credentials');
  url.searchParams.set('client_id', apiKey);
  url.searchParams.set('client_secret', secretKey);

  const res = await fetch(url, { method: 'POST' });
  const data = await res.json();
  if (!res.ok || !data.access_token) {
    const err = new Error(data.error_description || data.error || '获取百度 access_token 失败');
    err.code = 'BAIDU_TOKEN_FAILED';
    err.detail = data;
    throw err;
  }

  cachedToken = data.access_token;
  const expiresIn = Number(data.expires_in || 2592000);
  cachedExpireAt = now + expiresIn * 1000;
  return cachedToken;
}

/**
 * @param {Buffer} imageBuffer
 * @param {{ baikeNum?: number }} [opts]
 */
async function identifyPlant(imageBuffer, opts = {}) {
  if (!imageBuffer || !imageBuffer.length) {
    throw new Error('identifyPlant 需要图片 Buffer');
  }

  // Baidu limit: base64 size <= 4MB; keep a soft check
  const b64 = imageBuffer.toString('base64');
  if (b64.length > 4 * 1024 * 1024) {
    const err = new Error('图片过大（base64 超过 4MB），请压缩后重试');
    err.code = 'BAIDU_IMAGE_TOO_LARGE';
    throw err;
  }

  const token = await getAccessToken();
  const body = new URLSearchParams();
  body.set('image', b64);
  if (opts.baikeNum != null) body.set('baike_num', String(opts.baikeNum));

  const res = await fetch(`${PLANT_URL}?access_token=${encodeURIComponent(token)}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body
  });
  const data = await res.json();

  if (data.error_code) {
    // token expired → retry once
    if (data.error_code === 110 || data.error_code === 111) {
      await getAccessToken(true);
      return identifyPlant(imageBuffer, opts);
    }
    const err = new Error(data.error_msg || `百度植物识别失败 (${data.error_code})`);
    err.code = 'BAIDU_PLANT_FAILED';
    err.detail = data;
    throw err;
  }

  const results = Array.isArray(data.result) ? data.result : [];
  return {
    provider: 'baidu',
    log_id: data.log_id,
    results: results.map((r) => ({
      name: r.name,
      score: typeof r.score === 'number' ? r.score : Number(r.score) || 0,
      baike_info: r.baike_info || null
    }))
  };
}

module.exports = {
  getAccessToken,
  identifyPlant,
  assertCredentials
};
