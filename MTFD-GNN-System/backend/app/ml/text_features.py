"""
轻量级评论文本特征（L1：无需加载任何深度模型，纯字符串统计）

用途：
1. text_fraud_score(text, rating)  → 给单条评论一个 0~1 的"文本可疑度"分，
   供实时推理（realtime_predictor）作为辅助信号；
2. approx_feat_row(text, rating, product_mean, feat_dim) → 为一条新评论重建一个
   近似的"手工行为特征"向量（YelpChi.mat features 风格），供离线 L2 在完全冷启动
   （没有任何邻居可聚合）时作为评论节点的自身特征。

设计原则：
- 不依赖 numpy / torch / 任何模型权重，import 极轻，实时调用零额外开销；
- 所有特征都能从"评论文本 + 评分 + 商品均分"这些实时拿得到的信息算出；
- 这是对 Rayana & Akoglu(KDD'15) 那套 YelpChi 手工特征的**可复现近似**，不是
  官方特征本身——评论级特征(长度/大写比/情感等)可精确复现，用户/商品级行为特征
  只能用上下文近似，这一点在论文里需如实标注。
"""
import re
import math

# —— 简易情感词典（只列高频、判别力强的词，够做"评分-情感一致性"即可）——
_POS_WORDS = {
    'great', 'excellent', 'amazing', 'love', 'loved', 'best', 'perfect', 'wonderful',
    'fantastic', 'awesome', 'good', 'happy', 'recommend', 'recommended', 'nice',
    'outstanding', 'superb', 'satisfied', 'delicious', 'friendly', 'favorite',
}
_NEG_WORDS = {
    'terrible', 'awful', 'worst', 'bad', 'horrible', 'disappointed', 'disappointing',
    'waste', 'poor', 'cheap', 'broke', 'broken', 'damaged', 'rude', 'dirty', 'never',
    'avoid', 'refund', 'garbage', 'scam', 'fake', 'overpriced', 'disgusting',
}
# —— 刷单/模板化常见夸张短语 ——
_HYPE_PHRASES = (
    'highly recommend', 'best ever', 'must buy', 'five stars', '5 stars',
    'will buy again', 'best purchase', 'exceeded expectations', 'no complaints',
)

_WORD_RE = re.compile(r"[A-Za-z']+")


def _tokenize(text):
    return _WORD_RE.findall((text or '').lower())


def text_fraud_score(text, rating=None):
    """
    返回 0~1 的文本可疑度。越接近 1 越像虚假/刷单评论。

    综合 5 个互补信号（每个都 clip 到 0~1，再加权平均）：
      1. 长度异常   ——  过短(<=3词)的评论判别信息少、常见于刷单
      2. 夸张标点   ——  感叹号占比 / 全大写占比偏高
      3. 词汇贫乏   ——  去重词数 / 总词数 偏低（模板化、复读）
      4. 模板短语   ——  命中常见刷单夸张短语
      5. 评分-情感不一致 —— 例如 5 星却用负面词，或 1 星却用正面词
    """
    text = text or ''
    tokens = _tokenize(text)
    n = len(tokens)

    # 空文本：无法从文本判断，返回中性偏低 0.2（不放过、也不冤枉）
    if n == 0:
        return 0.2

    # 1) 长度异常
    if n <= 3:
        len_sig = 0.9
    elif n <= 6:
        len_sig = 0.55
    elif n <= 15:
        len_sig = 0.25
    else:
        len_sig = 0.1

    # 2) 夸张标点 / 大写
    raw = text
    n_excl = raw.count('!')
    excl_sig = min(1.0, n_excl / 4.0)
    letters = [c for c in raw if c.isalpha()]
    if letters:
        upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters)
    else:
        upper_ratio = 0.0
    # 全大写(>60%)很可疑；正常评论一般 <10%
    upper_sig = min(1.0, max(0.0, (upper_ratio - 0.1) / 0.5))
    punct_sig = max(excl_sig, upper_sig)

    # 3) 词汇贫乏
    uniq_ratio = len(set(tokens)) / n
    # 正常评论 uniq_ratio 多在 0.7~1.0；过低说明复读/模板
    poor_sig = min(1.0, max(0.0, (0.7 - uniq_ratio) / 0.5))

    # 4) 模板短语
    low = raw.lower()
    hype_hits = sum(1 for p in _HYPE_PHRASES if p in low)
    hype_sig = min(1.0, hype_hits / 2.0)

    # 5) 评分-情感不一致
    pos = sum(1 for t in tokens if t in _POS_WORDS)
    neg = sum(1 for t in tokens if t in _NEG_WORDS)
    mismatch_sig = 0.0
    if rating is not None and (pos + neg) > 0:
        # 情感极性：>0 偏正面，<0 偏负面
        polarity = (pos - neg) / (pos + neg)
        if rating >= 4 and polarity < -0.2:      # 高分配负面词
            mismatch_sig = min(1.0, -polarity)
        elif rating <= 2 and polarity > 0.2:     # 低分配正面词
            mismatch_sig = min(1.0, polarity)

    # 加权平均（长度与情感不一致权重略高，因为对刷单更敏感）
    score = (0.28 * len_sig +
             0.20 * punct_sig +
             0.18 * poor_sig +
             0.16 * hype_sig +
             0.18 * mismatch_sig)
    return float(max(0.0, min(1.0, score)))


