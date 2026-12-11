# 后端代码结构

<!-- AUTO-GENERATED -->
**Last Updated:** 2026-12-11 (按区域拆分租户、系统管理员、待注册设备)

## 目录结构

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI 应用入口
│   ├── api/                 # API 路由
│   │   ├── __init__.py      # 路由注册
│   │   └── endpoints/       # API 端点
│   │       ├── __init__.py
│   │       ├── auth.py      # 认证 API（含 CSRF、修改密码）
│   │       ├── users.py     # 用户管理 API（仅管理员）
│   │       ├── tenants.py   # 租户 API（租户列表、新增租户、当前租户信息）
│   │       ├── alarms.py    # 告警管理 API
│   │       ├── devices.py   # 设备 API
│   │       ├── zones.py     # 分区 API
│   │       ├── pending_devices.py # 待注册设备 API（仅系统管理员）
│   │       ├── reports.py   # 报表 API
│   │       ├── websocket.py # WebSocket 端点
│   │       ├── logs.py      # 操作日志 API（Phase 1.2）
│   │       ├── notifications.py # 通知规则 API（Phase 2.2）
│   │       ├── health.py    # 系统健康监控 API（Phase 4.1）
│   │       ├── backups.py   # 备份管理 API（Phase 3.1）
│   │       ├── restores.py  # 恢复管理 API（Phase 3.2）
│   │       ├── docs.py      # API 文档端点（Phase 4.2）
│   │       └── wechat.py    # 微信小程序登录 API（2026-04-30）
│   ├── core/                # 核心配置
│   │   ├── __init__.py
│   │   ├── config.py        # 配置管理（含安全检测）
│   │   ├── database.py      # 数据库连接
│   │   └── errors.py        # 错误码定义（Phase 4.2）
│   ├── models/              # SQLAlchemy 模型
│   │   ├── __init__.py
│   │   └── models.py        # 数据表定义
│   ├── mqtt/                # MQTT 模块
│   │   ├── __init__.py
│   │   ├── client.py        # MQTT 客户端
│   │   └── handlers.py      # 消息处理器
│   ├── schemas/             # Pydantic 模型
│   │   ├── __init__.py
│   │   ├── schemas.py       # 通用模型
│   │   ├── reports.py       # 报表模型
│   │   ├── backup.py        # 备份请求/响应模型
│   │   └── restore.py       # 恢复请求/响应模型
│   └── services/            # 业务服务
│   │   ├── __init__.py
│   │   ├── auth.py          # 认证服务（含 tenant_id 验证）
│   │   ├── csrf.py          # CSRF Token 服务
│   │   ├── init_data.py     # 启动初始化（默认用户创建）
│   │   ├── websocket_manager.py # WebSocket 连接管理
│   │   ├── protocol_parser.py   # 协议解析器
│   │   ├── rate_limiter.py      # 速率限制
│   │   ├── reports.py           # 报表服务
│   │   ├── version_detector.py  # 版本检测
│   │   ├── permissions.py       # 权限系统（Phase 1.1）
│   │   ├── device_permission.py # 设备可见性服务（系统内唯一的设备可见性规则）
│   │   ├── param_validator.py   # 参数验证器（V10/V20差异化）
│   │   ├── operation_log.py     # 操作日志（Phase 1.2）
│   │   ├── realtime_push.py     # 实时数据推送（Phase 2.3）
│   │   ├── device_monitor.py    # 设备离线监控（Phase 4.3）
│   │   ├── backup.py            # 备份服务（Phase 3.1）
│   │   ├── restore.py           # 恢复服务（Phase 3.2）
│   │   ├── backup_scheduler.py  # 备份定时任务（Phase 3.1）
│   │   ├── excel_export.py      # Excel导出（Phase 3.3）
│   │   └── notification/        # 多渠道通知服务（Phase 2.2）
│   │       ├── __init__.py
│   │       ├── dispatch_service.py    # 通知分发
│   │       ├── rule_service.py        # 规则管理
│   │       ├── template_service.py    # 模板渲染
│   │       ├── email_service.py       # 邮件通知
│   │       └── wechat_service.py      # 微信通知
│   │   └── wechat.py            # 微信小程序服务（2026-04-30）
├── migrations/              # Alembic 数据库迁移
│   ├── env.py
│   └── versions/
├── tests/
│   ├── conftest.py          # 测试配置
│   └── unit/                # 单元测试
│       ├── test_auth.py
│       ├── test_csrf.py
│       ├── test_websocket.py
│       ├── test_reports_api.py
│       ├── test_users_api.py
│       ├── test_alarms_api.py
│       ├── test_dashboard_stats.py
│       ├── test_config_security.py
│       ├── test_models.py
│       ├── test_api.py
│       ├── test_rate_limiter.py
│       ├── test_protocol_parser.py
│       ├── test_version_detector.py
│       ├── test_device_monitor.py # 设备离线监控测试（Phase 4.3）
│       ├── test_change_password.py # 修改密码测试
│       ├── test_security_fixes.py
│       ├── test_permissions.py
│       ├── test_device_permission.py # 设备权限服务测试
│       ├── test_device_api_permission.py # 设备API权限测试
│       ├── test_zone_authorization.py # 分区授权测试（自动授权、批量移动）
│       ├── test_param_setting.py # 参数设置测试（31 tests）
│       ├── test_device_list_extension.py # 设备列表扩展测试
│       └── test_wechat_login.py # 微信小程序登录测试（18 tests，2026-04-30）
├── Dockerfile
├── alembic.ini              # Alembic 配置
├── requirements.txt
└── pyproject.toml           # Ruff 配置
```

---

## API 端点

### 认证 (`/api/auth`)

| 方法 | 路径 | 描述 |
|------|------|------|
| POST | `/login` | 用户登录 |
| POST | `/register` | 用户注册 |
| GET | `/csrf-token` | 获取 CSRF Token |

### 用户管理 (`/api/users`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 用户列表（仅管理员；系统管理员看到所有租户，可按 tenant_id 过滤） |
| POST | `/` | 创建用户（仅管理员；系统管理员可通过 tenant_id 指定租户） |
| PUT | `/{user_id}` | 更新用户（仅管理员） |
| PATCH | `/{user_id}/status` | 启用/禁用用户（仅管理员） |
| DELETE | `/{user_id}` | 删除用户（仅管理员） |

租户管理员只能管理本租户的用户；系统管理员可以管理所有租户的用户。
非系统管理员不能禁用、删除或修改系统管理员（即使在同一租户）。

### 租户管理 (`/api/tenants`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 租户列表（仅管理员，需 USER_CREATE 权限；系统管理员看到全部，租户管理员只看到本租户） |
| POST | `/` | 新增租户（仅系统管理员） |
| GET | `/me` | 当前用户所属租户信息（需认证） |

**用途**：每个区域对应一个租户；分区授权和用户管理需要租户列表。

### 告警管理 (`/api/alarms`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 告警列表（支持过滤） |
| PATCH | `/{alarm_id}/handle` | 处理单个告警 |
| PATCH | `/batch-handle` | 批量处理告警 |
| GET | `/stats` | 告警统计 |

### 设备 (`/api/devices`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 设备列表（分页响应：`DeviceListResponse`） |
| GET | `/stats` | 仪表盘统计 |
| GET | `/{device_id}` | 设备详情 |
| POST | `/` | 创建设备 |
| PUT | `/{device_id}` | 更新设备 |
| DELETE | `/{device_id}` | 删除设备 |
| POST | `/{device_id}/control` | 远程控制设备 |
| GET | `/{device_id}/data` | 设备历史数据 |
| GET | `/{device_id}/events` | 开关机事件记录 |
| GET | `/{device_id}/runtime` | 运行时间统计 |
| GET | `/{device_id}/params` | 获取设备参数列表 |
| POST | `/{device_id}/set-param` | 设置单个设备参数 |
| POST | `/batch/control` | 批量控制设备 |
| POST | `/batch/delete` | 批量删除设备 |
| POST | `/batch/move-zone` | 批量迁移分区 |
| POST | `/batch/set-param` | 批量设置参数 |

**可见性（2026-12-11）**：所有设备接口只返回当前用户可见的设备（规则见"设备可见性服务"），不可见设备一律返回 404。
操作类接口（修改、删除、控制、设参、批量操作）只对本租户设备生效：跨租户授权的设备只读，返回 403（批量操作在结果中标记"无权操作其他租户的设备"）。
创建、修改、迁移设备时，分区必须属于设备所在租户。

设备列表中的最新温湿度按设备逐台取最新一条（标量子查询，走 `(device_id, time)` 索引）。
不用“IN 子查询 + DISTINCT ON”：时序数据量大时（生产近千万条）会退化为全表排序，接口超时。

**新增响应格式（2026-04-16）**：

`GET /api/devices` 返回 `DeviceListResponse` 分页响应：
```json
{
  "items": [...],     // DeviceListItemResponse 数组
  "total": 76,        // 设备总数
  "skip": 0,          // 偏移量
  "limit": 20         // 每页数量
}
```

**参数设置功能（2026-04-21）**：

| 端点 | 描述 | 权限 |
|------|------|------|
| `GET /{device_id}/params` | 获取设备参数列表（含当前值） | DEVICE_CONTROL |
| `POST /{device_id}/set-param` | 设置单个参数（发送 MQTT /set） | DEVICE_CONTROL |
| `POST /batch/set-param` | 批量设置多设备参数 | DEVICE_CONTROL |

**参数请求格式**：
```json
{
  "param_code": "102",    // 参数编号
  "param_value": 26.5     // 参数值
}
```

**参数响应格式**：
```json
{
  "success": true,
  "message": "参数设置命令已发送",
  "param_code": "102",
  "validation_errors": null
}
```

### 分区 (`/api/zones`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 分区列表 |
| POST | `/` | 创建分区（自动授权给创建者租户） |
| PUT | `/{zone_id}` | 更新分区 |
| DELETE | `/{zone_id}` | 删除分区 |
| GET | `/{zone_id}/authorizations` | 分区授权列表 |
| POST | `/{zone_id}/authorizations` | 授权分区给租户 |
| DELETE | `/{zone_id}/authorizations/{tenant_id}` | 移除分区授权 |

**分区自动授权**（2026-04-20）：
- 创建分区时自动授权给创建者的租户
- 确保创建者能立即看到新分区内的设备
- 避免创建分区后忘记授权的问题

**分区授权管理**（2026-12-11 更新）：
- 用户可见分区：本租户的分区 + 被授权给本租户的分区；系统管理员看到全部分区
- 只能管理本租户的分区（系统管理员可管理所有分区）
- 支持分区对多个租户授权（跨租户共享）

### 待注册设备 (`/api/pending-devices`) - 2026-12-11

仅系统管理员可访问。未知 IMEI 的设备上线时由 MQTT 处理器记录到待注册列表，不自动建档。

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 待注册设备列表（默认只返回待审核；status=pending/approved/rejected/all） |
| GET | `/count` | 待审核数量 |
| POST | `/{id}/approve` | 批准入网：创建设备并归入指定分区所属租户 |
| POST | `/batch-approve` | 批量批准到指定分区 |
| POST | `/{id}/reject` | 忽略（后续上报不再进入待注册列表） |
| DELETE | `/{id}` | 删除记录（设备再次上报时重新进入待注册列表） |

### 报表 (`/api/reports`)

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/energy` | 能耗统计 |
| GET | `/trend` | 温湿度趋势 |
| GET | `/alarms` | 告警统计 |
| GET | `/runtime` | 运行时长 |
| GET | `/export` | 报表导出 |

