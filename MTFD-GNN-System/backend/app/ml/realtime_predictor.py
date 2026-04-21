"""
实时推理器（Lambda架构 - 实时阶段）
功能：对新增的单条评论做轻量级预测，不跑完整GNN
原理：查预计算的用户嵌入缓存 + 简单特征 → MLP分类
如果缓存不存在，用启发式规则替代
"""
import os
import numpy as np

# 全局缓存（Flask启动时加载一次）
_user_embeddings = None  # {reviewer_id: embedding_vector}
_classifier_w = None     # 分类权重
_loaded = False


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
        _classifier_w = np.load(w_path, allow_pickle=True)
        print(f'[实时推理] 已加载分类器权重')

    _loaded = True


def predict_single(reviewer_id, product_id, rating, reviewer_fraud_ratio=0.0):
    """
    对单条新评论做实时预测

    参数:
        reviewer_id: 评论者ID
        product_id: 商品ID
        rating: 评分
        reviewer_fraud_ratio: 该评论者的历史欺诈率（从DB查询）

    返回:
        label: 0(正常) 或 1(欺诈)
    """
    # 方式1：如果有预计算嵌入和分类器权重，用MLP预测
    if _user_embeddings is not None and _classifier_w is not None:
        if reviewer_id in _user_embeddings:
            user_emb = _user_embeddings[reviewer_id]
            # 构造特征向量：用户嵌入 + 评分(归一化)
            feat = np.concatenate([user_emb, [rating / 5.0]])
            # 简单线性分类
            score = np.dot(_classifier_w[:len(feat)], feat)
            return 1 if score > 0 else 0

    # 方式2：启发式规则（无模型时的回退方案）
    # 规则：高欺诈率用户 + 极端评分 → 更可能是欺诈
    score = 0.0
    # 用户历史欺诈率权重最大
    score += reviewer_fraud_ratio * 0.6
    # 极端评分（1分或5分）略微增加嫌疑
    if rating >= 5.0 or rating <= 1.0:
        score += 0.15
    # 概率化判定
    return 1 if score > 0.4 else 0


def predict_batch(reviews_data):
    """
    对一批新评论做实时预测

    参数:
        reviews_data: list of dict, 每个dict包含:
            reviewer_id, product_id, rating, reviewer_fraud_ratio

    返回:
        labels: list of int (0或1)
    """
    return [
        predict_single(
            r['reviewer_id'], r['product_id'], r['rating'],
            r.get('reviewer_fraud_ratio', 0.0)
        ) for r in reviews_data
    ]
