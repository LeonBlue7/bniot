-- 租户迁移前检查（只读，不修改数据）
--
-- 执行方式（在服务器 /opt/bniot 目录下）：
--   docker exec -i bniot-postgres psql -U bniot -d bniot < scripts/migrate_tenants_precheck.sql
--
-- 预期结果（2026-12-11 核查）：
--   租户：1 个（默认租户）
--   用户：admin / jdzdx / srdx 都在默认租户
--   分区：景德镇电信、上饶电信，都属于默认租户
--   设备：景德镇 170 台，上饶 197 台（按 IMEI 前缀 86431708 划分）

\echo '=== 租户 ==='
SELECT id, name, code FROM tenants ORDER BY id;

\echo '=== 用户 ==='
SELECT u.username, u.role, u.is_system_admin, t.name AS tenant
FROM users u JOIN tenants t ON t.id = u.tenant_id
ORDER BY u.id;

\echo '=== 分区及授权 ==='
SELECT z.id, z.name, t.name AS tenant,
       (SELECT string_agg(tt.name, ', ' ORDER BY tt.id)
        FROM zone_tenants zt JOIN tenants tt ON tt.id = zt.tenant_id
        WHERE zt.zone_id = z.id) AS authorized_tenants
FROM zones z JOIN tenants t ON t.id = z.tenant_id
ORDER BY z.id;

\echo '=== 设备数量（按迁移划分：IMEI 前缀 86431708 归上饶） ==='
SELECT
    CASE WHEN device_id LIKE '86431708%' THEN '上饶电信' ELSE '景德镇电信' END AS target_tenant,
    count(*) AS devices
FROM devices
GROUP BY 1
ORDER BY 1;

\echo '=== 迁移后各租户设备数（按当前租户） ==='
SELECT t.name AS tenant, count(d.id) AS devices
FROM tenants t LEFT JOIN devices d ON d.tenant_id = t.id
GROUP BY t.name
ORDER BY t.name;

\echo '=== 上饶批次中创建时间早于 11-28 的设备（已确认归入上饶） ==='
SELECT id, device_id, name, created_at
FROM devices
WHERE device_id LIKE '86431708%' AND created_at < '2026-11-28 00:00:00+08'
ORDER BY id;
