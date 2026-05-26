"""
智运营 SmartEC - 本地数据库服务
SQLite + Flask RESTful API + 电商API集成层
端口 5000
"""

import sqlite3
import json
import os
import time
import threading
import hashlib
from datetime import datetime
from flask import Flask, jsonify, request

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'smartec_data.db')
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.json')

app = Flask(__name__)

# ==================== 电商API配置模块 ====================

def load_config():
    """加载 config.json 配置文件"""
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

CONFIG = load_config()

# RapidAPI 配置
RAPIDAPI_CONFIG = CONFIG.get('ecommerce_api', {}).get('rapidapi', {})
RAPIDAPI_ENABLED = RAPIDAPI_CONFIG.get('enabled', False)
RAPIDAPI_BASE_URL = RAPIDAPI_CONFIG.get('base_url', '')
RAPIDAPI_KEY = RAPIDAPI_CONFIG.get('api_key_placeholder', '')
RAPIDAPI_HOST = RAPIDAPI_CONFIG.get('api_host', '')
RAPIDAPI_ENDPOINTS = RAPIDAPI_CONFIG.get('endpoints', {})

# AI模型配置
AI_CONFIG = CONFIG.get('ai_models', {})
DOUBAO_CONFIG = AI_CONFIG.get('doubao', {})
DEEPSEEK_CONFIG = AI_CONFIG.get('deepseek', {})
DEFAULT_AI_MODEL = AI_CONFIG.get('default', 'deepseek')

# 限流配置
RATE_LIMIT = RAPIDAPI_CONFIG.get('rate_limit', {})
MAX_RPS = RATE_LIMIT.get('requests_per_second', 1)

# 缓存配置
CACHE_CONFIG = CONFIG.get('caching', {})
CACHE_ENABLED = CACHE_CONFIG.get('enabled', True)
CACHE_TTL = CACHE_CONFIG.get('ttl_seconds', 3600)

# 降级配置
FALLBACK_CONFIG = CONFIG.get('fallback', {})
FALLBACK_ENABLED = FALLBACK_CONFIG.get('enabled', True)

# API调用限流锁与时间记录
_last_api_call_time = 0
_api_lock = threading.Lock()

# 简单内存缓存
_cache_store = {}
_cache_lock = threading.Lock()

# ==================== 电商API数据获取函数 ====================

def rate_limit():
    """API调用限流，确保不超过每秒请求限制"""
    with _api_lock:
        global _last_api_call_time
        current_time = time.time()
        time_to_wait = 1.0 / MAX_RPS
        
        if current_time - _last_api_call_time < time_to_wait:
            time.sleep(time_to_wait - (current_time - _last_api_call_time))
        
        _last_api_call_time = time.time()

def get_cache_key(endpoint, params):
    """生成缓存键"""
    param_str = json.dumps(params, sort_keys=True)
    key_str = f"{endpoint}:{param_str}"
    return hashlib.md5(key_str.encode()).hexdigest()

def get_from_cache(cache_key):
    """从缓存获取数据"""
    if not CACHE_ENABLED:
        return None
    
    with _cache_lock:
        if cache_key in _cache_store:
            cached_data, timestamp = _cache_store[cache_key]
            if time.time() - timestamp < CACHE_TTL:
                return cached_data
            else:
                del _cache_store[cache_key]  # 过期删除
        return None

def save_to_cache(cache_key, data):
    """保存数据到缓存"""
    if not CACHE_ENABLED:
        return
    
    with _cache_lock:
        _cache_store[cache_key] = (data, time.time())
        # 清理过期的缓存项（简单实现）
        if len(_cache_store) > 100:
            expired_keys = []
            for key, (_, timestamp) in _cache_store.items():
                if time.time() - timestamp > CACHE_TTL:
                    expired_keys.append(key)
            for key in expired_keys:
                del _cache_store[key]

def call_rapidapi(endpoint, params=None):
    """调用RapidAPI接口"""
    if not RAPIDAPI_ENABLED or not RAPIDAPI_KEY or RAPIDAPI_KEY == 'YOUR_RAPIDAPI_KEY_HERE':
        return None, "API未配置或已禁用"
    
    try:
        rate_limit()  # 限流
        
        import requests
        headers = {
            'X-RapidAPI-Key': RAPIDAPI_KEY,
            'X-RapidAPI-Host': RAPIDAPI_HOST
        }
        
        url = f"{RAPIDAPI_BASE_URL}{endpoint}"
        response = requests.get(url, headers=headers, params=params, timeout=10)
        
        if response.status_code == 200:
            return response.json(), "success"
        elif response.status_code == 429:
            return None, "rate_limit_exceeded"
        else:
            return None, f"api_error_{response.status_code}"
    except Exception as e:
        return None, f"exception_{str(e)}"

