# 问渊部署

本项目暂时使用Linux 服务器部署，用 Nginx 提供 Vue 前端并转发 FastAPI 请求。

1. **构建和启动**。在 `code/module4_frontend` 执行 `npm ci` 和 `npm run build`，只将生成的 `dist/` 内容放入网站目录。在服务器的 Python 虚拟环境里执行 `pip install .` 安装依赖，用 systemd 以非 root 用户托管 `python code/run.py --host 127.0.0.1 --port 8000`。
2. **配置 Nginx**。
3. **保护配置和数据**。参照 `.env.example` 在服务器创建 `.env`，文件归运行用户所有，权限设为 `600`。启用 DeepSeek 时填写 API 密钥并设置 `DEMO_MODE=false`，启用邀请码时填写 `BETA_INVITE_CODE`。

## 使用说明

本项目仍在完善，代码和部署说明仅供学习、演示和小范围内测参考。计划公开部署时，请先评估代码、依赖和服务器配置的安全性。内测请使用测试账号和测试数据，避免提交真实个人信息或复用其他服务的密码。
