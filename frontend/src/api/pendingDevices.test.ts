/**
 * 待注册设备 API 测试
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import MockAdapter from 'axios-mock-adapter'
import apiClient from './client'
import { pendingDeviceApi } from './pendingDevices'

// Mock auth store
vi.mock('@/stores/auth', () => ({
  useAuthStore: vi.fn(() => ({
    token: 'test-token',
    logout: vi.fn()
  }))
}))

describe('PendingDevices API', () => {
  let mockAxios: MockAdapter

  const mockPending = {
    id: 1,
    device_id: '864317088000001',
    status: 'pending',
    first_seen_at: '2026-12-01T00:00:00Z',
    last_seen_at: '2026-12-01T01:00:00Z',
    message_count: 2,
    last_message_type: 'datas',
    protocol_version: 'V20',
    params: { Ver: 20 },
    reviewed_by: null,
    reviewed_at: null,
    created_device_id: null,
    created_at: '2026-12-01T00:00:00Z'
  }

  beforeEach(() => {
    mockAxios = new MockAdapter(apiClient)
  })

  afterEach(() => {
    mockAxios.restore()
  })

  describe('list', () => {
    it('不带参数时使用后端默认的待审核状态', async () => {
      mockAxios.onGet('/pending-devices').reply(200, { items: [mockPending], total: 1, skip: 0, limit: 20 })

      const result = await pendingDeviceApi.list()

      expect(result.total).toBe(1)
      expect(result.items[0].device_id).toBe('864317088000001')
      expect(mockAxios.history.get[0].params).toBeUndefined()
    })

    it('应传递状态、关键字和分页参数', async () => {
      mockAxios.onGet('/pending-devices').reply(200, { items: [], total: 0, skip: 20, limit: 20 })

      await pendingDeviceApi.list({ status: 'all', keyword: '8643', skip: 20, limit: 20 })

      expect(mockAxios.history.get[0].params).toEqual({ status: 'all', keyword: '8643', skip: 20, limit: 20 })
    })

    it('无权限应抛出错误', async () => {
      mockAxios.onGet('/pending-devices').reply(403, { detail: '仅系统管理员可以管理待注册设备' })

      await expect(pendingDeviceApi.list()).rejects.toThrow()
    })
  })

  describe('count', () => {
    it('应返回待审核数量', async () => {
      mockAxios.onGet('/pending-devices/count').reply(200, { pending: 195 })

      const result = await pendingDeviceApi.count()

      expect(result.pending).toBe(195)
    })
  })

  describe('approve', () => {
    it('应提交分区和名称', async () => {
      const device = { id: 10, device_id: '864317088000001', name: '上饶1号机' }
      mockAxios.onPost('/pending-devices/1/approve').reply(200, {
        device,
        pending: { ...mockPending, status: 'approved', created_device_id: 10 }
      })

      const result = await pendingDeviceApi.approve(1, { zone_id: 12, name: '上饶1号机' })

      expect(result.device.name).toBe('上饶1号机')
      expect(result.pending.status).toBe('approved')
      expect(JSON.parse(mockAxios.history.post[0].data)).toEqual({ zone_id: 12, name: '上饶1号机' })
    })

    it('设备已注册应抛出错误', async () => {
      mockAxios.onPost('/pending-devices/1/approve').reply(400, { detail: '设备已注册' })

      await expect(pendingDeviceApi.approve(1, { zone_id: 12 })).rejects.toThrow()
    })
  })

  describe('batchApprove', () => {
    it('应提交设备ID列表和分区', async () => {
      mockAxios.onPost('/pending-devices/batch-approve').reply(200, {
        success_count: 2,
        failed_count: 1,
        failed_details: [{ id: 3, reason: '该记录已处理' }]
      })

      const result = await pendingDeviceApi.batchApprove([1, 2, 3], 12)

      expect(result.success_count).toBe(2)
      expect(result.failed_count).toBe(1)
      expect(JSON.parse(mockAxios.history.post[0].data)).toEqual({ ids: [1, 2, 3], zone_id: 12 })
    })
  })

  describe('reject', () => {
    it('应忽略指定设备', async () => {
      mockAxios.onPost('/pending-devices/1/reject').reply(200, { message: '已忽略' })

      const result = await pendingDeviceApi.reject(1)

      expect(result.message).toBe('已忽略')
    })
  })

  describe('remove', () => {
    it('应删除指定记录', async () => {
      mockAxios.onDelete('/pending-devices/1').reply(200, { message: '记录已删除' })

      const result = await pendingDeviceApi.remove(1)

      expect(result.message).toBe('记录已删除')
    })

    it('记录不存在应抛出错误', async () => {
      mockAxios.onDelete('/pending-devices/999').reply(404, { detail: '待注册记录不存在' })

      await expect(pendingDeviceApi.remove(999)).rejects.toThrow()
    })
  })
})
