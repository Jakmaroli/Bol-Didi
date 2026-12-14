// The worker's core flow in a real browser, in demo mode: record with the (fake) microphone,
// hear the read-back, tap yes, and find the visit in the list.
const { test, expect } = require('@playwright/test');

test.beforeEach(async ({ page }) => {
  // Headless Chromium has no audio output: record what the app asks the phone to say instead.
  await page.addInitScript(() => {
    window.__spoken = [];
    if (window.speechSynthesis) {
      window.speechSynthesis.speak = (u) => window.__spoken.push(u.text);
      window.speechSynthesis.cancel = () => {};
    }
    // Playwright can't read a multipart body holding a Blob, so note what the page puts in it.
    window.__uploads = [];
    const append = FormData.prototype.append;
    FormData.prototype.append = function (name, value, filename) {
      if (value instanceof Blob) window.__uploads.push({ name, type: value.type, size: value.size, filename });
      return append.apply(this, arguments);
    };
  });
});

test('record, hear the read-back, tap yes, see the visit in the list', async ({ page }) => {
  await page.goto('/app?demo=worker-hi');
  await expect(page.locator('#s-home')).toHaveClass(/\bon\b/);
  const guide = page.locator('#guide');
  if (await guide.isVisible()) {                      // first-run guide: skip to the end, then close it
    await page.click('#g-skip');
    await page.click('#g-next');
    await expect(guide).toBeHidden();
  }

  await page.click('#b-mic');
  await expect(page.locator('#s-rec')).toHaveClass(/\bon\b/);
  await page.waitForTimeout(1500);                    // let the fake microphone record a little
  await page.click('#b-stop');

  await expect(page.locator('#s-confirm')).toHaveClass(/\bon\b/, { timeout: 15_000 });
  const readback = page.locator('#say-t');
  await expect(readback).toContainText('प्रिया');      // demo visit 1: Priya, complete
  const said = (await readback.textContent()).trim();
  await expect.poll(() => page.evaluate(() => window.__spoken)).toContain(said);

  const [clip] = await page.evaluate(() => window.__uploads);   // the recording that was sent
  expect(clip).toMatchObject({ name: 'file', filename: 'clip.webm' });
  expect(clip.type).toMatch(/^audio\/webm/);
  expect(clip.size).toBeGreaterThan(0);

  await expect(page.locator('#b-yes')).toBeEnabled();
  await page.click('#b-yes');
  await expect(page.locator('#s-visits')).toHaveClass(/\bon\b/);
  await expect(page.locator('#list [data-saved]')).toHaveCount(1);
  await expect(page.locator('#list')).toContainText('प्रिया');
});

test('the service worker installs and caches the app shell under the current VERSION', async ({ page }) => {
  await page.goto('/app');
  const keys = await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
    const cache = await caches.open('boldidi-v6');
    return { names: await caches.keys(), shell: (await cache.keys()).map((r) => new URL(r.url).pathname) };
  });
  expect(keys.names).toEqual(['boldidi-v6']);
  expect(keys.shell).toEqual(expect.arrayContaining(['/app', '/i18n.json', '/tokens.css', '/manifest.webmanifest']));
});