def search_products(keyword, category=None, min_price=None, max_price=None, limit=10):
    """搜索商品数据"""
    cache_key = get_cache_key('product_search', {
        'keyword': keyword,
        'category': category,
        'min_price': min_price,
        'max_price': max_price,
        'limit': limit
    })
    
    # 尝试从缓存获取
    cached = get_from_cache(cache_key)
    if cached:
        return cached, "cached"
    
    # 调用RapidAPI
    params = {
        'q': keyword,
        'limit': limit
    }
    if category:
        params['cat'] = category
    if min_price is not None:
        params['min_price'] = min_price
    if max_price is not None:
        params['max_price'] = max_price
    
    api_result, status = call_rapidapi(RAPIDAPI_ENDPOINTS.get('product_search', '/api/v1/product/search'), params)
    
    if api_result and status == "success":
        # 标准化API返回数据
        standardized_data = standardize_product_data(api_result)
        save_to_cache(cache_key, standardized_data)
        return standardized_data, "api"
    else:
        # API失败，降级到本地数据库
        return fallback_to_local_products(keyword, category, min_price, max_price, limit), "fallback"

def get_product_detail(product_id):
    """获取商品详情"""
    cache_key = get_cache_key('product_detail', {'product_id': product_id})
    
    cached = get_from_cache(cache_key)
    if cached:
        return cached, "cached"
    
    params = {'id': product_id}
    api_result, status = call_rapidapi(RAPIDAPI_ENDPOINTS.get('product_detail', '/api/v1/product/detail'), params)
    
    if api_result and status == "success":
        standardized_data = standardize_product_detail(api_result)
        save_to_cache(cache_key, standardized_data)
        return standardized_data, "api"
    else:
        return fallback_to_local_product_detail(product_id), "fallback"

def standardize_product_data(api_data):
    """标准化RapidAPI返回的商品数据"""
    # 根据实际API返回结构调整
    if isinstance(api_data, dict) and 'data' in api_data:
        items = api_data['data']
    elif isinstance(api_data, list):
        items = api_data
    else:
        items = []
    
    standardized = []
    for item in items:
        standardized.append({
            'id': item.get('id', item.get('item_id', 0)),
            'name': item.get('title', item.get('name', '未知商品')),
            'category': item.get('category', item.get('cat', '其他')),
            'subcategory': item.get('subcategory', ''),
            'price': float(item.get('price', item.get('zk_final_price', 0))),
            'sales': int(item.get('volume', item.get('sales', 0))),
            'trend': 0,  # 需要历史数据计算
            'lastUpdate': datetime.now().strftime("%Y-%m-%d %H:%M"),
            'image': item.get('pic_url', item.get('image', '📦')),
            'shop_name': item.get('shop_name', ''),
            'location': item.get('location', ''),
            'source': 'rapidapi'
        })
    
    return standardized

def standardize_product_detail(api_data):
    """标准化商品详情数据"""
    if isinstance(api_data, dict) and 'data' in api_data:
        item = api_data['data']
    else:
        item = api_data
    
    return {
        'id': item.get('id', 0),
        'name': item.get('title', '未知商品'),
        'category': item.get('category', '其他'),
        'price': float(item.get('price', 0)),
        'original_price': float(item.get('original_price', 0)),
        'sales': int(item.get('volume', 0)),
        'description': item.get('desc', ''),
        'images': item.get('images', []),
        'shop_info': {
            'name': item.get('shop_name', ''),
            'location': item.get('location', ''),
            'dsr': item.get('dsr', 0)
        },
        'source': 'rapidapi'
    }

def fallback_to_local_products(keyword, category=None, min_price=None, max_price=None, limit=10):
    """降级到本地数据库搜索商品"""
    conn = get_db()
    try:
        query = "SELECT * FROM competitors WHERE 1=1"
        params = []
        
        if keyword:
            query += " AND (name LIKE ? OR category LIKE ? OR subcategory LIKE ?)"
            like_keyword = f"%{keyword}%"
            params.extend([like_keyword, like_keyword, like_keyword])
        
        if category:
            query += " AND category = ?"
            params.append(category)
        
        if min_price is not None:
            query += " AND price >= ?"
            params.append(min_price)
        
        if max_price is not None:
            query += " AND price <= ?"
            params.append(max_price)
        
        query += " LIMIT ?"
        params.append(limit)
        
        rows = conn.execute(query, params).fetchall()
        result = [dict(r) for r in rows]
        for item in result:
            item['source'] = 'local_db'
        return result
    finally:
        conn.close()

def fallback_to_local_product_detail(product_id):
    """降级到本地数据库获取商品详情"""
    conn = get_db()
    try:
        row = conn.execute("SELECT * FROM competitors WHERE id=?", (product_id,)).fetchone()
        if row:
            item = dict(row)
            return {
                'id': item['id'],
                'name': item['name'],
                'category': item['category'],
                'price': float(item['price']),
                'original_price': float(item['price']),
                'sales': int(item['sales']),
                'description': f"{item['name']} - {item['category']}",
                'images': [item['image']],
                'shop_info': {'name': '本地店铺', 'location': '本地', 'dsr': 0},
                'source': 'local_db'
            }
        return {}
    finally:
        conn.close()

# ==================== AI集成层 ====================

# AI缓存（与RapidAPI缓存共用_store和_lock）
AI_CACHE_TTL = 3600  # 1小时

def get_ai_model_config(model_name=None):
    """获取AI模型配置，支持多模型路由"""
    if model_name == 'doubao':
        config = DOUBAO_CONFIG
    elif model_name == 'deepseek':
        config = DEEPSEEK_CONFIG
    else:
        config = AI_CONFIG.get(DEFAULT_AI_MODEL, DEEPSEEK_CONFIG)
    return config

