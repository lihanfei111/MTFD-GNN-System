"""
数据导入脚本（仅导入数据，不做模型推理）
运行：conda activate mtfd_web && cd backend && python import_data.py
"""
import gzip
import copy as cp
import bcrypt
from datetime import datetime
from app import create_app, db
from app.models import Review, Reviewer, Product, User, SystemState, Alert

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


def main():
    import config
    app = create_app()
    with app.app_context():
        db.drop_all()
        db.create_all()
        print('数据表已重建')

        # ---- 管理员账号 ----
        pw_hash = bcrypt.hashpw('admin123'.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        db.session.add(User(username='admin', password_hash=pw_hash, email='admin@example.com'))
        db.session.add(SystemState(key='new_since_offline', value='0'))
        db.session.commit()
        print('管理员账号: admin / admin123')

        # ---- 读取数据 ----
        print('读取 metadata.gz ...')
        upg, pug = read_graph_data(config.METADATA_GZ)
        removed_user, removed_prod = remove_reviews(upg, pug)
        user_data, prod_data = load_new_graph(config.METADATA_GZ, removed_user, removed_prod)
        review_gt = create_ground_truth(user_data)

        # 所有映射都 +1，避免MySQL把id=0当作NULL
        uid_map = {u: i + 1 for i, u in enumerate(user_data.keys())}
        pid_map = {p: i + 1 for i, p in enumerate(prod_data.keys())}
        rid_map = {r: i + 1 for i, r in enumerate(review_gt.keys())}
        review_keys = list(review_gt.keys())

        print(f'数据: {len(uid_map)}用户, {len(pid_map)}商品, {len(review_keys)}评论')

        # ---- 加载文本 ----
        print('加载评论文本...')
        texts = load_text_data(
            config.METADATA_TXT,
            [config.RAW_TEXT_FILE, config.RES_TEXT_FILE],
            removed_user, removed_prod, review_keys
        )

        # ---- 写入 reviews ----
        print('写入评论...')
        batch = []
        count = 0
        for (u_str, p_str), rid in rid_map.items():
            text_idx = rid - 1  # texts列表下标从0开始
            for r in user_data[u_str]:
                if r[0] == p_str:
                    try:
                        d = datetime.strptime(r[3], '%Y-%m-%d').date()
                    except:
                        d = None
                    batch.append(Review(
                        id=rid, reviewer_id=uid_map[u_str], product_id=pid_map[p_str],
                        rating=r[1], label=review_gt[(u_str, p_str)],
                        review_date=d, review_text=texts[text_idx] if text_idx < len(texts) else '',
                        is_original=True, dataset='yelp'
                    ))
                    count += 1
                    break
            if len(batch) >= 5000:
                db.session.bulk_save_objects(batch)
                db.session.commit()
                print(f'  已写入 {count} 条')
                batch = []
        if batch:
            db.session.bulk_save_objects(batch)
            db.session.commit()
        print(f'  评论写入完成: {count} 条')

        # ---- 写入 reviewers ----
        print('写入用户统计...')
        user_labels = {}
        for (u_str, p_str), label in review_gt.items():
            uid = uid_map[u_str]
            user_labels.setdefault(uid, []).append(label)

        batch = []
        for uid, labels in user_labels.items():
            total, fraud = len(labels), sum(labels)
            ratio = fraud / total if total > 0 else 0
            level = 'high' if ratio > 0.5 else ('medium' if ratio > 0.2 else 'low')
            batch.append(Reviewer(id=uid, total_reviews=total, fraud_ratio=round(ratio, 3),
                                  risk_level=level, dataset='yelp'))
        db.session.bulk_save_objects(batch)
        db.session.commit()
        print(f'  用户写入完成: {len(batch)} 个')

        # ---- 写入 products ----
        print('写入商品统计...')
        prod_labels = {}
        for (u_str, p_str), label in review_gt.items():
            pid = pid_map[p_str]
            prod_labels.setdefault(pid, []).append(label)

        batch = []
        for pid, labels in prod_labels.items():
            total, fraud = len(labels), sum(labels)
            ratio = fraud / total if total > 0 else 0
            batch.append(Product(id=pid, total_reviews=total, fraud_ratio=round(ratio, 3), dataset='yelp'))
        db.session.bulk_save_objects(batch)
        db.session.commit()
        print(f'  商品写入完成: {len(batch)} 个')

        total_reviews = len(review_gt)
        fraud_count = sum(review_gt.values())

        # ---- 生成警示通知 ----
        print('生成警示通知...')
        FRAUD_THRESHOLD = 0.3
        alert_count = 0
        for pid, labels in prod_labels.items():
            total, fraud = len(labels), sum(labels)
            ratio = fraud / total if total > 0 else 0
            if ratio > FRAUD_THRESHOLD and total >= 5:
                db.session.add(Alert(
                    title=f'商品#{pid} 欺诈评论占比超标',
                    content=f'商品#{pid} 共{total}条评论，欺诈占比{ratio:.1%}，超过阈值{FRAUD_THRESHOLD:.0%}',
                    target_type='product', target_id=pid,
                    fraud_ratio=round(ratio, 3)
                ))
                alert_count += 1
        db.session.commit()
        print(f'  警示通知: {alert_count} 条')

        print(f'\n=== 导入完成 ===')
        print(f'评论: {total_reviews}, 欺诈: {fraud_count} ({fraud_count/total_reviews:.1%})')

        print('\n生成模拟数据...')
        try:
            from generate_sim_data import main as gen_sim
            gen_sim()
        except Exception as e:
            print(f'模拟数据生成跳过: {e}')

        print('\n启动: python run.py')


if __name__ == '__main__':
    main()