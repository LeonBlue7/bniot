# 运行手册

## 服务概述

| 服务 | 端口 | 描述 |
|------|------|------|
| Nginx | 80/443 | 反向代理 |
| Backend | 5000 | FastAPI 服务 |
| PostgreSQL (TimescaleDB) | 5432 | 时序数据库 |
| Redis | 6379 | 缓存/Session |
| EMQX | 1883/8883/8083/8084/18083 | MQTT Broker |

---

## 一键部署

### 快速部署脚本（推荐）

项目提供一键部署脚本，自动完成环境检查、前端构建、服务部署和健康验证：

```bash
# 克隆项目
git clone <repository-url>
cd bniot

# 执行一键部署脚本
./scripts/deploy.sh
```

部署脚本会自动：
1. ✅ 检查 Docker 环境
2. ✅ 检查并生成环境变量配置
3. ✅ 检查 SSL 证书
4. ✅ 构建前端生产版本
5. ✅ 部署 Docker 服务
6. ✅ 执行健康检查
7. ✅ 自动创建默认管理员用户

### 手动部署

```bash
# 1. 配置环境变量
cp .env.example .env
vi .env  # 编辑配置

# 2. 构建前端
cd frontend && npm install && npm run build && cd ..

# 3. 启动服务
docker-compose up -d --build

# 4. 检查服务状态
docker-compose ps
```

### 部署完成后访问

- 前端：https://www.jxbonner.cloud
- API 文档：https://www.jxbonner.cloud/api/docs
- EMQX Dashboard：http://服务器IP:18083

**默认登录凭据**：
- 用户名：`admin`
- 密码：`admin123`（可通过 `DEFAULT_ADMIN_PASSWORD` 环境变量自定义）

> ⚠️ **安全提示**: 请在生产环境修改默认密码！

---

## 常见部署问题与解决方案

### 问题 1: 登录 API 返回 500 错误

**症状**: 登录时显示 "Request failed with status code 500"

**原因**: passlib 1.7.4 与 bcrypt 4.x 版本不兼容

**解决方案**: 已在 `requirements.txt` 中锁定 bcrypt 版本为 3.x

```bash
# 重新构建后端镜像
docker-compose build backend
docker-compose up -d backend
```

### 问题 2: 数据库密码认证失败

**症状**: 后端日志显示 `password authentication failed for user "bniot"`

**原因**: 数据库用户密码与 `.env` 中的密码不一致

**解决方案**: 使用诊断脚本重置密码

```bash
./scripts/diagnose.sh password
```

或手动执行：

```bash
source .env
docker exec -it bniot-postgres psql -U bniot -d bniot -c \
  "ALTER USER bniot WITH PASSWORD '${POSTGRES_PASSWORD}';"
```

### 问题 3: 默认用户不存在

**症状**: 登录返回 401 "用户名或密码错误"，数据库用户表为空

**原因**: 数据库初始化脚本未执行（数据目录已存在）

**解决方案**: 使用诊断脚本创建用户

```bash
./scripts/diagnose.sh user
```

**自动修复**: 后端启动时会自动检查并创建默认用户

### 问题 4: 登录速率限制触发

**症状**: 登录返回 429 "登录尝试过于频繁"

**原因**: 多次登录失败触发 Redis 速率限制（5 次/5 分钟）

**解决方案**: 清除速率限制

```bash
./scripts/diagnose.sh rate-limit
```

或手动执行：

```bash
source .env
docker exec -it bniot-redis redis-cli -a "${REDIS_PASSWORD}" \
  KEYS "rate_limit:*" | xargs -I {} docker exec -i bniot-redis \
  redis-cli -a "${REDIS_PASSWORD}" DEL "{}"
```

---

## 诊断工具

### 使用诊断脚本