def call_ai_api(messages, model_name=None, task_type=None, temperature=0.7, max_tokens=2000):
    """统一AI API调用接口
    
    Args:
        messages: OpenAI格式的消息列表 [{"role": "user", "content": "..."}]
        model_name: 模型名称（doubao/deepseek），默认使用配置中的default
        task_type: 任务类型，用于生成缓存键
        temperature: 温度参数
        max_tokens: 最大token数
    Returns:
        (content, model_used, status) 元组
    """
    config = get_ai_model_config(model_name)
    api_key = config.get('api_key', '')
    base_url = config.get('base_url', '')
    model = config.get('model', '')
    
    # 检查API Key是否配置
    if not api_key or api_key == 'YOUR_DOBAO_API_KEY' or api_key == 'YOUR_DEEPSEEK_API_KEY' or api_key.startswith('YOUR_'):
        return None, model_name or DEFAULT_AI_MODEL, 'not_configured'
    
    try:
        import requests
        
        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}'
        }
        
        payload = {
            'model': model,
            'messages': messages,
            'temperature': temperature,
            'max_tokens': max_tokens
        }
        
        url = f"{base_url}/chat/completions"
        response = requests.post(url, headers=headers, json=payload, timeout=30)
        
        if response.status_code == 200:
            data = response.json()
            content = data['choices'][0]['message']['content']
            return content, model_name or DEFAULT_AI_MODEL, 'success'
        elif response.status_code == 429:
            return None, model_name or DEFAULT_AI_MODEL, 'rate_limited'
        elif response.status_code == 401:
            return None, model_name or DEFAULT_AI_MODEL, 'auth_error'
        else:
            return None, model_name or DEFAULT_AI_MODEL, f'api_error_{response.status_code}'
    except Exception as e:
        return None, model_name or DEFAULT_AI_MODEL, f'exception_{str(e)}'

def get_ai_cache_key(query, model_name, task_type):
    """生成AI响应缓存键"""
    key_str = f"ai:{task_type}:{model_name}:{query}"
    return hashlib.md5(key_str.encode()).hexdigest()

def get_ai_cached_response(cache_key):
    """获取AI缓存响应"""
    if not CACHE_ENABLED:
        return None
    with _cache_lock:
        if cache_key in _cache_store:
            cached_data, timestamp = _cache_store[cache_key]
            if time.time() - timestamp < AI_CACHE_TTL:
                return cached_data
            else:
                del _cache_store[cache_key]
    return None

def save_ai_cache(cache_key, data):
    """保存AI响应到缓存"""
    if not CACHE_ENABLED:
        return
    with _cache_lock:
        _cache_store[cache_key] = (data, time.time())

def generate_ai_fallback(task_type, params):
    """生成AI降级分析模板（当所有AI服务不可用时）"""
    product_name = params.get('productName', '商品')
    category = params.get('category', '')
    price = params.get('price', '')
    
    if task_type == 'data_analysis':
        return f"""## 竞品数据分析报告

**分析对象**：{product_name}
**所属类目**：{category}
**分析时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')}

### 1. 价格趋势分析
- 当前价格区间：{price}元区间
- 行业均价：45-89元
- 建议定价策略：采取中低价位策略，保持价格竞争力

### 2. 销量对比
- 高销量竞品通常集中在 35-55元 区间
- 建议参考头部竞品的价格和营销策略

### 3. 市场定位
- 目标人群：18-35岁年轻女性为主
- 核心卖点：性价比、款式、品质
- 差异化策略：突出材质工艺优势，打造品质口碑

> 注：此报告为离线分析模板。配置AI模型后可获取更精准的实时分析。"""
    
    elif task_type == 'advice_generation':
        return f"""## 运营建议方案

**商品**：{product_name}
**生成时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')}

### 一、价格策略
- 建议定价区间：52-55元，此区间性价比最优
- 可考虑设置阶梯价格：基础款49元、升级款59元
- 配合限时优惠券提升转化率

### 二、标题优化
- 高转化关键词：显瘦、高腰、新款、百搭、时尚
- 建议标题结构：年份+新款+核心卖点+品类词+风格词+场景词
- 示例：2024新款高腰显瘦牛仔短裤女夏薄款修身休闲百搭时尚潮流

### 三、推广建议
- 重点投放渠道：抖音短视频、小红书种草
- 内容方向：穿搭教程、对比测评、开箱体验
- 投放时段：晚间20:00-22:00黄金时段

> 注：此建议为离线模板。配置AI模型后可获取更精准的个性化建议。"""
    
    elif task_type == 'image_prompt':
        return f"""## 电商主图设计描述

**商品**：{product_name}
**类目**：{category}

### 主图设计方案

**整体风格**：简约时尚风，突出商品质感

**背景设计**：
- 采用纯色或渐变背景（浅灰/米白/淡粉）
- 避免繁杂纹理，保持画面干净

**商品展示**：
- 商品居中放置，占据画面60%-70%
- 多角度展示（正面+侧面+细节特写）
- 自然光效，突出材质纹理

**文案布局**：
- 顶部或左上角：品牌Logo（小尺寸）
- 中部偏下：核心卖点文案（3-5字，大字加粗）
- 底部：促销信息（如"限时特价""爆款直降"）

**配色建议**：
- 主色调与商品风格协调
- 文字颜色与背景形成对比
- 促销标签使用暖色系（红/橙）

> 注：此提示词为模板生成。配置AI模型后可获得基于竞品分析的精准设计描述。"""
    
    elif task_type == 'product_optimization':
        return f"""## 商品优化建议

**商品**：{product_name}
**生成时间**：{datetime.now().strftime('%Y-%m-%d %H:%M')}

### 详情页布局优化
1. **海报区**：使用场景化主图，展示商品使用效果
2. **产品展示**：多角度实拍图+细节特写（材质/工艺/尺寸对比）
3. **特点说明**：提炼3-5个核心卖点，图文结合展示
4. **规格参数**：清晰表格展示，方便用户快速对比
5. **买家秀**：精选高质量用户评价+实拍图
6. **售后保障**：明确展示退换货政策、质保承诺

### 卖点提炼
- 核心卖点1：材质/面料优势
- 核心卖点2：版型/设计特点
- 核心卖点3：功能性/实用性

### 转化率提升建议
- 添加限时优惠倒计时
- 设置多SKU价格锚点
- 增加"已售XX件"等信任标识

> 注：此建议为离线模板。配置AI模型后可获得更精准的个性化优化建议。"""
    
    else:
        return f"## AI分析结果\n\n针对「{product_name}」的分析正在生成中。配置AI模型后可获取完整分析报告。"

