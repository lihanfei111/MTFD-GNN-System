from app import db
from datetime import datetime


class Review(db.Model):
    __tablename__ = 'reviews'
    id = db.Column(db.Integer, primary_key=True)
    reviewer_id = db.Column(db.Integer, index=True)
    product_id = db.Column(db.Integer, index=True)
    rating = db.Column(db.Float)
    label = db.Column(db.SmallInteger)
    review_date = db.Column(db.Date)
    review_text = db.Column(db.Text)
    is_original = db.Column(db.Boolean, default=True)  # True=原始数据集 False=新增
    dataset = db.Column(db.String(20), default='yelp')


class Reviewer(db.Model):
    __tablename__ = 'reviewers'
    id = db.Column(db.Integer, primary_key=True)
    total_reviews = db.Column(db.Integer)
    fraud_ratio = db.Column(db.Float)
    risk_level = db.Column(db.String(10))
    dataset = db.Column(db.String(20), default='yelp')


class Product(db.Model):
    __tablename__ = 'products'
    id = db.Column(db.Integer, primary_key=True)
    total_reviews = db.Column(db.Integer)
    fraud_ratio = db.Column(db.Float)
    dataset = db.Column(db.String(20), default='yelp')


class User(db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(100), default='')


class Alert(db.Model):
    __tablename__ = 'alerts'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    title = db.Column(db.String(200))
    content = db.Column(db.Text)
    target_type = db.Column(db.String(10))  # 'product' / 'user' / 'system'
    target_id = db.Column(db.Integer, nullable=True)
    fraud_ratio = db.Column(db.Float, nullable=True)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)


class DetectionTask(db.Model):
    __tablename__ = 'detection_tasks'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    task_name = db.Column(db.String(100))
    status = db.Column(db.String(20), default='pending')
    total_reviews = db.Column(db.Integer, default=0)
    fraud_count = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.now)
    completed_at = db.Column(db.DateTime, nullable=True)


class SystemState(db.Model):
    """键值对存储系统状态，如：new_since_offline = 新增评论计数"""
    __tablename__ = 'system_state'
    key = db.Column(db.String(50), primary_key=True)
    value = db.Column(db.String(200))
