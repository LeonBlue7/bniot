# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目概述

空调节能管理系统物联网项目（BNIoT）- 用于智能空调设备的远程监控、能耗管理和节能控制。

核心业务逻辑由嵌入式程序实现（温度控制、定时开关等节能策略），UI端主要实现参数调整、数据查看、数据分析统计、远程操控设置。

## 技术栈

### 后端
- **FastAPI** - Python 异步 Web 框架
- **SQLAlchemy** - 异步 ORM
- **TimescaleDB** - PostgreSQL 时序数据库扩展
- **Redis** - 缓存、Session、CSRF Token 存储
- **EMQX** - MQTT 消息代理
- **Alembic** - 数据库迁移工具

### 前端
- **Vue 3** - 渐进式 JavaScript 框架
- **TypeScript** - 类型安全
- **Ant Design Vue** - UI 组件库
- **ECharts** - 数据可视化图表
- **Pinia** - 状态管理
- **Vite** - 构建工具

### 基础设施
- **Docker & Docker Compose** - 容器化部署
- **Nginx** - 反向代理
- **SSL/TLS** - HTTPS 加密

## 开发工作流

严格遵循 **everything-claude-code** 工作流进行开发：
- 使用 `/everything-claude-code:plan` 进行实现规划
- 使用 `/everything-claude-code:tdd` 进行测试驱动开发
- 使用 `/everything-claude-code:code-review` 进行代码审查
- 使用 `/everything-claude-code:e2e` 进行端到端测试
- 使用 `/everything-claude-code:verify` 进行验证
- 使用 `/everything-claude-code:update-docs` 提交前同步更新相关技术文档

## 文档同步机制

为确保代码与技术文档保持同步，项目采用三层文档同步机制：

### 1. Git Hooks（推荐）

每次 `git commit` 前自动检查文档同步状态：

```bash
# 安装 Git Hooks
./scripts/install-hooks.sh
```

安装后，每次提交会自动检查以下内容：
- `.env.example` → `docs/ENV.md`
- `frontend/package.json` → `docs/CONTRIBUTING.md`
- `backend/app/*` → `docs/CODEMAPS/backend.md`
- `frontend/src/*` → `docs/CODEMAPS/frontend.md`
- `docker-compose.yml` → `docs/RUNBOOK.md`
- `CLAUDE.md` / 项目配置 → `README.md`

### 2. Claude Code Hooks

在 Claude Code 配置文件 `~/.claude/settings.json` 中添加：

```json
{
  "hooks": {
    "PreCommit": [
      {
        "command": "/everything-claude-code:update-docs",
        "description": "提交前自动更新文档"
      }
    ]
  }
}
```

### 3. 手动更新

当文档检查失败时，执行：

```bash
# 或通过 Claude Code 命令
claude /everything-claude-code:update-docs
```

### 文档目录结构

```
docs/
├── ARCHITECTURE_PLAN.md   # 技术架构规划
├── CONTRIBUTING.md         # 贡献指南
├── ENV.md                  # 环境变量文档
├── RUNBOOK.md              # 运行手册
└── CODEMAPS/
    ├── backend.md          # 后端代码结构
    └── frontend.md         # 前端代码结构
```

### 文档更新规则

- **自动更新**：从源代码生成，使用 `<!-- AUTO-GENERATED -->` 标记
- **手动维护**：技术决策、架构说明等人工编写内容
- **更新触发**：源文件修改时间 > 文档修改时间时触发更新提示

## UI 设计规范

前端界面（管理后台和小程序）必须使用 **frontend-design** 插件进行设计：
- 使用 `/frontend-design:frontend-design` 命令
- 避免 AI 生成的千篇一律的 UI 设计
- 注重用户体验和视觉差异化

## Docker 开发环境

项目开发和生产环境统一使用 Docker：
- 所有服务必须在 Docker 容器中运行
- 避免"我本地能跑"的环境差异问题
- 确保 Docker 配置与生产环境一致
- 本地开发使用 `docker-compose`，生产使用对应部署配置

## 服务器与域名配置

- **生产服务器**：腾讯云轻量级应用服务器，Ubuntu 22.04 LTS
- **域名**：www.jxbonner.cloud（已备案）
- **小程序域名**：
  - request合法域名：`https://jxbonner.cloud`、`https://jxbonner.cloud:5000`
  - socket合法域名：`wss://www.jxbonner.cloud:8084`
- **SSL证书**：存放在项目根目录 `ssl/` 文件夹下

## SSH 登录生产服务器

### 服务器信息

- **服务器地址**：`www.jxbonner.cloud` 或服务器 IP
- **用户名**：`ubuntu`
- **密码**：`lan.feng527`

### SSH 登录命令

