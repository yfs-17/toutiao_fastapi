<div align="center">

# 头条新闻 App

**多 Agent + 三级 RAG 的智能新闻助手**

FastAPI · LangGraph · Milvus · Redis Stack · MySQL · Vue 3

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1.2-1C3C3C)
![Vue](https://img.shields.io/badge/Vue-3-4FC08D?logo=vue.js&logoColor=white)
![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Stack-DC382D?logo=redis&logoColor=white)
![Milvus](https://img.shields.io/badge/Milvus-Lite-00A1EA)

</div>

> 个人作品集 / 学习项目：核心功能已跑通，上线工程化持续进行中。  
> 项目中的新闻为教学示例数据，非真实新闻。

---

## 项目简介

这是一个「新闻浏览 + AI 问答」的全栈项目：

- 用户可以浏览新闻、按分类查看、搜索、收藏、查看浏览历史
- AI 助手可以回答新闻正文细节，也能管理收藏和浏览历史
- AI 采用 **Supervisor + 三个域子 Agent** 的多 Agent 架构
- 正文检索采用 **Query Rewrite → 向量 + BM25 → RRF → Rerank → 证据判断** 的三级 RAG 漏斗
- 前后端通过 **SSE** 实时返回 token、工具过程、检索进度和确认请求
- 支持 **QQ 邮箱验证码**注册、登录、验证码登录和重置密码

项目目标不是做商业产品，而是用较完整的工程实践展示：

- LangGraph 多 Agent 编排
- RAG 检索链路与证据不足重试
- SSE 流式输出与客户端中断
- 邮箱认证、Token 哈希存储
- 移动端 + 桌面端响应式前端

---

## 核心特性

### 1. 多 Agent 编排

```text
START
  └─ Guardrails
        └─ Supervisor
              ├─ news_agent      新闻浏览 / 搜索 / 正文检索
              ├─ account_agent   收藏 / 浏览历史
              └─ chitchat_agent  闲聊
```

- **前置 Guardrails**：规则过滤 + DeepSeek 结构化分类，拦截注入与越权类指令
- **Supervisor 路由**：根据用户意图和上一轮结果决定下一个子 Agent
- **循环 handoff**：news / account 完成后回到 Supervisor，支持「先查新闻、再收藏」跨域任务，最多 3 次调度
- **工具隔离**：每个子 Agent 只暴露本域工具，降低工具误选
- **消息隔离**：wrapper 只把子 Agent 最终回复写回主历史，避免 ToolMessage 污染上下文

### 2. 三级 RAG

```text
Query Rewrite
   → 向量检索 Top20 + BM25 Top20
   → RRF 融合
   → gte-rerank 精排 Top5
   → 证据充分性判断
        ├─ 不充分且尝试次数 < 2 → 带反馈回到 Rewrite
        └─ 充分 / 次数用尽 → Finalize
```

- **Query Rewrite**：结合最近对话历史，把「它 / 这条 / 那篇」改成独立查询
- **混合检索**：Milvus 向量召回 + 本地 BM25 关键词召回
- **RRF 融合**：按名次融合两路结果，不依赖分数量纲
- **Rerank**：DashScope `gte-rerank-v2` 精排
- **证据判断**：基于 rerank 分数阈值，不足时自动重写并二次检索
- **RAG 图隔离**：工具内用独立 `thread_id` + `TAG_NOSTREAM`，改写/判断过程不冒泡到聊天 SSE

### 3. SSE 流式与可中断

单接口 `POST /api/ai/chat` 返回 SSE 事件：

| 事件 | 含义 |
|---|---|
| `token` | 模型生成的文本片段 |
| `tool_start` | 工具开始执行 |
| `tool_end` | 工具执行结束 |
| `progress` | RAG 检索阶段进度 |
| `news` | 新闻卡片旁路数据 |
| `interrupt` | 需要用户二次确认 |
| `done` | 本轮结束 |
| `error` | 执行异常 |

前端使用 `AbortController` 实现「停止」按钮；客户端断开后，后端取消 LangGraph 执行并关闭异步迭代器。

### 4. QQ 邮箱认证

- 只允许 `@qq.com` / `@foxmail.com`
- 注册：邮箱 + 6 位验证码 + 密码（至少 8 位）
- 登录：邮箱 + 密码
- 忘记密码：邮箱验证码直接登录，或验证码重置密码
- 验证码：Redis 存哈希、5 分钟过期、最多尝试 5 次、发送冷却 60 秒、IP 每日限额
- Token：数据库只存 `sha256(token)`，明文只在登录响应返回一次
- 邮件：默认 `ConsoleSender`（打印到后端日志）；配置 SMTP 后可接 QQ 邮箱 SMTP / 阿里云 DirectMail / 腾讯云 SES

> 只有系统发件邮箱需要开启 SMTP 和授权码；注册用户只需要用自己的 QQ 邮箱收验证码，不需要任何配置。

### 5. 响应式前端

- Vue 3 + Vite + Vant + Pinia
- 移动端：顶部导航 + 会话抽屉 + 底部 TabBar
- 桌面端（`>= 1024px`）：AI 聊天页改为「左侧会话栏 + 右侧聊天区」
- Markdown 渲染使用 `marked` + `DOMPurify`

---

## 技术栈

| 层次 | 技术 |
|---|---|
| 后端框架 | FastAPI、Uvicorn |
| 数据库 | MySQL 8 + SQLAlchemy Async + aiomysql |
| 缓存 / Checkpoint | Redis Stack（RediSearch + RedisJSON） |
| 向量库 | Milvus Lite / Milvus Standalone |
| AI 编排 | LangChain 1.x、LangGraph 1.x |
| 对话模型 | DeepSeek Chat |
| Embedding | DashScope `text-embedding-v3`（1024 维） |
| Rerank | DashScope `gte-rerank-v2` |
| 关键词检索 | rank-bm25 + jieba |
| 前端 | Vue 3、Vite、Vant 4、Pinia、Vue Router |
| 邮件 | aiosmtplib（QQ SMTP / DirectMail / SES） |

---

## 架构

```text
Browser (Vue 3 + Vant)
   │ HTTP / SSE
   ▼
FastAPI
   ├─ /api/user/*       邮箱验证码注册 / 登录 / 重置密码
   ├─ /api/news/*       新闻浏览 / 搜索
   ├─ /api/favorite/*   收藏
   ├─ /api/history/*    浏览历史
   └─ /api/ai/*         AI 对话 + SSE
        │
        ▼
LangGraph 主图
   Guardrails → Supervisor → news_agent / account_agent / chitchat_agent
        │
        ├─ news 工具 → RAG 图
        │     rewrite → hybrid retrieve → grade → retry / finalize
        │
        ├─ account 工具 → 收藏 / 历史 / interrupt 二次确认
        │
        ├─ MySQL          用户 / 新闻 / 收藏 / 历史
        ├─ Redis Stack    checkpoint（DB0）/ 缓存与验证码（DB1）
        ├─ Milvus         新闻正文向量
        └─ DeepSeek / 百炼
```

### 主图与 RAG 图

- 主图：`ai/graph.py`
- Guardrails：`ai/guardrails.py`
- Supervisor：`ai/supervisor.py`
- 子 Agent 与 wrapper：`ai/subagents.py`
- 工具：`ai/tools.py`
- RAG 图：`ai/rag/graph.py`
- 混合检索：`ai/rag/retrieval.py`
- BM25 索引：`ai/rag/bm25.py`
- 精排：`ai/rag/rerank.py`
- 向量库封装：`ai/vector_store.py`

---

## 快速开始

### 1. 环境要求

- Python 3.13
- Node.js 20+
- MySQL 8
- Redis Stack（必须包含 RediSearch + RedisJSON）
- Milvus：默认使用 Milvus Lite，不需要 Docker；也可选 Milvus Standalone

### 2. 后端

```bash
git clone <your-repo-url>
cd toutiao_fastapi

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

#### 初始化 MySQL

```sql
CREATE DATABASE news_app CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
```

导入表结构和邮箱字段迁移：

```bash
mysql -u root -p news_app < sql/news_app.sql
mysql -u root -p news_app < sql/migrations/20261210_email_auth.sql
```

> 当前数据库连接在 `config/db_config.py` 中配置，请改成你本地 MySQL 的账号密码；后续计划迁移到环境变量。

#### 启动 Redis Stack

```bash
docker run -d --name toutiao-redis \
  -p 6379:6379 \
  --restart unless-stopped \
  redis/redis-stack-server:latest
```

- DB 0：LangGraph checkpoints
- DB 1：业务缓存 + 登录/注册验证码

#### 配置环境变量

```bash
cp .env.example .env
```

填写 `.env` 中的密钥和连接信息，详见下方「环境变量」。

#### 构建向量索引

默认使用 Milvus Lite，数据写入 `data/milvus_news.db`：

```bash
python scripts/build_index.py --dry-run
python scripts/build_index.py
```

如果使用 Docker Milvus Standalone：

```bash
docker compose -f docker/milvus/docker-compose.yml up -d
# .env 设置：
# NEWS_MILVUS_URI=http://127.0.0.1:19530
python scripts/build_index.py --rebuild
```

> 重建索引后需要重启 FastAPI，因为 BM25 是进程内快照；Milvus Lite 同一时间只允许一个进程持有数据库文件。生产/演示环境使用单 worker。

#### 启动后端

```bash
uvicorn main:app --host 127.0.0.1 --port 8000
```

### 3. 前端

```bash
cd vue/fastapi_vue
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

打开 `http://127.0.0.1:5173`，用 QQ 邮箱注册后登录。

前端 API 地址在 `vue/fastapi_vue/src/config/api.js`，默认 `http://127.0.0.1:8000`。

### 4. 邮箱验证码

开发环境默认：

```env
MAIL_ENABLED=false
```

验证码不会真实发邮件，而是打印到后端日志：

```text
[DEV EMAIL] 注册验证码 -> xxx@qq.com: 123456（5 分钟内有效）
```

要真实发信，配置 QQ 邮箱 SMTP：

```env
MAIL_ENABLED=true
SMTP_HOST=smtp.qq.com
SMTP_PORT=465
SMTP_USER=你的发件QQ邮箱
SMTP_PASSWORD=QQ邮箱SMTP授权码
SMTP_FROM=你的发件QQ邮箱
SMTP_FROM_NAME=头条新闻
SMTP_USE_SSL=true
SMTP_START_TLS=false
```

- `SMTP_PASSWORD` 是授权码，不是 QQ 登录密码
- 注册用户只需要能收邮件，不需要开启 SMTP
- QQ 个人邮箱有发信频率限制；正式上线可替换为阿里云 DirectMail / 腾讯云 SES / 腾讯企业邮

---

## 环境变量

| 变量 | 说明 | 示例 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek 对话模型 Key | `sk-...` |
| `DASHSCOPE_API_KEY` | 百炼 Embedding / Rerank Key | `sk-...` |
| `NEWS_MILVUS_URI` | Milvus 地址或 Lite 文件路径 | `data/milvus_news.db` |
| `AI_REDIS_URL` | LangGraph checkpoint Redis | `redis://127.0.0.1:6379/0` |
| `MAIL_ENABLED` | 是否启用真实 SMTP；`false` 打印日志 | `false` |
| `SMTP_HOST` | SMTP 服务器 | `smtp.qq.com` |
| `SMTP_PORT` | SMTP 端口 | `465` |
| `SMTP_USER` | 系统发件邮箱 | `xxx@qq.com` |
| `SMTP_PASSWORD` | SMTP 授权码 | `***` |
| `SMTP_FROM` | 发件地址，通常同 `SMTP_USER` | `xxx@qq.com` |
| `SMTP_FROM_NAME` | 发件人名称 | `头条新闻` |
| `SMTP_USE_SSL` | 是否使用 SSL | `true` |
| `SMTP_START_TLS` | 是否使用 STARTTLS | `false` |

> 不要提交 `.env`。仓库只保留 `.env.example`。

---

## 主要接口

### 用户认证

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/user/send-code` | 发送邮箱验证码，`purpose`: `register` / `login` / `reset` |
| `POST` | `/api/user/register` | QQ 邮箱 + 验证码 + 密码注册 |
| `POST` | `/api/user/login` | QQ 邮箱 + 密码登录 |
| `POST` | `/api/user/login-by-code` | 邮箱验证码直接登录 |
| `POST` | `/api/user/reset-password` | 邮箱验证码重置密码 |
| `GET` | `/api/user/info` | 当前用户信息 |
| `POST` | `/api/user/logout` | 退出登录 |

### 新闻与账户

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/news/categories` | 新闻分类 |
| `GET` | `/api/news/list` | 分类新闻列表 |
| `GET` | `/api/news/detail` | 新闻详情 |
| `GET` | `/api/favorite/list` | 收藏列表 |
| `POST` | `/api/favorite/add` | 收藏新闻 |
| `DELETE` | `/api/favorite/remove` | 取消收藏 |
| `GET` | `/api/history/list` | 浏览历史 |
| `DELETE` | `/api/history/delete` | 删除浏览记录 |

### AI 对话

| 方法 | 路径 | 说明 |
|---|---|---|
| `POST` | `/api/ai/chat` | SSE 对话接口；请求体 `{ conversationId, message }` 或 `{ conversationId, resume }` |
| `GET` | `/api/ai/conversations` | 会话列表 |
| `POST` | `/api/ai/conversations` | 新建会话 |
| `GET` | `/api/ai/conversations/{id}/messages` | 会话历史 |
| `DELETE` | `/api/ai/conversations/{id}` | 删除会话 |

SSE 事件类型见「核心特性 → SSE 流式与可中断」。

---

## 项目结构

```text
toutiao_fastapi/
├─ ai/
│  ├─ agent.py              # 主图单例 + Redis checkpointer
│  ├─ graph.py              # 主图组装
│  ├─ guardrails.py         # 输入安全检查
│  ├─ supervisor.py         # 意图路由
│  ├─ subagents.py          # 三个域子 Agent + wrapper
│  ├─ tools.py              # 新闻/账户工具
│  ├─ prompts.py            # 各类提示词
│  ├─ embedding.py          # DashScope embedding
│  ├─ vector_store.py       # Milvus 封装
│  ├─ chunking.py           # 正文切片
│  └─ rag/
│     ├─ graph.py           # 三级 RAG 图
│     ├─ retrieval.py       # 混合检索 + RRF
│     ├─ bm25.py            # 本地 BM25 索引
│     └─ rerank.py          # DashScope rerank
├─ routers/                 # FastAPI 路由
├─ crud/                    # SQLAlchemy 查询
├─ models/                  # ORM 模型
├─ schemas/                 # 请求/响应模型
├─ cache/                   # 业务缓存
├─ utils/
│  ├─ email.py              # 邮件发送抽象
│  ├─ verification.py       # 验证码 Redis 存储/校验
│  ├─ auth.py               # Token 鉴权
│  └─ security.py           # 密码哈希
├─ scripts/build_index.py   # 离线向量索引构建
├─ sql/
│  ├─ news_app.sql          # 表结构
│  └─ migrations/           # 邮箱认证字段迁移
├─ docker/milvus/           # Milvus Standalone compose
├─ vue/fastapi_vue/         # Vue 3 前端
├─ .env.example
└─ DEPLOYMENT_PLAN.md       # 上线部署与作品集规划
```

---

## 设计取舍

- **单体而不是微服务**：个人作品集规模，单体 + 清晰分层足够；先保证可维护、可测试、可部署。
- **Milvus Lite 而不是集群**：2C4G 单机演示场景下，Lite 省掉 etcd/MinIO 的内存；通过 `NEWS_MILVUS_URI` 可切换 Standalone。
- **子 Agent 而不是单 Agent**：工具按域隔离，降低 12 个工具混用时的误选率；通过 wrapper 保持主历史干净。
- **RAG 图独立**：`retrieve_news_content` 工具内部调用独立 RAG 图，用 `TAG_NOSTREAM` 隔离内部 token 与 checkpoint namespace。
- **Token 哈希存储**：数据库只存 `sha256(token)`，降低泄库风险。
- **QQ 邮箱认证**：注册/验证码登录/重置密码统一使用 QQ 邮箱，验证码 Redis 哈希存储并限制频率。

---

## 当前状态与 Roadmap

### 已完成

- [x] Supervisor + 3 子 Agent + Guardrails
- [x] 三级 RAG：Rewrite + 向量/BM25 + RRF + gte-rerank + 证据重试
- [x] SSE 流式、工具事件、检索进度、新闻卡片、interrupt 确认
- [x] 前端停止按钮与后端取消执行链
- [x] 桌面端响应式两栏布局，移动端保持原样
- [x] QQ 邮箱注册 / 登录 / 验证码登录 / 重置密码
- [x] 只允许 QQ 邮箱、Token 哈希存储
- [x] 邮箱字段迁移 + `.env.example`
- [x] 真实 QQ SMTP 发信验证

### 进行中 / 计划中

- [ ] `config/settings.py` 统一配置管理
- [ ] 关闭 `DEBUG_MODE` 与 SQL echo
- [ ] CORS 白名单、安全响应头
- [ ] 登录/聊天限流、输入长度限制
- [ ] LLM 超时、重试、每日 token 配额与成本统计
- [ ] pytest 单元/集成测试
- [ ] GitHub Actions CI
- [ ] `Dockerfile`、`docker-compose.prod.yml`、Nginx 配置
- [ ] `/healthz`、结构化日志、Sentry、指标
- [ ] RAG 评测集与路由评测
- [ ] typed handoff + final synthesizer

详细部署与学习计划见 [DEPLOYMENT_PLAN.md](DEPLOYMENT_PLAN.md)。

---

## 已知限制

- 新闻内容为教学示例数据，篇幅较短，当前每篇基本只切出一个 chunk
- Milvus Lite 是进程内文件库，只适合单 worker；不能横向扩展
- BM25 是进程内快照，重建索引后需要重启 API
- 新闻卡片由 SSE 旁路推送，未写入 checkpoint，刷新页面后卡片不保留
- Guardrails 的 LLM 分类失败时是 fail-open
- 当前尚未加入完整的生产级限流、审计、测试与可观测性
- QQ 个人邮箱 SMTP 有发信频率限制，正式上线建议换事务邮件服务
- 前端 token 目前存在 localStorage，后续可改 HttpOnly Cookie / BFF

---

## 说明

- 本项目为个人学习与作品集项目，新闻数据为示例内容
- 不包含真实新闻版权内容
- 生产部署前请完成 `DEPLOYMENT_PLAN.md` 中的 P0 工程化项

如果这个项目对你有帮助，欢迎 Star ⭐