### 操作日志 (`/api/logs`) - Phase 1.2

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 操作日志列表（需 admin/operator 权限） |
| GET | `/{log_id}` | 日志详情 |

### 通知管理 (`/api/notifications`) - Phase 2.2

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/rules` | 通知规则列表 |
| POST | `/rules` | 创建通知规则 |
| GET | `/rules/{rule_id}` | 获取规则详情 |
| PATCH | `/rules/{rule_id}` | 更新通知规则 |
| DELETE | `/rules/{rule_id}` | 删除通知规则 |
| GET | `/records` | 通知记录列表 |
| GET | `/stats` | 通知统计 |

### 健康监控 (`/api/health`) - Phase 4.1

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/health` | 系统健康检查（公开端点） |
| GET | `/metrics` | 系统性能指标（需认证） |
| GET | `/diagnostics/database` | 数据库诊断（需管理员权限） |
| GET | `/diagnostics/redis` | Redis 诊断（需管理员权限） |
| GET | `/diagnostics/devices` | 设备诊断（需管理员权限；只统计当前用户可见的设备） |

### 备份管理 (`/api/backups`) - Phase 3.1

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 备份列表 |
| POST | `/` | 创建手动备份（需管理员权限） |
| GET | `/{backup_id}` | 备份详情 |
| GET | `/{backup_id}/download` | 下载备份文件 |
| DELETE | `/{backup_id}` | 删除备份（需管理员权限） |
| GET | `/{backup_id}/validate` | 验证备份文件 |
| POST | `/{backup_id}/restore` | 从备份恢复（需管理员权限） |
| GET | `/scheduler/jobs` | 定时任务信息 |
| GET | `/restores` | 恢复记录列表 |