```bash
# 直接 SSH 登录
ssh ubuntu@www.jxbonner.cloud

# 使用 sshpass 自动输入密码
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud

# 带命令执行
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud "cd /opt/bniot && sudo git pull"
```

### 常用运维命令

```bash
# 进入项目目录
cd /opt/bniot

# 查看服务状态
sudo docker-compose ps

# 重启服务
sudo docker-compose restart backend

# 查看日志
sudo docker logs bniot-backend --tail 100

# 更新部署
sudo git pull && sudo docker-compose restart backend
```

## 双远程仓库配置

项目同时推送到两个 Git 远程仓库（国内 + 国际）：

### 仓库地址

| 平台 | 地址 | 用途 |
|------|------|------|
| **GitHub** | `git@github.com:LeonBlue7/bniot.git` | 国际备份、主要开发 |
| **Gitee** | `git@gitee.com:leon_blue/bniot.git` | 国内镜像、服务器拉取源 |

### Git 配置

```bash
# 查看当前配置
git remote -v

# 配置双 push（一次性推送到两个仓库）
git remote set-url --add --push origin git@github.com:LeonBlue7/bniot.git
git remote set-url --add --push origin git@gitee.com:leon_blue/bniot.git
```

当前配置结果：
```
origin  git@github.com:LeonBlue7/bniot.git (fetch)
origin  git@gitee.com:leon_blue/bniot.git (push)
origin  git@github.com:LeonBlue7/bniot.git (push)
```

### 推送说明

- `git push origin main` - 同时推送到 GitHub 和 Gitee
- fetch 只从 GitHub 拉取（国际源优先）
- 生产服务器从 Gitee 拉取（国内访问更快）

### 重要注意事项

1. **服务器部署**：服务器配置从 Gitee 拉取代码，国内访问更稳定
2. **同步推送**：本地推送自动同步到两个仓库，无需手动分开推送
3. **冲突处理**：如服务器有本地修改，需先 `git checkout -- <files>` 再拉取

## 自动化部署与测试闭环

代码推送后，自动执行以下工作流，实现开发→部署→测试→修复的完整闭环：

### 工作流程

```
┌─────────────────────────────────────────────────────────────────────┐
│                        开发端（本地）                                  │
├─────────────────────────────────────────────────────────────────────┤
│  1. 功能开发 / Bug修复                                               │
│  2. 本地验证（build + test + lint）                                  │
│  3. 提交代码 + 文档同步检查                                           │
│  4. git push → GitHub + Gitee                                        │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        生产服务器（远程）                              │
├─────────────────────────────────────────────────────────────────────┤
│  5. SSH 登录服务器                                                   │
│  6. 拉取最新代码（git pull from Gitee）                              │
│  7. 根据变更类型执行操作：                                            │
│     • 后端代码变更 → docker-compose restart backend                  │
│     • 前端代码变更 → npm build + 更新静态文件                         │
│     • 数据库迁移 → alembic upgrade head                              │
│     • 配置变更 → 重启相关服务                                         │
│  8. 检查服务状态（docker-compose ps）                                 │
│  9. 查看启动日志（docker logs --tail 50）                            │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────────┐
│                        E2E 测试（本地）                                │
├─────────────────────────────────────────────────────────────────────┤
│  10. 运行生产环境 E2E 测试                                            │
│      npx playwright test --project=chromium                          │
│      BASE_URL=https://www.jxbonner.cloud                             │
│  11. 分析测试结果                                                    │
│      • 通过 → 功能实现完成，闭环结束                                  │
│      • 失败 → 记录 Bug，回到步骤 1                                    │
│  12. Bug 修复后重新推送，重复闭环                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### 执行命令

**推送后自动执行**（由 Claude Code 自动完成）：

```bash
# 步骤 5-6: SSH 登录并拉取代码
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud "cd /opt/bniot && sudo git pull"

# 步骤 7: 根据变更类型重启服务
# 后端变更
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "cd /opt/bniot && sudo docker-compose restart backend"

# 前端变更
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "cd /opt/bniot/frontend && sudo docker-compose restart frontend"

# 全量部署（重大变更）
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "cd /opt/bniot && sudo docker-compose restart"

# 步骤 8-9: 检查服务状态和日志
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "sudo docker-compose ps && sudo docker logs bniot-backend --tail 50"
```

**本地 E2E 测试**：

```bash
# 步骤 10: 运行生产环境 E2E 测试
cd frontend
npx playwright test --project=chromium \
  --base-url=https://www.jxbonner.cloud