```bash
# 查看帮助
./scripts/diagnose.sh help

# 检查所有服务健康状态
./scripts/diagnose.sh health

# 清除登录速率限制
./scripts/diagnose.sh rate-limit

# 检查并创建默认用户
./scripts/diagnose.sh user

# 重置数据库密码
./scripts/diagnose.sh password

# 执行所有诊断和修复
./scripts/diagnose.sh all
```

### 手动健康检查

```bash
# 后端健康检查
curl https://jxbonner.cloud/health

# PostgreSQL 检查
docker exec bniot-postgres pg_isready -U bniot

# Redis 检查
source .env
docker exec bniot-redis redis-cli -a "${REDIS_PASSWORD}" ping

# EMQX 检查
docker exec bniot-emqx emqx ctl status
```

---

## 更新部署

```bash
# 拉取最新代码
git pull origin main

# 重新构建并部署
docker-compose build backend
docker-compose up -d backend

# 验证服务
docker-compose ps
docker logs bniot-backend --tail 20
```

---

## 租户数据迁移（生产）

适用于 2026-12-11 的租户隔离改动：按区域拆分租户（景德镇电信 / 上饶电信）、admin 成为系统管理员。
脚本位于 `scripts/`，在服务器 `/opt/bniot` 目录下执行。

> 状态：2026-12-11 已在生产执行完成（景德镇电信 170 台、上饶电信 197 台）。以下步骤保留，供回滚和以后类似迁移参考。
>
> 服务器上仓库和 Docker 归 root 所有，git 与 docker 命令都需要 `sudo`。

> 设备按 IMEI 前缀划分：前缀 86431708 的 197 台归上饶电信，其余 170 台归景德镇电信（2026-12-11 确认）。
> 脚本内含设备数量校验（景德镇 170 台、上饶 197 台）。
> 如果执行时数量不同，脚本会中止且不产生任何改动，此时应先核对设备归属再决定是否调整脚本。

```bash
# 1. 备份数据库（必须）。文件约 760MB，写入备份卷
sudo docker exec bniot-postgres pg_dump -U bniot bniot \
  | sudo tee /opt/bniot/volumes/postgres/backups/pre_tenant_migration_$(date +%Y%m%d_%H%M).sql > /dev/null

# 2. 拉取代码并执行表结构迁移（新增 users.is_system_admin、pending_devices 表）
sudo git pull
sudo docker compose run --rm --no-deps --entrypoint alembic backend upgrade head

# 3. 迁移前检查（只读），确认租户、用户、分区、设备数量与预期一致
sudo docker exec -i bniot-postgres psql -U bniot -d bniot < scripts/migrate_tenants_precheck.sql

# 4. 执行数据迁移（单事务，校验失败自动回滚）
sudo docker exec -i bniot-postgres psql -U bniot -d bniot -v ON_ERROR_STOP=1 < scripts/migrate_tenants.sql

# 5. 重启后端并验证
sudo docker compose restart backend
sudo docker logs bniot-backend --tail 50
```

验证方式：用 admin、jdzdx、srdx 分别登录，仪表盘设备总数应分别为 367、170、197；
jdzdx 打开上饶设备详情应返回 404。

回滚（需同时回退后端代码，否则系统管理员将看不到任何设备）：

```bash
sudo docker exec -i bniot-postgres psql -U bniot -d bniot -v ON_ERROR_STOP=1 < scripts/migrate_tenants_rollback.sql
```

说明：
- 不迁移 `device_data.tenant_id`（TimescaleDB 压缩分片的 segmentby 列无法更新）；时序数据一律按设备 IMEI 过滤。
- 迁移后新上线的未知设备进入"待注册设备"列表，不再自动建档；由系统管理员审核后入网。
- 前端 `frontend/dist` 为构建产物并纳入版本管理，发布前需重新构建并提交。

---

## 备份与恢复

### 数据库备份

```bash
# 手动备份
docker exec bniot-postgres pg_dump -U bniot bniot > backup_$(date +%Y%m%d).sql

# 自动备份（cron）
0 2 * * * cd /opt/bniot && docker exec bniot-postgres pg_dump -U bniot bniot > /opt/bniot/backups/backup_$(date +\%Y\%m\%d).sql
```