def rating_extremity(rating):
    """极端评分先验：1 星或 5 星比中间分更容易出现在刷单中。返回 0~1。"""
    if rating is None:
        return 0.0
    if rating >= 5.0 or rating <= 1.0:
        return 1.0
    if rating >= 4.5 or rating <= 1.5:
        return 0.5
    return 0.0


def approx_feat_row(text, rating, product_mean=None, feat_dim=32):
    """
    为一条新评论重建一个近似的"手工行为特征"向量（长度 = feat_dim）。

    仅用于离线 L2 在**完全冷启动**（评论子图里找不到任何可聚合邻居）时，作为新评论
    节点的自身特征兜底。能精确复现的评论级特征放在前若干维，其余补零，最后会和原始
    feat_data 一样做行归一化后送入模型。

    返回 python list（长度 feat_dim），不依赖 numpy。
    """
    tokens = _tokenize(text)
    n = len(tokens)
    raw = text or ''
    letters = [c for c in raw if c.isalpha()]
    upper_ratio = (sum(1 for c in letters if c.isupper()) / len(letters)) if letters else 0.0
    uniq_ratio = (len(set(tokens)) / n) if n else 0.0
    excl_ratio = (raw.count('!') / max(1, len(raw)))
    pos = sum(1 for t in tokens if t in _POS_WORDS)
    neg = sum(1 for t in tokens if t in _NEG_WORDS)
    polarity = ((pos - neg) / (pos + neg)) if (pos + neg) else 0.0
    rating_norm = (rating / 5.0) if rating is not None else 0.6
    rating_dev = abs((rating or 3.0) - product_mean) / 5.0 if product_mean is not None else 0.0

    # 评论级可复现特征（顺序固定，论文中按此说明每一维含义）
    feats = [
        math.log1p(n) / 6.0,        # 0 评论长度(对数压缩)
        min(1.0, n / 50.0),         # 1 评论长度(线性裁剪)
        upper_ratio,                # 2 大写字母比例
        uniq_ratio,                 # 3 词汇丰富度
        min(1.0, excl_ratio * 20),  # 4 感叹号密度
        (polarity + 1) / 2.0,       # 5 情感极性(0~1)
        rating_norm,                # 6 评分(归一化)
        rating_dev,                 # 7 评分相对商品均分的偏差
        text_fraud_score(text, rating),  # 8 综合文本可疑度
        rating_extremity(rating),   # 9 评分极端度
    ]
    if len(feats) >= feat_dim:
        return feats[:feat_dim]
    return feats + [0.0] * (feat_dim - len(feats))
