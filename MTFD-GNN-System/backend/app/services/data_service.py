"""
数据服务：CSV解析、模拟数据、增量写入
"""
import csv
import io
import random
from datetime import datetime, timedelta
from app import db
from app.models import Review, Reviewer, Product, Alert
from app.ml import realtime_predictor

FRAUD_THRESHOLD = 0.3

# ===== 模拟数据 =====

POSITIVE_TEXTS = [
    "Great product, highly recommend!", "Excellent quality, very satisfied.",
    "Amazing deal, works perfectly.", "Love it! Fast shipping.",
    "Best purchase this year!", "Wonderful, exceeded expectations.",
    "Very happy, would buy again.", "Perfect gift idea!",
    "Outstanding quality for price.", "Fantastic, no complaints!",
    "Exactly what I needed.", "Super fast delivery, great product.",
    "Top notch quality.", "Really good, works as advertised.",
    "Couldn't be happier!", "Solid product, well made.",
]
NEGATIVE_TEXTS = [
    "Terrible quality, broke immediately.", "Waste of money, do not buy.",
    "Very disappointed, not as described.", "Awful product, returning it.",
    "Worst purchase ever.", "Poor quality, feels cheap.",
    "Does not work at all.", "Misleading description.",
    "Arrived damaged.", "Save your money, it's garbage.",
]
NEUTRAL_TEXTS = [
    "It's okay, nothing special.", "Average, you get what you pay for.",
    "Decent quality.", "Not bad, not great.", "Works as expected.",
]

_sim_index = 0
_sim_pool = []


def _build_sim_pool():
    global _sim_pool
    reviewers = db.session.query(Reviewer.id, Reviewer.fraud_ratio).all()
    products = db.session.query(Product.id).all()
    if not reviewers or not products:
        return
    reviewer_list = [(r.id, r.fraud_ratio) for r in reviewers]
    product_ids = [p.id for p in products]
    high_risk = [r for r in reviewer_list if r[1] > 0.3]
    low_risk = [r for r in reviewer_list if r[1] <= 0.3]
    _sim_pool = []
    base_date = datetime(2025, 1, 1)
    for i in range(500):
        if random.random() < 0.4 and high_risk:
            rid, frat = random.choice(high_risk)
        else:
            rid, frat = random.choice(low_risk) if low_risk else random.choice(reviewer_list)
        pid = random.choice(product_ids)
        if frat > 0.5 and random.random() < 0.6:
            rating = random.choice([5.0, 5.0, 5.0, 4.0, 1.0])
        else:
            rating = random.choice([1.0, 2.0, 3.0, 3.0, 4.0, 4.0, 5.0])
        if rating >= 4:
            text = random.choice(POSITIVE_TEXTS)
        elif rating <= 2:
            text = random.choice(NEGATIVE_TEXTS)
        else:
            text = random.choice(NEUTRAL_TEXTS)
        date = base_date + timedelta(days=random.randint(0, 180))
        _sim_pool.append({
            'reviewer_id': rid, 'product_id': pid, 'rating': rating,
            'review_text': text, 'review_date': date.strftime('%Y-%m-%d'),
            'reviewer_fraud_ratio': frat
        })
    random.shuffle(_sim_pool)


def get_next_sim_review():
    global _sim_index, _sim_pool
    if not _sim_pool:
        _build_sim_pool()
    if not _sim_pool:
        return None
    review = _sim_pool[_sim_index % len(_sim_pool)]
    _sim_index += 1
    return review


def reset_simulation():
    global _sim_index
    _sim_index = 0


# ===== CSV解析 =====

def parse_csv(file_content):
    reader = csv.DictReader(io.StringIO(file_content))
    reviews = []
    for row in reader:
        try:
            reviews.append({
                'reviewer_id': int(row.get('reviewer_id', 0)),
                'product_id': int(row.get('product_id', 0)),
                'rating': float(row.get('rating', 3.0)),
                'review_text': row.get('review_text', ''),
                'review_date': row.get('review_date', datetime.now().strftime('%Y-%m-%d')),
            })
        except (ValueError, KeyError):
            continue
    return reviews