### 恢复管理 (`/api/restores`) - Phase 3.2

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/` | 恢复记录列表 |
| GET | `/{restore_id}` | 恢复详情 |

### API 文档 (`/api/docs`) - Phase 4.2

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/error-codes` | 错误码文档 |

### 微信小程序登录 (`/api/wechat`) - 2026-04-30

| 方法 | 路径 | 描述 |
|------|------|------|
| POST | `/login` | 微信小程序登录（code → openid → JWT） |

**登录流程**：
1. 小程序调用 `wx.login()` 获取临时 code
2. 小程序将 code 发送到 `/api/wechat/login`
3. 后端调用微信 API 获取 openid
4. 后端查找已绑定该 openid 的用户，返回 JWT；未开通的用户返回 403（不自动创建）

**未开通用户**（2026-12-11 起）：登录返回 403"账号未开通，请联系管理员开通后绑定微信"。
管理员需先在对应租户下创建用户，再由用户在"个人中心"绑定微信。

**请求格式**：
```json
{
  "code": "wx.login返回的临时code"
}
```

**响应格式**：
```json
{
  "access_token": "JWT Token",
  "token_type": "bearer",
  "user": {
    "id": 1,
    "username": "wechat_openid_xxx",
    "role": "viewer",
    "tenant_id": 1
  }
}
```

