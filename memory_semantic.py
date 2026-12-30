"""Optional offline similarity search for ungrouped review excerpts."""
import base64
from functools import cache
import hashlib
from pathlib import Path
import re
from threading import Lock


_load_lock = Lock()
_BATCH_SIZE = 16


def preload_before_stdio():
    from importlib.util import find_spec
    if find_spec("onnxruntime") and find_spec("tokenizers"):
        from importlib import import_module
        for module in ("numpy", "onnxruntime", "tokenizers"):
            import_module(module)


@cache
def _load_minilm():
    try:
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
    except ImportError as exc:
        raise ValueError("Install the optional local semantic preview dependencies") from exc

    def asset(name, expected):
        data = (Path.home() / ".cache/infertrim/minilm" / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"Unexpected MiniLM asset: {name}")
        return data

    tokenizer = Tokenizer.from_buffer(asset(
        "tokenizer.json", "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"))
    tokenizer.enable_padding()
    tokenizer.enable_truncation(max_length=256)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(asset(
        "model_quint8_avx2.onnx", "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
        options, providers=["CPUExecutionProvider"])
    return np, tokenizer, session


def embeddings(texts):
    # Concurrent cache misses could otherwise initialize multiple sessions.
    with _load_lock:
        np, tokenizer, session = _load_minilm()
    vectors = []
    for start in range(0, len(texts), _BATCH_SIZE):
        batch = tokenizer.encode_batch(texts[start:start+_BATCH_SIZE])
        ids = np.array([entry.ids for entry in batch], dtype=np.int64)
        mask = np.array([entry.attention_mask for entry in batch], dtype=np.int64)
        hidden = session.run(None, dict(input_ids=ids, attention_mask=mask,
                                        token_type_ids=np.zeros_like(ids)))[0]
        pooled = (hidden * mask[:, :, None].astype(np.float32)).sum(axis=1)
        vectors.append(pooled / np.linalg.norm(pooled, axis=1, keepdims=True))
    return np.concatenate(vectors)


class LessonRanker:
    """One project server owns one snapshot of query-independent MiniLM batches."""

    def __init__(self):
        self._lock = Lock()
        self._snapshot = None

    def shortlist(self, task, pool, digest, *, min_score=None):
        # Quantized MiniLM vectors depend on batch neighbors. Preserve the
        # original [task, *pool] grouping even when the query changes.
        split = _BATCH_SIZE - 1
        try:
            with self._lock:
                if self._snapshot is not None and self._snapshot[0] != digest:
                    self._snapshot = None
                if not pool:
                    return [], "empty"
                if len(pool) > split and self._snapshot is None:
                    self._snapshot = (digest, embeddings(pool[split:]))
                snapshot = self._snapshot
            matrix = embeddings([task, *pool[:split]])
            if snapshot is not None:
                import numpy as np
                matrix = np.concatenate((matrix, snapshot[1]))
        except (ImportError, OSError, ValueError):
            return [], "unavailable"
        scores = matrix[1:] @ matrix[0]
        return [pool[i] for i in scores.argsort()[::-1][:3]
                if min_score is None or scores[i] >= min_score], "minilm"


def encode_cases(texts):
    return [base64.b64encode(row.astype("<f4").tobytes()).decode("ascii") for row in embeddings(texts)]


def scores(task, vectors):
    query = embeddings([task])[0]
    import numpy as np
    matrix = np.stack([np.frombuffer(base64.b64decode(v, validate=True), dtype="<f4") for v in vectors])
    return (matrix @ query).tolist()


def pairs(refs, offset, limit):
    texts = []
    for ref in refs:
        text = "\n".join(ref.get(k, "") for k in ("title", "finding", "check", "expected", "correction"))
        texts.append(re.sub(r"\b[0-9a-f]{7,64}\b", "", text, flags=re.I))
    matches, nearest = [], []
    if len(refs) > 1:
        vectors = embeddings(texts)
        for start in range(0, len(refs), 128):
            scores = vectors[start:start+128] @ vectors.T
            for i, row in enumerate(scores, start):
                row[i] = -1
                j = int(row.argmax())
                if j < i and nearest[j] == i and row[j] >= 0.8:
                    matches.append((float(row[j]), j, i))
                nearest.append(j)
    matches.sort(reverse=True)
    items = [dict(basis="semantic", similarity=round(score, 4), requires_review=True,
                  offsets=[refs[i]["offset"], refs[j]["offset"]], first=refs[i], second=refs[j])
             for score, i, j in matches[offset:offset+limit]]
    return dict(total=len(matches), compared=len(refs), items=items,
                next_offset=offset+limit if offset+limit < len(matches) else None)