# ===== 增量写入 =====

def insert_reviews(reviews_data):
    if not reviews_data:
        return {'inserted': 0, 'fraud': 0}

    max_id = db.session.query(db.func.max(Review.id)).scalar() or 0
    reviewer_ids = list(set(r['reviewer_id'] for r in reviews_data))
    existing_reviewers = {
        r.id: r.fraud_ratio for r in Reviewer.query.filter(Reviewer.id.in_(reviewer_ids)).all()
    }

    inserted, fraud = 0, 0
    updated_pids, updated_rids = set(), set()
    batch = []

    for r in reviews_data:
        max_id += 1
        fraud_ratio = existing_reviewers.get(r['reviewer_id'], 0.0)
        label = realtime_predictor.predict_single(
            r['reviewer_id'], r['product_id'], r['rating'], fraud_ratio,
            r.get('review_text', '')
        )
        try:
            d = datetime.strptime(r['review_date'], '%Y-%m-%d').date()
        except:
            d = datetime.now().date()
        batch.append(Review(
            id=max_id, reviewer_id=r['reviewer_id'], product_id=r['product_id'],
            rating=r['rating'], label=label, review_date=d,
            review_text=r.get('review_text', ''), is_original=False, dataset='yelp'
        ))
        if label == 1:
            fraud += 1
        inserted += 1
        updated_pids.add(r['product_id'])
        updated_rids.add(r['reviewer_id'])

    db.session.bulk_save_objects(batch)
    db.session.commit()

    _update_reviewers(updated_rids)
    _update_products(updated_pids)
    _check_alerts(updated_pids)
    return {'inserted': inserted, 'fraud': fraud}


def _update_reviewers(reviewer_ids):
    for rid in reviewer_ids:
        reviews = Review.query.filter_by(reviewer_id=rid).all()
        if not reviews:
            continue
        total = len(reviews)
        fraud = sum(1 for r in reviews if r.label == 1)
        ratio = fraud / total
        level = 'high' if ratio > 0.5 else ('medium' if ratio > 0.2 else 'low')
        reviewer = Reviewer.query.get(rid)
        if reviewer:
            reviewer.total_reviews = total
            reviewer.fraud_ratio = round(ratio, 3)
            reviewer.risk_level = level
        else:
            db.session.add(Reviewer(id=rid, total_reviews=total, fraud_ratio=round(ratio, 3),
                                    risk_level=level, dataset='yelp'))
    db.session.commit()


def _update_products(product_ids):
    for pid in product_ids:
        reviews = Review.query.filter_by(product_id=pid).all()
        if not reviews:
            continue
        total = len(reviews)
        fraud = sum(1 for r in reviews if r.label == 1)
        ratio = fraud / total
        product = Product.query.get(pid)
        if product:
            product.total_reviews = total
            product.fraud_ratio = round(ratio, 3)
        else:
            db.session.add(Product(id=pid, total_reviews=total, fraud_ratio=round(ratio, 3), dataset='yelp'))
    db.session.commit()


def _check_alerts(product_ids):
    for pid in product_ids:
        product = Product.query.get(pid)
        if not product or product.total_reviews < 5:
            continue
        if product.fraud_ratio > FRAUD_THRESHOLD:
            existing = Alert.query.filter_by(target_type='product', target_id=pid, is_read=False).first()
            if not existing:
                db.session.add(Alert(
                    title=f'商品#{pid} 欺诈评论占比超标',
                    content=f'商品#{pid} 共{product.total_reviews}条评论，欺诈占比{product.fraud_ratio:.1%}',
                    target_type='product', target_id=pid, fraud_ratio=product.fraud_ratio
                ))
    db.session.commit()
