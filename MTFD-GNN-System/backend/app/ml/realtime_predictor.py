"""
实时推理器（Lambda架构 - 实时阶段，L1 实现）
功能：对新增的单条评论做轻量级预测，不跑完整GNN。

核心改进（相对旧版）：
1. **区分评论者是否已存在**：已存在 → 用缓存用户嵌入 + 文本辅助；全新 → 文本 + 行为先验。
2. **引入评论文本信号**：旧版完全丢弃文本、只用 rating，是系统的主要盲区之一。现在用
   text_features 里的轻量文本可疑度作为辅助（不加载任何深度模型，零额外延迟）。
3. **修复"全新用户必判正常"的致命盲区**：旧版全新用户 fraud_ratio=0 → score=0 → 永远判正常，
   而"全新账号发一条极端好评"恰恰是最典型的刷单模式。现在改为基于文本 + singleton/极端评分
   先验给出有依据的判定。
4. **修掉旧版维度错位的点积 hack**：旧版把 rating 拼进特征再用 classifier_w[:len(feat)] 点积，
   维度对不上。现在改为在重叠维度上干净地做 dot(classifier_w, user_emb)。

说明：真正"用同源 BERT 对新评论编码并端到端融进主分类器"受限于固化的 classifier_weights 维度，
需重训模型，属于未来方向；实时阶段用轻量文本特征作为可解释的替代信号。
"""
import os
import numpy as np

from app.ml.text_features import text_fraud_score, rating_extremity

# 全局缓存（Flask启动时加载一次）
_user_embeddings = None  # {reviewer_id: embedding_vector}
_classifier_w = None     # 分类权重向量
_loaded = False

# —— 判定权重（集中在此便于调参/答辩说明）——
# 已存在用户：以 GNN 用户嵌入为主，文本/评分为辅
EXIST_W_MODEL = 0.70
EXIST_W_TEXT = 0.20
EXIST_W_RATING = 0.10
EXIST_THRESHOLD = 0.50
# 全新用户：没有用户嵌入，靠文本 + 历史欺诈率(通常为0) + 极端评分先验
NEW_W_TEXT = 0.50
NEW_W_FRAUD = 0.25
NEW_W_RATING = 0.25
NEW_THRESHOLD = 0.45


def load_cache(cache_dir):
    """加载离线阶段预计算的用户嵌入和分类器权重"""
    global _user_embeddings, _classifier_w, _loaded

    emb_path = os.path.join(cache_dir, 'user_embeddings.npy')
    w_path = os.path.join(cache_dir, 'classifier_weights.npy')

    if os.path.exists(emb_path):
        _user_embeddings = np.load(emb_path, allow_pickle=True).item()
        print(f'[实时推理] 已加载用户嵌入缓存: {len(_user_embeddings)} 个用户')
    else:
        print(f'[实时推理] 用户嵌入缓存不存在，将使用启发式规则')

    if os.path.exists(w_path):
        _classifier_w = np.load(w_path, allow_pickle=True).astype(np.float64).flatten()
        print(f'[实时推理] 已加载分类器权重 (dim={_classifier_w.shape[0]})')

    _loaded = True


def _sigmoid(x):
    # 数值稳定的 sigmoid
    if x >= 0:
        z = np.exp(-x)
        return 1.0 / (1.0 + z)
    z = np.exp(x)
    return z / (1.0 + z)


def _model_prob(user_emb):
    """用缓存的用户嵌入 + 分类器权重算欺诈概率。维度安全：在重叠维度上做点积。"""
    w = _classifier_w
    e = np.asarray(user_emb, dtype=np.float64).flatten()
    m = min(len(w), len(e))
    if m == 0:
        return None
    score = float(np.dot(w[:m], e[:m]))
    return _sigmoid(score)


def predict_single(reviewer_id, product_id, rating, reviewer_fraud_ratio=0.0,
                   review_text=''):
    """
    对单条新评论做实时预测（区分已存在 / 全新评论者）。

    参数:
        reviewer_id: 评论者ID
        product_id: 商品ID
        rating: 评分
        reviewer_fraud_ratio: 该评论者的历史欺诈率（从DB查询；全新用户为0）
        review_text: 评论文本（用于轻量文本特征；可为空）

    返回:
        label: 0(正常) 或 1(欺诈)
    """
    text_score = text_fraud_score(review_text, rating)
    rating_sig = rating_extremity(rating)

    # —— 情况A：已存在用户（缓存里有其用户嵌入）——
    is_existing = (_user_embeddings is not None and reviewer_id in _user_embeddings)
    if is_existing and _classifier_w is not None:
        p_model = _model_prob(_user_embeddings[reviewer_id])
        if p_model is not None:
            combined = (EXIST_W_MODEL * p_model +
                        EXIST_W_TEXT * text_score +
                        EXIST_W_RATING * rating_sig)
            return 1 if combined > EXIST_THRESHOLD else 0

    # —— 情况B：全新用户（或缺分类器权重时的回退）——
    # 关键修复：不再因 fraud_ratio=0 而必然判正常；文本 + 极端评分先验仍能给出依据。
    combined = (NEW_W_TEXT * text_score +
                NEW_W_FRAUD * float(reviewer_fraud_ratio) +
                NEW_W_RATING * rating_sig)
    return 1 if combined > NEW_THRESHOLD else 0


def is_known_reviewer(reviewer_id):
    """该评论者是否在原始数据集中出现过（有缓存用户嵌入）。供日志/统计区分用户类型。"""
    return _user_embeddings is not None and reviewer_id in _user_embeddings


def predict_batch(reviews_data):
    """
    对一批新评论做实时预测。

    参数:
        reviews_data: list of dict，每个 dict 含:
            reviewer_id, product_id, rating, [reviewer_fraud_ratio], [review_text]
    返回:
        labels: list of int (0或1)
    """
    return [
        predict_single(
            r['reviewer_id'], r['product_id'], r['rating'],
            r.get('reviewer_fraud_ratio', 0.0),
            r.get('review_text', '')
        ) for r in reviews_data
    ]
