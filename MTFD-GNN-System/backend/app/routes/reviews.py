from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app import db
from app.models import Review, Reviewer, Product
from sqlalchemy import func

reviews_bp = Blueprint('reviews', __name__)


@reviews_bp.route('/', methods=['GET'])
@jwt_required()
def list_reviews():
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 20, type=int)
    product_id = request.args.get('product_id', type=int)
    reviewer_id = request.args.get('reviewer_id', type=int)
    label = request.args.get('label', type=int)
    keyword = request.args.get('keyword', '')

    query = Review.query
    if product_id is not None:
        query = query.filter(Review.product_id == product_id)
    if reviewer_id is not None:
        query = query.filter(Review.reviewer_id == reviewer_id)
    if label is not None:
        query = query.filter(Review.label == label)
    if keyword:
        query = query.filter(Review.review_text.like(f'%{keyword}%'))

    pagination = query.order_by(Review.id).paginate(page=page, per_page=per_page, error_out=False)
    items = [{
        'id': r.id, 'reviewer_id': r.reviewer_id, 'product_id': r.product_id,
        'rating': r.rating, 'label': r.label,
        'review_date': r.review_date.isoformat() if r.review_date else None,
        'review_text': r.review_text[:100] if r.review_text else ''
    } for r in pagination.items]

    return jsonify(items=items, total=pagination.total, page=page, per_page=per_page, pages=pagination.pages)


@reviews_bp.route('/<int:review_id>', methods=['GET'])
@jwt_required()
def get_review(review_id):
    r = Review.query.get_or_404(review_id)
    user_reviews = Review.query.filter(
        Review.reviewer_id == r.reviewer_id, Review.id != r.id
    ).limit(10).all()
    return jsonify(
        id=r.id, reviewer_id=r.reviewer_id, product_id=r.product_id,
        rating=r.rating, label=r.label,
        review_date=r.review_date.isoformat() if r.review_date else None,
        review_text=r.review_text,
        user_other_reviews=[{
            'id': ur.id, 'product_id': ur.product_id, 'rating': ur.rating, 'label': ur.label
        } for ur in user_reviews]
    )


@reviews_bp.route('/delete', methods=['POST'])
@jwt_required()
def delete_reviews():
    """批量删除评论，并同步更新reviewer/product统计"""
    data = request.get_json()
    ids = data.get('ids', [])
    if not ids:
        return jsonify(msg='请选择要删除的评论'), 400

    # 找到受影响的reviewer和product
    affected = db.session.query(Review.reviewer_id, Review.product_id).filter(Review.id.in_(ids)).all()
    affected_rids = set(r[0] for r in affected)
    affected_pids = set(r[1] for r in affected)

    # 删除
    Review.query.filter(Review.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()

    # 同步更新统计
    _sync_reviewers(affected_rids)
    _sync_products(affected_pids)

    return jsonify(msg=f'已删除 {len(ids)} 条评论', deleted=len(ids))


def _sync_reviewers(reviewer_ids):
    for rid in reviewer_ids:
        reviews = Review.query.filter_by(reviewer_id=rid).all()
        reviewer = Reviewer.query.get(rid)
        if not reviews:
            if reviewer:
                db.session.delete(reviewer)
            continue
        total = len(reviews)
        fraud = sum(1 for r in reviews if r.label == 1)
        ratio = fraud / total
        level = 'high' if ratio > 0.5 else ('medium' if ratio > 0.2 else 'low')
        if reviewer:
            reviewer.total_reviews = total
            reviewer.fraud_ratio = round(ratio, 3)
            reviewer.risk_level = level
    db.session.commit()


def _sync_products(product_ids):
    for pid in product_ids:
        reviews = Review.query.filter_by(product_id=pid).all()
        product = Product.query.get(pid)
        if not reviews:
            if product:
                db.session.delete(product)
            continue
        total = len(reviews)
        fraud = sum(1 for r in reviews if r.label == 1)
        ratio = fraud / total
        if product:
            product.total_reviews = total
            product.fraud_ratio = round(ratio, 3)
    db.session.commit()
