"""
模型推理引擎
功能：加载MTFD-GNN模型权重，对所有评论运行推理，返回预测结果
如果模型权重不存在，返回None（调用方使用真实标签替代）
"""
import sys
import os
import pickle
import math
import numpy as np
import scipy.sparse as sp
from scipy.io import loadmat

import torch
import torch.nn as nn
import torch.nn.functional as F


def load_graph_data(data_dir):
    """
    从数据目录加载模型推理所需的全部数据
    数据目录下需要有: YelpChi.mat, 各种pickle和npy文件
    """

    
    mat_file = os.path.join(data_dir, 'YelpChi.mat')
    data_file = loadmat(mat_file)

    labels = data_file['label'].flatten()
    feat_data = data_file['features'].todense().A
    user_feat_data = data_file['user_features']
    net_upu = data_file['net_upu']

    # 邻接表
    def load_pickle(name):
        with open(os.path.join(data_dir, name), 'rb') as f:
            return pickle.load(f)

    homo = load_pickle('yelp_homo_adjlists.pickle')
    relation1 = load_pickle('yelp_rur_adjlists.pickle')
    relation2 = load_pickle('yelp_rtr_adjlists.pickle')
    relation3 = load_pickle('yelp_rsr_adjlists.pickle')
    relations = [relation1, relation2, relation3]
    user_reviews = load_pickle('yelp_user_reviews.pickle')

    # numpy数据
    review_bert = np.load(os.path.join(data_dir, 'yelp_review_bert.npy'))
    upu_sem_sim = np.load(os.path.join(data_dir, 'yelp_upu_semsim.npy'))
    review_time = np.load(os.path.join(data_dir, 'yelp_review_time.npy'))
    review_product = data_file['review_product'].flatten()

    index = list(range(len(labels)))

    return (homo, relations, feat_data, labels, index,
            user_feat_data, net_upu, review_bert, upu_sem_sim, user_reviews,
            review_time, review_product)


def normalize(mx):
    """行归一化"""
    rowsum = np.array(mx.sum(1)) + 0.01
    r_inv = np.power(rowsum, -1).flatten()
    r_inv[np.isinf(r_inv)] = 0.
    r_mat_inv = sp.diags(r_inv)
    mx = r_mat_inv.dot(mx)
    return mx


def sparse_to_edge_index(sp_adj):
    """scipy稀疏矩阵转edge_index和edge_weight"""
    coo = sp_adj.tocoo()
    edge_index = torch.LongTensor(np.vstack([coo.row, coo.col]))
    edge_weight = torch.FloatTensor(coo.data)
    return edge_index, edge_weight


