<template>
  <div class="pending-devices-page">
    <a-card title="待注册设备">
      <a-alert
        type="info"
        show-icon
        message="未注册的设备上线后会自动出现在这里，不会计入仪表盘和设备列表。审核通过并指定分区后，设备才会成为正式设备。"
        style="margin-bottom: 16px"
      />

      <a-space
        style="margin-bottom: 16px"
        wrap
      >
        <a-radio-group
          v-model:value="statusFilter"
          @change="handleFilterChange"
        >
          <a-radio-button value="pending">
            待审核
          </a-radio-button>
          <a-radio-button value="approved">
            已批准
          </a-radio-button>
          <a-radio-button value="rejected">
            已忽略
          </a-radio-button>
          <a-radio-button value="all">
            全部
          </a-radio-button>
        </a-radio-group>
        <a-input-search
          v-model:value="keyword"
          placeholder="按 IMEI 搜索"
          style="width: 240px"
          allow-clear
          @search="handleSearch"
        />
        <a-button
          type="primary"
          :disabled="selectedRowKeys.length === 0"
          @click="showBatchApproveModal"
        >
          批量批准 ({{ selectedRowKeys.length }})
        </a-button>
        <a-button @click="fetchList">
          刷新
        </a-button>
      </a-space>

      <a-table
        :columns="columns"
        :data-source="items"
        :loading="loading"
        row-key="id"
        :pagination="pagination"
        :row-selection="statusFilter === 'pending' ? rowSelection : undefined"
        @change="handleTableChange"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'status'">
            <a-tag :color="getStatusColor(record.status)">
              {{ getStatusText(record.status) }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'first_seen_at'">
            {{ formatTime(record.first_seen_at) }}
          </template>
          <template v-else-if="column.key === 'last_seen_at'">
            {{ formatTime(record.last_seen_at) }}
          </template>
          <template v-else-if="column.key === 'protocol_version'">
            {{ record.protocol_version || '-' }}
          </template>
          <template v-else-if="column.key === 'last_message_type'">
            {{ record.last_message_type || '-' }}
          </template>
          <template v-else-if="column.key === 'action'">
            <a-space>
              <a-button
                v-if="record.status === 'pending'"
                size="small"
                type="primary"
                @click="showApproveModal(record)"
              >
                批准
              </a-button>
              <a-button
                v-if="record.status === 'pending'"
                size="small"
                @click="handleReject(record)"
              >
                忽略
              </a-button>
              <a-button
                size="small"
                danger
                @click="handleDelete(record)"
              >
                删除
              </a-button>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>

    <!-- 批准弹窗 -->
    <a-modal
      v-model:open="approveModalVisible"
      title="批准设备入网"
      :confirm-loading="approveLoading"
      @ok="handleApprove"
    >
      <a-form layout="vertical">
        <a-form-item label="设备 IMEI">
          <a-input
            :value="approveTarget?.device_id"
            disabled
          />
        </a-form-item>
        <a-form-item label="所属分区">
          <a-select
            v-model:value="approveForm.zone_id"
            placeholder="请选择分区"
            style="width: 100%"
          >
            <a-select-option
              v-for="zone in zones"
              :key="zone.id"
              :value="zone.id"
            >
              {{ zone.name }}（{{ getTenantName(zone.tenant_id) }}）
            </a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item label="设备名称（可选）">
          <a-input
            v-model:value="approveForm.name"
            placeholder="留空则使用默认名称"
          />
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 批量批准弹窗 -->
    <a-modal
      v-model:open="batchModalVisible"
      title="批量批准"
      :confirm-loading="batchLoading"
      @ok="handleBatchApprove"
    >
      <a-form layout="vertical">
        <a-form-item :label="`已选择 ${selectedRowKeys.length} 台设备`">
          <a-select
            v-model:value="batchZoneId"
            placeholder="请选择分区"
            style="width: 100%"
          >
            <a-select-option
              v-for="zone in zones"
              :key="zone.id"
              :value="zone.id"
            >
              {{ zone.name }}（{{ getTenantName(zone.tenant_id) }}）
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { message, Modal } from 'ant-design-vue'
import dayjs from 'dayjs'
import { pendingDeviceApi } from '@/api/pendingDevices'
import { zoneApi } from '@/api/zones'
import { tenantApi, type Tenant } from '@/api/tenants'
import { useAuthStore } from '@/stores/auth'
import type { PendingDevice, PendingDeviceStatus, Zone } from '@/types'
import type { TableProps } from 'ant-design-vue'

const router = useRouter()
const authStore = useAuthStore()

const items = ref<PendingDevice[]>([])
const zones = ref<Zone[]>([])
const tenants = ref<Tenant[]>([])
const loading = ref(false)

const statusFilter = ref<PendingDeviceStatus | 'all'>('pending')
const keyword = ref('')
const selectedRowKeys = ref<number[]>([])

const pagination = reactive({
  current: 1,
  pageSize: 20,
  total: 0,
  showSizeChanger: false
})

// 批准弹窗
const approveModalVisible = ref(false)
const approveLoading = ref(false)
const approveTarget = ref<PendingDevice | null>(null)
const approveForm = reactive({
  zone_id: undefined as number | undefined,
  name: ''
})

// 批量批准弹窗
const batchModalVisible = ref(false)
const batchLoading = ref(false)
const batchZoneId = ref<number | undefined>(undefined)

const columns: TableProps['columns'] = [
  { title: 'IMEI', dataIndex: 'device_id', key: 'device_id' },
  { title: '协议版本', dataIndex: 'protocol_version', key: 'protocol_version', width: 100 },
  { title: '消息数', dataIndex: 'message_count', key: 'message_count', width: 90 },
  { title: '最近消息', dataIndex: 'last_message_type', key: 'last_message_type', width: 130 },
  { title: '首次出现', dataIndex: 'first_seen_at', key: 'first_seen_at' },
  { title: '最后上报', dataIndex: 'last_seen_at', key: 'last_seen_at' },
  { title: '状态', dataIndex: 'status', key: 'status', width: 100 },
  { title: '操作', key: 'action', width: 220 }
]

const rowSelection = computed(() => ({
  selectedRowKeys: selectedRowKeys.value,
  onChange: (keys: number[]) => {
    selectedRowKeys.value = keys
  }
}))

onMounted(async () => {
  // 待注册设备仅系统管理员可见
  if (!authStore.isSystemAdmin) {
    message.warning('仅系统管理员可以管理待注册设备')
    router.replace({ name: 'Dashboard' })
    return
  }
  await Promise.all([loadZones(), loadTenants()])
  await fetchList()
})

async function loadZones() {
  try {
    zones.value = await zoneApi.list()
  } catch (err: unknown) {
    console.error('获取分区列表失败:', err)
    zones.value = []
  }
}

async function loadTenants() {
  try {
    tenants.value = await tenantApi.list()
  } catch (err: unknown) {
    console.error('获取租户列表失败:', err)
    tenants.value = []
  }
}

function getTenantName(tenantId: number): string {
  const tenant = tenants.value.find(t => t.id === tenantId)
  return tenant?.name || `租户 ${tenantId}`
}

async function fetchList() {
  loading.value = true
  try {
    const result = await pendingDeviceApi.list({
      status: statusFilter.value,
      keyword: keyword.value || undefined,
      skip: (pagination.current - 1) * pagination.pageSize,
      limit: pagination.pageSize
    })
    items.value = result.items
    pagination.total = result.total
    selectedRowKeys.value = []
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '获取待注册设备失败')
  } finally {
    loading.value = false
  }
}

