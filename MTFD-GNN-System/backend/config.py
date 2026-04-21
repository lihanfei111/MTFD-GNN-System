import os

# ============================
# 【需要修改】数据库配置
# ============================
MYSQL_USER = 'root'
MYSQL_PASSWORD = '123456'  # ← 改成你安装MySQL时设置的密码
MYSQL_HOST = 'localhost'
MYSQL_PORT = 3306
MYSQL_DB = 'mtfd_gnn'

# ============================
# 【需要修改】数据文件路径（用正斜杠）
# ============================
DATA_DIR = 'E:/bishe-Yelp/data/'

METADATA_GZ = DATA_DIR + 'metadata.gz'
METADATA_TXT = DATA_DIR + 'metadata.txt'
RAW_TEXT_FILE = DATA_DIR + 'raw_text.txt'
RES_TEXT_FILE = DATA_DIR + 'output_review_yelpResData_NRYRcleaned.txt'
MAT_FILE = DATA_DIR + 'YelpChi.mat'

# ============================
# 【需要修改】模型相关路径
# ============================
MODEL_PROJECT_DIR = 'E:/bishe-Yelp/MTFD-GNN/'  # ← 改成你模型代码的根目录
MODEL_WEIGHT_PATH = r'E:\bishe-Yelp\log_0331091325\model_weights\mtfd_gnn.pth'  # ← 训练完后改成实际路径

# ============================
# 嵌入缓存目录（自动创建，不需要改）
# ============================
CACHE_DIR = os.path.join(os.path.dirname(__file__), 'data', 'cache')
os.makedirs(CACHE_DIR, exist_ok=True)

# 离线重算阈值：新增评论超过此数量后建议全量重算
OFFLINE_THRESHOLD = 5000

# ============================
# Flask 配置（不需要改）
# ============================
SQLALCHEMY_DATABASE_URI = f'mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}?charset=utf8mb4'
SQLALCHEMY_TRACK_MODIFICATIONS = False
JWT_SECRET_KEY = 'mtfd-gnn-secret-key-2024'
SECRET_KEY = 'flask-secret-key-2024'
MAX_CONTENT_LENGTH = 50 * 1024 * 1024  # CSV上传最大50MB
