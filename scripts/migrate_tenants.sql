-- 生产数据迁移：按区域拆分租户（景德镇电信 / 上饶电信）
--
-- 目的：让每个区域对应一个租户，租户内的用户只能看到本租户的设备；admin 成为系统管理员。
--
-- 执行前提：
--   1. 已备份数据库（pg_dump 或后台"备份管理"）
--   2. 已执行 alembic upgrade head（users.is_system_admin、pending_devices 已存在）
--   3. 已核对 scripts/migrate_tenants_precheck.sql 的输出与预期一致
--
-- 执行方式（在服务器 /opt/bniot 目录下）：
--   docker exec -i bniot-postgres psql -U bniot -d bniot -v ON_ERROR_STOP=1 < scripts/migrate_tenants.sql
--
-- 全程在一个事务中执行，任何检查失败都会回滚，不会留下中间状态。
--
-- 设备划分依据（2026-12-11 用户确认）：按 IMEI 前缀
--   IMEI 前缀 86431708 的 197 台 → 上饶电信（上饶项目待上线设备，含 11-19、11-20 创建的 2 台）
--   其余 170 台 → 景德镇电信
--
-- 不迁移 device_data.tenant_id：该列是 TimescaleDB 压缩分区的 segmentby 列，已压缩分片无法更新；
--   平台查询时序数据一律按设备 IMEI 过滤，不再依赖该列。

BEGIN;

DO $$
DECLARE
    v_default_tenant_id INT;
    v_jdz_tenant_id INT;
    v_sr_tenant_id INT;
    v_jdz_zone_id INT;
    v_sr_zone_id INT;
    v_jdz_devices INT;
    v_sr_devices INT;
BEGIN
    -- ============ 1. 前置检查 ============
    SELECT id INTO v_default_tenant_id FROM tenants WHERE code = 'default';
    IF v_default_tenant_id IS NULL THEN
        RAISE EXCEPTION '未找到默认租户（code=default），请确认数据库';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM users WHERE username = 'admin') THEN
        RAISE EXCEPTION '未找到 admin 用户';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM users WHERE username = 'jdzdx') THEN
        RAISE EXCEPTION '未找到 jdzdx 用户';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM users WHERE username = 'srdx') THEN
        RAISE EXCEPTION '未找到 srdx 用户';
    END IF;

    SELECT id INTO v_jdz_zone_id FROM zones WHERE name = '景德镇电信' AND tenant_id = v_default_tenant_id;
    SELECT id INTO v_sr_zone_id FROM zones WHERE name = '上饶电信' AND tenant_id = v_default_tenant_id;
    IF v_jdz_zone_id IS NULL OR v_sr_zone_id IS NULL THEN
        RAISE EXCEPTION '未找到景德镇电信或上饶电信分区';
    END IF;

    -- 设备数量必须与核查结果一致，否则中止，避免误迁移
    SELECT count(*) INTO v_jdz_devices FROM devices WHERE device_id NOT LIKE '86431708%';
    SELECT count(*) INTO v_sr_devices FROM devices WHERE device_id LIKE '86431708%';
    IF v_jdz_devices <> 170 OR v_sr_devices <> 197 THEN
        RAISE EXCEPTION '设备数量与预期不符（景德镇 % 台，上饶 % 台；预期 170 / 197），请先核对再迁移',
            v_jdz_devices, v_sr_devices;
    END IF;

    -- ============ 2. 设置系统管理员 ============
    UPDATE users SET is_system_admin = TRUE
    WHERE username = 'admin' AND tenant_id = v_default_tenant_id;

    -- ============ 3. 创建区域租户 ============
    INSERT INTO tenants (name, code, settings, created_at, updated_at)
    VALUES ('景德镇电信', 'jingdezhen', '{}'::jsonb, NOW(), NOW())
    ON CONFLICT (code) DO NOTHING;

    INSERT INTO tenants (name, code, settings, created_at, updated_at)
    VALUES ('上饶电信', 'shangrao', '{}'::jsonb, NOW(), NOW())
    ON CONFLICT (code) DO NOTHING;

    SELECT id INTO v_jdz_tenant_id FROM tenants WHERE code = 'jingdezhen';
    SELECT id INTO v_sr_tenant_id FROM tenants WHERE code = 'shangrao';

    -- ============ 4. 迁移用户 ============
    UPDATE users SET tenant_id = v_jdz_tenant_id WHERE username = 'jdzdx';
    UPDATE users SET tenant_id = v_sr_tenant_id WHERE username = 'srdx';

    -- ============ 5. 迁移分区 ============
    UPDATE zones SET tenant_id = v_jdz_tenant_id WHERE id = v_jdz_zone_id;
    UPDATE zones SET tenant_id = v_sr_tenant_id WHERE id = v_sr_zone_id;

    -- ============ 6. 迁移设备（按 IMEI 前缀） ============
    UPDATE devices SET tenant_id = v_jdz_tenant_id, zone_id = v_jdz_zone_id WHERE device_id NOT LIKE '86431708%';
    UPDATE devices SET tenant_id = v_sr_tenant_id, zone_id = v_sr_zone_id WHERE device_id LIKE '86431708%';

    -- ============ 7. 同步告警归属（按设备） ============
    UPDATE alarms a SET tenant_id = d.tenant_id
    FROM devices d
    WHERE a.device_id = d.device_id AND a.tenant_id <> d.tenant_id;

    -- ============ 8. 修正分区授权：分区只授权给所属租户 ============
    DELETE FROM zone_tenants WHERE zone_id IN (v_jdz_zone_id, v_sr_zone_id);
    INSERT INTO zone_tenants (zone_id, tenant_id, created_at) VALUES
        (v_jdz_zone_id, v_jdz_tenant_id, NOW()),
        (v_sr_zone_id, v_sr_tenant_id, NOW());

    -- 记录迁移时间：回滚脚本据此区分迁移前已存在的设备和迁移后新批准的设备
    UPDATE tenants SET updated_at = NOW() WHERE id IN (v_jdz_tenant_id, v_sr_tenant_id);

    -- 注意：notification_rules 当前为空，未迁移。通知按告警所属租户匹配规则，
    --       后续新建通知规则时需建在设备所属的区域租户下。

    -- ============ 9. 迁移后检查 ============
    IF (SELECT count(*) FROM devices WHERE tenant_id = v_jdz_tenant_id) <> 170 THEN
        RAISE EXCEPTION '景德镇电信设备数量异常';
    END IF;
    IF (SELECT count(*) FROM devices WHERE tenant_id = v_sr_tenant_id) <> 197 THEN
        RAISE EXCEPTION '上饶电信设备数量异常';
    END IF;
    IF (SELECT count(*) FROM devices WHERE tenant_id = v_default_tenant_id) <> 0 THEN
        RAISE EXCEPTION '默认租户下仍有设备';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM users WHERE username = 'admin' AND is_system_admin = TRUE) THEN
        RAISE EXCEPTION 'admin 未设置为系统管理员';
    END IF;

    RAISE NOTICE '迁移完成：景德镇电信 % 台，上饶电信 % 台', v_jdz_devices, v_sr_devices;
END $$;

COMMIT;
