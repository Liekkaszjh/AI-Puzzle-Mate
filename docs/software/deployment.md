# 问渊部署指南

以单台 Ubuntu 云服务器为例。Nginx 提供 Vue 静态页面，并将 `/api/` 转发给本机 FastAPI。账号和对局保存在 SQLite 中，AI 功能使用 DeepSeek API。

## 1. 构建并上传

在本地项目根目录执行。前端构建使用 Node.js 22.12 或更新的 LTS 版本。将 `SERVER_IP` 换成服务器地址。 [Vite 7 环境要求](https://v7.vite.dev/guide/migration)

```powershell
Push-Location code/module4_frontend
npm ci
npm run build
Pop-Location
tar.exe -czf ai-puzzle-mate.tar.gz --exclude=node_modules --exclude=__pycache__ code scripts pyproject.toml .env.example
scp ai-puzzle-mate.tar.gz root@SERVER_IP:/root/
```

## 2. 配置后端

以下命令在服务器的 root SSH 窗口运行。示例将项目放在 `/opt/ai-puzzle-mate`。Python 需要 3.11 或以上。

```bash
apt update
apt install -y nginx python3-venv curl
mkdir -p /opt/ai-puzzle-mate
tar -xzf /root/ai-puzzle-mate.tar.gz -C /opt/ai-puzzle-mate
cd /opt/ai-puzzle-mate
python3 -m venv .venv
.venv/bin/python -m pip install .
cp -n .env.example .env
nano .env
```

在 `.env` 填写 `DEEPSEEK_API_KEY` 并设置 `DEMO_MODE=false`。仅使用演示题时可保留 `DEMO_MODE=true`。内测时填写 `BETA_INVITE_CODE`，留空则直接进入登录页。保留 `COOKIE_SECURE=true`，并在测试注册和登录前配置 HTTPS。

```bash
id -u puzzle-mate >/dev/null 2>&1 || useradd --system --user-group --shell /usr/sbin/nologin puzzle-mate
mkdir -p data /var/www/ai-puzzle-mate
chown puzzle-mate:puzzle-mate .env data
chmod 600 .env
cp -a code/module4_frontend/dist/. /var/www/ai-puzzle-mate/
```

将下面的内容保存为 `/etc/systemd/system/ai-puzzle-mate.service`。如果同名服务已通过 `systemd-run` 启动，先停止该服务。

```ini
[Unit]
Description=AI Puzzle Mate
After=network.target

[Service]
User=puzzle-mate
WorkingDirectory=/opt/ai-puzzle-mate
Environment=FORWARDED_ALLOW_IPS=127.0.0.1
ExecStart=/opt/ai-puzzle-mate/.venv/bin/python /opt/ai-puzzle-mate/code/run.py --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now ai-puzzle-mate
curl -fsS http://127.0.0.1:8000/api/health
```

## 3. 配置 Nginx 和 HTTPS

将下面的配置保存为 `/etc/nginx/sites-available/ai-puzzle-mate`。把 `SERVER_NAME` 换成域名或公网 IP。`proxy_pass` 的地址末尾省略斜杠，以保留 `/api/` 前缀。 [Nginx 转发规则](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)

```nginx
server {
    listen 80;
    server_name SERVER_NAME;
    root /var/www/ai-puzzle-mate;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }
}
```

```bash
ln -sfn /etc/nginx/sites-available/ai-puzzle-mate /etc/nginx/sites-enabled/ai-puzzle-mate
nginx -t && systemctl reload nginx
```

安全组放行 TCP 80 和 443，SSH 端口按管理需要限来源。8000 只在本机监听。有域名时，先把域名解析到服务器，再用 Certbot 的 Nginx 插件签发证书并开启 HTTP 跳转。仅有公网 IP 时，也可申请免费的 IP 证书并配置自动续期。 [Ubuntu 证书配置](https://ubuntu.com/server/docs/how-to/security/obtain-tls-certificates/) · [Let’s Encrypt 公网 IP 证书](https://letsencrypt.org/2026/03/11/shorter-certs-certbot)

如果沿用公网 IP 的 HTTP 内测部署，将 `.env` 中的 `COOKIE_SECURE` 设为 `false` 并重启后端。HTTP 下密码、邀请码和登录会话会明文传输，请使用专用测试密码。 [OWASP 传输安全指南](https://cheatsheetseries.owasp.org/cheatsheets/Transport_Layer_Security_Cheat_Sheet.html#use-tls-for-all-pages)

## 4. 验收和更新

- `/api/health` 应返回 `{"status":"ok"}`。若启动失败，用 `journalctl -u ai-puzzle-mate -n 50 --no-pager` 查看日志。
- 打开首页验证邀请码（如已启用）、注册、登录和开局。开启 DeepSeek 时，再生成一道新题。
- 更新时重新构建并上传，覆盖代码和静态文件，保留服务器的 `.env`、`.venv` 和 `data/`。依赖有变化时重新执行 `.venv/bin/python -m pip install .`，然后重启 `ai-puzzle-mate` 并重新检查。
