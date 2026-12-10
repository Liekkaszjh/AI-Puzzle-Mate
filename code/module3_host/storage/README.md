# 存储模块 · SQLite

唯一实现入口为 `repository.py`。SQLite 使用外键、WAL 和事务；游戏写入通过版本号做乐观并发校验，冲突返回业务层处理。模型请求期间不占用数据库写事务。

数据库默认在根目录 `data/puzzle-mate.sqlite3`，可通过 `DATABASE_PATH` 设置。无需独立数据库服务。

核心表包括 `users`、`sessions`、`puzzles`、`games`、`messages` 和 `teammate_memories`。结构 v4 增加了 `registration_codes`（绑定会话与邮箱的验证码散列）、`rate_events`（限流记录）和 `model_leases`（模型调用并发状态）。

队友记忆只保留已公开的 `actor/kind/question/verdict`，与对话在同一事务提交。不是跨局画像或向量记忆。未登录 Cookie 只用于注册/登录与 CSRF，不能开始游戏。注册、登录和退出会轮换会话标识。密码使用带随机盐的 PBKDF2-SHA256 哈希，不保存明文。管理员只能通过本地脚本创建；禁用玩家会使其会话过期。

旧 JSON 题库可从根目录执行 `python scripts/import_puzzles.py` 导入。重复 ID 跳过，内存会话无法迁移。导入脚本不使用模型。

旧数据库启动时自动增加账号与角色相关列并建立邮箱唯一索引；迁移可重复执行，不删除已有数据。
