"""
离线检测服务（Lambda架构 - 离线阶段）
全量重算：原始数据通过完整GNN推理，新增数据通过更新后的用户嵌入+MLP推理
最终所有评论的label都被更新，所有统计表重建
"""
import gzip
import copy as cp
from datetime import datetime
import numpy as np
from app import db
from app.models import Review, Reviewer, Product, Alert, DetectionTask
from app.ml.predictor import run_inference
from app.ml import realtime_predictor


def read_graph_data(metadata_gz):
    user_data, prod_data = {}, {}
    with gzip.open(metadata_gz, 'rt') as f:
        for line in f:
            items = line.strip().split()
            u_id, p_id = items[0], items[1]
            rating, label, date = float(items[2]), int(items[3]), items[4]
            user_data.setdefault(u_id, []).append((p_id, rating, label, date))
            prod_data.setdefault(p_id, []).append((u_id, rating, label, date))
    return user_data, prod_data


def remove_reviews(upg, pug):
    user_prod_graph = cp.deepcopy(upg)
    prod_user_graph = cp.deepcopy(pug)
    removed_prod = [p for p, r in prod_user_graph.items() if len(r) > 800]
    for user in user_prod_graph:
        user_prod_graph[user] = [r for r in user_prod_graph[user] if r[0] not in removed_prod]
    removed_user = [u for u, r in user_prod_graph.items() if len(r) == 0]
    return removed_user, removed_prod


def load_new_graph(metadata_gz, removed_user, removed_prod):
    user_data, prod_data = {}, {}
    with gzip.open(metadata_gz, 'rt') as f:
        for line in f:
            items = line.strip().split()
            u_id, p_id = items[0], items[1]
            rating, label, date = float(items[2]), int(items[3]), items[4]
            if u_id not in removed_user and p_id not in removed_prod:
                user_data.setdefault(u_id, []).append((p_id, rating, label, date))
                prod_data.setdefault(p_id, []).append((u_id, rating, label, date))
    return user_data, prod_data


def create_ground_truth(user_data):
    review_gt = {}
    for user_id, reviews in user_data.items():
        for r in reviews:
            review_gt[(user_id, r[0])] = 1 if r[2] == -1 else 0
    return review_gt


def load_text_data(metadata_txt, text_files, removed_user, removed_prod, review_keys):
    text_list = []
    for tf in text_files:
        try:
            with open(tf, 'rt', encoding='utf-8', errors='ignore') as f:
                text_list.extend(line.strip() for line in f)
        except FileNotFoundError:
            pass
    if not text_list:
        return [''] * len(review_keys)
    review_text_map = {}
    line_idx = 0
    try:
        with open(metadata_txt, 'rt', encoding='utf-8', errors='ignore') as f:
            for line in f:
                parts = line.strip().split()
                u_id, p_id = parts[0], parts[1]
                if u_id not in removed_user and p_id not in removed_prod:
                    review_text_map[(u_id, p_id)] = text_list[line_idx] if line_idx < len(text_list) else ''
                line_idx += 1
    except FileNotFoundError:
        pass
    return [review_text_map.get(k, '') for k in review_keys]


FRAUD_THRESHOLD = 0.3


