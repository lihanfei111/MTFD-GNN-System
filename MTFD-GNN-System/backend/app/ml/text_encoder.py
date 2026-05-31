"""
新评论文本 → BERT 语义向量编码器（L2 离线阶段用）

背景：
原始数据集的评论文本语义向量是预计算好的 yelp_review_bert.npy（bert-base，768维），
喂给 UserContrastModel（用户子图）。新进评论没有预计算行，必须**现场**把文本编码成
同维度向量，才能把这条新评论的语义并进它作者的用户嵌入里。

实现策略（按优先级自动降级，保证离线流程在任何环境都能跑完）：
  方式A：transformers 的 bert-base-uncased，mean-pooling → 768 维（与原始管线同源，最忠实）。
  方式B：sentence-transformers（若已装）→ 再线性/截断/补齐到目标维度。
  方式C：哈希词袋 → 目标维度的确定性伪嵌入（无任何模型依赖的兜底，保证维度对齐、流程不中断）。

只有方式A 与原始 BERT 同分布、效果最好；B/C 是退化兜底，会在日志里明确告知。
真正端到端、与训练同源的实时文本编码属于"未来方向"，原因见方案说明（分类器维度固定、
需重训）。这里做的是离线、与用户子图对接的近似集成。
"""
import hashlib
import numpy as np

_MODE = None        # 'bert' | 'sbert' | 'hash'
_bert_tok = None
_bert_model = None
_sbert = None


def _try_init(target_dim):
    """惰性初始化编码后端，只在第一次需要时尝试加载，结果缓存。"""
    global _MODE, _bert_tok, _bert_model, _sbert
    if _MODE is not None:
        return

    # 方式A：transformers bert-base-uncased（768 维，与原始 review_bert 同源）
    if target_dim == 768:
        try:
            import torch  # noqa: F401
            from transformers import AutoTokenizer, AutoModel
            _bert_tok = AutoTokenizer.from_pretrained('bert-base-uncased')
            _bert_model = AutoModel.from_pretrained('bert-base-uncased')
            _bert_model.eval()
            _MODE = 'bert'
            print('[文本编码] 使用 transformers bert-base-uncased (768维, 与原始管线同源)')
            return
        except Exception as e:
            print(f'[文本编码] bert-base 不可用({type(e).__name__})，尝试 sentence-transformers')

    # 方式B：sentence-transformers（任意目标维，靠投影/裁剪对齐）
    try:
        from sentence_transformers import SentenceTransformer
        _sbert = SentenceTransformer('all-MiniLM-L6-v2')
        _MODE = 'sbert'
        print('[文本编码] 使用 sentence-transformers all-MiniLM-L6-v2 (降级近似)')
        return
    except Exception as e:
        print(f'[文本编码] sentence-transformers 不可用({type(e).__name__})，回退哈希词袋兜底')

    # 方式C：哈希词袋兜底（无依赖，保证维度对齐、流程不中断）
    _MODE = 'hash'
    print('[文本编码] 使用哈希词袋伪嵌入兜底（仅保证维度对齐，语义近似很弱，建议安装 transformers）')


def _hash_embed(texts, dim):
    """确定性哈希词袋：把词散列到 dim 维并做 L2 归一化。无模型依赖。"""
    out = np.zeros((len(texts), dim), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in (t or '').lower().split():
            h = int(hashlib.md5(w.encode('utf-8')).hexdigest(), 16)
            out[i, h % dim] += 1.0
        nrm = np.linalg.norm(out[i])
        if nrm > 0:
            out[i] /= nrm
    return out


def _fit_dim(mat, dim):
    """把任意维度的嵌入矩阵对齐到 dim：多了截断，少了补零。"""
    if mat.shape[1] == dim:
        return mat
    if mat.shape[1] > dim:
        return mat[:, :dim]
    pad = np.zeros((mat.shape[0], dim - mat.shape[1]), dtype=mat.dtype)
    return np.concatenate([mat, pad], axis=1)


def encode_bert(texts, dim=768):
    """
    把一批评论文本编码成 [len(texts), dim] 的 numpy float32 矩阵。

    与原始 review_bert 一致：调用方在拼进模型前仍需做 F.normalize(dim=1)（保持口径一致）。
    """
    if not texts:
        return np.zeros((0, dim), dtype=np.float32)
    _try_init(dim)

    if _MODE == 'bert':
        import torch
        embs = []
        with torch.no_grad():
            for start in range(0, len(texts), 32):
                chunk = [t or '' for t in texts[start:start + 32]]
                enc = _bert_tok(chunk, padding=True, truncation=True,
                                max_length=128, return_tensors='pt')
                out = _bert_model(**enc).last_hidden_state      # [B, L, 768]
                mask = enc['attention_mask'].unsqueeze(-1).float()
                summed = (out * mask).sum(1)
                cnt = mask.sum(1).clamp(min=1e-9)
                embs.append((summed / cnt).cpu().numpy())       # mean-pooling
        return _fit_dim(np.concatenate(embs, axis=0).astype(np.float32), dim)

    if _MODE == 'sbert':
        mat = np.asarray(_sbert.encode([t or '' for t in texts]), dtype=np.float32)
        return _fit_dim(mat, dim)

    # _MODE == 'hash'
    return _hash_embed(texts, dim)