### WebSocket (`/api/ws`)

| 端点 | 描述 |
|------|------|
| `ws://host/api/ws?token=JWT` | WebSocket 连接 |

消息类型：
- `ping/pong` - 心跳
- `subscribe/unsubscribe` - 订阅管理
- `device_data/alarm/device_status` - 数据推送

---

## 核心模块

### 认证服务 (`services/auth.py`)

- `get_password_hash()` - 密码哈希
- `verify_password()` - 密码验证
- `create_access_token()` - JWT 生成（含 tenant_id）
- `get_current_user()` - 获取当前用户

### CSRF 服务 (`services/csrf.py`)

- `generate_csrf_token()` - 生成 Token
- `verify_csrf_token()` - 验证 Token
- `CsrfMiddleware` - CSRF 中间件

### 启动初始化服务 (`services/init_data.py`)

自动检查并创建默认数据：
- `ensure_default_tenant()` - 确保默认租户存在
- `ensure_admin_user()` - 确保管理员用户存在
- `init_default_data()` - 初始化默认数据
- 支持环境变量自定义默认密码 (`DEFAULT_ADMIN_PASSWORD`)

### 权限系统 (`services/permissions.py`) - Phase 1.1

基于角色的访问控制（RBAC）：
- `Permission` - 权限枚举（设备、用户、分区、告警、报表、设置、日志、备份）
- `ROLE_PERMISSIONS` - 角色权限映射（admin/operator/viewer）
- `PermissionChecker` - 权限检查器
- `require_permission()` - 权限依赖装饰器
- `check_tenant_access()` - 租户隔离检查
- `can_manage_user()` - 用户管理权限检查

