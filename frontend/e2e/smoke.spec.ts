import { expect, test, type Page } from '@playwright/test'

// Throwaway accounts in the local development database only.
const run = Date.now().toString(36)
const password = `e2e-local-only-${run}`
const owner = { name: 'Owen Santos', email: `owner-${run}@example.com` }
const invitee = { name: 'Ivy Ramos', email: `driver-${run}@example.com` }
const workspaceName = `E2E Logistics ${run}`

async function register(page: Page, who: { name: string; email: string }) {
  await page.getByLabel('Full name').fill(who.name)
  await page.getByLabel('Email').fill(who.email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Create account' }).click()
}

test.describe.configure({ mode: 'serial' })

test('sign up, create a workspace, sign out and back in', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)

  await page.getByRole('link', { name: 'Create an account' }).click()
  await register(page, owner)

  await expect(page.getByRole('heading', { name: 'Welcome, Owen' })).toBeVisible()
  await page.getByLabel('Workspace name').fill(workspaceName)
  await page.getByRole('button', { name: 'Create workspace' }).click()

  await expect(page).toHaveURL(/\/w\/[0-9a-f-]+\/overview$/)
  await expect(page.getByRole('heading', { level: 1, name: /, Owen$/ })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Workspace' })).toContainText('Asia/Manila')

  await page.getByRole('button', { name: 'Account menu' }).click()
  await page.getByRole('menuitem', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)

  await page.getByLabel('Email').fill(owner.email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /, Owen$/ })).toBeVisible()
})

test('invite a driver who signs up from the link and joins', async ({ page, browser }) => {
  await page.goto('/login')
  await page.getByLabel('Email').fill(owner.email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('link', { name: 'Invite your team' }).click()

  await page.getByRole('button', { name: 'Invite member' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Email').fill(invitee.email)
  await dialog.getByLabel('Role').selectOption('driver')
  await dialog.getByRole('button', { name: 'Create invitation' }).click()
  const link = await dialog.getByLabel('Invitation link').inputValue()
  expect(link).toMatch(/^http:\/\/localhost:5173\/invitations\/[\w-]{40,}$/)
  await dialog.getByRole('button', { name: 'Done' }).click()

  // A different browser profile: the invitee has no session yet.
  const context = await browser.newContext()
  const guest = await context.newPage()
  await guest.goto(link)
  await guest.getByRole('link', { name: 'Create an account' }).click()
  await register(guest, invitee)
  await expect(guest).toHaveURL(/\/invitations\//)
  await guest.getByRole('button', { name: 'Accept invitation' }).click()
  // A driver lands on their own route, never on staff pages they can't use.
  await expect(guest).toHaveURL(/\/w\/[0-9a-f-]+\/my-route$/)
  await expect(guest.getByText('No route assigned for today')).toBeVisible()
  await context.close()

  await page.reload()
  await expect(page.getByRole('table', { name: 'Members' })).toContainText(invitee.email)
})

test('phone layout has bottom navigation and no sideways scrolling', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true })
  const page = await context.newPage()
  await page.goto('/login')
  await page.getByLabel('Email').fill(owner.email)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()

  await expect(page.getByRole('navigation', { name: 'Main (mobile)' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Main', exact: true })).toBeHidden()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await page.screenshot({ path: 'e2e/artifacts/overview-mobile.png', fullPage: true })
  await context.close()
})
