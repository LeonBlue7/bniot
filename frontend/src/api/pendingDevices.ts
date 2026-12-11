/**
 * 待注册设备 API（仅系统管理员）
 *
 * 未知 IMEI 上线时由后端记录到待注册列表；审核通过后才成为正式设备。
 */
import apiClient from './client'
import type { Device, PendingDevice, PendingDeviceListResponse, PendingDeviceStatus } from '@/types'

export interface PendingDeviceQueryParams {
  status?: PendingDeviceStatus | 'all'
  keyword?: string
  skip?: number
  limit?: number
}

export interface BatchApproveResult {
  success_count: number
  failed_count: number
  failed_details: Array<Record<string, unknown>>
}

export const pendingDeviceApi = {
  /**
   * 获取待注册设备列表（默认只返回待审核）
   */
  async list(params?: PendingDeviceQueryParams): Promise<PendingDeviceListResponse> {
    const response = await apiClient.get<PendingDeviceListResponse>('/pending-devices', { params })
    return response.data
  },

  /**
   * 获取待审核数量
   */
  async count(): Promise<{ pending: number }> {
    const response = await apiClient.get<{ pending: number }>('/pending-devices/count')
    return response.data
  },

  /**
   * 批准单台设备入网
   */
  async approve(id: number, data: { zone_id: number; name?: string }): Promise<{ device: Device; pending: PendingDevice }> {
    const response = await apiClient.post<{ device: Device; pending: PendingDevice }>(
      `/pending-devices/${id}/approve`,
      data
    )
    return response.data
  },

  /**
   * 批量批准到指定分区
   */
  async batchApprove(ids: number[], zoneId: number): Promise<BatchApproveResult> {
    const response = await apiClient.post<BatchApproveResult>('/pending-devices/batch-approve', {
      ids,
      zone_id: zoneId
    })
    return response.data
  },

  /**
   * 忽略待注册设备
   */
  async reject(id: number): Promise<{ message: string }> {
    const response = await apiClient.post<{ message: string }>(`/pending-devices/${id}/reject`)
    return response.data
  },

  /**
   * 删除待注册记录
   */
  async remove(id: number): Promise<{ message: string }> {
    const response = await apiClient.delete<{ message: string }>(`/pending-devices/${id}`)
    return response.data
  }
}