**角色权限差异（2026-04-20更新）**：
| 角色 | 分区权限 | 用户管理 | 设备操作 |
|------|---------|---------|---------|
| admin | 全权限(CRUD) | 全权限 | 全权限 |
| operator | 仅查看(R) | 无权限 | 全权限 |
| viewer | 仅查看(R) | 无权限 | 仅查看(R) |

### 设备可见性服务 (`services/device_permission.py`) - 2026-12-11

系统内唯一的设备可见性规则，设备、告警、报表、分区、WebSocket 等接口统一调用：
- `DevicePermissionService` - 设备可见性服务类
- `conditions()` - 返回用于过滤 Device 的 SQL 条件（系统管理员返回空列表，即不过滤）
- `visible_device_ids_subquery()` - 可见设备 IMEI 子查询（告警、时序数据过滤用）
- `get_visible_devices()` - 获取用户可见设备列表
- `can_access_device()` / `can_access_device_by_imei()` - 检查单设备访问权限
- `writable_conditions()` / `can_write_device()` - 可操作设备的条件
- **可见性规则（查看）**：
  - 系统管理员（`users.is_system_admin`）：全部设备
  - 其他用户：本租户的设备 + 被授权给本租户的分区的设备
  - 禁用用户：无任何设备访问权限
- **操作规则（修改、删除、控制、设参、处理告警）**：
  - 系统管理员：全部设备
  - 其他用户：仅本租户设备；跨租户授权只用于查看，被授权租户不能操作其他租户的设备

### 参数验证器 (`services/param_validator.py`) - 2026-04-21

V10/V20 协议版本差异化参数验证：
- `ParamValidator` - 参数验证器类
- `validate(param_code, param_value)` - 验证单个参数
- `validate_batch(params)` - 批量验证参数
- `get_supported_params()` - 获取支持的参数列表
- `get_param_info(param_code)` - 获取参数信息

**验证规则**：
- 温度参数范围：-5.0 ~ 45.0
- 时间段格式：HH:MM~HH:MM
- 月份范围：1 ~ 12
- V20 独有参数：108/109/110（V10 不支持）

**关键参数编号**：
| 编号 | V10 含义 | V20 含义 |
|------|---------|---------|
| 104 | 冬天开机温度 | 夏天关机温度 |
| 107 | 无 | 冬天关机温度 |
| 108 | 无 | 冬天开始月份 |
| 109 | 无 | 冬天结束月份 |
| 110 | 无 | 空调关机间隔 |

### 操作日志服务 (`services/operation_log.py`) - Phase 1.2

审计追踪功能：
- `ActionType` - 操作类型枚举（设备、用户、分区、告警、参数、登录）
- `ResourceType` - 资源类型枚举
- `OperationLogService` - 日志服务类
- `log()` - 记录操作日志
- `query()` - 查询日志（支持多条件过滤）
- `count()` - 统计日志数量
- `log_operation()` - 便捷函数

### WebSocket 管理器 (`services/websocket_manager.py`)

- `ConnectionManager` - 连接管理
- `connect()` - 建立连接
- `disconnect()` - 断开连接
- `broadcast_to_tenant()` - 租户广播
- `push_device_data()` / `push_device_status()` / `push_alarm()` - 按设备可见性规则投递：系统管理员、本租户用户、设备所在分区被授权的租户收到；其他租户不投递

### 实时数据推送 (`services/realtime_push.py`) - Phase 2.3

集成 MQTT 和 WebSocket：
- `RealtimeDataPushService` - 实时推送服务
- `push_device_data()` - 推送设备数据（温湿度、状态等）
- `push_device_status()` - 推送设备在线/离线状态
- `push_alarm()` - 推送告警通知

### 多渠道通知服务 (`services/notification/`) - Phase 2.2

通知分发系统：
- `NotificationDispatchService` - 分发服务（规则匹配、渠道分发）
- `NotificationRuleService` - 规则管理（创建、更新、匹配）
- `NotificationTemplateService` - 模板渲染（邮件、微信）
- `EmailNotificationService` - 邮件通知（SMTP）
- `WeChatNotificationService` - 微信企业号通知