function handleFilterChange() {
  pagination.current = 1
  fetchList()
}

function handleSearch() {
  pagination.current = 1
  fetchList()
}

function handleTableChange(pager: { current?: number }) {
  pagination.current = pager.current || 1
  fetchList()
}

function formatTime(time: string) {
  return dayjs(time).format('YYYY-MM-DD HH:mm:ss')
}

function getStatusText(status: PendingDeviceStatus) {
  const texts: Record<PendingDeviceStatus, string> = {
    pending: '待审核',
    approved: '已批准',
    rejected: '已忽略'
  }
  return texts[status] || status
}

function getStatusColor(status: PendingDeviceStatus) {
  const colors: Record<PendingDeviceStatus, string> = {
    pending: 'orange',
    approved: 'green',
    rejected: 'default'
  }
  return colors[status] || 'default'
}

function showApproveModal(record: PendingDevice) {
  approveTarget.value = record
  approveForm.zone_id = undefined
  approveForm.name = ''
  approveModalVisible.value = true
}

async function handleApprove() {
  if (!approveTarget.value || !approveForm.zone_id) {
    message.error('请选择分区')
    return
  }

  approveLoading.value = true
  try {
    await pendingDeviceApi.approve(approveTarget.value.id, {
      zone_id: approveForm.zone_id,
      name: approveForm.name || undefined
    })
    message.success('设备已批准入网')
    approveModalVisible.value = false
    fetchList()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '批准失败')
  } finally {
    approveLoading.value = false
  }
}

function showBatchApproveModal() {
  batchZoneId.value = undefined
  batchModalVisible.value = true
}

async function handleBatchApprove() {
  if (!batchZoneId.value) {
    message.error('请选择分区')
    return
  }

  batchLoading.value = true
  try {
    const result = await pendingDeviceApi.batchApprove(selectedRowKeys.value, batchZoneId.value)
    if (result.success_count > 0) {
      message.success(`成功批准 ${result.success_count} 台`)
    }
    if (result.failed_count > 0) {
      // 逐条说明失败原因，最多显示 5 条
      const details = result.failed_details
        .slice(0, 5)
        .map(item => `${item.device_id || item.id}：${item.reason}`)
        .join('；')
      const more = result.failed_count > 5 ? ` 等 ${result.failed_count} 条` : ''
      message.warning(`失败 ${result.failed_count} 台：${details}${more}`)
    }
    batchModalVisible.value = false
    fetchList()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '批量批准失败')
  } finally {
    batchLoading.value = false
  }
}

function handleReject(record: PendingDevice) {
  Modal.confirm({
    title: '确认忽略',
    content: `忽略后，设备 ${record.device_id} 再次上报时不会回到待审核列表。`,
    okText: '忽略',
    cancelText: '取消',
    async onOk() {
      try {
        await pendingDeviceApi.reject(record.id)
        message.success('已忽略')
        fetchList()
      } catch (err: unknown) {
        const error = err as { response?: { data?: { detail?: string } } }
        message.error(error.response?.data?.detail || '操作失败')
      }
    }
  })
}

function handleDelete(record: PendingDevice) {
  Modal.confirm({
    title: '确认删除',
    content: `删除记录后，设备 ${record.device_id} 再次上报时会重新进入待审核列表。`,
    okText: '删除',
    okType: 'danger',
    cancelText: '取消',
    async onOk() {
      try {
        await pendingDeviceApi.remove(record.id)
        message.success('记录已删除')
        fetchList()
      } catch (err: unknown) {
        const error = err as { response?: { data?: { detail?: string } } }
        message.error(error.response?.data?.detail || '删除失败')
      }
    }
  })
}
</script>

<style scoped>
.pending-devices-page {
  padding: 0;
}

.pending-devices-page :deep(.ant-space .ant-btn-sm) {
  letter-spacing: 0 !important;
}
</style>
