import { chromium } from 'playwright'

const FRONTEND_URL = process.env.FRONTEND_URL || 'http://127.0.0.1:5173'
const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'mobile', width: 390, height: 844 },
]

async function run() {
  const browser = await chromium.launch({
    headless: true,
    executablePath: 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
  })

  const consoleErrors = []
  const pageErrors = []

  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  const page = await context.newPage()
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err) => pageErrors.push(err.message))

  // 1. Register a fresh user through the UI
  const email = `e2e_${Date.now()}@example.com`
  await page.goto(`${FRONTEND_URL}/register`, { waitUntil: 'domcontentloaded' })
  await page.getByLabel('Email address').waitFor({ timeout: 20000 })
  await page.getByLabel('Email address').fill(email)
  await page.getByLabel(/^Password$/i).fill('Password123')
  await page.getByLabel(/Confirm password/i).fill('Password123')
  await page.getByRole('button', { name: /Create account/i }).click()
  await page.waitForURL(`${FRONTEND_URL}/`, { timeout: 20000 })
  await page.getByText('Stateful clarity, every turn.').waitFor({ timeout: 15000 })
  await page.screenshot({ path: 'C:\\Users\\Naveen\\.gemini\\antigravity\\brain\\b1419924-0b28-4bb0-8b38-13ad9c86be3b\\scratch\\e2e_welcome.png' })

  // 2. Send a real streamed message (with live Nemotron 3 Ultra)
  await page.getByLabel('Message input').fill('Remember that my project codename is ZenBot. Reply with a short 1-line greeting acknowledging ZenBot.')
  await page.getByRole('button', { name: 'Send message' }).click()
  await page.getByText(/Context \(\d+ tok\)/).waitFor({ timeout: 60000 })

  // 3. Test context diagnostics toggle
  await page.getByRole('button', { name: /Context \(\d+ tok\)/ }).click()
  await page.getByText('Context Assembly Diagnostics').waitFor({ timeout: 5000 })
  await page.screenshot({ path: 'C:\\Users\\Naveen\\.gemini\\antigravity\\brain\\b1419924-0b28-4bb0-8b38-13ad9c86be3b\\scratch\\e2e_chat.png' })

  // 4. Test Memory workspace
  await page.getByRole('button', { name: 'Memories' }).click()
  await page.getByLabel('New memory content').fill('Prefer concise TypeScript interfaces')
  await page.getByRole('button', { name: 'Save memory' }).click()
  await page.getByText('Prefer concise TypeScript interfaces').waitFor({ timeout: 5000 })
  await page.screenshot({ path: 'C:\\Users\\Naveen\\.gemini\\antigravity\\brain\\b1419924-0b28-4bb0-8b38-13ad9c86be3b\\scratch\\e2e_memory.png' })

  // 5. Test Optimization Lab end-to-end
  await page.getByRole('button', { name: 'Optimization Lab' }).click()
  await page.getByRole('button', { name: 'Run Optimization' }).click()
  await page.getByText('Discovery Tree Trajectory').waitFor({ timeout: 30000 })
  await page.getByText('seed_baseline').waitFor({ timeout: 15000 })
  await page.screenshot({ path: 'C:\\Users\\Naveen\\.gemini\\antigravity\\brain\\b1419924-0b28-4bb0-8b38-13ad9c86be3b\\scratch\\e2e_optimization.png' })

  // 6. Responsive overflow & layout audit across desktop, tablet, mobile
  await page.getByRole('button', { name: 'Conversations' }).click()
  const overflowReport = {}
  for (const vp of VIEWPORTS) {
    await page.setViewportSize({ width: vp.width, height: vp.height })
    await page.waitForTimeout(250)
    const overflow = await page.evaluate(() => {
      return document.documentElement.scrollWidth > window.innerWidth + 2
    })
    overflowReport[vp.name] = { width: vp.width, height: vp.height, horizontalOverflow: overflow }
    if (vp.name === 'mobile') {
      await page.screenshot({ path: 'C:\\Users\\Naveen\\.gemini\\antigravity\\brain\\b1419924-0b28-4bb0-8b38-13ad9c86be3b\\scratch\\e2e_mobile.png' })
    }
  }

  await browser.close()

  console.log(JSON.stringify({
    status: 'ok',
    email,
    overflowReport,
    consoleErrors,
    pageErrors,
  }, null, 2))

  if (pageErrors.length > 0 || Object.values(overflowReport).some((v) => v.horizontalOverflow)) {
    process.exit(1)
  }
}

run().catch((err) => {
  console.error(err)
  process.exit(1)
})