### 数据库恢复

```bash
# 从备份恢复
cat backup_20260415.sql | docker exec -i bniot-postgres psql -U bniot bniot
```

---

## 服务管理

### 启动/停止/重启

```bash
# 启动所有服务
docker-compose up -d

# 停止所有服务
docker-compose down

# 重启所有服务
docker-compose restart

# 重启单个服务
docker-compose restart backend
docker-compose restart nginx
```

### 查看日志

```bash
# 查看所有日志
docker-compose logs -f

# 查看特定服务日志
docker-compose logs -f backend
docker-compose logs -f emqx

# 查看最近 50 行
docker logs bniot-backend --tail 50
```

### 更新 SSL 证书

证书文件统一放在项目根目录 `ssl/`，nginx 与 EMQX 均挂载该目录：

| 文件 | 用途 |
|------|------|
| `jxbonner.cloud_bundle.pem` | 服务器证书 + 中间证书链（含私钥配对） |
| `jxbonner.cloud.key` | 私钥 |

1. 替换 `ssl/` 下的证书文件（保持文件名不变）
2. 重载 Nginx（无需中断服务）：
   ```bash
   docker exec bniot-nginx nginx -t && docker exec bniot-nginx nginx -s reload
   ```
3. 重建 EMQX 容器（证书路径通过 compose 环境变量传入，`restart` 不会重新读取环境变量）：
   ```bash
   docker-compose up -d emqx
   ```
4. 验证各端口实际下发的证书有效期：
   ```bash
   echo | openssl s_client -connect www.jxbonner.cloud:443  -servername www.jxbonner.cloud 2>/dev/null | openssl x509 -noout -dates
   echo | openssl s_client -connect www.jxbonner.cloud:8084 -servername www.jxbonner.cloud 2>/dev/null | openssl x509 -noout -dates
   echo | openssl s_client -connect www.jxbonner.cloud:8883 -servername www.jxbonner.cloud 2>/dev/null | openssl x509 -noout -dates
   ```

> EMQX 的 8883（MQTT over TLS）与 8084（WSS）监听器证书由 `docker-compose.yml` 中的
> `EMQX_LISTENERS__{SSL,WSS}__DEFAULT__SSL_OPTIONS__{CACERTFILE,CERTFILE,KEYFILE}` 指定，
> 未配置时 EMQX 会回退到不存在的 `etc/certs/cacert.pem`，导致 TLS 握手失败。

---

## 安全配置清单

| 配置项 | 要求 | 检查方法 |
|--------|------|----------|
| POSTGRES_PASSWORD | 强密码，非示例值 | 检查 .env |
| REDIS_PASSWORD | 强密码，非示例值 | 检查 .env |
| JWT_SECRET | 随机字符串，至少 32 位 | 检查 .env |
| DEFAULT_ADMIN_PASSWORD | 生产环境修改默认值 | 部署后修改 |
| SSL 证书 | 有效证书文件 | 检查 ssl/ 目录 |

---

## 回滚流程

```bash
# 1. 查看最近提交
git log --oneline -5

# 2. 回滚到指定版本
git checkout <commit-hash>

# 3. 重新构建部署
docker-compose build backend
docker-compose up -d backend

# 4. 验证
docker-compose ps
docker logs bniot-backend --tail 20
```

---

## 监控端点

| 端点 | URL | 说明 |
|------|-----|------|
| 后端健康 | `/health` | 服务状态 |
| API 文档 | `/api/docs` | Swagger UI |
| EMQX Dashboard | `:18083` | MQTT 管理 |

---

## 联系支持

遇到问题请按以下顺序排查：
1. 使用诊断脚本 `./scripts/diagnose.sh all`
2. 查看服务日志 `docker logs bniot-backend --tail 50`
3. 检查环境变量配置
4. 联系技术支持