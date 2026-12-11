<template>
  <div class="users-page">
    <a-card title="用户管理">
      <template #extra>
        <a-button
          type="primary"
          @click="showCreateModal"
        >
          <plus-outlined />
          添加用户
        </a-button>
      </template>

      <a-table
        :columns="columns"
        :data-source="users"
        :loading="loading"
        :pagination="false"
        row-key="id"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'role'">
            <a-tag :color="getRoleColor(record.role)">
              {{ getRoleText(record.role) }}
            </a-tag>
            <a-tag
              v-if="record.is_system_admin"
              color="gold"
            >
              系统管理员
            </a-tag>
          </template>
          <template v-else-if="column.key === 'tenant'">
            {{ getTenantName(record.tenant_id) }}
          </template>
          <template v-else-if="column.key === 'is_active'">
            <a-tag :color="record.is_active ? 'green' : 'red'">
              {{ record.is_active ? '正常' : '禁用' }}
            </a-tag>
          </template>
          <template v-else-if="column.key === 'created_at'">
            {{ formatTime(record.created_at) }}
          </template>
          <template v-else-if="column.key === 'action'">
            <a-space>
              <a-button
                size="small"
                @click="showEditModal(record)"
              >
                编辑
              </a-button>
              <a-button
                size="small"
                :type="record.is_active ? 'default' : 'primary'"
                @click="handleToggleStatus(record)"
              >
                {{ record.is_active ? '禁用' : '启用' }}
              </a-button>
            </a-space>
          </template>
        </template>
      </a-table>
    </a-card>

    <!-- 创建用户弹窗 -->
    <a-modal
      v-model:open="createModalVisible"
      title="添加用户"
      :confirm-loading="createLoading"
      @ok="handleCreate"
    >
      <a-form layout="vertical">
        <a-form-item label="用户名">
          <a-input
            v-model:value="createForm.username"
            placeholder="请输入用户名"
            autocomplete="off"
          />
        </a-form-item>
        <a-form-item label="密码">
          <a-input-password
            v-model:value="createForm.password"
            placeholder="请输入密码"
            autocomplete="new-password"
          />
        </a-form-item>
        <a-form-item label="角色">
          <a-select v-model:value="createForm.role">
            <a-select-option value="admin">
              管理员
            </a-select-option>
            <a-select-option value="operator">
              操作员
            </a-select-option>
            <a-select-option value="viewer">
              观察员
            </a-select-option>
          </a-select>
        </a-form-item>
        <a-form-item
          v-if="authStore.isSystemAdmin"
          label="所属租户"
        >
          <a-select
            v-model:value="createForm.tenant_id"
            placeholder="请选择租户"
          >
            <a-select-option
              v-for="tenant in tenants"
              :key="tenant.id"
              :value="tenant.id"
            >
              {{ tenant.name }} ({{ tenant.code }})
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>

    <!-- 编辑用户弹窗 -->
    <a-modal
      v-model:open="editModalVisible"
      title="编辑用户"
      :confirm-loading="editLoading"
      @ok="handleEdit"
    >
      <a-form layout="vertical">
        <a-form-item label="用户名">
          <a-input
            v-model:value="editForm.username"
            disabled
          />
        </a-form-item>
        <a-form-item label="角色">
          <a-select v-model:value="editForm.role">
            <a-select-option value="admin">
              管理员
            </a-select-option>
            <a-select-option value="operator">
              操作员
            </a-select-option>
            <a-select-option value="viewer">
              观察员
            </a-select-option>
          </a-select>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { message } from 'ant-design-vue'
import { PlusOutlined } from '@ant-design/icons-vue'
import dayjs from 'dayjs'
import { userApi } from '@/api'
import { tenantApi, type Tenant } from '@/api/tenants'
import { useAuthStore } from '@/stores/auth'
import type { User } from '@/types'
import type { TableProps } from 'ant-design-vue'

const authStore = useAuthStore()

const users = ref<User[]>([])
const tenants = ref<Tenant[]>([])
const loading = ref(false)
const createLoading = ref(false)
const editLoading = ref(false)