def full_detect(metadata_gz, metadata_txt, text_files, data_dir,
                model_project_dir, model_weight_path, task_name=None):
    """
    离线全量检测：
    1. 原始数据 → 完整GNN推理（或真实标签）
    2. 新增数据 → 用更新后的用户嵌入重新预测
    3. 重建全部统计表和警报
    """
    if task_name is None:
        task_name = f'离线检测-{datetime.now().strftime("%m%d%H%M")}'

    # ---- 1. 处理原始数据 ----
    print('[离线] 读取原始数据...')
    upg, pug = read_graph_data(metadata_gz)
    removed_user, removed_prod = remove_reviews(upg, pug)
    user_data, prod_data = load_new_graph(metadata_gz, removed_user, removed_prod)
    review_gt = create_ground_truth(user_data)

    uid_map = {u: i for i, u in enumerate(user_data.keys())}
    pid_map = {p: i for i, p in enumerate(prod_data.keys())}
    rid_map = {r: i for i, r in enumerate(review_gt.keys())}
    review_keys = list(review_gt.keys())
    num_original = len(review_keys)

    texts = load_text_data(metadata_txt, text_files, removed_user, removed_prod, review_keys)

    # ---- 先读取数据库中的新增数据（非原始），以便随原始数据一起送进 GNN（L2）----
    print('[离线] 读取新增数据...')
    new_reviews_db = Review.query.filter_by(is_original=False).all()
    print(f'[离线] 新增评论: {len(new_reviews_db)} 条')
    # 区分已存在 / 全新评论者（已存在 = 在原始数据集用户里），便于日志与统计
    known_user_set = set(uid_map.values())
    n_known = sum(1 for r in new_reviews_db if r.reviewer_id in known_user_set)
    print(f'[离线] 新增评论中：已存在用户 {n_known} 条，全新用户 {len(new_reviews_db) - n_known} 条')
    # reviewer_id / product_id 在导入时即等于模型的用户/商品索引，可直接喂模型
    new_reviews_input = [{
        'reviewer_id': r.reviewer_id, 'product_id': r.product_id,
        'rating': r.rating, 'text': r.review_text or ''
    } for r in new_reviews_db]

    print('[离线] 运行模型推理（原始评论完整 GNN + 新增评论归纳式 GNN）...')
    predictions, new_predictions = run_inference(
        data_dir, model_project_dir, model_weight_path, new_reviews=new_reviews_input)
    use_ground_truth = predictions is None

    # 构建原始评论信息
    original_reviews = {}
    for (u_str, p_str), rid in rid_map.items():
        for r in user_data[u_str]:
            if r[0] == p_str:
                label = review_gt[(u_str, p_str)] if use_ground_truth else int(predictions[rid])
                original_reviews[rid] = {
                    'reviewer_id': uid_map[u_str], 'product_id': pid_map[p_str],
                    'rating': r[1], 'label': label, 'date': r[3],
                    'text': texts[rid] if rid < len(texts) else ''
                }
                break

    # ---- 2. 给新增数据定标签 ----
    # 优先用 L2 的真 GNN 结果；若 L2 不可用（无权重或推理异常），回退到实时启发式(L1)
    print('[离线] 处理新增数据...')
    if new_predictions is not None:
        print('[离线] 新增评论使用 L2 归纳式 GNN 结果')
    else:
        print('[离线] L2 不可用，新增评论回退到实时启发式(L1)')
        # 预先按用户聚合原始欺诈率，避免对每条新评论 O(原始) 扫描
        fraud_by_user = {}
        for info in original_reviews.values():
            fraud_by_user.setdefault(info['reviewer_id'], []).append(info['label'])

    new_reviews_info = []
    for i, r in enumerate(new_reviews_db):
        if new_predictions is not None:
            new_label = int(new_predictions[i])
        else:
            lbls = fraud_by_user.get(r.reviewer_id, [])
            fraud_ratio = sum(lbls) / len(lbls) if lbls else 0.0
            new_label = realtime_predictor.predict_single(
                r.reviewer_id, r.product_id, r.rating, fraud_ratio, r.review_text or ''
            )
        new_reviews_info.append({
            'id': r.id, 'reviewer_id': r.reviewer_id, 'product_id': r.product_id,
            'rating': r.rating, 'label': new_label,
            'review_date': r.review_date, 'review_text': r.review_text
        })

    # ---- 3. 清空并重建所有数据 ----
    print('[离线] 重建数据库...')
    Review.query.delete()
    Reviewer.query.delete()
    Product.query.delete()
    Alert.query.filter(Alert.target_type != 'system').delete()  # 保留系统类警示
    db.session.commit()

    # 写入原始评论
    batch = []
    for rid in sorted(original_reviews.keys()):
        info = original_reviews[rid]
        try:
            d = datetime.strptime(info['date'], '%Y-%m-%d').date()
        except:
            d = None
        batch.append(Review(
            id=rid, reviewer_id=info['reviewer_id'], product_id=info['product_id'],
            rating=info['rating'], label=info['label'], review_date=d,
            review_text=info['text'], is_original=True, dataset='yelp'
        ))
        if len(batch) >= 5000:
            db.session.bulk_save_objects(batch)
            db.session.commit()
            batch = []
    if batch:
        db.session.bulk_save_objects(batch)
        db.session.commit()

    # 写回新增评论（保留它们，更新label）
    for info in new_reviews_info:
        db.session.add(Review(
            id=info['id'], reviewer_id=info['reviewer_id'], product_id=info['product_id'],
            rating=info['rating'], label=info['label'], review_date=info['review_date'],
            review_text=info['review_text'], is_original=False, dataset='yelp'
        ))
    db.session.commit()

    # ---- 4. 重建统计 ----
    all_reviews = Review.query.all()
    user_labels, prod_labels = {}, {}
    for r in all_reviews:
        user_labels.setdefault(r.reviewer_id, []).append(r.label)
        prod_labels.setdefault(r.product_id, []).append(r.label)

    for uid, labels in user_labels.items():
        total, fraud = len(labels), sum(labels)
        ratio = fraud / total if total > 0 else 0
        level = 'high' if ratio > 0.5 else ('medium' if ratio > 0.2 else 'low')
        db.session.add(Reviewer(id=uid, total_reviews=total, fraud_ratio=round(ratio, 3),
                                risk_level=level, dataset='yelp'))

    for pid, labels in prod_labels.items():
        total, fraud = len(labels), sum(labels)
        ratio = fraud / total if total > 0 else 0
        db.session.add(Product(id=pid, total_reviews=total, fraud_ratio=round(ratio, 3), dataset='yelp'))
    db.session.commit()

    # ---- 5. 生成商品欺诈警报 ----
    alert_count = 0
    for pid, labels in prod_labels.items():
        total, fraud = len(labels), sum(labels)
        ratio = fraud / total if total > 0 else 0
        if ratio > FRAUD_THRESHOLD and total >= 5:
            db.session.add(Alert(
                title=f'商品#{pid} 欺诈评论占比超标',
                content=f'商品#{pid} 共{total}条评论，欺诈占比{ratio:.1%}',
                target_type='product', target_id=pid, fraud_ratio=round(ratio, 3)
            ))
            alert_count += 1
    db.session.commit()

    # ---- 6. 记录任务 ----
    total_all = len(all_reviews)
    fraud_all = sum(1 for r in all_reviews if r.label == 1)
    task = DetectionTask(
        task_name=task_name, status='completed',
        total_reviews=total_all, fraud_count=fraud_all,
        created_at=datetime.now(), completed_at=datetime.now()
    )
    db.session.add(task)
    db.session.commit()

    print(f'[离线] 完成! 总计{total_all}条(原始{num_original}+新增{len(new_reviews_info)}), 欺诈{fraud_all}, 警报{alert_count}')
    return {
        'task_id': task.id, 'total': total_all, 'fraud': fraud_all,
        'fraud_ratio': round(fraud_all / total_all, 3) if total_all > 0 else 0,
        'alert_count': alert_count, 'used_model': not use_ground_truth
    }
