import { test, expect } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('../../../', import.meta.url))
const python = fileURLToPath(new URL(process.platform === 'win32' ? '../../../.venv/Scripts/python.exe' : '../../../.venv/bin/python', import.meta.url))
const database = join(process.env.E2E_TEMP, 'e2e.sqlite3')

test('administrator can find, edit and disable registered players', async ({ page }) => {
  const suffix = Date.now()
  const playerUsername = `managed-${suffix}`
  const adminUsername = `admin-${suffix}`
  await page.goto('/')
  await page.getByRole('button', { name: '注册', exact: true }).click()
  await page.getByLabel('账号').fill(playerUsername)
  await page.getByLabel('注册昵称').fill('待管理玩家')
  await page.getByLabel('密码', { exact: true }).fill('player-password')
  await page.getByRole('button', { name: '创建账号' }).click()
  await expect(page.getByRole('button', { name: '开始新的一局' })).toBeVisible()
  await page.getByRole('button', { name: '退出登录' }).click()

  execFileSync(python, ['-c', 'import sys; from module3_host.storage import Repository; Repository(sys.argv[1]).create_admin(sys.argv[2], "admin-password", "管理员")', database, adminUsername],
    { cwd: root, env: { ...process.env, PYTHONPATH: `${root}code` } })
  await page.getByLabel('账号').fill(adminUsername)
  await page.getByLabel('密码', { exact: true }).fill('admin-password')
  await page.locator('button[type=submit]').filter({ hasText: /^登录$/ }).click()
  await expect(page.getByRole('heading', { name: '注册用户管理' })).toBeVisible()
  await expect(page.getByRole('button', { name: '开始新的一局' })).toHaveCount(0)

  await page.getByLabel('搜索账号或昵称').fill(playerUsername)
  await expect(page.getByRole('button', { name: '搜索', exact: true })).toHaveAttribute('type', 'submit')
  await page.getByRole('button', { name: '搜索' }).click()
  await expect(page.getByText(playerUsername, { exact: true })).toBeVisible()
  await page.getByLabel(`${playerUsername} 的昵称`).fill('已管理玩家')
  await page.getByRole('button', { name: '保存昵称' }).click()
  await expect(page.getByLabel(`${playerUsername} 的昵称`)).toHaveValue('已管理玩家')
  await page.getByRole('button', { name: '禁用账号' }).click()
  await expect(page.getByRole('button', { name: '启用账号' })).toBeVisible()
  await page.getByRole('button', { name: '启用账号' }).click()
  await expect(page.getByRole('button', { name: '禁用账号' })).toBeVisible()
})
