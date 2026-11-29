import { expect, test } from '@playwright/test'

test('runs an eligible refund, restores it, and records approval', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('pageerror', (error) => consoleErrors.push(error.message))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Support Console' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Ready for a ticket' })).toBeVisible()
  await page.getByRole('button', { name: 'Run ticket' }).click()
  const pending = page.getByRole('heading', { name: 'Refund needs approval' })
  await expect(pending).toBeVisible()
  await expect(pending).toBeFocused()
  await expect(page.getByText('₹499.00', { exact: true })).toBeVisible()
  await expect(page.getByText('Read refund policy', { exact: true })).toBeVisible()
  await expect(page.getByText('Record mock refund', { exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Run ticket' })).toBeDisabled()

  await page.reload()
  await expect(pending).toBeVisible()
  await page.getByRole('button', { name: 'Approve mock refund' }).click()
  await expect(page.getByRole('heading', { name: 'Mock refund recorded' })).toBeVisible()
  await expect(page.getByText('Record mock refund', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve mock refund' })).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Mock refund recorded' })).toBeVisible()
  await page.getByRole('button', { name: 'New demo' }).click()
  await expect(page.getByRole('heading', { name: 'Ready for a ticket' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Run ticket' })).toBeFocused()
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await page.getByRole('button', { name: 'Reject', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Refund proposal rejected' })).toBeVisible()
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(pending).toBeVisible()
  await page.getByRole('button', { name: 'New demo' }).click()
  await expect(page.getByRole('button', { name: 'Run ticket' })).toBeFocused()
  expect(consoleErrors).toEqual([])
})

test('reviews rejection, order status, policy denial, and escalation', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await page.getByRole('button', { name: 'Reject', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Refund proposal rejected' })).toBeVisible()
  await expect(page.getByText('Record mock refund', { exact: true })).toHaveCount(0)

  for (const [scenario, heading] of [
    ['Delivery status', 'Order status found'],
    ['Outside policy', 'Refund declined by policy'],
    ['Escalation', 'Needs human review'],
  ] as const) {
    await page.getByText(scenario, { exact: true }).click()
    await expect(page.getByRole('radio', { name: new RegExp(scenario) })).toBeChecked()
    await page.getByRole('button', { name: 'Run ticket' }).click()
    await expect(page.getByRole('heading', { name: heading })).toBeVisible()
  }
})

test('keeps a mobile, keyboard-driven path usable in dark theme', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await page.getByRole('button', { name: 'Switch to dark theme' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  const selected = page.getByRole('radio', { name: /Refund review/ })
  await selected.focus()
  await selected.press('ArrowDown')
  await expect(page.getByRole('radio', { name: /Delivery status/ })).toBeChecked()
  await page.getByRole('button', { name: 'Run ticket' }).press('Enter')
  await expect(page.getByRole('heading', { name: 'Order status found' })).toBeFocused()
  expect(await page.locator('body').evaluate((body) => body.scrollWidth)).toBeLessThanOrEqual(375)
})

test('recovers from an expired saved session without retrying a write', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByRole('heading', { name: 'Refund needs approval' })).toBeVisible()
  await page.route('**/tickets/*', async (route) => {
    if (route.request().method() === 'GET') await route.fulfill({ status: 401, json: { detail: 'invalid_session' } })
    else await route.continue()
  })
  await page.reload()
  await expect(page.getByText('This demo session expired.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByRole('heading', { name: 'Refund needs approval' })).toBeVisible()
})

test('reads the saved decision after a conflicting response without repeating approval', async ({ page }) => {
  let submitted = 0
  await page.goto('/')
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByRole('heading', { name: 'Refund needs approval' })).toBeVisible()
  await page.route('**/tickets/*/decision', async (route) => {
    submitted += 1
    const response = await route.fetch()
    expect(response.ok()).toBeTruthy()
    await route.fulfill({ status: 409, json: { detail: 'decision_not_available' } })
  })
  await page.getByRole('button', { name: 'Approve mock refund' }).click()
  await expect(page.getByRole('heading', { name: 'Mock refund recorded' })).toBeVisible()
  await expect(page.getByText('The latest saved decision is shown below.')).toBeVisible()
  expect(submitted).toBe(1)
})

test('shows the right recovery when session or minute limits are reached', async ({ page }) => {
  await page.goto('/')
  await page.route('**/sessions', async (route) => {
    await route.fulfill({ status: 429, json: { detail: 'demo_rate_limit' } })
  }, { times: 1 })
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByText('The demo is busy. Try again in a minute.')).toBeVisible()

  await page.route('**/tickets', async (route) => {
    await route.fulfill({ status: 429, json: { detail: 'demo_session_limit' } })
  }, { times: 1 })
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByText('This demo session reached its limit.', { exact: false })).toBeVisible()
  await page.getByRole('button', { name: 'New demo' }).click()
  await page.getByRole('button', { name: 'Run ticket' }).click()
  await expect(page.getByRole('heading', { name: 'Refund needs approval' })).toBeVisible()
})
