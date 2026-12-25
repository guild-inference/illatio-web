import { test, expect as baseExpect, type Page } from '@playwright/test';

// The block of experts, drawn with WebGL. The page refuses software rendering, because a visitor would get a slideshow.
// These tests accept it, slowly, so that they also run on machines without a GPU.
test.use({
  viewport: { width: 1024, height: 720 }, // Enough for the desktop layout, small enough for software rendering.
  launchOptions: { args: ['--enable-unsafe-swiftshader'] },
});

test.describe.configure({ timeout: 90_000 });
const expect = baseExpect.configure({ timeout: 20_000 });
test.beforeEach(({ page }) =>
  page.addInitScript(() => {
    const original = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (
      this: HTMLCanvasElement,
      type: string,
      options?: object,
    ) {
      return original.call(this, type, { ...options, failIfMajorPerformanceCaveat: false });
    } as typeof original;
    const gl = WebGL2RenderingContext.prototype;
    const parameter = gl.getParameter;
    gl.getParameter = function (name) {
      const RENDERER = 0x1f01;
      const UNMASKED_RENDERER = 0x9246;
      return name === RENDERER || name === UNMASKED_RENDERER
        ? 'accepted by the tests'
        : parameter.call(this, name);
    };
  }),
);

const canvas = 'canvas[data-lit]';

/** Scrolls an act to a point of its own progress, the way the page's script and scrollcraft measure it. */
async function scrollTo(page: Page, act: string, progress: number) {
  await page.evaluate(
    ([sel, p]) => {
      const r = document.querySelector(sel as string)!.getBoundingClientRect();
      const top = r.top + scrollY + (p as number) * (r.height - innerHeight);
      window.scrollTo({ top, behavior: 'instant' });
    },
    [act, progress],
  );
}

/** Counts draw calls from before the page loads, so a test can tell a resting block from a busy one. */
async function countDraws(page: Page) {
  await page.addInitScript(() => {
    const w = window as unknown as { draws: number };
    w.draws = 0;
    const gl = WebGL2RenderingContext.prototype;
    for (const name of ['drawArraysInstanced', 'drawElementsInstanced', 'drawArrays'] as const) {
      const draw = gl[name] as (...args: unknown[]) => void;
      (gl as unknown as Record<string, unknown>)[name] = function (...args: unknown[]) {
        w.draws++;
        return draw.apply(this, args);
      };
    }
  });
  return () => page.evaluate(() => (window as unknown as { draws: number }).draws);
}

async function settled(page: Page, draws: () => Promise<number>) {
  await expect
    .poll(
      async () => {
        const before = await draws();
        await page.waitForTimeout(150);
        return (await draws()) - before;
      },
      { timeout: 15_000 },
    )
    .toBe(0);
}

test('the block takes the place of the 2D field and routes your own word', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('[data-poster]')).toHaveClass(/is-3d/);
  await expect(page.locator(`[data-flight-view] > ${canvas}`)).toHaveCount(1);
  await expect(page.locator('#peak-field')).toBeHidden();
  await scrollTo(page, '#sparse', 0.5);
  await page.getByLabel('Route your own word').fill('hardware');
  await expect(page.locator('#route-result')).toContainText('goes to experts');
  await expect(page.locator(canvas)).toHaveAttribute('data-lit', '10');
});

test('every word of the sentence lights ten experts and joins the trace', async ({ page }) => {
  await page.goto('/');
  const touched = page.locator('[data-touched]');
  await scrollTo(page, '#sparse', 0.08);
  await expect(touched).toHaveText('512'); // Every expert is awake, and the number says so.
  await scrollTo(page, '#sparse', 0.195);
  await expect(touched).toHaveText('0');
  await expect(page.locator(canvas)).toHaveAttribute('data-lit', '0');
  for (const [progress, word] of [
    [0.24, 'Make'],
    [0.5, 'the'],
    [0.76, 'have.'],
  ] as const) {
    await scrollTo(page, '#sparse', progress);
    await expect(page.locator('[data-token].is-now')).toHaveText(word);
    await expect(page.locator(canvas)).toHaveAttribute('data-lit', '10');
  }
  await scrollTo(page, '#sparse', 0.95);
  await expect(page.locator(canvas)).toHaveAttribute('data-lit', '10'); // The last word stays lit.
  await expect(touched).toHaveText('65');
  await page.locator('#start').scrollIntoViewIfNeeded();
  await expect(page.locator(`[data-close-view] > ${canvas}`)).toHaveCount(1);
  await expect(page.locator('[data-trace-count]')).toHaveText('92');
});

test('the block rests: no drawing when nothing changes or when it is off screen', async ({
  page,
}) => {
  const draws = await countDraws(page);
  await page.goto('/');
  await expect.poll(draws).toBeGreaterThan(0);
  await settled(page, draws);
  await scrollTo(page, '#illatio', 0); // A screen or so away from the block on either side.
  await settled(page, draws);
  const before = await draws();
  await page.mouse.move(400, 300);
  await page.mouse.wheel(0, -60);
  await page.waitForTimeout(400);
  expect((await draws()) - before).toBe(0);
});

test('losing the WebGL context brings the 2D field back in the same state', async ({ page }) => {
  await page.goto('/');
  await scrollTo(page, '#sparse', 0.5);
  await expect(page.locator(canvas)).toHaveAttribute('data-lit', '10');
  await page.evaluate((sel) => {
    const el = document.querySelector<HTMLCanvasElement>(sel)!;
    el.getContext('webgl2')!.getExtension('WEBGL_lose_context')!.loseContext();
  }, canvas);
  await expect(page.locator('[data-poster]')).toHaveClass(/is-flat/);
  await expect(page.locator('#peak-field')).toBeVisible();
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10);
});

test('the memory tiers are named beside their slabs', async ({ page }) => {
  await page.goto('/');
  await scrollTo(page, '.guild', 0.6);
  const names = page.locator('[data-tier]');
  await expect(names).toHaveText(['GPU memory', 'System RAM', 'Mapped files']);
  for (const name of await names.all()) await expect(name).toHaveCSS('opacity', '1');
  const tops = await names.evaluateAll((els) => els.map((el) => el.getBoundingClientRect().top));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
});

test('keyboard focus opens the pinned cue it lands in', async ({ page }) => {
  await page.goto('/');
  await scrollTo(page, '#sparse', 0.4);
  const link = page.getByRole('link', { name: 'The engine page' });
  await link.focus();
  await expect(link).toBeInViewport();
  await expect
    .poll(() => link.evaluate((el) => getComputedStyle(el.closest('[data-sc-cue]')!).opacity))
    .toBe('1');
});