# ==================== 数据库初始化 ====================

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.executescript('''
        CREATE TABLE IF NOT EXISTS competitors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            subcategory TEXT NOT NULL,
            price INTEGER NOT NULL,
            sales INTEGER NOT NULL,
            trend INTEGER NOT NULL DEFAULT 0,
            lastUpdate TEXT NOT NULL,
            image TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS competitor_changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            action TEXT NOT NULL,
            amount TEXT NOT NULL,
            category TEXT NOT NULL,
            time TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS todos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS templates (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            selected INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS detail_modules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            icon TEXT NOT NULL,
            added INTEGER NOT NULL DEFAULT 0,
            "order" INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS dashboard_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_key TEXT NOT NULL UNIQUE,
            value TEXT NOT NULL,
            change TEXT NOT NULL,
            positive INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS trend_chart (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chart_data TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS export_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            size TEXT NOT NULL,
            time TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS materials (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            type TEXT NOT NULL,
            size TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
    ''')

    conn.commit()

    # 预填充数据
    seed_data(cursor, conn)

    conn.close()

def seed_data(cursor, conn):
    # 检查是否已有数据
    cursor.execute("SELECT COUNT(*) FROM competitors")
    if cursor.fetchone()[0] > 0:
        return

    # 竞品数据
    competitors = [
        (1, "2024新款高腰显瘦牛仔短裤", "女装", "牛仔裤", 59, 2300, 15, "2026-05-25 10:30", "👗"),
        (2, "哑光雾面口红持久不脱色", "美妆", "口红", 89, 5100, -3, "2026-05-25 09:15", "💄"),
        (3, "无线蓝牙耳机降噪运动", "数码", "耳机", 45, 8200, 22, "2026-05-25 08:45", "📱"),
        (4, "北欧简约客厅地毯", "家居", "地毯", 129, 1200, 8, "2026-05-24 16:20", "🏠"),
        (5, "夏季薄款防晒衬衫", "女装", "衬衫", 79, 3500, 12, "2026-05-24 14:10", "👚"),
    ]
    cursor.executemany(
        "INSERT INTO competitors (id, name, category, subcategory, price, sales, trend, lastUpdate, image) VALUES (?,?,?,?,?,?,?,?,?)",
        competitors
    )

    # 竞品动态
    competitor_changes = [
        (1, "竞品A", "降价", "¥10", "女装", "2小时前"),
        (2, "竞品B", "上新主图", "", "美妆", "4小时前"),
        (3, "竞品C", "销量上升", "15%", "数码", "6小时前"),
        (4, "竞品D", "新增SKU", "3个", "家居", "8小时前"),
    ]
    cursor.executemany(
        "INSERT INTO competitor_changes (id, name, action, amount, category, time) VALUES (?,?,?,?,?,?)",
        competitor_changes
    )

    # 待办事项
    todos = [
        (1, "商品A主图待更新", "根据竞品分析结果优化", 0),
        (2, "3个竞品需监控", "新发现的高销量竞品", 0),
        (3, "详情页模板待确认", "新品上市需要", 0),
        (4, "价格策略分析报告", "季度汇报需要", 0),
    ]
    cursor.executemany(
        "INSERT INTO todos (id, title, description, completed) VALUES (?,?,?,?)",
        todos
    )

    # 模板
    templates = [
        (1, "简约风", "适合品牌商品", 1),
        (2, "促销风", "适合活动商品", 0),
        (3, "轻奢风", "适合高价商品", 0),
    ]
    cursor.executemany(
        "INSERT INTO templates (id, name, description, selected) VALUES (?,?,?,?)",
        templates
    )

    # 详情页模块
    detail_modules = [
        (1, "海报区", "📷", 1, 1),
        (2, "产品展示", "📦", 1, 2),
        (3, "特点说明", "✨", 1, 3),
        (4, "规格参数", "📋", 1, 4),
        (5, "买家秀", "🖼️", 0, 5),
        (6, "售后保障", "🛡️", 0, 6),
    ]
    cursor.executemany(
        'INSERT INTO detail_modules (id, name, icon, added, "order") VALUES (?,?,?,?,?)',
        detail_modules
    )

    # Dashboard指标
    dashboard_metrics = [
        ("competitors", "12", "↑ 2个", 1),
        ("sales", "+8.5%", "↑ 1.2%", 1),
        ("price", "35-89", "↓ 5元", 0),
        ("conversion", "4.2%", "↑ 0.3%", 1),
    ]
    cursor.executemany(
        "INSERT INTO dashboard_metrics (metric_key, value, change, positive) VALUES (?,?,?,?)",
        dashboard_metrics
    )

    # 趋势图表
    trend_data = json.dumps({
        "labels": ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"],
        "datasets": [
            {
                "label": "价格趋势",
                "data": [65, 59, 80, 81, 56, 55, 40, 45, 60, 70, 75, 80],
                "borderColor": "#6366F1",
                "backgroundColor": "rgba(99, 102, 241, 0.1)",
                "tension": 0.4,
                "fill": True
            },
            {
                "label": "销量趋势",
                "data": [28, 48, 40, 19, 86, 27, 90, 45, 60, 30, 50, 70],
                "borderColor": "#10B981",
                "backgroundColor": "rgba(16, 185, 129, 0.1)",
                "tension": 0.4,
                "fill": True
            }
        ]
    }, ensure_ascii=False)
    cursor.execute(
        "INSERT INTO trend_chart (id, chart_data, updated_at) VALUES (1, ?, ?)",
        (trend_data, datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    )

    # 导出历史
    export_history = [
        (1, "竞品分析报告_2026-05-25", "PDF", "2.3MB", "今天 10:30"),
        (2, "价格趋势数据", "Excel", "1.8MB", "昨天 15:20"),
        (3, "主图素材包", "ZIP", "15.4MB", "2026-05-23 09:45"),
    ]
    cursor.executemany(
        "INSERT INTO export_history (id, name, type, size, time) VALUES (?,?,?,?,?)",
        export_history
    )

    conn.commit()


def row_to_dict(row):
    """将 sqlite3.Row 转为普通字典"""
    return dict(row) if row else None


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# ==================== API 路由 ====================

@app.route('/api/ai/chat', methods=['POST'])
def ai_chat():
    """统一AI聊天接口，支持多模型切换和任务类型
    
    Request JSON:
    {
        "model": "deepseek",  # doubao/deepseek, 可选
        "task_type": "data_analysis",  # data_analysis/advice_generation/image_prompt/product_optimization
        "query": "分析竞品A的价格策略",  # 用户查询
        "params": {  # 任务相关参数
            "productName": "商品A",
            "category": "女装",
            "price": "59",
            "competitors": [...]
        }
    }
    """
    try:
        data = request.json
        if not data:
            return jsonify({"error": "请求体不能为空"}), 400
        
        model_name = data.get('model', DEFAULT_AI_MODEL)
        task_type = data.get('task_type', 'data_analysis')
        query = data.get('query', '')
        params = data.get('params', {})
        
        if not query and not params:
            return jsonify({"error": "查询内容或参数不能为空"}), 400
        
        # 生成缓存键
        cache_key = get_ai_cache_key(query, model_name, task_type)
        
        # 尝试从缓存获取
        cached = get_ai_cached_response(cache_key)
        if cached:
            return jsonify({
                "content": cached,
                "model_used": model_name,
                "status": "cached",
                "cache_hit": True,
                "timestamp": datetime.now().isoformat()
            })
        
        # 根据任务类型构建系统提示词
        system_prompts = {
            "data_analysis": """你是一个专业的电商数据分析师。请基于提供的竞品数据，进行深入的价格趋势、销量对比和市场定位分析。要求：
1. 分析价格分布规律和最优价格区间
2. 对比销量数据，找出高销量竞品的共同特征
3. 给出市场定位建议和差异化策略
4. 使用Markdown格式输出，包含数据表格和关键结论""",
            
            "advice_generation": """你是一个经验丰富的电商运营专家。请基于商品信息和竞品分析，生成具体的运营建议。要求：
1. 价格策略：给出具体的定价建议和促销方案
2. 标题优化：提炼高转化关键词，优化标题结构
3. 推广建议：提供渠道选择、内容方向和投放策略
4. 使用Markdown格式输出，结构清晰，可操作性强""",
            
            "image_prompt": """你是一个专业的电商视觉设计师。请基于商品信息和竞品分析，生成详细的主图设计描述。要求：
1. 整体风格：确定适合商品类目的视觉风格
2. 背景设计：给出具体的背景方案和配色建议
3. 商品展示：描述商品摆放、角度、光影效果
4. 文案布局：设计文案位置、字体、颜色和内容
5. 使用Markdown格式输出，描述具体可执行""",
            
            "product_optimization": """你是一个资深的电商产品经理。请基于商品现状，给出详细的优化建议。要求：
1. 详情页布局：优化模块结构和顺序
2. 卖点提炼：提炼3-5个核心卖点，突出差异化
3. 转化率提升：给出具体的转化优化方案
4. 使用Markdown格式输出，建议具体可执行"""
        }
        
        system_prompt = system_prompts.get(task_type, "你是一个专业的电商运营助手。请根据用户需求提供专业建议。")
        
        # 构建用户消息
        user_content = f"任务类型：{task_type}\n"
        if query:
            user_content += f"用户查询：{query}\n"
        if params:
            user_content += f"相关参数：{json.dumps(params, ensure_ascii=False)}\n"
        user_content += "\n请基于以上信息提供专业分析。"
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content}
        ]
        
        # 调用AI API
        content, model_used, status = call_ai_api(messages, model_name, task_type)
        
        if content and status == 'success':
            # 保存到缓存
            save_ai_cache(cache_key, content)
            
            return jsonify({
                "content": content,
                "model_used": model_used,
                "status": "success",
                "cache_hit": False,
                "timestamp": datetime.now().isoformat()
            })
        else:
            # AI API失败，返回降级模板
            fallback_content = generate_ai_fallback(task_type, params)
            
            return jsonify({
                "content": fallback_content,
                "model_used": model_used,
                "status": "fallback",
                "error": status,
                "cache_hit": False,
                "timestamp": datetime.now().isoformat()
            })
            
    except Exception as e:
        return jsonify({
            "error": str(e),
            "status": "exception",
            "timestamp": datetime.now().isoformat()
        }), 500

