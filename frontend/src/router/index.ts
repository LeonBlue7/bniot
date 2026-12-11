/**
 * Vue Router 配置
 */
import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录', requiresAuth: false }
  },
  {
    path: '/',
    name: 'Layout',
    component: () => import('@/layouts/MainLayout.vue'),
    redirect: '/dashboard',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'dashboard',
        name: 'Dashboard',
        component: () => import('@/views/Dashboard.vue'),
        meta: { title: '仪表盘', requiresAuth: true }
      },
      {
        path: 'devices',
        name: 'Devices',
        component: () => import('@/views/Devices.vue'),
        meta: { title: '设备管理', requiresAuth: true }
      },
      {
        path: 'devices/:id',
        name: 'DeviceDetail',
        component: () => import('@/views/DeviceDetail.vue'),
        meta: { title: '设备详情', requiresAuth: true }
      },
      {
        path: 'zones',
        name: 'Zones',
        component: () => import('@/views/Zones.vue'),
        meta: { title: '分区管理', requiresAuth: true }
      },
      {
        path: 'alarms',
        name: 'Alarms',
        component: () => import('@/views/Alarms.vue'),
        meta: { title: '告警中心', requiresAuth: true }
      },
      {
        path: 'reports',
        name: 'Reports',
        component: () => import('@/views/Reports.vue'),
        meta: { title: '报表分析', requiresAuth: true }
      },
      {
        path: 'users',
        name: 'Users',
        component: () => import('@/views/Users.vue'),
        meta: { title: '用户管理', requiresAuth: true, roles: ['admin'] }
      },
      {
        path: 'pending-devices',
        name: 'PendingDevices',
        component: () => import('@/views/PendingDevices.vue'),
        meta: { title: '待注册设备', requiresAuth: true, roles: ['admin'], systemAdmin: true }
      },
      {
        path: 'tenants',
        name: 'Tenants',
        component: () => import('@/views/Tenants.vue'),
        meta: { title: '租户管理', requiresAuth: true, roles: ['admin'], systemAdmin: true }
      },
      {
        path: 'settings',
        name: 'Settings',
        component: () => import('@/views/Settings.vue'),
        meta: { title: '系统设置', requiresAuth: true }
      },
      {
        path: 'profile',
        name: 'Profile',
        component: () => import('@/views/Profile.vue'),
        meta: { title: '个人中心', requiresAuth: true }
      }
    ]
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/views/NotFound.vue'),
    meta: { title: '页面不存在', requiresAuth: false }
  }
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes
})

// 路由守卫
router.beforeEach((to, _from, next) => {
  const authStore = useAuthStore()
  const meta = to.meta as { title?: string; requiresAuth?: boolean; roles?: string[]; systemAdmin?: boolean }

  // 页面标题统一固定为"物联网智能管控系统"（在 index.html 中定义），不再随路由动态变化

  // 检查认证
  if (meta.requiresAuth && !authStore.isAuthenticated) {
    next({ name: 'Login', query: { redirect: to.fullPath } })
    return
  }

  // 检查角色权限
  if (meta.roles && meta.roles.length > 0) {
    if (!authStore.userRole || !meta.roles.includes(authStore.userRole)) {
      next({ name: 'Dashboard' })
      return
    }
  }

  // 检查系统管理员权限
  if (meta.systemAdmin && !authStore.isSystemAdmin) {
    next({ name: 'Dashboard' })
    return
  }

  // 已登录用户访问登录页，跳转到首页
  if (to.name === 'Login' && authStore.isAuthenticated) {
    next({ name: 'Dashboard' })
    return
  }

  next()
})

export default router