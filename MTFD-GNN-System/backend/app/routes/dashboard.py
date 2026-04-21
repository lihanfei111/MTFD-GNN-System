from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app import db
from app.models import Review, Reviewer, Product
from sqlalchemy import func

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    """统计卡片数据"""
    total_reviews = Review.query.count()
    total_reviewers = Reviewer.query.count()
    total_products = Product.query.count()
    fraud_reviews = Review.query.filter_by(label=1).count()

    return jsonify(
        total_reviews=total_reviews,
        total_reviewers=total_reviewers,
        total_products=total_products,
        fraud_reviews=fraud_reviews
    )


@dashboard_bp.route('/fraud-by-product', methods=['GET'])
@jwt_required()
def fraud_by_product():
    """按商品统计欺诈占比（取评论数最多的前20个商品）"""
    top_products = db.session.query(
        Review.product_id,
        func.count(Review.id).label('total'),
        func.sum(Review.label).label('fraud')
    ).group_by(Review.product_id).order_by(func.count(Review.id).desc()).limit(20).all()

    data = []
    for p in top_products:
        data.append({
            'product_id': p.product_id,
            'total': p.total,
            'fraud': int(p.fraud or 0),
            'normal': p.total - int(p.fraud or 0),
            'fraud_ratio': round(int(p.fraud or 0) / p.total, 3)
        })
    return jsonify(data)


@dashboard_bp.route('/rating-distribution', methods=['GET'])
@jwt_required()
def rating_distribution():
    """评分分布（可按商品筛选）"""
    product_id = request.args.get('product_id', type=int)
    query = db.session.query(
        Review.rating, func.count(Review.id)
    )
    if product_id is not None:
        query = query.filter(Review.product_id == product_id)
    results = query.group_by(Review.rating).all()

    data = [{'rating': r[0], 'count': r[1]} for r in results]
    return jsonify(data)


@dashboard_bp.route('/risk-distribution', methods=['GET'])
@jwt_required()
def risk_distribution():
    """用户风险等级分布"""
    results = db.session.query(
        Reviewer.risk_level, func.count(Reviewer.id)
    ).group_by(Reviewer.risk_level).all()

    data = [{'level': r[0], 'count': r[1]} for r in results]
    return jsonify(data)


@dashboard_bp.route('/fraud-trend', methods=['GET'])
@jwt_required()
def fraud_trend():
    """按月统计欺诈趋势"""
    results = db.session.query(
        func.date_format(Review.review_date, '%Y-%m').label('month'),
        func.count(Review.id).label('total'),
        func.sum(Review.label).label('fraud')
    ).group_by('month').order_by('month').all()

    data = [{'month': r.month, 'total': r.total, 'fraud': int(r.fraud or 0)} for r in results]
    return jsonify(data)