def run_inference(data_dir, model_project_dir, model_weight_path, new_reviews=None):
    """
    运行MTFD-GNN推理

    参数:
        data_dir: 数据文件所在目录（包含YelpChi.mat等）
        model_project_dir: 模型代码所在目录（包含model/, RL/文件夹）
        model_weight_path: 模型权重.pth文件路径
        new_reviews: 可选，离线 L2 用。list of dict，每条为新增评论，需含:
            reviewer_id(=模型用户索引), product_id(=模型商品索引), rating, text
            提供时，会把这些新评论以"近似手工特征 + 真实 BERT"纳入评论子图/用户子图，
            对它们跑真正的 GNN 推理（而非退化为评分启发式）。

    返回:
        (predictions, new_predictions)
        predictions: np.ndarray [num_reviews]，原始评论的预测(0/1)；权重缺失时为 None
        new_predictions: list[int]，与 new_reviews 等长的预测；无新评论或权重缺失时为 None
    """
    # 检查权重文件是否存在
    if not os.path.exists(model_weight_path):
        print(f'[推理] 模型权重文件不存在: {model_weight_path}')
        print('[推理] 将使用数据集真实标签作为检测结果')
        return None, None

    # 将模型代码目录加入sys.path以便import
    if model_project_dir not in sys.path:
        sys.path.insert(0, model_project_dir)

    # 导入模型类（从用户的项目代码中导入）
    from model.layers import InterAgg, IntraAgg
    from model.model import OneLayerRio
    from model.user_contrast import UserContrastModel

    print('[推理] 加载数据...')
    (homo, relations, feat_data, labels, index,
     user_feat_data, net_upu, review_bert, upu_sem_sim, user_reviews,
     review_time, review_product) = load_graph_data(data_dir)

    # 特征初始化
    feat_data_norm = normalize(feat_data)
    if isinstance(feat_data_norm, np.matrix):
        feat_data_norm = np.asarray(feat_data_norm)
    features = nn.Embedding(feat_data_norm.shape[0], feat_data_norm.shape[1])
    features.weight = nn.Parameter(torch.FloatTensor(feat_data_norm), requires_grad=False)

    # RL action space（与train.py中一致）
    ALPHA = 10
    width_rl = [ALPHA for _ in range(len(relations))]
    height_rl = [math.ceil(pow(len(max(relations[r].values(), key=len)), 1 / width_rl[r]))
                 for r in range(len(relations))]

    # 构建模型（与train.py中一致）
    print('[推理] 构建模型...')
    intra_aggs = [IntraAgg(features, feat_data_norm.shape[1], cuda=False, time_dim=32)
                  for _ in range(len(relations))]
    inter1 = InterAgg(width_rl, height_rl, 'cpu', 0.01, 0.95, 3,
                      features, feat_data_norm.shape[1], 64, relations,
                      intra_aggs, inter='GNN', cuda=False,
                      time_dim=32, agg_mode='temporal')

    user_contrast = UserContrastModel(
        user_feat_dim=user_feat_data.shape[1],
        bert_dim=review_bert.shape[1],
        hidden_dim=128,
        out_dim=feat_data_norm.shape[1],
        tau=0.5, p_e=0.5, p_keep=0.5, cuda=False
    )

    # 用户标签
    num_users = user_feat_data.shape[0]
    user_labels_list = []
    for u in range(num_users):
        if u in user_reviews and len(user_reviews[u]) > 0:
            fraud_ratio = np.mean([labels[r] for r in user_reviews[u]])
            user_labels_list.append(1 if fraud_ratio > 0 else 0)
        else:
            user_labels_list.append(0)

    gnn_model = OneLayerRio(
        2, inter1, lambda_1=2,
        user_contrast=user_contrast,
        lambda_con=0.5,
        user_labels=torch.LongTensor(user_labels_list),
        lambda_user=0.1
    )

    # 加载权重
    print('[推理] 加载模型权重...')
    state_dict = torch.load(model_weight_path, map_location='cpu')
    gnn_model.load_state_dict(state_dict)
    gnn_model.eval()

    # 准备用户子图数据并更新到模型
    print('[推理] 计算用户嵌入...')
    user_features_t = torch.FloatTensor(normalize(user_feat_data) if sp.issparse(user_feat_data) else user_feat_data)
    review_bert_t = F.normalize(torch.FloatTensor(review_bert), dim=1)
    upu_edge_index, upu_edge_weight = sparse_to_edge_index(net_upu)
    upu_sem_sim_t = torch.FloatTensor(upu_sem_sim)
    review_time_t = torch.FloatTensor(review_time)

    with torch.no_grad():
        gnn_model.update_user_data(
            user_features_t, review_bert_t, user_reviews,
            upu_edge_index, upu_edge_weight, upu_sem_sim_t, review_time_t
        )

    # 批量推理
    print('[推理] 运行推理...')
    num_reviews = len(labels)
    predictions = np.zeros(num_reviews, dtype=int)
    batch_size = 512

    with torch.no_grad():
        for start in range(0, num_reviews, batch_size):
            end = min(start + batch_size, num_reviews)
            batch_nodes = list(range(start, end))
            batch_labels = labels[np.array(batch_nodes)]
            gnn_prob, _ = gnn_model.to_prob(batch_nodes, batch_labels, train_flag=False)
            preds = gnn_prob.data.numpy().argmax(axis=1)
            predictions[start:end] = preds
            if (start // batch_size) % 10 == 0:
                print(f'  进度: {end}/{num_reviews}')

    fraud_count = int(predictions.sum())
    print(f'[推理] 完成! 共{num_reviews}条评论, 其中{fraud_count}条欺诈 ({fraud_count/num_reviews:.1%})')

    # ---- L2：把新增评论纳入图，对它们跑真正的 GNN ----
    new_predictions = None
    if new_reviews:
        try:
            print(f'[推理-L2] 对 {len(new_reviews)} 条新增评论做归纳式 GNN 推理...')
            new_predictions = _predict_new_reviews(
                gnn_model, features, feat_data_norm, relations,
                review_bert_t, user_features_t, user_reviews,
                upu_edge_index, upu_edge_weight, upu_sem_sim_t,
                review_time_t, review_product, num_users, new_reviews
            )
            print(f'[推理-L2] 完成，新增评论欺诈 {int(sum(new_predictions))} 条')
        except Exception as e:
            import traceback
            print(f'[推理-L2] 失败，新增评论将回退到实时启发式: {type(e).__name__}: {e}')
            traceback.print_exc()
            new_predictions = None

    return predictions, new_predictions


def _predict_new_reviews(gnn_model, features, feat_data_norm, relations,
                         review_bert_t, user_features_t, user_reviews,
                         upu_edge_index, upu_edge_weight, upu_sem_sim_t,
                         review_time_t, review_product, num_users, new_reviews):
    """
    离线 L2 核心：为每条新增评论构造
      - 近似 32 维手工特征行 → 追加进评论子图的节点特征（IntraAgg/InterAgg 用）
      - 三类关系边 R-U-R / R-T-R / R-S-R（可计算，自带 self-loop 保证非空）
      - 真实 BERT 768 维语义行 → 追加进 review_bert（UserContrastModel 用户子图用）
    然后重算用户嵌入、对新节点跑真正的 GNN，得到预测。

    返回 list[int]，与 new_reviews 等长。
    """
    from app.ml.text_encoder import encode_bert
    from app.ml.text_features import approx_feat_row

    N0 = feat_data_norm.shape[0]      # 原始评论数
    fd = feat_data_norm.shape[1]      # 评论特征维度(32)
    K = len(new_reviews)
    MAX_NEIGH = 100

    # 商品索引 -> 原始评论节点（R-S-R 近似）
    rp = np.asarray(review_product).flatten()
    prod_to_reviews = {}
    for nid in range(min(N0, len(rp))):
        prod_to_reviews.setdefault(int(rp[nid]), []).append(nid)

    review_time_np = review_time_t.detach().cpu().numpy().flatten()
    time_median = float(np.median(review_time_np)) if review_time_np.size else 0.0
    tw = float(np.std(review_time_np)) * 0.1 if review_time_np.size else 0.0  # R-T-R 时间窗

    # 复制邻接表（只新增 key，不改原有 value，避免污染原图）
    rels = [dict(r) for r in relations]

    # 用户子图扩展：复制 user_reviews，必要时为全新用户分配新索引
    user_reviews_ext = {u: list(v) for u, v in user_reviews.items()}
    sysid_to_uidx = {}
    next_user_idx = num_users
    new_user_feat_rows = []
    ufd = user_features_t.shape[1]

    new_feat_rows, new_times, new_node_ids, new_texts = [], [], [], []

    for k, r in enumerate(new_reviews):
        nid = N0 + k
        new_node_ids.append(nid)
        text = r.get('text', '') or ''
        new_texts.append(text)
        rating = r.get('rating', 3.0)
        sys_uid = r.get('reviewer_id')
        prod = r.get('product_id')

        # 用户索引：已存在 / 全新
        if sys_uid in user_reviews_ext:
            uidx = sys_uid
        elif sys_uid in sysid_to_uidx:
            uidx = sysid_to_uidx[sys_uid]
        else:
            uidx = next_user_idx
            sysid_to_uidx[sys_uid] = uidx
            next_user_idx += 1
            new_user_feat_rows.append(approx_feat_row(text, rating, feat_dim=ufd))
            user_reviews_ext[uidx] = []

        # 三类关系邻居（仅连原始评论节点）
        rur = [x for x in user_reviews_ext.get(uidx, []) if x < N0][:MAX_NEIGH]
        rsr = ([x for x in prod_to_reviews.get(int(prod), []) if x < N0][:MAX_NEIGH]
               if prod is not None else [])
        cand = list(dict.fromkeys(rur + rsr))
        if cand:
            ntime = float(np.mean([review_time_np[c] for c in cand])) if review_time_np.size else time_median
            rtr = [c for c in cand if tw > 0 and abs(review_time_np[c] - ntime) <= tw][:MAX_NEIGH]
        else:
            ntime, rtr = time_median, []

        # 写入邻接表（顺序与加载一致：[R-U-R, R-T-R, R-S-R]；每种都加 self-loop 保证非空）
        rels[0][nid] = set(rur) | {nid}
        rels[1][nid] = set(rtr) | {nid}
        rels[2][nid] = set(rsr) | {nid}

        # 评论节点自身特征：归纳式——优先取邻居特征均值(落在邻域质心)；
        # 完全冷启动(无邻居)时用重建的近似手工特征，并按 normalize() 行归一化口径处理
        nbrs = list(dict.fromkeys(rur + rsr + rtr))
        if nbrs:
            own = np.asarray(feat_data_norm)[np.array(nbrs)].mean(axis=0)
        else:
            raw = np.array(approx_feat_row(text, rating, feat_dim=fd), dtype=np.float64)
            own = raw / (raw.sum() + 0.01)
        new_feat_rows.append(np.asarray(own, dtype=np.float64).flatten())
        new_times.append(ntime)
        user_reviews_ext[uidx].append(nid)

    # 扩展评论特征嵌入
    all_feat = np.vstack([np.asarray(feat_data_norm, dtype=np.float32),
                          np.vstack(new_feat_rows).astype(np.float32)])
    features.weight = nn.Parameter(torch.FloatTensor(all_feat), requires_grad=False)

    # 扩展 review_bert（编码新文本 → 与原始同口径 F.normalize → 拼接）
    new_bert = encode_bert(new_texts, dim=review_bert_t.shape[1])
    new_bert_t = F.normalize(torch.FloatTensor(new_bert), dim=1)
    review_bert_ext = torch.cat([review_bert_t, new_bert_t], dim=0)

    # 扩展 user_features（若出现全新用户）
    if new_user_feat_rows:
        nuf = torch.FloatTensor(np.vstack(new_user_feat_rows).astype(np.float32))
        user_features_ext = torch.cat([user_features_t, nuf], dim=0)
    else:
        user_features_ext = user_features_t

    # 扩展 review_time
    review_time_ext = torch.cat(
        [review_time_t, torch.FloatTensor(np.array(new_times, dtype=np.float32))], dim=0)

    # 重算用户嵌入（含新用户）；必须重置缓存矩阵让其按新规模重建
    if gnn_model.user_contrast is not None:
        gnn_model.user_contrast.user_review_matrix = None
    with torch.no_grad():
        gnn_model.update_user_data(
            user_features_ext, review_bert_ext, user_reviews_ext,
            upu_edge_index, upu_edge_weight, upu_sem_sim_t, review_time_ext
        )

    # 临时替换邻接表，对新节点跑真 GNN
    old_adj = gnn_model.inter1.adj_lists
    gnn_model.inter1.adj_lists = rels
    try:
        batch = list(new_node_ids)
        filler = False
        if len(batch) == 1:          # InterAgg 在单节点批次下 itemgetter 会退化，补一个填充节点
            batch = batch + [0]
            filler = True
        with torch.no_grad():
            gnn_prob, _ = gnn_model.to_prob(batch, torch.LongTensor([0] * len(batch)),
                                            train_flag=False)
        preds = gnn_prob.data.numpy().argmax(axis=1)
        if filler:
            preds = preds[:1]
    finally:
        gnn_model.inter1.adj_lists = old_adj

    return [int(p) for p in preds[:K]]
