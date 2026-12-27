import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

// Only exercise the local production build with CI fixtures.
const origin = 'http://127.0.0.1:3257';
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const page = await browser.newPage({
    baseURL: origin, userAgent: 'BlogOwnerQualityCheck', viewport: { width: 320, height: 810 },
  });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    return url.origin === origin ? route.continue() : route.abort();
  });
  async function visit(path) {
    const response = await page.goto(path);
    assert.equal(response.status(), 200, path);
    await page.evaluate(() => document.fonts.ready);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), path);
  }

  await visit('/blog/');
  const bytes = await page.evaluate(() => performance.getEntriesByType('resource')
    .filter(entry => entry.name.endsWith('.js')).reduce((sum, entry) => sum + entry.encodedBodySize, 0));
  assert.ok(bytes > 0 && bytes < 220000, 'TECH scripts ' + bytes);
  const paths = await page.locator('nav a[href], main article a[href]').evaluateAll(links =>
    [...new Set(links.filter(a => a.origin === location.origin).map(a => a.pathname))]);
  assert.ok(paths.length > 0);
  for (const path of paths) {
    const response = await page.request.get(path);
    assert.ok(response.ok(), path);
    await response.dispose();
  }
  await page.getByLabel('Toggle theme').click();
  await page.locator('nav a[rel=next]').click();
  await page.waitForURL('**/blog/page/2/');

  await visit('/search/');
  assert.ok(await page.evaluate(() => performance.getEntriesByType('navigation')[0].encodedBodySize < 40000));
  await page.fill('#blog-search', 'RAG');
  await page.press('#blog-search', 'Enter');
  await page.locator('article mark').first().waitFor();
  await page.getByRole('navigation', { name: '검색 범위' }).getByText(/^TECH/).click();
  await page.waitForURL('**/search/?q=RAG&type=blog');
  await page.locator('article a[href="/blog/local-rag-ollama/"]').waitFor();
  await visit('/search/?q=나는&type=essay');
  await page.locator('article a[href^="/Insight/"]').first().waitFor();
  await visit('/search/?q=테스트+저자&type=book');
  await page.locator('article a[href="/Insight/books/sample/"]').click();
  await page.waitForURL('**/Insight/books/sample/');

  await visit('/blog/local-rag-ollama/');
  const image = page.locator('.brunch-img').first();
  await image.scrollIntoViewIfNeeded();
  await image.evaluate(img => img.decode());
  const report = await image.evaluate(img => ({
    current: img.currentSrc,
    bytes: performance.getEntriesByName(img.currentSrc)[0]?.encodedBodySize,
    originals: performance.getEntriesByName(img.src).length,
  }));
  assert.match(report.current, /\/article-images\/.*\.webp$/);
  assert.equal(report.originals, 0);
  assert.ok(report.bytes > 0 && report.bytes < 250000, JSON.stringify(report));
  await image.click();
  await page.locator('dialog[open] img').evaluate(img => img.decode());
  await page.keyboard.press('Escape');
  await page.locator('dialog[open]').waitFor({ state: 'detached' });
  assert.deepEqual(errors, []);
  console.log('Checked links, TECH scripts (bytes), mobile image (bytes)', paths.length, bytes, report.bytes);
} finally {
  await browser.close();
}
