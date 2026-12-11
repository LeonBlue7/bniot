-- 回滚 scripts/migrate_tenants.sql
--
-- 把用户、分区、设备、告警迁回默认租户，删除两个区域租户，并恢复迁移前的分区布局。
-- 迁移前的布局（2026-12-11 核查）：全部设备在"景德镇电信"分区，
-- 只有 IMEI 864317088512101（南昌测试机上饶）在"上饶电信"分区；
-- "景德镇电信"分区授权给默认租户，"上饶电信"分区无授权。
--
-- 执行方式（在服务器 /opt/bniot 目录下）：
--   docker exec -i bniot-postgres psql -U bniot -d bniot -v ON_ERROR_STOP=1 < scripts/migrate_tenants_rollback.sql
--
-- 注意：
--   1. 回滚后应同时回退到迁移前的后端代码，否则系统管理员将看不到任何设备。
--   2. 迁移后新批准的设备（迁移时间之后创建）会迁回默认租户并移出分区，
--      相当于迁移前"自动建档、未分区"的状态。
--   3. 区域租户下的操作日志、通知规则、通知记录、恢复记录、备份记录会迁回默认租户，不会随租户删除。

BEGIN;

DO $$
DECLARE
    v_default_tenant_id INT;
    v_jdz_tenant_id INT;
    v_sr_tenant_id INT;
    v_jdz_zone_id INT;
    v_sr_zone_id INT;
    v_migrated_at TIMESTAMPTZ;
BEGIN
    SELECT id INTO v_default_tenant_id FROM tenants WHERE code = 'default';
    IF v_default_tenant_id IS NULL THEN
        RAISE EXCEPTION '未找到默认租户（code=default）';
    END IF;

    SELECT id INTO v_jdz_tenant_id FROM tenants WHERE code = 'jingdezhen';
    SELECT id INTO v_sr_tenant_id FROM tenants WHERE code = 'shangrao';
    IF v_jdz_tenant_id IS NULL OR v_sr_tenant_id IS NULL THEN
        RAISE EXCEPTION '未找到区域租户，无需回滚';
    END IF;

    -- 迁移时间：迁移脚本结束时把两个区域租户的 updated_at 设为迁移时刻
    SELECT max(updated_at) INTO v_migrated_at
    FROM tenants WHERE id IN (v_jdz_tenant_id, v_sr_tenant_id);
    IF v_migrated_at IS NULL THEN
        RAISE EXCEPTION '无法确定迁移时间（区域租户 updated_at 为空），请人工核对';
    END IF;

    SELECT id INTO v_jdz_zone_id FROM zones WHERE name = '景德镇电信';
    SELECT id INTO v_sr_zone_id FROM zones WHERE name = '上饶电信';
    IF v_jdz_zone_id IS NULL OR v_sr_zone_id IS NULL THEN
        RAISE EXCEPTION '未找到景德镇电信或上饶电信分区（分区是否被改名？），请人工核对';
    END IF;

    -- 用户迁回默认租户；取消系统管理员标记（迁移前没有任何系统管理员）
    UPDATE users SET tenant_id = v_default_tenant_id
    WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    UPDATE users SET is_system_admin = FALSE;

    -- 迁移前已存在的设备：迁回默认租户并恢复迁移前的分区布局
    UPDATE devices SET tenant_id = v_default_tenant_id, zone_id = v_jdz_zone_id
    WHERE created_at < v_migrated_at;
    UPDATE devices SET zone_id = v_sr_zone_id
    WHERE created_at < v_migrated_at AND device_id = '864317088512101';

    -- 迁移后新批准的设备：迁回默认租户并移出分区
    UPDATE devices SET tenant_id = v_default_tenant_id, zone_id = NULL
    WHERE created_at >= v_migrated_at;

    -- 分区迁回默认租户
    UPDATE zones SET tenant_id = v_default_tenant_id
    WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);

    -- 同步告警归属（按设备）
    UPDATE alarms a SET tenant_id = d.tenant_id
    FROM devices d
    WHERE a.device_id = d.device_id AND a.tenant_id <> d.tenant_id;

    -- 恢复分区授权
    DELETE FROM zone_tenants WHERE zone_id IN (v_jdz_zone_id, v_sr_zone_id);
    INSERT INTO zone_tenants (zone_id, tenant_id, created_at)
    VALUES (v_jdz_zone_id, v_default_tenant_id, NOW());

    -- 区域租户下的日志、通知、恢复、备份记录迁回默认租户（避免删除租户时级联删除）
    IF to_regclass('operation_logs') IS NOT NULL THEN
        UPDATE operation_logs SET tenant_id = v_default_tenant_id
        WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    END IF;
    IF to_regclass('notification_rules') IS NOT NULL THEN
        UPDATE notification_rules SET tenant_id = v_default_tenant_id
        WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    END IF;
    IF to_regclass('notification_records') IS NOT NULL THEN
        UPDATE notification_records SET tenant_id = v_default_tenant_id
        WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    END IF;
    IF to_regclass('restore_records') IS NOT NULL THEN
        UPDATE restore_records SET tenant_id = v_default_tenant_id
        WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    END IF;
    IF to_regclass('backup_records') IS NOT NULL THEN
        UPDATE backup_records SET tenant_id = v_default_tenant_id
        WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id);
    END IF;

    -- 删除区域租户
    DELETE FROM tenants WHERE id IN (v_jdz_tenant_id, v_sr_tenant_id);

    -- 回滚后检查
    IF EXISTS (SELECT 1 FROM tenants WHERE id IN (v_jdz_tenant_id, v_sr_tenant_id)) THEN
        RAISE EXCEPTION '区域租户未删除';
    END IF;
    IF EXISTS (SELECT 1 FROM users WHERE is_system_admin = TRUE) THEN
        RAISE EXCEPTION '仍存在系统管理员';
    END IF;
    IF EXISTS (SELECT 1 FROM devices WHERE tenant_id IN (v_jdz_tenant_id, v_sr_tenant_id)) THEN
        RAISE EXCEPTION '区域租户下仍有设备';
    END IF;

    RAISE NOTICE '已回滚到迁移前状态';
END $$;

COMMIT;