### 协议解析器 (`services/protocol_parser.py`)

- `ProtocolParser` - 策略模式解析器
- `V10Parser` - V10 协议解析
- `V20Parser` - V20 协议解析

### 版本检测 (`services/version_detector.py`)

- `VersionDetector` - 版本检测类
- 自动检测设备协议版本
- Redis 缓存管理
- **版本识别策略**（三级优先级）：
  1. **特征参数检测**（最高优先级）：V20 独有参数 108/109/110
  2. **Ver 字段检测**（次要优先级）：Ver >= 20 → V20，Ver >= 10 → V10
  3. **默认版本**：V10

### 设备离线监控 (`services/device_monitor.py`) - Phase 4.3

定期检测设备在线状态：
- `DeviceMonitorService` - 监控服务类
- 每 60 秒检测一次
- 15 分钟离线阈值（`OFFLINE_THRESHOLD_MINUTES`）
- 自动标记超时设备为离线
- WebSocket 实时推送状态变化
- `start_device_monitor()` - 启动服务
- `stop_device_monitor()` - 停止服务

### 备份服务 (`services/backup.py`) - Phase 3.1

数据库备份功能：
- `BackupService` - 备份服务类
- `create_backup_record()` - 创建备份记录
- `list_backups()` - 获取备份列表
- `generate_backup()` - 执行 pg_dump 备份
- `delete_backup()` - 删除备份文件和记录
- `cleanup_old_backups()` - 清理旧备份
- `get_backup_file_content()` - 获取备份内容
- `_validate_path()` - 路径安全验证

### 恢复服务 (`services/restore.py`) - Phase 3.2

数据恢复功能：
- `RestoreService` - 恢复服务类
- `validate_backup_file()` - 验证备份文件完整性
- `create_safety_backup()` - 创建恢复前安全备份
- `restore_from_backup()` - 执行恢复操作
- `_rollback_restore()` - 回滚恢复
- `update_restore_progress()` - 更新恢复进度
- `has_active_restore()` - 检查活跃恢复任务

### 备份调度器 (`services/backup_scheduler.py`) - Phase 3.1

定时备份任务：
- `BackupScheduler` - 调度器类（APScheduler）
- 每日凌晨2点自动备份
- 每周清理旧备份
- `execute_backup()` - 执行备份任务
- `cleanup_backups()` - 清理任务

### Excel 导出服务 (`services/excel_export.py`) - Phase 3.3

报表导出功能：
- `ExcelExportService` - Excel导出服务
- `export_data()` - 导出单工作表
- `export_multi_sheet()` - 导出多工作表
- `export_report_data()` - 按报表类型导出
- `_export_energy_report()` - 能耗报表
- `_export_trend_report()` - 温湿度趋势报表
- `_export_alarm_report()` - 告警报表
- `_export_runtime_report()` - 运行时长报表

### MQTT 处理 (`mqtt/handlers.py`)

- 设备上线处理
- 数据上送处理
- 主动版本探测
- **电流值转换**：设备上报电流单位 mA，存储/返回时转换为 A（除以 1000）
- **未注册设备不自动建档**（2026-12-11）：未知 IMEI 的 login/datas/parameter 消息只记录到
  `pending_devices` 待注册列表，不创建正式设备、不存时序数据；消息照常回复。
  已注册设备的处理逻辑不变。

### MQTT 客户端 (`mqtt/client.py`) - 2026-09-14

- 使用 paho `CallbackAPIVersion.VERSION2`，回调签名必须为 5 个位置参数：
  - `on_connect(client, userdata, flags, rc, properties)`
  - `on_disconnect(client, userdata, disconnect_flags, rc, properties)`
  - `on_message(client, userdata, msg)`
- **历史事故**：`on_disconnect` 曾缺少 `disconnect_flags` 参数，EMQX 重启时回调抛
  `TypeError: takes 5 positional arguments but 6 were given`，导致网络循环线程终止、
  后端永不自动重连，全部设备显示离线，只能手动重启 backend 容器恢复。