// 创建弹窗
const createModalVisible = ref(false)
const createForm = reactive({
  username: '',
  password: '',
  role: 'viewer' as 'admin' | 'operator' | 'viewer',
  tenant_id: undefined as number | undefined
})

// 编辑弹窗
const editModalVisible = ref(false)
const editForm = reactive({
  username: '',
  role: 'viewer' as 'admin' | 'operator' | 'viewer'
})
const editUserId = ref<number>(0)

// 表格列
const columns: TableProps['columns'] = [
  { title: '用户名', dataIndex: 'username', key: 'username' },
  { title: '角色', dataIndex: 'role', key: 'role' },
  { title: '所属租户', dataIndex: 'tenant_id', key: 'tenant' },
  { title: '状态', dataIndex: 'is_active', key: 'is_active' },
  { title: '创建时间', dataIndex: 'created_at', key: 'created_at' },
  { title: '操作', key: 'action', width: 150 }
]

onMounted(() => {
  fetchUsers()
  fetchTenants()
})

async function fetchTenants() {
  try {
    // 系统管理员拿到全部租户；租户管理员只拿到本租户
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

async function fetchUsers() {
  loading.value = true
  try {
    users.value = await userApi.list()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    console.error('获取用户列表失败:', error)
    message.error(error.response?.data?.detail || '获取用户列表失败')
  } finally {
    loading.value = false
  }
}

function formatTime(time: string) {
  return dayjs(time).format('YYYY-MM-DD HH:mm')
}

function getRoleText(role: string) {
  const roles: Record<string, string> = {
    admin: '管理员',
    operator: '操作员',
    viewer: '观察员'
  }
  return roles[role] || role
}

function getRoleColor(role: string) {
  const colors: Record<string, string> = {
    admin: 'purple',
    operator: 'blue',
    viewer: 'default'
  }
  return colors[role] || 'default'
}

function showCreateModal() {
  createForm.username = ''
  createForm.password = ''
  createForm.role = 'viewer'
  createForm.tenant_id = authStore.user?.tenant_id
  createModalVisible.value = true
}

async function handleCreate() {
  if (!createForm.username || !createForm.password) {
    message.error('请填写用户名和密码')
    return
  }

  if (authStore.isSystemAdmin && !createForm.tenant_id) {
    message.error('请选择所属租户')
    return
  }

  createLoading.value = true
  try {
    await userApi.create({
      username: createForm.username,
      password: createForm.password,
      role: createForm.role,
      // 只有系统管理员可以指定租户
      ...(authStore.isSystemAdmin ? { tenant_id: createForm.tenant_id } : {})
    })
    message.success('用户创建成功')
    createModalVisible.value = false
    fetchUsers()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '创建用户失败')
  } finally {
    createLoading.value = false
  }
}

function showEditModal(user: User) {
  editUserId.value = user.id
  editForm.username = user.username
  editForm.role = user.role
  editModalVisible.value = true
}

async function handleEdit() {
  editLoading.value = true
  try {
    await userApi.update(editUserId.value, { role: editForm.role })
    message.success('用户更新成功')
    editModalVisible.value = false
    fetchUsers()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '更新用户失败')
  } finally {
    editLoading.value = false
  }
}

async function handleToggleStatus(user: User) {
  try {
    const newStatus = !user.is_active
    await userApi.updateStatus(user.id, { is_active: newStatus })
    message.success(newStatus ? '用户已启用' : '用户已禁用')
    fetchUsers()
  } catch (err: unknown) {
    const error = err as { response?: { data?: { detail?: string } } }
    message.error(error.response?.data?.detail || '操作失败')
  }
}
</script>

<style scoped>
.users-page {
  padding: 0;
}

/* 修复按钮文字间距问题 - Ant Design Vue 小按钮渲染中文时的 letter-spacing 问题 */
.users-page :deep(.ant-space .ant-btn-sm) {
  letter-spacing: 0 !important;
}

.users-page :deep(.ant-btn-sm span) {
  letter-spacing: 0 !important;
  word-spacing: 0 !important;
}
</style>
