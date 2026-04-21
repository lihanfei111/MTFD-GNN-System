from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
import bcrypt
from app import db
from app.models import User

profile_bp = Blueprint('profile', __name__)


@profile_bp.route('/', methods=['GET'])
@jwt_required()
def get_profile():
    user = User.query.get(int(get_jwt_identity()))
    return jsonify(id=user.id, username=user.username, email=user.email)


@profile_bp.route('/', methods=['PUT'])
@jwt_required()
def update_profile():
    user = User.query.get(int(get_jwt_identity()))
    data = request.get_json()
    if 'email' in data:
        user.email = data['email']
    db.session.commit()
    return jsonify(msg='修改成功')


@profile_bp.route('/password', methods=['PUT'])
@jwt_required()
def change_password():
    user = User.query.get(int(get_jwt_identity()))
    data = request.get_json()
    old_pw = data.get('old_password', '')
    new_pw = data.get('new_password', '')
    if not bcrypt.checkpw(old_pw.encode('utf-8'), user.password_hash.encode('utf-8')):
        return jsonify(msg='原密码错误'), 400
    if len(new_pw) < 6:
        return jsonify(msg='新密码至少6位'), 400
    user.password_hash = bcrypt.hashpw(new_pw.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    db.session.commit()
    return jsonify(msg='密码修改成功')
