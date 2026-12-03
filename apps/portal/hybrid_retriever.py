"""Hybrid semantic + domain BM25 retrieval engine for CareMemory.

Features:
- Dual-mode dense semantic embeddings:
  1) Local Chinese ONNX model (BAAI/bge-small-zh-v1.5, reuses onnxruntime/tokenizers)
  2) OpenAI-compatible /v1/embeddings HTTP API
  3) Graceful fallback to domain-expanded BM25 when neither is available
- SQLite persistent vector cache (`v0_memory_embeddings`) keyed by (model_id, text_sha256)
- Caregiving-domain synonym expansion & Okapi BM25 scoring with stopword suppression
- Cross-source weighted RRF + tiered slot quota reranking (prevents truncation starvation)
"""
from __future__ import annotations

import array
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import threading
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import paths

SHANGHAI = timezone(timedelta(hours=8))

EMBEDDING_CACHE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS v0_memory_embeddings (
  model_id TEXT NOT NULL,
  text_sha256 TEXT NOT NULL,
  dim INTEGER NOT NULL,
  vector_blob BLOB NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (model_id, text_sha256)
);
'''

_TOKEN_RE = re.compile(r'[\w\u4e00-\u9fff]+', re.UNICODE)

# High-frequency generic tokens that dilute caregiving BM25 precision
_STOP_TOKENS = frozenset({
    '的', '了', '和', '是', '在', '有', '与', '及', '或', '也', '都', '就', '很', '比较',
    '一下', '一些', '今天', '最近', '情况', '怎么样', '如何', '什么', '哪些', '请问',
    '帮忙', '看看', '查一下', '告诉我', '记录', '观察', '护工', '老人', '长者', '居民',
    '奶奶', '爷爷', '阿姨', '叔叔', '她', '他', '王奶奶', '王秀兰',
})

# Caregiving-domain synonym clusters (bi-directional expansion)
CARE_SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ('胃口', '食欲', '进食', '吃饭', '吃得', '饭量', '食量', '主食', '三餐', '早饭', '早餐', '午饭', '午餐', '晚饭', '晚餐', '吞咽', '吃下', '剩饭'),
    ('喝水', '饮水', '水分', '温水', '茶水', '茉莉花茶', '毫升', 'ml', '补水'),
    ('睡眠', '睡觉', '入睡', '夜醒', '起夜', '失眠', '醒了', '熬夜', '午休', '午睡', '困倦', '嗜睡', '浅睡'),
    ('活动', '散步', '走路', '步行', '出房', '外出', '下楼', '锻炼', '运动', '起身', '久动'),
    ('腿酸', '乏力', '累', '疲倦', '疲劳', '无力', '脚痛', '膝盖', '关节', '站不稳', '扶', '搀扶', '助行器', '轮椅', '步态', '行动'),
    ('情绪', '心情', '精神', '兴致', '愉快', '开心', '高兴', '笑容', '平稳', '低落', '烦躁', '焦虑', '闷闷不乐', '委屈', '想家', '主动', '愿意', '配合'),
    ('社交', '聊天', '交流', '说话', '互动', '病友', '老姐妹', '女儿', '家属', '视频', '通话', '探望', '来访', '打电话'),
    ('偏好', '喜欢', '爱好', '习惯', '爱喝', '爱吃', '爱看', '爱听', '常态', '平时', '日常', '忌口'),
    ('园艺', '薄荷', '茉莉', '浇水', '种花', '植物', '阳台的', '绿植', '花盆', '共护'),
    ('粤剧', '粤曲', '戏曲', '听歌', '音乐', '收音机', '手工', '折纸', '下棋'),
    ('手部', '手指', '节奏', '手愈', '节拍', '敲击', '训练', '复健', '康复'),
    ('血压', '心率', '体温', '血糖', '体征', '头晕', '咳嗽', '发烧', '疼痛', '不适', '跌倒', '翻身', '压疮', '皮肤'),
    ('交班', '待办', '跟进', '提醒', '注意', '复查', '巡视', '观察重点', '下一班'),
)

# Facet -> domain keywords for boosting aligned evidence dimensions
FACET_KEYWORDS: dict[str, tuple[str, ...]] = {
    'eating': ('胃口', '食欲', '进食', '吃饭', '午饭', '晚饭', '早饭', '主食', '喝水', '饮水', '食量'),
    'sleep': ('睡', '夜醒', '起夜', '失眠', '午休', '困倦', '入睡'),
    'activity': ('活动', '散步', '走', '出房', '腿酸', '累', '助行器', '轮椅', '步态', '行动'),
    'mood_social': ('情绪', '心情', '精神', '低落', '愉快', '聊天', '社交', '女儿', '家属', '通话'),
    'preference': ('偏好', '喜欢', '爱好', '习惯', '常态', '平时', '薄荷', '粤曲', '茉莉', '档案'),
    'handoff': ('交班', '待办', '跟进', '提醒', '注意', '任务', '下一班'),
}


def _now_iso() -> str:
    return datetime.now(SHANGHAI).isoformat(timespec='seconds')


def _text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return float(sum(x * y for x, y in zip(a, b)))


def _pack_vector(vec: list[float]) -> bytes:
    arr = array.array('f', vec)
    return arr.tobytes()


def _unpack_vector(blob: bytes) -> list[float]:
    arr = array.array('f')
    arr.frombytes(blob)
    return list(arr)


def tokenize_zh_en(text: str) -> list[str]:
    """Tokenize Chinese/English text into word tokens + Chinese bigrams with stopword filtering."""
    raw = str(text or '').lower()
    chunks = _TOKEN_RE.findall(raw)
    tokens: list[str] = []
    for chunk in chunks:
        if chunk.isascii():
            if len(chunk) >= 2 and chunk not in _STOP_TOKENS:
                tokens.append(chunk)
            continue
        # Chinese / mixed chunk: add known domain phrases + overlapping 2-grams
        if len(chunk) <= 4 and chunk not in _STOP_TOKENS:
            tokens.append(chunk)
        for i in range(len(chunk) - 1):
            bg = chunk[i : i + 2]
            if bg not in _STOP_TOKENS:
                tokens.append(bg)
        if len(chunk) == 1 and chunk not in _STOP_TOKENS:
            tokens.append(chunk)
    return tokens


def expand_care_terms(query: str, extra_terms: list[str] | None = None) -> list[str]:
    """Expand caregiving synonyms triggered by the query text."""
    q = str(query or '')
    expanded: list[str] = []
    seen: set[str] = set()

    def add(term: str) -> None:
        t = str(term or '').strip()
        if t and t not in seen and t not in _STOP_TOKENS:
            seen.add(t)
            expanded.append(t)

    for term in extra_terms or []:
        add(term)

    for group in CARE_SYNONYM_GROUPS:
        if any(word in q for word in group):
            for word in group:
                if word not in q:
                    add(word)
    return expanded[:24]


def detect_query_facets(query: str) -> set[str]:
    q = str(query or '')
    facets = {name for name, kws in FACET_KEYWORDS.items() if any(k in q for k in kws)}
    return facets


class CareBM25Index:
    """Okapi BM25 scorer tuned for Chinese caregiving notes with synonym expansion."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._docs: list[tuple[str, Counter[str], int]] = []
        self._df: Counter[str] = Counter()
        self._avgdl: float = 1.0

    def fit(self, doc_texts: dict[str, str]) -> 'CareBM25Index':
        self._docs = []
        self._df = Counter()
        total_len = 0
        for doc_id, text in doc_texts.items():
            toks = tokenize_zh_en(text)
            tf = Counter(toks)
            dl = len(toks)
            total_len += dl
            self._docs.append((doc_id, tf, dl))
            for tok in tf:
                self._df[tok] += 1
        self._avgdl = (total_len / len(self._docs)) if self._docs else 1.0
        return self

    def score_all(self, query: str, expanded_terms: list[str] | None = None) -> dict[str, float]:
        if not self._docs:
            return {}
        n_docs = len(self._docs)
        primary_tokens = set(tokenize_zh_en(query))
        exp_tokens: set[str] = set()
        for term in expanded_terms or []:
            exp_tokens.update(tokenize_zh_en(term))
        exp_tokens -= primary_tokens

        # Exact phrase bonuses for multi-char domain synonyms present in query/expanded terms
        scores: dict[str, float] = {}
        for doc_id, tf, dl in self._docs:
            s = 0.0
            for tok in primary_tokens:
                freq = tf.get(tok, 0)
                if freq <= 0:
                    continue
                df = self._df.get(tok, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / max(self._avgdl, 1.0)))
                s += idf * (freq * (self.k1 + 1.0)) / denom
            for tok in exp_tokens:
                freq = tf.get(tok, 0)
                if freq <= 0:
                    continue
                df = self._df.get(tok, 0)
                idf = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))
                denom = freq + self.k1 * (1.0 - self.b + self.b * (dl / max(self._avgdl, 1.0)))
                s += 0.48 * idf * (freq * (self.k1 + 1.0)) / denom
            scores[doc_id] = round(s, 6)
        return scores


# ---------------------------------------------------------------------------
# Dual-Mode Dense Semantic Embedder (Local ONNX + OpenAI-Compatible API)
# ---------------------------------------------------------------------------

_ONNX_WORKER_CODE = r'''
import json, sys, numpy as np, onnxruntime as ort
from tokenizers import Tokenizer