- 自动重连由 paho `loop_start()` 内置机制负责，但前提是回调本身不抛异常。

---

## 数据模型

### 核心表

| 表名 | 描述 | 索引 |
|------|------|------|
| `tenants` | 租户表 | - |
| `users` | 用户表（含 wechat_openid、is_system_admin 字段） | `idx_users_tenant_id`, `uq_wechat_openid` |
| `zones` | 分区表 | `idx_zones_tenant_id` |
| `zone_tenants` | 分区-租户授权表 | `idx_zone_tenants_zone_id`, `idx_zone_tenants_tenant_id`, `uq_zone_tenant` |
| `devices` | 设备表 | `idx_devices_tenant_id`, `idx_devices_is_online`, `idx_devices_last_seen` |
| `pending_devices` | 待注册设备表（未知 IMEI 上线记录） | `idx_pending_devices_status`, `idx_pending_devices_last_seen` |
| `device_data` | 设备数据（时序） | Hypertable, `idx_device_data_time`, `idx_device_data_airstate` |
| `alarms` | 告警表 | `idx_alarms_tenant_id`, `idx_alarms_device_id`, `idx_alarms_occurred_at` |
| `operation_logs` | 操作日志 | `idx_operation_logs_tenant_id`, `idx_operation_logs_user_id`, `idx_operation_logs_action` |
| `protocol_versions` | 协议版本注册 | - |

### zone_tenants 分区授权表（2026-04-20）

**用途**：控制哪些租户可以访问哪些分区的设备。

**字段**：
- `id` - 主键
- `zone_id` - 分区ID（外键，级联删除）
- `tenant_id` - 租户ID（外键，级联删除）
- `created_at` - 创建时间

**约束**：
- `uq_zone_tenant` - 唯一约束（zone_id + tenant_id），防止重复授权

**权限规则**（2026-12-11）：
- 授权分区内的设备对被授权租户的用户可见（跨租户共享）
- 未授权分区的设备只对本租户用户和系统管理员可见

### users 用户表（2026-12-11 更新）

**新增字段**：
- `wechat_openid` - 微信小程序 openid（可选，唯一约束）
- `is_system_admin` - 系统管理员标记（默认 false）。系统管理员跨租户可见，可管理所有租户的用户、新增租户、管理待注册设备

**用途**：
- 支持微信小程序登录
- 用户可通过管理后台绑定/解绑微信
- openid 关联后可实现免登录

### Phase 2.2 新增表

| 表名 | 描述 | 索引 |
|------|------|------|
| `notification_rules` | 通知规则表 | `idx_notification_rules_tenant_id`, `idx_notification_rules_enabled` |
| `notification_records` | 通知记录表 | `idx_notification_records_tenant_id`, `idx_notification_records_alarm_id`, `idx_notification_records_status` |

### Phase 3.1/3.2 新增表

| 表名 | 描述 | 索引 |
|------|------|------|
| `backup_records` | 备份记录表 | `idx_backup_records_tenant_id`, `idx_backup_records_status`, `idx_backup_records_backup_type` |
| `restore_records` | 恢复记录表 | `idx_restore_records_tenant_id`, `idx_restore_records_status`, `idx_restore_records_backup_id` |

### TimescaleDB 配置

- `device_data` 配置为 Hypertable
- 压缩策略：7 天后压缩
- 保留策略：365 天

---

## 数据库迁移

### 迁移文件列表

| 迁移文件 | 描述 | 创建日期 |
|----------|------|----------|
| `b9f4d3e6f2c5_add_airstate_index_for_runtime_queries.py` | 添加 airstate 索引优化运行时间查询 | 2026-04-15 |
| `c1e2f3a4b5d6_add_zone_tenants_table.py` | 创建分区-租户授权表（设备权限管理） | 2026-04-20 |
| `d2f4a5b6c7e8_add_wechat_openid_to_users.py` | 用户表添加 wechat_openid | 2026-04-28 |
| `e3f5a6b7c8d9_add_is_system_admin_to_users.py` | 用户表添加 is_system_admin | 2026-12-11 |
| `f4a6b7c8d9e0_add_pending_devices_table.py` | 创建待注册设备表 | 2026-12-11 |

