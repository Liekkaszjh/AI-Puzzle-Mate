import { test, expect } from '@playwright/test'
import { submitRegistration } from './registration.js'

async function register(page) {
  await page.getByRole('button', { name: '注册', exact: true }).click()
  await page.getByLabel('邮箱').fill(`quality-${Date.now()}@example.com`)
  await page.getByLabel('注册昵称').fill('质量回归玩家')
  await page.getByLabel('密码', { exact: true }).fill('quality-test-password')
  await submitRegistration(page)
  await expect(page.getByRole('button', { name: '开始新的一局' })).toBeEnabled()
}

test('form submit intent stays explicit through login, setup and game controls', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: '邮箱登录' })).toHaveAttribute('type', 'submit')
  await register(page)
  for (const name of ['保存我的昵称', '修改密码', '开始新的一局']) {
    await expect(page.getByRole('button', { name, exact: true })).toHaveAttribute('type', 'submit')
  }
  await page.getByRole('button', { name: '开始新的一局' }).click()
  await expect(page.getByRole('button', { name: '提问', exact: true })).toHaveAttribute('type', 'submit')
  await page.getByLabel('你的问题（是 / 否 / 无关）').fill('和身高有关吗？')
  await page.getByRole('button', { name: '提问', exact: true }).click()
  await expect(page.locator('.turn')).toHaveCount(3)
  await page.getByText('我要提交完整还原', { exact: true }).click()
  await expect(page.getByRole('button', { name: '提交答案并评分' })).toHaveAttribute('type', 'submit')
  await page.getByLabel('请写出完整故事与原因').fill('无关的故事')
  await page.getByRole('button', { name: '提交答案并评分' }).click()
  await expect(page.locator('.score')).toBeVisible()
})

test('roundtable decorations retain a generic font fallback', async ({ page }) => {
  await page.goto('/')
  await register(page)
  await page.getByRole('button', { name: '开始新的一局' }).click()
  for (const selector of ['.table-mark', '.soup-bowl']) {
    await expect(page.locator(selector)).toHaveCSS('font-family', /,\s*serif$/)
    await expect(page.locator(selector)).toBeVisible()
  }
})
