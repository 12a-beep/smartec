# 电商运营工具 - 电商API集成指南

## 已完成的功能

1. **电商API配置模块** (`config.json`)
   - RapidAPI 配置（密钥、端点、限流）
   - 缓存配置（TTL、启用状态）
   - 降级策略配置

2. **后端电商API集成层** (`smartec_db.py`)
   - 配置加载与验证
   - 限流机制（1次/秒）
   - 内存缓存系统
   - 数据标准化函数
   - 降级策略（API失败时使用本地数据）
   - 新增API路由：
     - `/api/ecommerce/search` - 商品搜索
     - `/api/ecommerce/product/<product_id>` - 商品详情
     - `/api/ecommerce/status` - API状态检查
     - `/api/ecommerce/cache/clear` - 清理缓存
     - `/api/ecommerce/enhanced-competitors` - 增强竞品数据

3. **前端电商API支持** (`smartec_complete.html`)
   - 在 `DataService` 中添加电商API方法
   - API状态指示器（右上角）
   - 竞品表格显示数据来源
   - 增强竞品数据加载
   - 点击状态指示器查看详情

4. **配置文件** (`config.json`)
   - RapidAPI 密钥占位符
   - API端点配置
   - 限流设置
   - 缓存和降级配置

## 如何申请免费API密钥并配置

### 1. 申请 RapidAPI 免费密钥

1. **访问 RapidAPI 网站**
   - 打开 https://rapidapi.com/
   - 注册/登录账号

2. **搜索 "Toabao Open API"**
   - 在搜索框中输入 "Toabao Open API"
   - 选择免费版本（每月50次请求）

3. **获取 API 密钥**
   - 点击 "Subscribe to Test"
   - 选择免费套餐
   - 复制 `X-RapidAPI-Key` 和 `X-RapidAPI-Host`

### 2. 配置 config.json

1. **打开配置文件**
   ```bash
   # 编辑 config.json
   ```

2. **填入你的 API 密钥**
   ```json
   {
     "ecommerce_api": {
       "rapidapi": {
         "enabled": true,
         "api_key_placeholder": "你的_X_RapidAPI_Key",
         "api_host": "你的_X_RapidAPI_Host",
         "base_url": "https://taobao-api8.p.rapidapi.com",
         "endpoints": {
           "search": "/taobao/item_search",
           "product_detail": "/taobao/item_detail",
           "shop_search": "/taobao/shop_search"
         },
         "rate_limit": {
           "requests_per_second": 1,
           "monthly_limit": 50
         }
       }
     },
     "caching": {
       "enabled": true,
       "ttl_seconds": 3600
     },
     "fallback": {
       "enabled": true
     }
   }
   ```

### 3. 启动服务

1. **启动后端服务**
   ```bash
   python smartec_db.py
   ```
   - 服务将在 http://localhost:5000 启动

2. **打开前端页面**
   - 在浏览器中打开 `smartec_complete.html`
   - 右上角状态指示器会显示API状态

### 4. 验证集成

1. **检查API状态**
   - 点击右上角状态指示器
   - 查看 RapidAPI 连接状态

2. **测试商品搜索**
   - 在竞品分析页面搜索商品
   - 查看数据来源标签（API实时/API缓存/本地数据）

3. **查看增强竞品数据**
   - 竞品表格会显示数据来源
   - 支持实时API数据、缓存数据和本地降级数据

## API使用限制

1. **免费套餐限制**
   - 每月 50 次请求
   - 每秒 1 个请求
   - 超出后自动降级到本地数据

2. **缓存策略**
   - 搜索结果缓存 1 小时
   - 减少API调用次数
   - 缓存命中时显示"API缓存"标签

3. **降级策略**
   - API失败时自动使用本地模拟数据
   - 显示"本地数据"标签
   - 保持UI功能完整

## 故障排除

### 1. API连接失败
- 检查 `config.json` 中的密钥是否正确
- 确认 RapidAPI 订阅状态
- 查看浏览器控制台错误信息

### 2. 状态指示器显示异常
- 检查后端服务是否运行
- 查看网络请求状态码
- 刷新页面重新加载配置

### 3. 数据不显示
- 确认数据库文件存在
- 检查浏览器控制台错误
- 验证API端点配置

## AI模型集成

### 支持的AI模型

| 模型 | 提供商 | API地址 | 免费额度 | 模型ID |
|------|--------|---------|----------|--------|
| 豆包AI | 字节跳动火山方舟 | `https://ark.cn-beijing.volces.com/api/v3` | 每月50万tokens | `doubao-lite-32k` |
| DeepSeek | 深度求索 | `https://api.deepseek.com` | 注册送10元额度 | `deepseek-chat` |
| 超算DeepSeek | 超算中心 | `https://api.scnet.cn` | 限时免费tokens | `deepseek-chat` |