### 生产数据迁移脚本（`scripts/`，2026-12-11）

| 脚本 | 用途 |
|------|------|
| `migrate_tenants_precheck.sql` | 迁移前检查（只读） |
| `migrate_tenants.sql` | 按区域拆分租户：建两个区域租户、设置系统管理员、迁移用户/分区/设备/告警、修正分区授权（事务化，数量不符即中止） |
| `migrate_tenants_rollback.sql` | 回滚到迁移前状态 |

不迁移 `device_data.tenant_id`（TimescaleDB 压缩分片的 segmentby 列无法更新）；时序数据一律按设备 IMEI 过滤。

### 索引说明

#### `idx_device_data_airstate` - 运行时间查询优化索引

**用途**：优化设备运行时间统计查询性能。

**索引字段**：`(device_id, tenant_id, airstate)`

**优化场景**：
- `/api/reports/runtime` 报表接口查询设备运行时长
- 统计空调开机/关机状态时长分布
- 按设备 ID 和租户 ID 过滤，同时筛选 airstate（空调运行状态）

**查询示例**：
```sql
-- 运行时间统计查询（使用此索引）
SELECT airstate, COUNT(*), SUM(duration)
FROM device_data
WHERE device_id = :device_id
  AND tenant_id = :tenant_id
  AND airstate IN (1, 2)  -- 1=制冷, 2=制热
GROUP BY airstate;
```

**性能提升**：对于百万级数据量的 device_data 表，该复合索引可将运行时间统计查询的响应时间从秒级降至毫秒级。

---

## 安全特性

### JWT 增强

- Token 包含 `tenant_id`
- 验证用户租户归属
- 不安全密钥检测

### CSRF 保护

- Token 存储在 Redis
- 1 小时过期
- 一次性使用

### 权限控制 (RBAC) - Phase 1.1

- 三级角色：admin/operator/viewer
- 权限细分：设备、用户、分区、告警、报表、设置、日志、备份
- 依赖装饰器：`require_permission(Permission.DEVICE_CREATE)`
- 租户隔离：`check_tenant_access()`

### 数据库安全

- Row Level Security (RLS)
- 租户隔离策略
- 外键级联删除

### 备份文件安全 - Phase 3.1

- 路径遍历攻击防护
- 允许目录白名单验证
- 规范化路径检查

---

## 错误码系统 (`core/errors.py`) - Phase 4.2

标准化错误码定义：

| 分类 | 范围 | 示例 |
|------|------|------|
| AUTH | 100-199 | AUTH_001（用户名或密码错误） |
| PERMISSION | 200-299 | PERMISSION_001（无权限访问） |
| VALIDATION | 300-399 | VALIDATION_001（参数验证失败） |
| RESOURCE | 400-499 | RESOURCE_001（资源不存在） |
| DEVICE | 500-599 | DEVICE_001（设备不存在） |
| SYSTEM | 600-699 | SYSTEM_001（服务器内部错误） |

错误响应格式：
```json
{
  "code": "DEVICE_001",
  "message": "设备不存在",
  "details": {"device_id": 12345},
  "http_status": 404
}
```

---

## 测试

```bash
# 运行所有测试
pytest

# 运行单元测试
pytest tests/unit/

# 运行带覆盖率
pytest --cov=app

# 运行特定测试文件
pytest tests/unit/test_csrf.py
pytest tests/unit/test_websocket.py
pytest tests/unit/test_users_api.py
pytest tests/unit/test_alarms_api.py
pytest tests/unit/test_permissions.py
```

### 测试统计

- 单元测试：594 tests（含参数设置 31 tests、微信登录 18 tests）
- 跳过测试：46 (需项目根目录文件)
- 设备权限测试：17 tests（test_device_permission.py + test_device_api_permission.py）
- 分区授权测试：15 tests（test_zone_authorization.py）
- 参数设置测试：31 tests（test_param_setting.py）
- 微信登录测试：18 tests（test_wechat_login.py，2026-04-30）