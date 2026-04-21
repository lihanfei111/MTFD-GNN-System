# MTFD-GNN 虚假评论智能检测系统

## 项目结构

```
MTFD-GNN-System/
├── backend/
│   ├── config.py               ← 【需要修改】数据库密码、文件路径、模型路径
│   ├── run.py                  ← 启动后端
│   ├── import_data.py          ← 数据导入脚本
│   ├── requirements.txt
│   └── app/
│       ├── __init__.py
│       ├── models.py           ← 数据库表定义（6张表）
│       ├── ml/
│       │   ├── __init__.py
│       │   └── predictor.py    ← 模型推理引擎（加载权重、运行GNN推理）
│       ├── services/
│       │   └── detection_service.py  ← 核心：数据读取→推理→更新全部表→生成警报
│       └── routes/
│           ├── auth.py         ← 登录
│           ├── dashboard.py    ← 仪表盘数据
│           ├── reviews.py      ← 评论列表
│           ├── detection.py    ← 批量检测（调用detection_service）
│           ├── alerts.py       ← 警示通知
│           └── profile.py      ← 个人中心
│
└── frontend/
    └── src/
        ├── api/index.js
        ├── layout/Layout.vue
        └── views/
            ├── Login.vue       ← 登录页
            ├── Dashboard.vue   ← 数据总览仪表盘
            ├── Detection.vue   ← 检测分析（评论列表 + 批量检测）
            ├── Alerts.vue      ← 警示通知
            └── Profile.vue     ← 个人中心
```

## 模型推理逻辑说明

```
用户点击"开始检测"
  → detection路由 → detection_service.full_detect()
    → 1. 从metadata.gz读取评论数据
    → 2. predictor.run_inference() 加载模型权重并推理
         （如果权重文件不存在，自动回退为使用数据集真实标签）
    → 3. 清空并重建 reviews 表
    → 4. 清空并重建 reviewers 表（重新计算欺诈率、风险等级）
    → 5. 清空并重建 products 表（重新计算欺诈率）
    → 6. 生成新的 alerts（欺诈超标的商品）
    → 7. 记录 detection_task

所有页面从数据库读取 → 自动看到新数据
```

## 启动步骤

### 第1步：修改配置

打开 `backend/config.py`，修改三处：
```python
MYSQL_PASSWORD = '你的MySQL密码'
DATA_DIR = 'E:/bishe-Yelp/'                    # 你的数据文件目录
MODEL_PROJECT_DIR = 'E:/bishe-Yelp/RioGNN/'    # 你的模型代码目录
MODEL_WEIGHT_PATH = 'E:/bishe-Yelp/xxx.pth'    # 模型权重路径（没训练好先不管）
```

同时检查 METADATA_GZ、METADATA_TXT、RAW_TEXT_FILE、RES_TEXT_FILE 的路径是否正确。

### 第2步：创建数据库

```bash
mysql -u root -p
```
```sql
CREATE DATABASE mtfd_gnn CHARACTER SET utf8mb4;
EXIT;
```

### 第3步：导入数据

```bash
conda activate mtfd_web
cd MTFD-GNN-System/backend
python import_data.py
```

首次运行时模型权重不存在，会自动使用真实标签。训练完模型后，修改MODEL_WEIGHT_PATH并重新运行即可使用模型推理。

### 第4步：启动后端（终端1）

```bash
conda activate mtfd_web
cd MTFD-GNN-System/backend
python run.py
```

### 第5步：安装前端依赖 + 启动前端（终端2）

```bash
cd MTFD-GNN-System/frontend
npm install
npm run dev
```

### 第6步：打开浏览器

http://localhost:5173 → 账号 `admin` 密码 `admin123`

## 更换数据后重新检测

1. 将新的数据文件（metadata.gz等）放到数据目录
2. 如有新的模型权重，更新 config.py 中的 MODEL_WEIGHT_PATH
3. 在系统"批量检测"页面点击"开始检测"
4. 等待完成后，所有页面（仪表盘、评论列表、警示通知）自动刷新为新数据
