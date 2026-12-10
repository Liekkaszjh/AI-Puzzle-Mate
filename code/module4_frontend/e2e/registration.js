import { expect } from '@playwright/test'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { join } from 'node:path'

export async function submitRegistration(page) {
  const email = await page.getByLabel('邮箱').inputValue()
  await page.getByRole('button', { name: '发送验证码' }).click()
  await expect(page.getByText('验证码已发送，请查收邮件', { exact: true })).toBeVisible()
  const filename = createHash('sha256').update(email.toLowerCase()).digest('hex')
  const code = await readFile(join(process.env.E2E_TEMP, filename), 'ascii')
  await page.getByLabel('验证码', { exact: true }).fill(code)
  await page.getByRole('button', { name: '创建账号' }).click()
}