# 可选：生成测试报告
npx playwright show-report
```

### 变更类型判断规则

| 变更文件 | 执行操作 | 重启命令 |
|----------|----------|----------|
| `backend/app/**/*.py` | 重启后端容器 | `restart backend` |
| `backend/requirements.txt` | 重建后端镜像 | `up -d --build backend` |
| `frontend/src/**/*.vue/ts` | 重启前端容器 | `restart frontend` |
| `frontend/package.json` | 重建前端镜像 | `up -d --build frontend` |
| `migrations/versions/*.py` | 执行数据库迁移 | `alembic upgrade head` |
| `docker-compose.yml` | 重启所有服务 | `restart` |
| `.env` / `config.py` | 重启相关服务 | `restart backend frontend` |

### 日志查询命令

```bash
# 查看后端最近日志
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "sudo docker logs bniot-backend --tail 100"

# 实时跟踪日志
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "sudo docker logs -f bniot-backend"

# 查看特定时间段日志
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "sudo docker logs bniot-backend --since 10m"

# 查看错误日志
sshpass -p 'lan.feng527' ssh ubuntu@www.jxbonner.cloud \
  "sudo docker logs bniot-backend 2>&1 | grep -i error"
```

### 测试失败处理流程

1. **记录 Bug 详情**：
   - 测试名称、失败步骤、错误信息
   - 截图/视频位置
   - 预期行为 vs 实际行为

2. **分析失败原因**：
   - 查看生产服务器日志
   - 检查前端/后端代码逻辑
   - 确认环境配置差异

3. **修复 Bug**：
   - 本地开发环境修复
   - 本地验证（单元测试 + E2E）
   - 提交并推送

4. **重新执行闭环**：
   - 部署到生产环境
   - 运行 E2E 测试验证
   - 直至测试通过

### 闭环完成标准

- ✅ 生产环境部署成功
- ✅ 服务状态正常（docker-compose ps 显示 healthy）
- ✅ 启动日志无错误
- ✅ E2E 测试全部通过
- ✅ 功能符合预期

## MQTT 设备认证

设备端嵌入式程序已硬编码认证信息，无法修改：
- `MQTT_USERNAME=test1`
- `MQTT_PASSWORD=test123`

## 通信协议版本

设备端有两个协议版本，需区分解析：

### V10 参数集合
- 101-106：联动模式、温度设置参数
- 201-204：时间段设置
- 301-306：空调参数
- 401-405：告警参数
- 501：上送周期

### V20 新增参数
- 104：夏天空调关机温度
- 107：冬天空调关机温度
- 108：冬天开始月份
- 109：冬天结束月份
- 110：空调关机间隔

### 版本识别策略（主动探测 + 特征参数检测）

设备上线消息无版本字段，采用以下策略：

#### 主动探测流程
1. 收到设备 `/login` 消息后，平台**立即主动发送** `/getparam` 命令
2. 等待设备返回 `/getparam_reply`
3. 解析参数数据，检测版本特征参数
4. 缓存版本信息到 Redis，同时更新数据库设备表

#### 特征参数检测（最高优先级）
V20 独有参数（V10 不存在）：
- `108`：冬天开始月份
- `109`：冬天结束月份
- `110`：空调关机间隔

判断逻辑：若参数数据包含 `108`、`109` 或 `110` 任一参数，则为 V20。

**注意**：不能用 `104`、`107` 区分版本，因为 V10 和 V20 中这些参数含义完全不同：
- V10 `104` = 冬天空调允许开机温度
- V20 `104` = 夏天空调关机温度

#### Ver 字段检测（次要优先级）
设备端 `Ver` 字段使用标准版本号：
- V10 → Ver=10
- V20 → Ver=20
- V30 → Ver=30

判断逻辑：Ver >= 20 视为 V20，Ver >= 10 视为 V10。

#### 默认版本（最低优先级）
若特征参数和 Ver 字段都无法识别，默认为 V10。

#### 缓存策略
- Redis 存储：`device_version:{device_id}`，过期时间 7 天
- 设备重连时重新主动探测确认版本
- 设备换版本烧录固件时，缓存自动过期更新

#### 无需区分版本的消息
`/datas` 和 `/getdatas_reply` 消息体 V10/V20 相同，无需版本判断。

### 多版本演进规划

由于当前版本不支持固件远程升级，未来会有 V30、V40 等新版本。采用版本注册表 + 协议解析器模式，实现可扩展架构：

#### 版本编号规范
设备端 `Ver` 字段应使用标准版本号：
- V10 → Ver=10
- V20 → Ver=20
- V30 → Ver=30

#### 版本注册表（数据库）
```sql
CREATE TABLE protocol_versions (
    version_code VARCHAR(10),      -- 'V10', 'V20'
    version_number INT,            -- 10, 20（对应Ver字段）
    feature_params JSONB,          -- 特征参数定义
    param_mappings JSONB,          -- 参数编号→含义映射
    is_active BOOLEAN
);
```

#### 协议解析器架构（策略模式）
```python
class ProtocolParser:
    parsers = {}  # 版本→解析器映射
    
    @classmethod
    def get_parser(cls, device_id, data):
        version = VersionDetector.detect(device_id, data)
        return cls.parsers.get(version, DefaultParser())

# 新版本接入：注册新解析器即可，无需修改核心逻辑
ProtocolParser.register('V30', V30Parser())
```

#### 新版本接入流程
1. 数据库添加版本注册记录
2. 编写新版本 Parser 类
3. 注册到 ProtocolParser
4. 无需修改版本识别/分发核心逻辑

## MQTT 主题格式

所有主题使用 `/up/{deviceID}/xxx`（设备上报）和 `/down/{deviceID}/xxx`（平台下发）格式：
- `/login` / `/login_reply`：设备上线
- `/datas` / `/datas_reply`：数据上送
- `/getdatas` / `/getdatas_reply`：平台刷新数据
- `/parameter` / `/parameter_reply`：设置参数上送
- `/getparam` / `/getparam_reply`：平台刷新参数
- `/ctr` / `/ctr_reply`：远程控制（开机/关机/复位）
- `/set` / `/set_reply`：设置参数
- `/ntp` / `/ntp_reply`：远程校时

deviceID 为 4G 模组的 IMEI 号。

## 设备数据单位规范

设备上报的原始数据单位与平台显示单位不同，需进行转换：

### 实时数据字段

| 字段 | 设备上报单位 | 平台显示单位 | 转换规则 |
|------|-------------|-------------|---------|
| `temp` | °C | °C | 无需转换 |
| `humi` | % | % | 无需转换 |
| `current` | mA | A | 除以 1000 |
| `csq` | dB | dB | 无需转换 |
| `airstate` | 状态码 | 状态码 | 无需转换 |

### 转换实现位置

- **存储转换**：`backend/app/mqtt/handlers.py` - MQTT 数据入库时转换
- **查询转换**：`backend/app/api/endpoints/devices.py` - API 返回时转换（兼容旧数据）

### 重要注意事项

1. **电流值转换**：设备上报电流单位为 mA（毫安），如 215mA，需转换为 0.215A 显示
2. **兼容旧数据**：API 查询时也需要转换，确保数据库中旧数据正确显示
3. **新增字段**：如设备上报新数据字段，必须确认其单位并在文档中记录

## 系统功能需求

### 多租户（2026-12-11 更新）
- 每个区域对应一个租户：分区属于租户，设备归入分区所属租户；租户内的用户只能看到本租户的设备。
- 被授权给本租户的分区的设备也可见（跨租户共享，见 `zone_tenants` 表）。
- 跨租户授权只用于查看：被授权租户可以查看其他租户分区的设备和告警，但不能操作（控制、修改、删除、设参、处理告警）。
- 系统管理员（`users.is_system_admin`）：跨租户可见，可管理所有租户的用户、新增租户、管理待注册设备。
- 可见性规则唯一实现在 `backend/app/services/device_permission.py`；所有查询设备的接口（设备、告警、报表、分区、WebSocket）必须通过它构造过滤条件，不可只按 tenant_id 过滤。
- 生产数据迁移脚本：`scripts/migrate_tenants_precheck.sql`（检查）、`scripts/migrate_tenants.sql`（迁移）、`scripts/migrate_tenants_rollback.sql`（回滚）。执行前必须备份并核对检查输出。

### 分区功能
按空调物理空间位置进行分区管理。

### 待注册设备（2026-12-11 新增）
未知 IMEI 的设备上线时不再自动建档，只记录到 `pending_devices` 待注册列表，不计入仪表盘和设备列表。
系统管理员在"待注册设备"页面审核并指定分区后，设备才成为正式设备。

### 仪表盘
- 空调总数、开机状态数量
- 告警数量（MQTT设备离线告警、空调非法开启告警）
- 非法开启：不在温度设定内开启、不在正常上班时间开启

### 设备管理
- 单台/批量增删改查
- 模糊查询、批量设置参数、批量操作
- 开启/关闭空调功能
- 显示：MQTT设备ID、空调名称、温湿度

### 设备详情页
点击设备进入详情页，展示完整数据（参考通信协议）。

### 用户管理
仅系统管理员可见。

### 报表查询分析
数据统计与分析功能。

## 小程序配置

小程序已备案，后续迭代开发：
- `WECHAT_APPID=wx9fcb70ddbcf43ecd`
- `WECHAT_SECRET=fe7f8f3aa2b838ea2cc0fbb4ad4a6c38`
- 微信新用户不再自动建档（2026-12-11）：管理员先在对应租户下创建用户，用户在"个人中心"绑定微信后才能登录小程序；未开通的 openid 登录返回 403。

## 开发优先级

先完成后端与管理后台开发，小程序和固件远程升级后续迭代。

## 交互语言

全程使用中文与用户交互。
