# 问渊 · AI Puzzle Mate

AI 海龟汤推理游戏。保留圆桌围坐展示，支持单人或多名 AI 队友合作（默认2位，可选1至3位）、已有题库与生成新题、对话判定、完整还原评分和刷新/重启恢复。

![产品封面](docs/assets/product-cover.png)

## 使用说明

本项目仍在完善，代码和部署说明仅供学习、演示和小范围内测参考。计划公开部署时，请先评估代码、依赖和服务器配置的安全性。内测请使用测试账号和测试数据，避免提交真实个人信息或复用其他服务的密码。

## 当前技术架构

| 部分 | 技术 | 目录 | 职责 |
| --- | --- | --- | --- |
| 出题模块 | LangGraph + DeepSeek | `code/module1_puzzles` | 题库 RAG → 规划 → 图谱辅助出题 → 审核 → 专门修改 |
| 队友模块 | DeepSeek | `code/module2_teammate` | 根据汤面与公开对话提问 |
| 汤主模块 | FastAPI + DeepSeek + SQLite | `code/module3_host` | 判题、评分、用户、回合、数据持久化 |
| 前端模块 | Vue 3 + Vite | `code/module4_frontend` | 游戏桌面、对话记录、评分展示 |

共用的模型客户端、接口协议和引擎装配分别放在 `code/llm.py`、`code/contracts.py`、`code/engine.py`。旧实现已归档至 `legacy/`。

新系统使用本地 FastAPI 与 SQLite。新玩家使用账号和密码注册，账号支持 3 到 30 位英文字母、数字、下划线和连字符，大小写视为相同。注册时昵称可选，登录后可恢复最近一局。旧账号迁移后可将原邮箱填在「账号」栏，继续使用原密码。管理员使用独立界面查看、搜索、修改和启用/禁用注册用户。暂不支持找回密码或多人实时房间。旧的 Supabase/原生 JS 技术栈说明已被本架构取代。

## 启动

需要 Python 3.11+、Node 22.12+。在项目根目录运行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
$env:COOKIE_SECURE = 'false' # 仅用于本地 HTTP 开发
.\.venv\Scripts\python.exe code/run.py --demo
```

首次使用管理端时，在项目根目录运行 `.\.venv\Scripts\python.exe scripts/create_admin.py --username admin`，按提示输入并确认管理员密码。管理员账号不能通过公开注册接口创建。管理员与玩家共用登录入口，登录后会进入各自界面。

另开终端启动前端：

```powershell
cd code/module4_frontend
npm ci
npm run dev
```

浏览器打开 <http://127.0.0.1:5173>。如需本地交互接口文档，设置 `API_DOCS=true` 后重启后端，即可访问 <http://127.0.0.1:8000/docs>。

离线演示无需模型密钥。接入真实模型时，在 `.env` 填写 `DEEPSEEK_API_KEY` 并设置 `DEMO_MODE=false`，随后正常启动后端。网页出题最多修改六次。规划和审核遇到格式错误时各可重试一次，单次出题总计最多十七次模型请求。同一账号同时最多调用模型一次，整个后端同时最多四次。

生产环境通过 HTTPS 提供服务，保留 `COOKIE_SECURE=true` 和 `API_DOCS=false`。使用反向代理时，将 `FORWARDED_ALLOW_IPS` 设为实际可信的代理地址，以便按客户端 IP 限流。过期的无对局会话和无会话访客自动回收。需要按创建时间清理旧对局时，设置 `GAME_RETENTION_DAYS` 为正整数。活跃会话的当前局会保留，默认值 `0` 保留对局历史。

内测时在服务器的 `.env` 设置 `BETA_INVITE_CODE`，重启后端即可启用邀请码入口。邀请码由内测用户共用，同一浏览器验证后七天内可进入网站。更换邀请码并重启后端会要求浏览器重新验证。

## 协作与验证

分工、依赖方向、接口字段、数据库表和已知范围详见 [架构与协作约定](docs/software/architecture.md)。前端可直接使用 [OpenAPI 快照](docs/software/openapi.json) 对接。建议按 frontend/backend/agents/model/storage 分支开发，经 PR 审查后合并。

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts/evaluate_teammates.py
cd code/module4_frontend
npm test
npm run build
```

`scripts/evaluate_teammates.py` 是队友提问质量的离线评测：默认演示模式、不联网，输出重复率、判题无关率、确认覆盖与每回合模型调用数，指标不达标时退出码为 1。加 `--live` 才对真实模型采样（需要 `.env` 配置 API Key 并关闭演示模式）。

Python 安装定义在 `pyproject.toml`，前端依赖锁定在 `package-lock.json`。数据库首次启动自动建立于 `data/`；重启保留，会话创建24小时后过期。JSON 题库可以运行 `python scripts/import_puzzles.py` 导入。四个 module 目录均为当前实现，旧代码在 `legacy/` 备查。

后端已验证依赖快照见 `requirements-dev.lock`。端到端联调在前端目录运行 `npm run test:e2e`（需要根目录 `.venv` 与 Chrome）；GitHub Actions 配置位于 `.github/workflows/ci.yml`。

CI 在推送代码、创建或更新 PR 时自动运行，也可从 GitHub 仓库的 **Actions → CI → Run workflow** 手动触发。后端任务检查 Python 测试、队友离线评测及 OpenAPI 快照；前端任务检查单元测试、生产构建和 Chrome 端到端测试。全部使用演示模式，无需配置 API 密钥。运行详情的 **Artifacts** 提供后端测试结果和浏览器报告、失败追踪及截图，保留 7 天。

## 项目文档

- [架构与协作约定](docs/software/architecture.md)
- [架构决策记录](docs/adr/README.md)
- [出题](code/module1_puzzles/README.md) / [队友](code/module2_teammate/README.md) / [汤主](code/module3_host/README.md) / [前端](code/module4_frontend/README.md)
- [需求分析](docs/requirements/functional_spec.md)
- [GitHub 协作流程](docs/mgmt/github_workflow.md)
- [项目管理](docs/mgmt/README.md)
- [产品介绍视频](promo-video/out/wenyuan-promo-final.mp4)