model_path, tok_path, max_len = sys.argv[1], sys.argv[2], int(sys.argv[3])
tokenizer = Tokenizer.from_file(tok_path)
tokenizer.enable_truncation(max_length=max_len)
tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
sess = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
input_names = {i.name for i in sess.get_inputs()}

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    texts = req.get("texts") or []
    if not texts:
        sys.stdout.write(json.dumps({"vectors": []}) + "\n")
        sys.stdout.flush()
        continue
    encs = tokenizer.encode_batch(texts)
    input_ids = np.array([e.ids for e in encs], dtype=np.int64)
    attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
    feeds = {"input_ids": input_ids, "attention_mask": attention_mask}
    if "token_type_ids" in input_names:
        feeds["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)
    outputs = sess.run(None, feeds)
    # BGE uses CLS pooling (index 0) + L2 normalization
    hidden = outputs[0]
    cls_vecs = hidden[:, 0, :] if hidden.ndim == 3 else hidden
    norms = np.linalg.norm(cls_vecs, axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    normed = (cls_vecs / norms).astype(np.float32)
    sys.stdout.write(json.dumps({"vectors": normed.tolist()}) + "\n")
    sys.stdout.flush()
'''


class _LocalOnnxBackend:
    """In-process OR persistent-subprocess ONNX encoder for BAAI/bge-small-zh-v1.5."""

    def __init__(self, model_path: Path, tokenizer_path: Path, *, max_length: int = 512, worker_python: Path | None = None) -> None:
        self.model_path = model_path
        self.tokenizer_path = tokenizer_path
        self.max_length = max_length
        self.worker_python = worker_python
        self._lock = threading.Lock()
        self._inproc: tuple[Any, Any, set[str], Any] | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._mode: str | None = None

    def _init_inproc(self) -> bool:
        try:
            import numpy as np  # type: ignore
            import onnxruntime as ort  # type: ignore
            from tokenizers import Tokenizer  # type: ignore

            tok = Tokenizer.from_file(str(self.tokenizer_path))
            tok.enable_truncation(max_length=self.max_length)
            tok.enable_padding(pad_id=0, pad_token='[PAD]')
            sess = ort.InferenceSession(str(self.model_path), providers=['CPUExecutionProvider'])
            names = {i.name for i in sess.get_inputs()}
            self._inproc = (sess, tok, names, np)
            self._mode = 'inproc'
            return True
        except Exception:
            return False

    def _ensure_worker(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        py = str(self.worker_python or sys.executable)
        self._proc = subprocess.Popen(
            [py, '-c', _ONNX_WORKER_CODE, str(self.model_path), str(self.tokenizer_path), str(self.max_length)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
        )
        self._mode = 'worker'
        return self._proc

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        with self._lock:
            if self._mode is None:
                if not self._init_inproc():
                    self._mode = 'worker'
            if self._mode == 'inproc' and self._inproc is not None:
                sess, tok, names, np = self._inproc
                encs = tok.encode_batch(texts)
                input_ids = np.array([e.ids for e in encs], dtype=np.int64)
                attention_mask = np.array([e.attention_mask for e in encs], dtype=np.int64)
                feeds = {'input_ids': input_ids, 'attention_mask': attention_mask}
                if 'token_type_ids' in names:
                    feeds['token_type_ids'] = np.zeros_like(input_ids, dtype=np.int64)
                hidden = sess.run(None, feeds)[0]
                cls_vecs = hidden[:, 0, :] if hidden.ndim == 3 else hidden
                norms = np.linalg.norm(cls_vecs, axis=1, keepdims=True)
                norms = np.where(norms > 1e-12, norms, 1.0)
                return (cls_vecs / norms).astype(np.float32).tolist()
            proc = self._ensure_worker()
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(json.dumps({'texts': texts}, ensure_ascii=False) + '\n')
            proc.stdin.flush()
            resp_line = proc.stdout.readline()
            if not resp_line:
                self.close()
                raise RuntimeError('local ONNX embedding worker exited unexpectedly')
            data = json.loads(resp_line)
            return data.get('vectors') or []

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                pass
            self._proc = None


class DenseEmbedder:
    """Dual-mode Chinese semantic embedder: local ONNX (default) + OpenAI-compatible API."""

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        *,
        custom_embed_fn: Callable[[list[str]], list[list[float]]] | None = None,
        custom_model_id: str | None = None,
    ) -> None:
        self.config = config if config is not None else self._load_default_config()
        self._custom_embed_fn = custom_embed_fn
        self._custom_model_id = custom_model_id
        self._onnx_backend: _LocalOnnxBackend | None = None
        self._opener = build_opener(ProxyHandler({}))
        self.provider: str = 'none'
        self.model_id: str = ''
        self.query_instruction: str = str(self.config.get('query_instruction') or '')
        self._resolve_provider()

    @staticmethod
    def _load_default_config() -> dict[str, Any]:
        cfg_path = paths.CONFIG_DIR / 'embedding-model.json'
        if cfg_path.is_file():
            return paths.read_json(cfg_path)
        return {'provider': 'auto'}

    @staticmethod
    def _find_worker_python() -> Path | None:
        mm_path = paths.CONFIG_DIR / 'multimodal.json'
        if mm_path.is_file():
            mm = paths.read_json(mm_path)
            wp = mm.get('worker_python')
            if wp:
                cand = paths.workspace_path(wp)
                if cand.is_file():
                    return cand
        return None

    def _resolve_provider(self) -> None:
        paths.load_root_env()
        if self._custom_embed_fn is not None:
            self.provider = 'custom'
            self.model_id = self._custom_model_id or 'custom-dense-embedder'
            return

        pref = str(os.environ.get('CAREBRIDGE_EMBEDDING_PROVIDER') or self.config.get('provider') or 'auto').strip().lower()
        if pref in {'none', 'off', 'disabled', 'bm25'}:
            self.provider = 'none'
            self.model_id = ''
            return

        # 1. Try local ONNX model (priority in 'auto' or 'local_onnx')
        if pref in {'auto', 'local', 'local_onnx'}:
            raw_dir = str(os.environ.get('CAREBRIDGE_EMBEDDING_LOCAL_DIR') or self.config.get('local_model_dir') or 'data/runtime/models/bge-small-zh-v1.5')
            try:
                model_dir = Path(raw_dir) if Path(raw_dir).is_absolute() else paths.workspace_path(raw_dir)
            except ValueError:
                model_dir = Path(raw_dir)
            onnx_file = model_dir / str(self.config.get('local_onnx_filename') or 'model.onnx')
            tok_file = model_dir / str(self.config.get('local_tokenizer_filename') or 'tokenizer.json')
            if onnx_file.is_file() and tok_file.is_file() and onnx_file.stat().st_size > 1024:
                self._onnx_backend = _LocalOnnxBackend(
                    onnx_file,
                    tok_file,
                    max_length=int(self.config.get('max_length') or 512),
                    worker_python=self._find_worker_python(),
                )
                self.provider = 'local_onnx'
                self.model_id = f"local:{self.config.get('local_model_id') or 'BAAI/bge-small-zh-v1.5'}"
                return

        # 2. Try OpenAI-compatible /v1/embeddings API
        if pref in {'auto', 'api', 'openai'}:
            key_env = str(self.config.get('api_key_environment') or 'CAREBRIDGE_EMBEDDING_API_KEY')
            api_key = os.environ.get(key_env, '').strip()
            api_base = str(os.environ.get('CAREBRIDGE_EMBEDDING_BASE_URL') or self.config.get('api_base_url') or '').strip().rstrip('/')
            api_model = str(os.environ.get('CAREBRIDGE_EMBEDDING_MODEL') or self.config.get('api_model') or 'BAAI/bge-m3').strip()
            if api_key and api_base:
                self.provider = 'api'
                self.model_id = f'api:{api_model}'
                self._api_key = api_key
                self._api_base = api_base
                self._api_model = api_model
                self._api_timeout = int(self.config.get('timeout_seconds') or 15)
                return

        self.provider = 'none'
        self.model_id = ''

    @property
    def available(self) -> bool:
        return self.provider != 'none'

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts or not self.available:
            return []
        cleaned = [str(t or '').strip()[:1500] or '空' for t in texts]
        return self._encode_batch(cleaned)

    def embed_query(self, query: str) -> list[float] | None:
        if not self.available:
            return None
        q = str(query or '').strip()[:1000]
        if not q:
            return None
        if self.provider == 'local_onnx' and self.query_instruction and 'bge' in self.model_id.lower():
            q = f'{self.query_instruction}{q}'
        vecs = self._encode_batch([q])
        return vecs[0] if vecs else None

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        if self._custom_embed_fn is not None:
            return [_l2_normalize([float(x) for x in v]) for v in self._custom_embed_fn(texts)]
        if self.provider == 'local_onnx' and self._onnx_backend is not None:
            return [_l2_normalize([float(x) for x in v]) for v in self._onnx_backend.encode(texts)]
        if self.provider == 'api':
            url = self._api_base if self._api_base.endswith('/embeddings') else f'{self._api_base}/embeddings'
            body = json.dumps({'model': self._api_model, 'input': texts}, ensure_ascii=False).encode('utf-8')
            req = Request(
                url,
                data=body,
                headers={
                    'Content-Type': 'application/json',
                    'Authorization': f'Bearer {self._api_key}',
                },
                method='POST',
            )
            with self._opener.open(req, timeout=self._api_timeout) as resp:
                payload = json.loads(resp.read().decode('utf-8'))
            items = sorted(payload.get('data') or [], key=lambda x: int(x.get('index', 0)))
            return [_l2_normalize([float(x) for x in item['embedding']]) for item in items]
        return []

    def close(self) -> None:
        if self._onnx_backend is not None:
            self._onnx_backend.close()


class SQLiteEmbeddingCache:
    """Persistent vector cache in carememory.sqlite (`v0_memory_embeddings`)."""

    @staticmethod
    def ensure_schema(store) -> None:
        store.conn.executescript(EMBEDDING_CACHE_SCHEMA)
        store.commit()

    @staticmethod
    def get_or_compute(
        store,
        embedder: DenseEmbedder,
        doc_texts: dict[str, str],
    ) -> dict[str, list[float]]:
        """Return {doc_id: normalized_vector}, computing & caching only unseen text hashes."""
        if not doc_texts or not embedder.available:
            return {}
        SQLiteEmbeddingCache.ensure_schema(store)
        model_id = embedder.model_id
        hash_by_doc = {doc_id: _text_sha256(text) for doc_id, text in doc_texts.items()}
        unique_hashes = list(dict.fromkeys(hash_by_doc.values()))

        cached: dict[str, list[float]] = {}
        # Query in chunks to stay well under SQLite parameter limits
        for start in range(0, len(unique_hashes), 200):
            chunk = unique_hashes[start : start + 200]
            placeholders = ','.join('?' for _ in chunk)
            rows = store.execute(
                f'SELECT text_sha256, vector_blob FROM v0_memory_embeddings WHERE model_id = ? AND text_sha256 IN ({placeholders})',
                (model_id, *chunk),
            ).fetchall()
            for r in rows:
                cached[r['text_sha256']] = _unpack_vector(r['vector_blob'])

        missing_pairs: list[tuple[str, str]] = []
        seen_missing: set[str] = set()
        for doc_id, text in doc_texts.items():
            h = hash_by_doc[doc_id]
            if h not in cached and h not in seen_missing:
                seen_missing.add(h)
                missing_pairs.append((h, text))

        if missing_pairs:
            try:
                computed = embedder.embed_documents([t for _, t in missing_pairs])
                stamp = _now_iso()
                for (h, _), vec in zip(missing_pairs, computed):
                    if not vec:
                        continue
                    cached[h] = vec
                    store.execute(
                        '''INSERT OR REPLACE INTO v0_memory_embeddings (model_id, text_sha256, dim, vector_blob, updated_at)
                           VALUES (?, ?, ?, ?, ?)''',
                        (model_id, h, len(vec), _pack_vector(vec), stamp),
                    )
                store.commit()
            except (HTTPError, URLError, OSError, RuntimeError, ValueError):
                # Graceful degradation if external API / worker fails transiently
                pass

        return {doc_id: cached[h] for doc_id, h in hash_by_doc.items() if h in cached}


# ---------------------------------------------------------------------------
# Cross-Source Hybrid Scoring & Tiered Quota Reranker
# ---------------------------------------------------------------------------

def _evidence_slot_bucket(item: dict[str, Any]) -> str:
    kind = str(item.get('kind') or '')
    eid = str(item.get('evidence_id') or '')
    if eid.startswith('profile:') or kind == 'fact':
        return 'long_term'
    if kind in {'trend', 'daily_state'}:
        return 'summary_trend'
    if kind == 'follow_up':
        return 'follow_up'
    return 'episodic'


def _evidence_text_for_ranking(item: dict[str, Any]) -> str:
    parts = [
        str(item.get('occurred_at') or '')[:10],
        str(item.get('category') or ''),
        str(item.get('predicate') or ''),
        str(item.get('value') or ''),
        str(item.get('content') or ''),
        str(item.get('source_excerpt') or ''),
    ]
    return ' | '.join(p.strip() for p in parts if p and p.strip())


def _recency_bonus(occurred_at: str | None, anchor_day: str) -> float:
    when = str(occurred_at or '')[:10]
    if len(when) != 10:
        return 0.0
    try:
        delta = (date.fromisoformat(anchor_day) - date.fromisoformat(when)).days
    except ValueError:
        return 0.0
    if delta < 0:
        return 0.0
    # Smooth exponential decay: recent records get up to +0.008 tie-breaking nudge
    return round(0.008 * math.exp(-delta / 14.0), 6)


def rerank_and_select_evidence(
    candidates: list[dict[str, Any]],
    *,
    store,
    embedder: DenseEmbedder,
    standalone_query: str,
    expanded_terms: list[str],
    anchor_day: str,
    explicit_day: str | None = None,
    focus_facets: list[str] | None = None,
    top_k: int = 14,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run hybrid Dense + BM25 RRF fusion and tiered quota selection across all CareMemory sources."""
    if not candidates:
        return [], {'mode': 'empty', 'dense_used': False, 'top_episodic_score': 0.0, 'candidate_count': 0}

    # Deduplicate by evidence_id while preserving order
    unique: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in candidates:
        eid = str(item.get('evidence_id') or '')
        if eid and eid not in seen_ids:
            seen_ids.add(eid)
            unique.append(dict(item))

    doc_texts = {item['evidence_id']: _evidence_text_for_ranking(item) for item in unique}
    bm25 = CareBM25Index().fit(doc_texts)
    bm25_scores = bm25.score_all(standalone_query, expanded_terms=expanded_terms)
    bm25_ranked = sorted(
        ((eid, sc) for eid, sc in bm25_scores.items() if sc > 0),
        key=lambda x: (-x[1], x[0]),
    )
    bm25_rank = {eid: idx for idx, (eid, _) in enumerate(bm25_ranked, 1)}

    dense_scores: dict[str, float] = {}
    dense_rank: dict[str, int] = {}
    dense_used = False
    if embedder.available:
        try:
            q_vec = embedder.embed_query(standalone_query)
            if q_vec:
                doc_vecs = SQLiteEmbeddingCache.get_or_compute(store, embedder, doc_texts)
                if doc_vecs:
                    dense_used = True
                    for eid, dvec in doc_vecs.items():
                        dense_scores[eid] = round(_cosine(q_vec, dvec), 4)
                    dense_ranked = sorted(dense_scores.items(), key=lambda x: (-x[1], x[0]))
                    dense_rank = {eid: idx for idx, (eid, _) in enumerate(dense_ranked, 1)}
        except (HTTPError, URLError, OSError, RuntimeError, ValueError):
            dense_used = False

    facets = set(focus_facets or [])
    w_dense = 1.25 if dense_used else 0.0
    w_bm25 = 1.0
    rrf_k = 40

    scored_items: list[tuple[float, str, dict[str, Any]]] = []
    for item in unique:
        eid = item['evidence_id']
        b_rank = bm25_rank.get(eid)
        d_rank = dense_rank.get(eid)
        b_score = bm25_scores.get(eid, 0.0)
        d_score = dense_scores.get(eid, 0.0)

        rrf_score = 0.0
        if b_rank is not None:
            rrf_score += w_bm25 / (rrf_k + b_rank)
        if d_rank is not None:
            rrf_score += w_dense / (rrf_k + d_rank)
            # Extra semantic similarity lift when cosine similarity is genuinely high
            if d_score >= 0.55:
                rrf_score += 0.015 * (d_score - 0.50)

        # Direct BM25 magnitude nudge so clearly matching terms outrank zero-match items
        if b_score > 0:
            rrf_score += min(0.02, b_score * 0.0025)

        when = str(item.get('occurred_at') or '')[:10]
        exact_date_bonus = 0.045 if (explicit_day and when == explicit_day) else 0.0
        recency = _recency_bonus(item.get('occurred_at'), anchor_day)

        # Trust & facet alignment bonus
        status = str(item.get('status') or 'confirmed')
        trust_bonus = 0.004 if status == 'confirmed' else (0.001 if status == 'active' else 0.0)
        bucket = _evidence_slot_bucket(item)
        facet_bonus = 0.0
        if 'preference_profile' in facets and bucket == 'long_term':
            facet_bonus += 0.012
        if 'trend_change' in facets and bucket == 'summary_trend':
            facet_bonus += 0.010
        if 'followup_handoff' in facets and bucket == 'follow_up':
            facet_bonus += 0.012

        final_score = round(rrf_score + exact_date_bonus + recency + trust_bonus + facet_bonus, 6)
        item['retrieval'] = {
            'bm25_score': round(b_score, 4),
            'dense_score': round(d_score, 4) if dense_used else None,
            'final_score': final_score,
            'bucket': bucket,
            'mode': f'dense({embedder.provider})+bm25' if dense_used else 'bm25+synonyms',
        }
        scored_items.append((final_score, when, item))

    scored_items.sort(key=lambda x: (x[0], x[1], x[2]['evidence_id']), reverse=True)

    # Tiered slot quota selection so high-value profile/facts/trends/follow-ups & episodic evidence coexist
    quotas = {
        'long_term': 3 if 'preference_profile' in facets else 2,
        'summary_trend': 3 if ('trend_change' in facets or 'daily_overview' in facets) else 2,
        'follow_up': 2 if 'followup_handoff' in facets else 1,
        'episodic': 6,
    }
    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    bucket_counts = Counter()

    # Pass 1: fill each bucket's guaranteed quota with top-scoring items of that bucket
    for bucket_name, quota in quotas.items():
        if quota <= 0:
            continue
        for score, _, item in scored_items:
            if bucket_counts[bucket_name] >= quota:
                break
            if item['retrieval']['bucket'] != bucket_name:
                continue
            # Do not force totally irrelevant non-profile items when better items exist
            if bucket_name == 'follow_up' and 'followup_handoff' not in facets and score < 0.015:
                continue
            selected.append(item)
            selected_ids.add(item['evidence_id'])
            bucket_counts[bucket_name] += 1

    # Pass 2: fill remaining budget up to top_k purely by global final_score
    for _, _, item in scored_items:
        if len(selected) >= top_k:
            break
        if item['evidence_id'] in selected_ids:
            continue
        selected.append(item)
        selected_ids.add(item['evidence_id'])

    # Final ordering by descending final_score so composer sees highest-relevance evidence first
    selected.sort(key=lambda x: (x['retrieval']['final_score'], str(x.get('occurred_at') or '')[:10]), reverse=True)

    episodic_hits = [
        x for x in selected
        if x['retrieval']['bucket'] == 'episodic'
        and (x['retrieval']['bm25_score'] > 0.25 or (x['retrieval']['dense_score'] or 0.0) >= 0.48)
    ]
    top_ep_bm25 = max((x['retrieval']['bm25_score'] for x in selected if x['retrieval']['bucket'] == 'episodic'), default=0.0)
    top_ep_dense = max(((x['retrieval']['dense_score'] or 0.0) for x in selected if x['retrieval']['bucket'] == 'episodic'), default=0.0)

    # Check whether the user's primary query tokens actually appeared in episodic hits (detects missing rare entities like "荔枝颂")
    q_primary = set(tokenize_zh_en(standalone_query))
    top_primary_cov = 0.0
    if q_primary:
        for x in selected:
            if x['retrieval']['bucket'] != 'episodic':
                continue
            doc_toks = set(tokenize_zh_en(doc_texts.get(x['evidence_id'], '')))
            cov = len(q_primary & doc_toks) / len(q_primary)
            if cov > top_primary_cov:
                top_primary_cov = cov

    diagnostics = {
        'mode': f'dense({embedder.provider})+bm25' if dense_used else 'bm25+synonyms',
        'provider': embedder.provider if dense_used else 'bm25_expanded',
        'model_id': embedder.model_id if dense_used else 'care-bm25-v1',
        'dense_used': dense_used,
        'candidate_count': len(unique),
        'selected_count': len(selected),
        'relevant_episodic_hits': len(episodic_hits),
        'top_episodic_bm25': round(top_ep_bm25, 4),
        'top_episodic_dense': round(top_ep_dense, 4) if dense_used else None,
        'top_primary_coverage': round(top_primary_cov, 4),
    }
    return selected, diagnostics
