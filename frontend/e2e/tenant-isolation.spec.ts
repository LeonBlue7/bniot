/**
 * 租户隔离 E2E 测试（本地环境）
 *
 * 前置条件：
 * - 本地后端已启动（http://localhost:5000），前端由 Playwright 自动启动开发服务器
 * - 本地数据库已按生产形态演练迁移：景德镇电信 170 台、上饶电信 197 台
 * - 账号：admin（系统管理员，密码取环境变量 ADMIN_PASSWORD，默认 admin123）、
 *         jdzdx（景德镇电信 操作员）、srdx（上饶电信 观察员），后两者密码 test123456
 */
import { test, expect, type Page } from '@playwright/test'
import { LoginPage } from './pages/LoginPage'

const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || 'admin123'
const REGION_PASSWORD = 'test123456'

async function loginAs(page: Page, username: string, password: string) {
  const loginPage = new LoginPage(page)
  await loginPage.goto()
  await loginPage.login(username, password)
  await loginPage.expectLoginSuccess()
}

async function expectDashboardTotal(page: Page, total: string) {
  await expect(page.locator('.stat-card.cool .stat-value')).toHaveText(total, { timeout: 15000 })
}

async function expectDevicesPage(page: Page, total: number, zoneName: string) {
  await page.goto('/devices')
  await expect(page.locator('.ant-pagination-total-text')).toContainText(`共 ${total} 条`, { timeout: 15000 })

  // 表格中每一行的分区都应是指定分区
  const headerTexts = await page.locator('.ant-table-thead th').allInnerTexts()
  const index = headerTexts.findIndex(text => text.includes('分区'))
  expect(index).toBeGreaterThanOrEqual(0)

  const cells = page.locator(`.ant-table-tbody tr td:nth-child(${index + 1})`)
  const texts = (await cells.allInnerTexts()).map(text => text.trim())
  expect(texts.length).toBeGreaterThan(0)
  expect([...new Set(texts)]).toEqual([zoneName])
}

async function menuTexts(page: Page): Promise<string[]> {
  return (await page.locator('.sidebar .ant-menu-item').allInnerTexts()).map(text => text.trim())
}

function expectNoMenu(menu: string[], hidden: string[]) {
  for (const item of hidden) {
    expect(menu.some(text => text.includes(item)), `菜单不应包含「${item}」`).toBe(false)
  }
}

test.describe('租户隔离', () => {
  test('景德镇账号只看到景德镇的设备', async ({ page }) => {
    await loginAs(page, 'jdzdx', REGION_PASSWORD)
    await expectDashboardTotal(page, '170')
    await expectDevicesPage(page, 170, '景德镇电信')
  })

  test('上饶账号只看到上饶的设备', async ({ page }) => {
    await loginAs(page, 'srdx', REGION_PASSWORD)
    await expectDashboardTotal(page, '197')
    await expectDevicesPage(page, 197, '上饶电信')
  })

  test('系统管理员看到全部设备', async ({ page }) => {
    await loginAs(page, 'admin', ADMIN_PASSWORD)
    await expectDashboardTotal(page, '367')
  })

  test('景德镇账号看不到系统管理菜单', async ({ page }) => {
    await loginAs(page, 'jdzdx', REGION_PASSWORD)
    const menu = await menuTexts(page)
    expectNoMenu(menu, ['用户管理', '分区管理', '待注册设备', '租户管理'])
    expect(menu.some(text => text.includes('设备管理'))).toBe(true)
  })

  test('上饶账号看不到系统管理菜单', async ({ page }) => {
    await loginAs(page, 'srdx', REGION_PASSWORD)
    const menu = await menuTexts(page)
    expectNoMenu(menu, ['用户管理', '分区管理', '待注册设备', '租户管理'])
    expect(menu.some(text => text.includes('设备管理'))).toBe(true)
  })

  test('系统管理员可以进入待注册设备和租户管理', async ({ page }) => {
    await loginAs(page, 'admin', ADMIN_PASSWORD)
    const menu = await menuTexts(page)
    for (const item of ['用户管理', '待注册设备', '租户管理']) {
      expect(menu.some(text => text.includes(item)), `菜单应包含「${item}」`).toBe(true)
    }

    // 待注册设备菜单项只显示文字（和数量角标），不能出现函数源码等异常文本
    const pendingItem = page.locator('.sidebar .ant-menu-item', { hasText: '待注册设备' })
    await expect(pendingItem).toHaveCount(1)
    expect((await pendingItem.innerText()).trim()).toMatch(/^待注册设备\s*\d*$/)

    await page.goto('/pending-devices')
    await expect(page.locator('.ant-card-head-title')).toContainText('待注册设备', { timeout: 15000 })

    await page.goto('/tenants')
    await expect(page.locator('.ant-table-tbody')).toContainText('景德镇电信', { timeout: 15000 })
    await expect(page.locator('.ant-table-tbody')).toContainText('上饶电信')
  })

  test('景德镇账号不能打开上饶设备的详情', async ({ browser }) => {
    // 上饶账号打开第一台设备的详情，记录地址和设备名
    const srContext = await browser.newContext()
    const srPage = await srContext.newPage()
    await loginAs(srPage, 'srdx', REGION_PASSWORD)
    await srPage.goto('/devices')
    await srPage.waitForSelector('.ant-table-tbody tr a')
    await srPage.locator('.ant-table-tbody tr a').first().click()
    await srPage.waitForURL(/\/devices\/\d+/)
    const detailUrl = srPage.url()
    // 等待详情加载完成（加载完成前标题是默认的"设备详情"）
    const srTitle = srPage.locator('.ant-page-header-heading-title')
    await expect(srTitle).not.toHaveText('设备详情', { timeout: 15000 })
    const deviceName = (await srTitle.innerText()).trim()
    const deviceImei = (await srPage.locator('.ant-page-header-heading-sub-title').innerText()).trim()
    expect(deviceImei).not.toBe('')
    await srContext.close()

    // 景德镇账号访问同一地址，不应看到该设备
    const jdzContext = await browser.newContext()
    const jdzPage = await jdzContext.newPage()
    await loginAs(jdzPage, 'jdzdx', REGION_PASSWORD)
    const detailResponse = jdzPage.waitForResponse(
      response => /\/api\/devices\/\d+(\?|$)/.test(response.url()) && response.request().method() === 'GET'
    )
    await jdzPage.goto(detailUrl)
    expect((await detailResponse).status()).toBe(404)
    await expect(jdzPage.locator('.ant-page-header-heading-title')).toHaveText('设备详情')
    // 设备 IMEI（副标题）不应出现
    await expect(jdzPage.locator('.ant-page-header-heading-sub-title')).toHaveCount(0)
    await expect(jdzPage.locator('body')).not.toContainText(deviceName)
    await expect(jdzPage.locator('body')).not.toContainText(deviceImei)
    await jdzContext.close()
  })
})
