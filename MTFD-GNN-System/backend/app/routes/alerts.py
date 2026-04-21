from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app import db
from app.models import Alert

alerts_bp = Blueprint('alerts', __name__)


@alerts_bp.route('/', methods=['GET'])
@jwt_required()
def list_alerts():
    alerts = Alert.query.order_by(Alert.created_at.desc()).all()
    return jsonify([{
        'id': a.id, 'title': a.title, 'content': a.content,
        'target_type': a.target_type, 'target_id': a.target_id,
        'fraud_ratio': a.fraud_ratio, 'is_read': a.is_read,
        'created_at': a.created_at.isoformat() if a.created_at else None
    } for a in alerts])


@alerts_bp.route('/unread-count', methods=['GET'])
@jwt_required()
def unread_count():
    count = Alert.query.filter_by(is_read=False).count()
    return jsonify(count=count)


@alerts_bp.route('/<int:alert_id>/read', methods=['PUT'])
@jwt_required()
def mark_read(alert_id):
    alert = Alert.query.get_or_404(alert_id)
    alert.is_read = True
    db.session.commit()
    return jsonify(msg='已标记为已读')


@alerts_bp.route('/delete', methods=['POST'])
@jwt_required()
def delete_alerts():
    """批量删除警示"""
    data = request.get_json()
    ids = data.get('ids', [])
    if not ids:
        return jsonify(msg='请选择要删除的通知'), 400
    Alert.query.filter(Alert.id.in_(ids)).delete(synchronize_session=False)
    db.session.commit()
    return jsonify(msg=f'已删除 {len(ids)} 条通知', deleted=len(ids))