### 如何申请AI模型API密钥

#### 1. 豆包AI（字节跳动火山方舟）

1. **访问火山方舟平台**
   - 打开 https://www.volcengine.com/product/ark
   - 注册/登录火山引擎账号

2. **开通豆包模型服务**
   - 进入"模型广场"选择豆包系列模型
   - 点击"开通服务"
   - 免费额度：每月50万tokens（约等于免费）

3. **获取API密钥**
   - 进入"API密钥管理"
   - 点击"创建API Key"
   - 复制生成的API Key

#### 2. DeepSeek（深度求索）

1. **访问DeepSeek平台**
   - 打开 https://platform.deepseek.com
   - 注册/登录账号

2. **获取API密钥**
   - 进入"API Keys"页面
   - 点击"创建新的API Key"
   - 复制生成的API Key
   - 新用户注册赠送10元额度

3. **兼容OpenAI SDK**
   - DeepSeek API完全兼容OpenAI SDK格式
   - 可直接使用 `openai` Python库调用

#### 3. 超算DeepSeek

1. **访问超算中心**
   - 打开 https://api.scnet.cn
   - 注册账号

2. **获取API密钥**
   - 限时免费额度，注册即可使用
   - 按平台指引获取API Key

### 配置AI模型

编辑 `config.json`，在 `ai_models` 配置节中填入API密钥：

```json
{
  "ai_models": {
    "doubao": {
      "api_key": "你的豆包API_Key",
      "base_url": "https://ark.cn-beijing.volces.com/api/v3",
      "model": "doubao-lite-32k",
      "free_tokens": "每月50万tokens免费"
    },
    "deepseek": {
      "api_key": "你的DeepSeek_API_Key",
      "base_url": "https://api.deepseek.com",
      "model": "deepseek-chat",
      "free_tokens": "注册送10元额度"
    },
    "default": "deepseek"
  }
}
```

- `default` 字段指定默认使用的AI模型（可选值：`doubao` / `deepseek`）
- 未配置API Key时，系统自动返回预设的离线分析模板

### AI任务类型

| 任务类型 | 说明 | 应用场景 |
|----------|------|----------|
| `data_analysis` | 竞品数据分析 | 价格趋势、销量对比、市场定位 |
| `advice_generation` | 运营建议生成 | 价格策略、标题优化、推广建议 |
| `image_prompt` | 主图生成提示词 | 根据商品信息生成主图设计描述 |
| `product_optimization` | 商品优化建议 | 详情页布局、卖点提炼 |

### AI调用接口

**端点**: `POST /api/ai/chat`

**请求参数**:
```json
{
  "model": "deepseek",
  "task_type": "data_analysis",
  "query": "请分析以下竞品数据...",
  "params": {
    "productName": "示例商品",
    "category": "女装"
  }
}
```

**响应格式**:
```json
{
  "status": "success",
  "content": "AI分析结果文本...",
  "model_used": "deepseek",
  "task_type": "data_analysis"
}
```

### AI响应缓存

- 相同 `query + model` 组合缓存1小时
- 缓存命中时响应中 `status` 字段为 `"cached"`
- 所有AI服务不可用时自动返回预设分析模板（`status: "fallback"`）

### AI功能验证

1. **检查AI接口状态**
   ```bash
   curl -X POST http://localhost:5000/api/ai/chat \
     -H "Content-Type: application/json" \
     -d '{"model":"deepseek","task_type":"data_analysis","query":"测试"}'
   ```

2. **前端功能测试**
   - 竞品分析页：点击"AI深度分析"按钮
   - 运营建议页：输入商品链接后点击"分析"
   - 智能生成页：点击"AI优化文案"和"AI智能填充"

3. **降级模板验证**
   - 清空 `config.json` 中所有API Key
   - 重启服务
   - 调用AI功能应返回预设分析模板，UI功能不受影响

## 文件结构

```
电商网页/
├── smartec_complete.html      # 前端页面（已集成电商API和AI）
├── smartec_db.py              # 后端服务（已添加AI集成层）
├── config.json                # API配置文件（含AI密钥配置）
├── smartec_data.db            # SQLite数据库
└── README_电商API集成.md      # 本说明文档
```

## 注意事项

1. **API密钥安全**
   - 不要将 `config.json` 提交到公开仓库
   - 使用环境变量或密钥管理服务

2. **免费套餐监控**
   - 每月50次请求，合理使用缓存
   - 超出限制后自动降级，不影响基本功能
   - AI模型各有免费额度，注意用量

3. **本地开发**
   - 未配置API时使用本地数据或降级模板
   - 所有UI功能保持完整
   - 便于离线开发和测试

4. **扩展性**
   - 支持更换其他电商API和AI模型
   - 缓存和降级机制可复用
   - 前端状态指示器通用