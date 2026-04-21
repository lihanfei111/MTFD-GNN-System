from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager

db = SQLAlchemy()
jwt = JWTManager()


def create_app():
    app = Flask(__name__)
    app.config.from_object('config')

    CORS(app, supports_credentials=True)
    db.init_app(app)
    jwt.init_app(app)

    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.reviews import reviews_bp
    from app.routes.detection import detection_bp
    from app.routes.alerts import alerts_bp
    from app.routes.profile import profile_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(dashboard_bp, url_prefix='/api/dashboard')
    app.register_blueprint(reviews_bp, url_prefix='/api/reviews')
    app.register_blueprint(detection_bp, url_prefix='/api/detection')
    app.register_blueprint(alerts_bp, url_prefix='/api/alerts')
    app.register_blueprint(profile_bp, url_prefix='/api/profile')

    with app.app_context():
        db.create_all()
        # 启动时加载嵌入缓存（如果存在）
        from app.ml import realtime_predictor
        realtime_predictor.load_cache(app.config.get('CACHE_DIR', 'data/cache'))

    return app