@app.route('/api/competitors', methods=['GET'])
def get_competitors():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM competitors ORDER BY id").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/competitors', methods=['POST'])
def add_competitor():
    data = request.json
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO competitors (name, category, subcategory, price, sales, trend, lastUpdate, image) VALUES (?,?,?,?,?,?,?,?)",
            (data['name'], data['category'], data['subcategory'], data['price'],
             data['sales'], data['trend'], data['lastUpdate'], data['image'])
        )
        conn.commit()
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM competitors WHERE id=?", (new_id,)).fetchone()
        return jsonify(dict(row)), 201
    finally:
        conn.close()


@app.route('/api/competitors/<int:id>', methods=['PUT'])
def update_competitor(id):
    data = request.json
    conn = get_db()
    try:
        conn.execute(
            "UPDATE competitors SET name=?, category=?, subcategory=?, price=?, sales=?, trend=?, lastUpdate=?, image=? WHERE id=?",
            (data['name'], data['category'], data['subcategory'], data['price'],
             data['sales'], data['trend'], data['lastUpdate'], data['image'], id)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM competitors WHERE id=?", (id,)).fetchone()
        return jsonify(dict(row))
    finally:
        conn.close()


@app.route('/api/competitors/<int:id>', methods=['DELETE'])
def delete_competitor(id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM competitors WHERE id=?", (id,))
        conn.commit()
        return jsonify({"success": True})
    finally:
        conn.close()


@app.route('/api/competitors/changes', methods=['GET'])
def get_competitor_changes():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM competitor_changes ORDER BY id").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/todos', methods=['GET'])
def get_todos():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM todos ORDER BY id").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['completed'] = bool(d['completed'])
            result.append(d)
        return jsonify(result)
    finally:
        conn.close()


@app.route('/api/todos', methods=['POST'])
def add_todo():
    data = request.json
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO todos (title, description, completed) VALUES (?,?,?)",
            (data['title'], data.get('description', ''), 1 if data.get('completed') else 0)
        )
        conn.commit()
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM todos WHERE id=?", (new_id,)).fetchone()
        d = dict(row)
        d['completed'] = bool(d['completed'])
        return jsonify(d), 201
    finally:
        conn.close()


@app.route('/api/todos/<int:id>', methods=['PUT'])
def update_todo(id):
    data = request.json
    conn = get_db()
    try:
        conn.execute(
            "UPDATE todos SET title=?, description=?, completed=? WHERE id=?",
            (data['title'], data.get('description', ''), 1 if data.get('completed') else 0, id)
        )
        conn.commit()
        row = conn.execute("SELECT * FROM todos WHERE id=?", (id,)).fetchone()
        d = dict(row)
        d['completed'] = bool(d['completed'])
        return jsonify(d)
    finally:
        conn.close()


@app.route('/api/todos/<int:id>', methods=['DELETE'])
def delete_todo(id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM todos WHERE id=?", (id,))
        conn.commit()
        return jsonify({"success": True})
    finally:
        conn.close()


@app.route('/api/templates', methods=['GET'])
def get_templates():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM templates ORDER BY id").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['selected'] = bool(d['selected'])
            result.append(d)
        return jsonify(result)
    finally:
        conn.close()


@app.route('/api/templates/<int:id>/select', methods=['PUT'])
def select_template(id):
    conn = get_db()
    try:
        conn.execute("UPDATE templates SET selected=0")
        conn.execute("UPDATE templates SET selected=1 WHERE id=?", (id,))
        conn.commit()
        rows = conn.execute("SELECT * FROM templates ORDER BY id").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['selected'] = bool(d['selected'])
            result.append(d)
        return jsonify(result)
    finally:
        conn.close()


@app.route('/api/detail-modules', methods=['GET'])
def get_detail_modules():
    conn = get_db()
    try:
        rows = conn.execute('SELECT * FROM detail_modules ORDER BY "order"').fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d['added'] = bool(d['added'])
            d['order'] = d['order']
            result.append(d)
        return jsonify(result)
    finally:
        conn.close()


@app.route('/api/detail-modules/<int:id>', methods=['PUT'])
def update_detail_module(id):
    data = request.json
    conn = get_db()
    try:
        if 'added' in data:
            conn.execute("UPDATE detail_modules SET added=? WHERE id=?",
                        (1 if data['added'] else 0, id))
        if 'order' in data:
            conn.execute('UPDATE detail_modules SET "order"=? WHERE id=?',
                        (data['order'], id))
        conn.commit()
        row = conn.execute("SELECT * FROM detail_modules WHERE id=?", (id,)).fetchone()
        d = dict(row)
        d['added'] = bool(d['added'])
        return jsonify(d)
    finally:
        conn.close()


@app.route('/api/materials', methods=['GET'])
def get_materials():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM materials ORDER BY id DESC").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/materials', methods=['POST'])
def add_material():
    data = request.json
    conn = get_db()
    try:
        cursor = conn.execute(
            "INSERT INTO materials (name, type, size, created_at) VALUES (?,?,?,?)",
            (data['name'], data['type'], data['size'], data['created_at'])
        )
        conn.commit()
        new_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM materials WHERE id=?", (new_id,)).fetchone()
        return jsonify(dict(row)), 201
    finally:
        conn.close()


@app.route('/api/dashboard/metrics', methods=['GET'])
def get_dashboard_metrics():
    conn = get_db()
    try:
        rows = conn.execute("SELECT * FROM dashboard_metrics").fetchall()
        result = {}
        for r in rows:
            d = dict(r)
            result[d['metric_key']] = {
                "value": d['value'],
                "change": d['change'],
                "positive": bool(d['positive'])
            }
        return jsonify(result)
    finally:
        conn.close()


@app.route('/api/trend/chart', methods=['GET'])
def get_trend_chart():
    conn = get_db()
    try:
        row = conn.execute("SELECT chart_data FROM trend_chart ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            return jsonify(json.loads(row['chart_data']))
        return jsonify({"labels": [], "datasets": []})
    finally:
        conn.close()


@app.route('/api/analysis/advice', methods=['GET'])
def get_analysis_advice():
    link = request.args.get('link', '')
    # 模拟分析逻辑，生成分析建议
    advice = {
        "statusTime": datetime.now().strftime("%H:%M:%S"),
        "priceStrategy": {
            "currentPrice": "¥59",
            "range": "35-89元",
            "suggestion": "52-55 元区间提升价格竞争力",
            "confidence": "85%",
            "basis": "竞品价格与销量关系模型"
        },
        "imageOptimization": {
            "painPoints": "背景复杂、文案过多、卖点不突出",
            "suggestion": "简洁背景 + 核心卖点放大 + 促销氛围",
            "references": ["竞品A", "竞品C"]
        },
        "titleOptimization": {
            "highConvKeywords": ["显瘦", "高腰", "新款2024"],
            "lowEffKeywords": ["厂家直销", "特价"],
            "suggestedTitle": "2024新款高腰显瘦牛仔短裤女夏薄款修身休闲百搭时尚潮流",
            "competitorData": [
                {"name": "竞品A", "price": "¥59", "sales": "2.3k"},
                {"name": "竞品B", "price": "¥89", "sales": "5.1k"},
                {"name": "竞品C", "price": "¥45", "sales": "8.2k"},
                {"name": "竞品D", "price": "¥129", "sales": "1.2k"}
            ]
        }
    }
    return jsonify(advice)


@app.route('/api/exports/history', methods=['GET'])
def get_export_history():
    conn = get_db()
    try:
        rows = conn.execute("SELECT name, type, size, time FROM export_history ORDER BY id DESC").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.route('/api/exports/history', methods=['POST'])
def add_export_history():
    data = request.json
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO export_history (name, type, size, time) VALUES (?,?,?,?)",
            (data['name'], data['type'], data['size'], data['time'])
        )
        conn.commit()
        return jsonify({"success": True}), 201
    finally:
        conn.close()


@app.route('/api/health', methods=['GET'])
def health_check():
    return jsonify({"status": "ok", "timestamp": datetime.now().isoformat()})

# ==================== 电商API集成路由 ====================

@app.route('/api/ecommerce/search', methods=['GET'])
def ecommerce_search():
    """电商商品搜索API"""
    keyword = request.args.get('q', '')
    category = request.args.get('category', '')
    min_price = request.args.get('min_price', type=float)
    max_price = request.args.get('max_price', type=float)
    limit = request.args.get('limit', 10, type=int)
    
    if not keyword:
        return jsonify({"error": "搜索关键词不能为空"}), 400
    
    try:
        products, source = search_products(keyword, category, min_price, max_price, limit)
        return jsonify({
            "products": products,
            "metadata": {
                "count": len(products),
                "source": source,
                "keyword": keyword,
                "timestamp": datetime.now().isoformat()
            }
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/ecommerce/product/<int:product_id>', methods=['GET'])
def ecommerce_product_detail(product_id):
    """电商商品详情API"""
    try:
        detail, source = get_product_detail(product_id)
        if not detail:
            return jsonify({"error": "商品不存在"}), 404
        
        return jsonify({
            "product": detail,
            "metadata": {
                "source": source,
                "timestamp": datetime.now().isoformat()
            }
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/ecommerce/status', methods=['GET'])
def ecommerce_status():
    """电商API状态检查"""
    status_info = {
        "rapidapi_enabled": RAPIDAPI_ENABLED,
        "rapidapi_configured": bool(RAPIDAPI_KEY and RAPIDAPI_KEY != 'YOUR_RAPIDAPI_KEY_HERE'),
        "cache_enabled": CACHE_ENABLED,
        "fallback_enabled": FALLBACK_ENABLED,
        "rate_limit": MAX_RPS,
        "cache_size": len(_cache_store),
        "config_loaded": bool(CONFIG)
    }
    
    # 测试API连接
    if RAPIDAPI_ENABLED and RAPIDAPI_KEY and RAPIDAPI_KEY != 'YOUR_RAPIDAPI_KEY_HERE':
        try:
            test_result, test_status = call_rapidapi(RAPIDAPI_ENDPOINTS.get('product_search', '/api/v1/product/search'), {'q': 'test', 'limit': 1})
            status_info["api_test"] = {
                "connected": test_status == "success",
                "status": test_status,
                "has_data": bool(test_result)
            }
        except Exception as e:
            status_info["api_test"] = {
                "connected": False,
                "error": str(e)
            }
    else:
        status_info["api_test"] = {
            "connected": False,
            "reason": "API未配置"
        }
    
    return jsonify(status_info)

@app.route('/api/ecommerce/cache/clear', methods=['POST'])
def clear_cache():
    """清除缓存"""
    with _cache_lock:
        _cache_store.clear()
    return jsonify({"success": True, "message": "缓存已清除"})

@app.route('/api/ecommerce/competitors/enhanced', methods=['GET'])
def get_enhanced_competitors():
    """增强版竞品数据 - 混合真实API和本地数据"""
    try:
        # 获取本地竞品数据
        conn = get_db()
        local_rows = conn.execute("SELECT * FROM competitors ORDER BY id").fetchall()
        local_competitors = [dict(r) for r in local_rows]
        conn.close()
        
        # 如果有API配置，尝试获取真实数据
        enhanced_competitors = []
        api_used = False
        
        if RAPIDAPI_ENABLED and RAPIDAPI_KEY and RAPIDAPI_KEY != 'YOUR_RAPIDAPI_KEY_HERE':
            # 对每个本地商品尝试获取真实数据
            for local_item in local_competitors:
                cache_key = get_cache_key('product_search', {'q': local_item['name'], 'limit': 1})
                cached = get_from_cache(cache_key)
                
                if cached:
                    # 使用缓存数据
                    if cached:
                        enhanced_item = {**local_item, **cached[0], 'source': 'api_cached'}
                        enhanced_competitors.append(enhanced_item)
                        api_used = True
                else:
                    # 尝试API调用
                    api_result, status = call_rapidapi(
                        RAPIDAPI_ENDPOINTS.get('product_search', '/api/v1/product/search'),
                        {'q': local_item['name'], 'limit': 1}
                    )
                    
                    if api_result and status == "success":
                        standardized = standardize_product_data(api_result)
                        if standardized:
                            enhanced_item = {**local_item, **standardized[0], 'source': 'api_live'}
                            enhanced_competitors.append(enhanced_item)
                            api_used = True
                            # 缓存结果
                            save_to_cache(cache_key, standardized)
                    else:
                        # API失败，使用本地数据
                        enhanced_item = {**local_item, 'source': 'local_fallback'}
                        enhanced_competitors.append(enhanced_item)
        else:
            # API未配置，全部使用本地数据
            enhanced_competitors = [{**item, 'source': 'local_only'} for item in local_competitors]
        
        return jsonify({
            "competitors": enhanced_competitors,
            "metadata": {
                "total": len(enhanced_competitors),
                "api_used": api_used,
                "sources": {
                    "api_cached": len([c for c in enhanced_competitors if c.get('source') == 'api_cached']),
                    "api_live": len([c for c in enhanced_competitors if c.get('source') == 'api_live']),
                    "local": len([c for c in enhanced_competitors if 'local' in c.get('source', '')])
                },
                "timestamp": datetime.now().isoformat()
            }
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ==================== 启动入口 ====================

if __name__ == '__main__':
    print("=" * 50)
    print("  智运营 SmartEC - 数据库服务启动中...")
    print(f"  数据库路径: {DB_PATH}")
    print("  API 服务: http://localhost:5000")
    print("=" * 50)

    init_db()
    app.run(host='0.0.0.0', port=5000, debug=False)