<template>
  <div class="tenants-page">
    <a-card title="租户管理">
      <template #extra>
        <a-button
          type="primary"
          @click="showCreateModal"
        >
          <plus-outlined />
          新增租户
        </a-button>
      </template>

      <a-alert
        type="info"
        show-icon
        message="每个区域对应一个租户，租户内的用户只能看到本租户的设备。新增租户后，请在用户管理中为该租户创建用户，并在分区管理中为该租户创建分区。"
        style="margin-bottom: 16px"
      />

      <a-table
        :columns="columns"
        :data-source="tenants"
        :loading="loading"
        :pagination="false"
        row-key="id"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'created_at'">
            {{ formatTime(record.created_at) }}
          </template>
        </template>
      </a-table>
    </a-card>

    <!-- 新增租户弹窗 -->
    <a-modal
      v-model:open="createModalVisible"
      title="新增租户"
      :confirm-loading="createLoading"
      @ok="handleCreate"
    >
      <a-form layout="vertical">
        <a-form-item label="租户名称">
          <a-input
            v-model:value="createForm.name"
            placeholder="例如：上饶电信"
          />
        </a-form-item>
        <a-form-item label="租户编码">
          <a-input
            v-model:value="createForm.code"
            placeholder="英文或拼音，例如：shangrao"
          />
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { message } from 'ant-design-vue'
import { PlusOutlined } from '@ant-design/icons-vue'
import dayjs from 'dayjs'
import { tenantApi, type Tenant } from '@/api/tenants'
import { useAuthStore } from '@/stores/auth'
import type { TableProps } from 'ant-design-vue'

const router = useRouter()
const authStore = useAuthStore()

const tenants = ref<Tenant[]>([])
const loading = ref(false)

// 新增弹窗
const createModalVisible = ref(false)
const createLoading = ref(false)
const createForm = reactive({
  name: '',
  code: ''
})

const columns: TableProps['columns'] = [
  { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
  { title: '租户名称', dataIndex: 'name', key: 'name' },
  { title: '租户编码', dataIndex: 'code', key: 'code' },
  { title: '创建时间', dataIndex: 'created_at', key: 'created_at' }
]

onMounted(() => {
  // 租户管理仅系统管理员可见
  if (!authStore.isSystemAdmin) {
    message.warning('仅系统管理员可以管理租户')
    router.replace({ name: 'Dashboard' })
    return
  }
  fetchTenants()
})

async function fetchTenants() {
  loading.value = true
  try {
    tenants.value = await tenantApi.list()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '获取租户列表失败')
  } finally {
    loading.value = false
  }
}

function formatTime(time: string) {
  return dayjs(time).format('YYYY-MM-DD HH:mm')
}

function showCreateModal() {
  createForm.name = ''
  createForm.code = ''
  createModalVisible.value = true
}

async function handleCreate() {
  if (!createForm.name || !createForm.code) {
    message.error('请填写租户名称和编码')
    return
  }

  createLoading.value = true
  try {
    await tenantApi.create({ name: createForm.name, code: createForm.code })
    message.success('租户创建成功')
    createModalVisible.value = false
    fetchTenants()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '创建租户失败')
  } finally {
    createLoading.value = false
  }
}
</script>

<style scoped>
.tenants-page {
  padding: 0;
}
</style>
