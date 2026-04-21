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


def run_inference(data_dir, model_project_dir, model_weight_path):
    """
    运行MTFD-GNN推理

    参数:
        data_dir: 数据文件所在目录（包含YelpChi.mat等）
        model_project_dir: 模型代码所在目录（包含model/, RL/文件夹）
        model_weight_path: 模型权重.pth文件路径

    返回:
        predictions: np.ndarray, shape [num_reviews], 每个元素为0或1
        如果权重文件不存在，返回None
    """
    # 检查权重文件是否存在
    if not os.path.exists(model_weight_path):
        print(f'[推理] 模型权重文件不存在: {model_weight_path}')
        print('[推理] 将使用数据集真实标签作为检测结果')
        return None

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
    return predictions
