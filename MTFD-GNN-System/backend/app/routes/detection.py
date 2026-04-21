from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required
from app import db
from app.models import DetectionTask, Review, SystemState
from app.services.detection_service import full_detect
from app.services.data_service import parse_csv, insert_reviews, get_next_sim_review, reset_simulation
import config

detection_bp = Blueprint('detection', __name__)


def get_new_count():
    """获取上次离线检测以来的新增评论数"""
    row = SystemState.query.get('new_since_offline')
    return int(row.value) if row else 0


def increment_new_count(n):
    """增加新增计数，超过阈值时自动创建警示"""
    row = SystemState.query.get('new_since_offline')
    if row:
        row.value = str(int(row.value) + n)
    else:
        db.session.add(SystemState(key='new_since_offline', value=str(n)))
    db.session.commit()

    # 检查是否超过离线阈值
    current = get_new_count()
    if current >= config.OFFLINE_THRESHOLD:
        from app.models import Alert
        # 避免重复：检查是否已有未读的离线提醒
        existing = Alert.query.filter_by(target_type='system', is_read=False).filter(
            Alert.title.like('%建议执行离线检测%')
        ).first()
        if not existing:
            db.session.add(Alert(
                title=f'新增评论已达 {current} 条，建议执行离线检测',
                content=f'自上次离线检测以来已新增 {current} 条评论（阈值 {config.OFFLINE_THRESHOLD}），'
                        f'建议执行全量离线检测以更新图结构和预测结果。',
                target_type='system', target_id=None, fraud_ratio=None
            ))
            db.session.commit()


def reset_new_count():
    """离线检测后重置计数"""
    row = SystemState.query.get('new_since_offline')
    if row:
        row.value = '0'
    else:
        db.session.add(SystemState(key='new_since_offline', value='0'))
    db.session.commit()


# ===== API =====

@detection_bp.route('/tasks', methods=['GET'])
@jwt_required()
def list_tasks():
    tasks = DetectionTask.query.order_by(DetectionTask.created_at.desc()).all()
    return jsonify([{
        'id': t.id, 'task_name': t.task_name, 'status': t.status,
        'total_reviews': t.total_reviews, 'fraud_count': t.fraud_count,
        'created_at': t.created_at.isoformat() if t.created_at else None,
        'completed_at': t.completed_at.isoformat() if t.completed_at else None
    } for t in tasks])


@detection_bp.route('/stats', methods=['GET'])
@jwt_required()
def detection_stats():
    total = Review.query.count()
    new_count = get_new_count()
    return jsonify(
        total_reviews=total,
        new_since_offline=new_count,
        offline_threshold=config.OFFLINE_THRESHOLD
    )


@detection_bp.route('/upload-csv', methods=['POST'])
@jwt_required()
def upload_csv():
    file = request.files.get('file')
    if not file:
        return jsonify(msg='请选择CSV文件'), 400
    content = file.read().decode('utf-8', errors='ignore')
    reviews_data = parse_csv(content)
    if not reviews_data:
        return jsonify(msg='CSV中没有有效数据'), 400
    result = insert_reviews(reviews_data)
    increment_new_count(result['inserted'])
    return jsonify(
        msg=f'成功导入 {result["inserted"]} 条评论，其中 {result["fraud"]} 条检测为欺诈',
        inserted=result['inserted'], fraud=result['fraud']
    )


@detection_bp.route('/simulate-next', methods=['POST'])
@jwt_required()
def simulate_next():
    review_data = get_next_sim_review()
    if not review_data:
        return jsonify(msg='模拟数据池为空'), 400
    result = insert_reviews([review_data])
    increment_new_count(1)
    total = Review.query.count()
    return jsonify(
        msg='已添加1条模拟评论',
        review={
            'reviewer_id': review_data['reviewer_id'],
            'product_id': review_data['product_id'],
            'rating': review_data['rating'],
            'review_text': review_data['review_text'],
            'label': 1 if result['fraud'] > 0 else 0
        },
        total_reviews=total, inserted=result['inserted'], fraud=result['fraud']
    )


@detection_bp.route('/simulate-reset', methods=['POST'])
@jwt_required()
def simulate_reset():
    reset_simulation()
    return jsonify(msg='模拟已重置')


@detection_bp.route('/run-offline', methods=['POST'])
@jwt_required()
def run_offline():
    """离线全量检测：用全部数据（原始+新增）重建图结构并预测"""
    data = request.get_json() or {}
    task_name = data.get('task_name', None)

    result = full_detect(
        metadata_gz=config.METADATA_GZ,
        metadata_txt=config.METADATA_TXT,
        text_files=[config.RAW_TEXT_FILE, config.RES_TEXT_FILE],
        data_dir=config.DATA_DIR,
        model_project_dir=config.MODEL_PROJECT_DIR,
        model_weight_path=config.MODEL_WEIGHT_PATH,
        task_name=task_name
    )

    # 离线检测完成后重置新增计数
    reset_new_count()

    msg = '全量检测完成（模型推理）' if result['used_model'] else '全量检测完成（使用真实标签+启发式规则）'
    result['msg'] = msg
    return jsonify(result)
