import { test, expect as base, type Page } from '@playwright/test';
import geometry from '../src/assets/film/geometry.json' with { type: 'json' };
import { LEGS, LIGHT, TRACK, startOf, weightOf } from '../src/lib/legs';
import { route } from '../src/scripts/router';

// Generous, because GitHub's machine has no graphics card: there the processor draws the film and the light on the chip.
test.describe.configure({ timeout: 120_000 });
// A clip has to be fetched and decoded before it can be looked at, and a busy machine takes its time over that.
const expect = base.configure({ timeout: 20_000 });

/** Some builds of Chromium cannot play H.264: there is no clip to look at. In CI that has to be noticed. */
async function needsClips(page: Page) {
  const can = await page.evaluate(() =>
    document.createElement('video').canPlayType('video/mp4; codecs="avc1.640028"'),
  );
  if (process.env.CI) expect(can, 'CI needs a browser that plays H.264').toBeTruthy();
  test.skip(!can, 'this browser cannot play H.264');
}
/** Scrolls to a point of the film, in viewport heights from its start. */
async function filmTo(page: Page, at: number) {
  await page.evaluate((at) => {
    const top = document.querySelector('[data-film]')!.getBoundingClientRect().top + scrollY;
    scrollTo({ top: top + at * innerHeight, behavior: 'instant' });
  }, at);
}
/** Every piece of copy that can be read right now, by the first words in it. */
const legible = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('.beat')]
      .filter((el) => Number(getComputedStyle(el).opacity) > 0.02)
      .map((el) => el.className.split(' ')[1]),
  );
const middleOf = (window: string) => {
  const [from, to] = window.split(' ').map(Number);
  return ((from + to) / 2) * TRACK;
};

test('scrolling plays the film, one leg at a time, and only fetches what is near', async ({
  page,
}) => {
  const fetched = new Set<string>();
  page.on('request', (r) => {
    const name = /\/([a-z]+)-desk\.[^/]*mp4/.exec(r.url())?.[1];
    if (name) fetched.add(name);
  });
  await needsClips(page);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  /** How much of a leg's clip has played, 0..1. */
  const played = (leg: string) =>
    page
      .locator(`[data-leg="${leg}"] video`)
      .evaluate((v: HTMLVideoElement) => v.currentTime / (v.duration || Infinity));
  await expect.poll(() => [...fetched].sort()).toEqual(['desk', 'open']);
  await filmTo(page, 0.6);
  await expect.poll(() => played('desk')).toBeCloseTo(0.5, 1);
  await filmTo(page, 0.2);
  await expect.poll(() => played('desk')).toBeLessThan(0.25); // It runs backwards too.
  expect(fetched.has('morning')).toBe(false);
  await filmTo(page, startOf('morning') + 1);
  await expect.poll(() => played('morning')).toBeCloseTo(1 / weightOf('morning'), 1);
});

/** Notes which clips are asked for, and keeps the first one waiting until arrive() is called. */
async function holdFirstClip(page: Page) {
  const asked: string[] = [];
  let arrive = () => {};
  const held = new Promise<void>((done) => (arrive = done));
  await page.route(/-desk\.[^/]*mp4/, async (r) => {
    asked.push(/\/([a-z]+)-desk\./.exec(r.request().url())![1]);
    if (asked.length === 1) await held;
    await r.continue();
  });
  return { asked, arrive };
}

test('the clip on screen comes first, and the next one when it is in', async ({ page }) => {
  await needsClips(page);
  const { asked, arrive } = await holdFirstClip(page);
  await page.goto('/');
  await expect.poll(() => asked).toEqual(['desk']);
  await page.waitForTimeout(400);
  expect(asked).toEqual(['desk']);
  arrive();
  await expect.poll(() => asked).toEqual(['desk', 'open']);
});

test('whoever scrolls on does not have to wait for the first clip', async ({ page }) => {
  await needsClips(page);
  const { asked, arrive } = await holdFirstClip(page);
  await page.goto('/');
  await expect.poll(() => asked).toEqual(['desk']);
  await filmTo(page, startOf('card') + 1);
  await expect.poll(() => asked).toContain('card');
  arrive();
});

test('one section is on screen at a time, and every one gets its turn', async ({ page }, info) => {
  test.setTimeout(180_000);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  const beats = await page
    .locator('.beat')
    .evaluateAll((els) =>
      els.map((el) => [el.className.split(' ')[1], el.getAttribute('data-sc-window')!] as const),
    );
  expect(beats.length).toBeGreaterThan(5);
  for (const [name, window] of beats) {
    await filmTo(page, middleOf(window));
    await expect.poll(() => legible(page), { message: name }).toEqual([name]);
    await page.screenshot({ path: info.outputPath(`${name}.png`) }); // CI keeps these as evidence.
  }
  const crowded = await page.evaluate(async (track) => {
    const top = document.querySelector('[data-film]')!.getBoundingClientRect().top + scrollY;
    const beats = [...document.querySelectorAll('.beat')];
    const frame = () => new Promise(requestAnimationFrame);
    const found: string[] = [];
    for (let at = 0; at <= track; at += 0.1) {
      scrollTo({ top: top + at * innerHeight, behavior: 'instant' });
      await frame();
      await frame();
      const seen = beats.filter((el) => Number(getComputedStyle(el).opacity) > 0.02);
      if (seen.length > 1) found.push(`${at.toFixed(1)}: ${seen.map((el) => el.className)}`);
    }
    return found;
  }, TRACK);
  expect(crowded).toEqual([]);
});

test('every sentence inside a section gets its turn too', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  for (const piece of await page.locator('[data-sc-copy]').all()) {
    await filmTo(page, middleOf((await piece.getAttribute('data-sc-window'))!));
    const shown = () =>
      piece.evaluate((el) => {
        let opacity = 1;
        for (let e: Element | null = el; e; e = e.parentElement)
          opacity *= Number(getComputedStyle(e).opacity);
        return opacity;
      });
    await expect
      .poll(shown, { message: (await piece.innerText()).slice(0, 40) })
      .toBeGreaterThanOrEqual(0.99);
  }
});

test('every word lights ten experts and joins the trace', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  const chip = startOf('chip');
  await filmTo(page, chip + (LIGHT.dark + LIGHT.words[0]) / 2);
  await expect(page.locator('[data-touched]')).toHaveText('0');
  for (const [i, word, soFar] of [
    [0, 'Make', '10'],
    [3, 'the', '39'],
    [6, 'have.', '65'],
  ] as const) {
    await filmTo(page, chip + LIGHT.words[i] + 0.05);
    await expect(page.locator('[data-token].is-now')).toHaveText(word);
    await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10);
    await expect(page.locator('[data-now]')).toHaveText('10');
    await expect(page.locator('[data-touched]')).toHaveText(soFar);
  }
  await filmTo(page, startOf('places') - 0.1);
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10); // The last word stays lit.
  await expect(page.locator('[data-trace-count]')).toHaveText('65');
  // The strip at the end is the visitor's own, so it waits for a word of theirs.
  await expect(page.locator('.trace')).toBeHidden();
  await page.getByLabel('Route your own word').fill('gold');
  await expect(page.locator('.trace')).toBeVisible();
  await expect(page.locator('[data-token].is-now')).toHaveCount(0); // The lit cells are not the sentence's any more.
  await filmTo(page, startOf('home') + 1);
  await expect(page.locator('[data-trace-count]')).toHaveText('73');
});

/** How orange each of the 512 cells is in what is on screen, looked up where geometry.json says the cells are. */
async function warmth(page: Page): Promise<number[]> {
  const shot = (await page.screenshot()).toString('base64');
  const { width, height } = page.viewportSize()!;
  const upright = width / height <= 0.9;
  // How the picture lies in the window right now: which side is cropped, and how far the camera has breathed in.
  const [focus, zoom] = await page.evaluate(() => {
    const film = document.querySelector<HTMLElement>('[data-film]')!;
    const leg = [...film.querySelectorAll<HTMLElement>('[data-leg]')].find(
      (l) => l.dataset.leg === 'chip' && Number(getComputedStyle(l).opacity) === 1,
    );
    const media = film.querySelector('[data-leg="chip"] img')!;
    return [
      parseFloat(getComputedStyle(media).objectPosition) / 100,
      Number(leg?.style.getPropertyValue('--zoom') || 1),
    ];
  });
  return page.evaluate(
    async ([shot, corners, ratio, focus, zoom]) => {
      const image = new Image();
      image.src = `data:image/png;base64,${shot}`;
      await image.decode();
      const { width: w, height: h } = image;
      const flat = new OffscreenCanvas(w, h).getContext('2d')!;
      flat.drawImage(image, 0, 0);
      // The picture covers the window: where a point of the frame lands on the screen.
      const [fw, fh] = [Math.max(w, h * ratio), Math.max(h, w / ratio)];
      const place = ([x, y]: number[]) => [
        0.62 * w + (x * fw - (fw - w) * focus - 0.62 * w) * zoom,
        0.5 * h + (y * fh - (fh - h) * 0.5 - 0.5 * h) * zoom,
      ];
      const [a, b, c, d] = corners.map(place);
      const [dx1, dx2, sx] = [b[0] - c[0], d[0] - c[0], a[0] - b[0] + c[0] - d[0]];
      const [dy1, dy2, sy] = [b[1] - c[1], d[1] - c[1], a[1] - b[1] + c[1] - d[1]];
      const det = dx1 * dy2 - dx2 * dy1;
      const [g, k] = [(sx * dy2 - dx2 * sy) / det, (dx1 * sy - sx * dy1) / det];
      return Array.from({ length: 512 }, (_, i) => {
        const [u, v] = [((i % 32) + 0.5) / 32, (Math.floor(i / 32) + 0.5) / 16];
        const z = g * u + k * v + 1;
        const x = ((b[0] - a[0] + g * b[0]) * u + (d[0] - a[0] + k * d[0]) * v + a[0]) / z;
        const y = ((b[1] - a[1] + g * b[1]) * u + (d[1] - a[1] + k * d[1]) * v + a[1]) / z;
        const { data } = flat.getImageData(x - 1, y - 1, 3, 3);
        let sum = 0;
        for (let n = 0; n < data.length; n += 4) sum += data[n] - data[n + 2];
        return sum / 9;
      });
    },
    [
      shot,
      geometry[upright ? 'phone' : 'desk'].corners,
      upright ? 9 / 16 : 16 / 9,
      focus,
      zoom,
    ] as const,
  );
}
const warmest = async (page: Page) =>
  (await warmth(page))
    .map((w, i) => [w, i])
    .sort((p, q) => q[0] - p[0])
    .slice(0, 10)
    .map(([, i]) => i)
    .sort((p, q) => p - q);
/** Leaves only the picture on screen. */
const bare = (page: Page) =>
  page.addStyleTag({ content: '.film__copy, .sc-grain, .gnav { opacity: 0 !important }' });

for (const [name, width, height] of [
  ['wide', 1280, 720],
  ['upright', 450, 800],
] as const) {
  test(`all 512 cells light up, go out, and leave ten: ${name}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await bare(page);
    const chip = startOf('chip');
    const orange = async () => (await warmth(page)).filter((w) => w > 60).length;
    await filmTo(page, chip + LIGHT.full + 0.05);
    await expect(page.locator('[data-leg="chip"]')).toHaveAttribute('data-lit', '');
    await expect.poll(orange).toBe(512);
    await filmTo(page, chip + LIGHT.dark + 0.05);
    await expect.poll(orange).toBe(0);
    await filmTo(page, chip + LIGHT.words[0] + 0.1);
    await expect.poll(() => warmest(page)).toEqual(route('Make'));
    await page.getByLabel('Route your own word').fill('hardware');
    await expect.poll(() => warmest(page)).toEqual(route('hardware'));
  });

  // The film was rendered with the last word already routed. This compares the picture with the page's own routing, so it
  // also notices when geometry.json no longer fits the film.
  test(`the film itself shows the ten experts of the last word: ${name}`, async ({ page }) => {
    await needsClips(page);
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await bare(page);
    await filmTo(page, startOf('places') - 1);
    const video = page.locator('[data-leg="places"] video');
    await expect
      .poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState))
      .toBeGreaterThan(1);
    await filmTo(page, startOf('places') + 0.031);
    await expect(page.locator('[data-leg="places"]')).toHaveCSS('opacity', '1');
    await expect.poll(() => warmest(page)).toEqual(route('have'));
  });
}

test('the chip is only drawn while its light is changing', async ({ page }) => {
  await page.addInitScript(() => {
    const draw = WebGLRenderingContext.prototype.drawArrays;
    const count = window as unknown as { drawn: number };
    count.drawn = 0;
    WebGLRenderingContext.prototype.drawArrays = function (...args) {
      count.drawn++;
      return draw.apply(this, args);
    };
  });
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  const drawn = () => page.evaluate(() => (window as unknown as { drawn: number }).drawn);
  await filmTo(page, startOf('chip') + LIGHT.words[2] + 0.05);
  await expect.poll(drawn).toBeGreaterThan(0);
  for (const at of [startOf('chip') + 3, startOf('home') + 1, 0.3]) {
    await filmTo(page, at);
    const more = async () => {
      const before = await drawn();
      await page.waitForTimeout(700);
      return (await drawn()) - before;
    };
    await expect.poll(more, { message: `at ${at}` }).toBe(0);
  }
});

test('losing WebGL brings the 2D field in with the same state', async ({ page }) => {
  await page.goto('/');
  await filmTo(page, startOf('chip') + 1.8);
  await expect(page.locator('[data-poster]')).toHaveClass(/is-lit/);
  await expect(page.locator('#peak-field')).toBeHidden();
  await page.evaluate(() =>
    document
      .querySelector<HTMLCanvasElement>('[data-chip]')!
      .getContext('webgl')!
      .getExtension('WEBGL_lose_context')!
      .loseContext(),
  );
  await expect(page.locator('#peak-field')).toBeVisible();
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10);
});

test('a GPU that refuses the pictures brings the 2D field in as well', async ({ page }) => {
  await page.addInitScript(() => {
    WebGLRenderingContext.prototype.getError = () => WebGLRenderingContext.INVALID_VALUE;
  });
  await page.goto('/');
  await filmTo(page, startOf('chip') + 1.8);
  await expect(page.locator('#peak-field')).toBeVisible();
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10);
});

test('a clip that arrives late starts where the reader is', async ({ page }) => {
  await needsClips(page);
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.route(/places-desk.*mp4/, async (r) => {
    await new Promise((done) => setTimeout(done, 1500));
    await r.continue();
  });
  await page.goto('/');
  await filmTo(page, startOf('places') + 1.6);
  const shown = await page.evaluate(async () => {
    const video = document.querySelector<HTMLVideoElement>('[data-leg="places"] video')!;
    const places: number[] = [];
    const until = performance.now() + 4000;
    while (performance.now() < until) {
      await new Promise(requestAnimationFrame);
      if (Number(getComputedStyle(video).opacity) > 0.1)
        places.push(video.currentTime / video.duration);
    }
    return places;
  });
  expect(shown.length).toBeGreaterThan(0);
  expect(Math.min(...shown)).toBeGreaterThan(0.75);
});

test('with reduced motion the stills carry the page and no clip is fetched', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.setViewportSize({ width: 1024, height: 768 });
  let clips = 0;
  page.on('request', (r) => (clips += r.url().includes('.mp4') ? 1 : 0));
  await page.goto('/');
  for (const { name, calm } of LEGS) {
    await filmTo(page, startOf(name) + 0.3);
    const leg = page.locator(`[data-leg="${name}"]`);
    await expect(leg).toHaveCSS('opacity', '1');
    const picture = () =>
      leg.locator('img').evaluate((i: HTMLImageElement) => (i.naturalWidth ? i.currentSrc : ''));
    await expect.poll(picture).toContain(`/${calm}-desk.`);
  }
  for (const name of ['card', 'home'] as const) {
    const placed = () =>
      page.locator(`[data-leg="${name}"] img`).evaluate((i) => getComputedStyle(i).objectPosition);
    await filmTo(page, startOf(name) + 0.2);
    const early = await placed();
    await filmTo(page, startOf(name) + 1.3);
    expect(await placed(), name).toBe(early); // The crop does not slide.
  }
  await filmTo(page, startOf('chip') + 0.5);
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(512);
  await filmTo(page, startOf('chip') + 1.8);
  await expect(page.locator('#peak-field')).toBeVisible();
  await expect(page.locator('#peak-field > i.is-on')).toHaveCount(10);
  expect(clips).toBe(0);
});

test('an upright window gets the upright cut', async ({ page }) => {
  await needsClips(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  const video = page.locator('[data-leg="desk"] video');
  await expect(video).toHaveAttribute('data-sc-src', /desk-phone/);
  await expect
    .poll(() => video.evaluate((v: HTMLVideoElement) => v.videoHeight > v.videoWidth))
    .toBe(true);
});

test.describe('on a sharp screen', () => {
  test.use({ viewport: { width: 1440, height: 810 }, deviceScaleFactor: 2 });
  /** What the browser says about itself. The light clips stand in for the 4K ones, which not every Chromium can play. */
  const visitor = async (page: Page, { decodes4K = true, saveData = false, fine = 'light' }) => {
    await page.addInitScript(
      ([able, saveData]) => {
        navigator.mediaCapabilities.decodingInfo = async () =>
          ({
            supported: able,
            smooth: able,
            powerEfficient: able,
          }) as MediaCapabilitiesDecodingInfo;
        const connection = { saveData, effectiveType: '4g' };
        Object.defineProperty(navigator, 'connection', { value: connection });
      },
      [decodes4K, saveData],
    );
    await page.route(/-fine\.[^/]*mp4/, (r) => {
      const name = /\/(\w+-\w+)-fine/.exec(r.request().url())![1];
      if (fine === 'broken') return r.fulfill({ body: 'not a film', contentType: 'video/mp4' });
      return r.fulfill({ path: `src/assets/film/${name}.mp4`, contentType: 'video/mp4' });
    });
    const asked: string[] = [];
    page.on('request', (r) => {
      const [, name, kind] = /\/([a-z-]+)\.[^/]*(mp4|webp)$/.exec(r.url()) ?? [];
      if (name) asked.push(`${name}.${kind}`);
    });
    return asked;
  };
  const ready = (page: Page, leg: string) =>
    expect
      .poll(() =>
        page
          .locator(`[data-leg="${leg}"] video`)
          .evaluate((v: HTMLVideoElement) => (v.error ? -1 : v.readyState)),
      )
      .toBeGreaterThan(1);

  test('the film comes in 4K where the machine decodes it with ease', async ({ page }) => {
    await needsClips(page);
    const asked = await visitor(page, {});
    await page.goto('/');
    await ready(page, 'desk');
    await filmTo(page, startOf('chip') + 1);
    await expect(page.locator('[data-leg="chip"]')).toHaveAttribute('data-lit', '');
    await filmTo(page, startOf('morning') + 1);
    await ready(page, 'morning');
    const clips = asked.filter((name) => name.endsWith('.mp4'));
    expect(clips.length).toBeGreaterThan(3);
    expect(clips.filter((name) => !name.endsWith('-desk-fine.mp4'))).toEqual([]);
    expect(asked).toContain('chip-lit-desk-fine.webp');
    expect(asked).not.toContain('chip-lit-desk.webp');
  });

  for (const [why, visit] of [
    ['the machine cannot decode 4K with ease', { decodes4K: false }],
    ['the visitor is saving data', { saveData: true }],
  ] as const)
    test(`the film comes in the light size when ${why}`, async ({ page }) => {
      await needsClips(page);
      const asked = await visitor(page, visit);
      await page.goto('/');
      await ready(page, 'desk');
      expect(asked).toContain('open-desk.mp4');
      expect(asked.filter((name) => name.endsWith('-fine.mp4'))).toEqual([]);
    });

  test('on a slow line the legs to come arrive in the light size', async ({ page }) => {
    await needsClips(page);
    const asked = await visitor(page, {});
    await page.addInitScript(() => {
      performance.getEntriesByName = () =>
        [
          { encodedBodySize: 3e6, responseStart: 0, responseEnd: 9000 },
        ] as unknown as PerformanceEntryList;
    });
    await page.goto('/');
    await ready(page, 'desk');
    await filmTo(page, startOf('places') + 1);
    await ready(page, 'places');
    expect(asked).toContain('places-desk.mp4');
    expect(asked).not.toContain('places-desk-fine.mp4');
  });

  test('with reduced motion the stills come in 4K', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    const asked = await visitor(page, {});
    await page.goto('/');
    for (const { name, calm } of LEGS) {
      await filmTo(page, startOf(name) + 0.3);
      const picture = page.locator(`[data-leg="${name}"] img`);
      await expect
        .poll(() => picture.evaluate((i: HTMLImageElement) => (i.naturalWidth ? i.currentSrc : '')))
        .toContain(`/${calm}-desk-fine.`);
    }
    expect(asked.filter((name) => name.endsWith('.mp4'))).toEqual([]);
  });

  test('a clip the machine cannot play after all is replaced by the light one', async ({
    page,
  }) => {
    await needsClips(page);
    const asked = await visitor(page, { fine: 'broken' });
    await page.goto('/');
    await ready(page, 'desk');
    expect(asked).toContain('desk-desk-fine.mp4');
    await filmTo(page, 0.6);
    await expect
      .poll(() =>
        page
          .locator('[data-leg="desk"] video')
          .evaluate((v: HTMLVideoElement) => v.currentTime / v.duration),
      )
      .toBeCloseTo(0.5, 1);
    await filmTo(page, startOf('morning') + 1);
    await ready(page, 'morning');
    expect(asked).not.toContain('morning-desk-fine.mp4');
  });
});

for (const [cut, viewport, deviceScaleFactor] of [
  ['desk', { width: 1440, height: 810 }, 2],
  ['phone', { width: 390, height: 844 }, 3],
] as const)
  test.describe(`the first picture, ${cut} cut`, () => {
    test.use({ viewport, deviceScaleFactor });
    test('comes in the fine size on a sharp screen', async ({ page }) => {
      await page.goto('/');
      await expect
        .poll(() =>
          page.locator('[data-leg="desk"] img').evaluate((i: HTMLImageElement) => i.currentSrc),
        )
        .toContain(`/desk-${cut}-fine.`);
    });
  });

/** Whether the middle of an element is really on screen, with nothing over it. */
const uncovered = (page: Page, name: string) =>
  page.getByRole('link', { name }).evaluate((el) => {
    const r = el.getClientRects()[0];
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    const shown = Number(getComputedStyle(el.closest('[data-sc-copy]')!).opacity);
    return shown === 1 && (hit === el || el.contains(hit));
  });

test('keyboard focus brings the film to the copy it lands in', async ({ page }) => {
  await page.goto('/');
  await page.keyboard.press('Tab');
  for (const name of ['The engine page', 'Read the Labs notes', 'source on GitHub']) {
    await page.getByRole('link', { name }).focus();
    await expect.poll(() => uncovered(page, name), { message: name }).toBe(true);
  }
  await page.locator('.gfoot a').first().focus();
  await page.evaluate(() => scrollTo({ top: 1e6, behavior: 'instant' }));
  await page.keyboard.press('Shift+Tab');
  await expect(page.getByRole('link', { name: 'source on GitHub' })).toBeFocused();
  await expect.poll(() => uncovered(page, 'source on GitHub')).toBe(true);
});

test('pressing something with a mouse does not move the film', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  await filmTo(page, TRACK + 0.1); // Past the end of the film, with the footer already over the last copy.
  const link = page.getByRole('link', { name: 'documentation' });
  await expect.poll(() => legible(page)).toEqual(['close']);
  const before = await page.evaluate(() => scrollY);
  const box = (await link.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await expect(link).toBeFocused();
  await page.waitForTimeout(200);
  expect(await page.evaluate(() => scrollY)).toBe(before);
});

test('every link in the film can really be pressed', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  const blocked: string[] = [];
  for (const link of await page.locator('.film__copy a').all()) {
    const piece = link.locator('xpath=ancestor::*[@data-sc-copy][1]');
    const [from, to, fadeIn, fadeOut] = (await piece.getAttribute('data-sc-window'))!
      .split(' ')
      .map(Number);
    for (const share of [fadeIn + 0.02, 0.5, 0.98 - fadeOut]) {
      await filmTo(page, (from + (to - from) * share) * TRACK);
      await page.waitForTimeout(80);
      const hit = await link.evaluate((el) => {
        const r = el.getClientRects()[0];
        const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return el === top || el.contains(top) ? '' : `${el.textContent} is under ${top?.className}`;
      });
      if (hit) blocked.push(`${share.toFixed(2)}: ${hit}`);
    }
  }
  expect(blocked).toEqual([]);
});

// The Worker sends every old cloud.illatio.dev address here.
test('a link to a section opens the film at that section', async ({ page }) => {
  await page.goto('/#illatio');
  const illatio = page.locator('#illatio');
  await expect(illatio).toBeInViewport();
  await expect
    .poll(() => illatio.evaluate((el) => getComputedStyle(el.closest('.beat')!).opacity))
    .toBe('1');
  await expect(illatio).toContainText('Parked');
  // It opens the page there. A reload later keeps the reader where they are by then.
  await filmTo(page, startOf('morning') + 1.8);
  await expect.poll(() => legible(page)).toEqual(['close']);
  await page.reload();
  await expect.poll(() => legible(page)).toEqual(['close']);
});

test('a reload comes back to the same place without running through the film', async ({ page }) => {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { seen: string[] }).seen = seen;
    const look = () => {
      const leg = document
        .querySelector<HTMLElement>('[data-film]')
        ?.style.getPropertyValue('--sc-seg');
      if (leg && !seen.includes(leg)) seen.push(leg);
      requestAnimationFrame(look);
    };
    requestAnimationFrame(look);
  });
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto('/');
  await filmTo(page, startOf('home') + 1.4);
  await expect.poll(() => legible(page)).toEqual(['labs-prop']);
  await page.reload();
  await expect.poll(() => legible(page)).toEqual(['labs-prop']);
  const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
  const between = ['open', 'card', 'chip', 'places'].map((name) =>
    String(LEGS.findIndex((leg) => leg.name === name)),
  );
  expect(seen.filter((leg) => between.includes(leg))).toEqual([]);
  // The browser of these tests jumps either way. A real one travels there if the page asks for smooth scrolling.
  await expect(page.locator('html')).toHaveCSS('scroll-behavior', 'auto');
});

for (const [width, height] of [
  [1440, 900],
  [1024, 690],
  [1024, 768],
  [820, 1180],
  [390, 844],
  [390, 745],
  [360, 740],
  [360, 640],
])
  test(`the names of the three parts are clear of the copy at ${width}x${height}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    const [from, to] = (await page.locator('.tiers').getAttribute('data-sc-window'))!
      .split(' ')
      .map(Number);
    const names = page.locator('.tier__name');
    await expect(names).toHaveText(['GPU memory', 'System RAM', 'Mapped files, on the SSD']);
    await filmTo(page, ((from + to) / 2) * TRACK);
    await expect.poll(() => legible(page)).toEqual(['guild']);
    // In a nearly square window and on a very low phone the copy stands on the parts, so they go without their names.
    const nameless = height === 768 || height === 640;
    if (nameless) return expect(names.first()).toBeHidden();
    await expect(page.locator('.tiers')).toHaveCSS('opacity', '1');
    for (const name of await names.all()) await expect(name).toBeVisible();
    const touching = await page.evaluate(() => {
      const lines = [...document.querySelectorAll('.guild h2, .guild .beat__text > *')].flatMap(
        (el) => {
          const range = document.createRange();
          range.selectNodeContents(el);
          return [...range.getClientRects()];
        },
      );
      const boxes = [...document.querySelectorAll('.tier__name')].map((name) => ({
        name: name.textContent,
        box: name.getBoundingClientRect(),
      }));
      const meet = (a: DOMRect, b: DOMRect) =>
        a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
      return boxes
        .filter(
          ({ box }) =>
            box.left < 0 ||
            box.top < 0 ||
            box.right > innerWidth ||
            box.bottom > innerHeight ||
            lines.some((line) => meet(box, line)) ||
            boxes.some((other) => other.box !== box && meet(box, other.box)),
        )
        .map(({ name }) => name);
    });
    expect(touching).toEqual([]);
  });

// Copy drifts while it is on screen, so look at both ends of every window, not only at its middle.
for (const [width, height] of [
  [1440, 900],
  [1366, 625],
  [960, 612],
  [820, 1180],
  [390, 844],
  [390, 664],
  [320, 568],
])
  test(`no copy leaves the screen at ${width}x${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const windows = await page
      .locator('[data-sc-copy]')
      .evaluateAll((els) => els.map((el) => el.getAttribute('data-sc-window')!));
    const cut: string[] = [];
    for (const [i, window] of windows.entries()) {
      const [from, to, fadeIn, fadeOut] = window.split(' ').map(Number);
      const clear = [from + (to - from) * fadeIn, to - (to - from) * fadeOut];
      for (const at of clear) {
        await filmTo(page, at * TRACK);
        await page.waitForTimeout(60);
        cut.push(
          ...(await page.evaluate((i) => {
            const root = document.querySelectorAll('[data-sc-copy]')[i];
            return [...root.querySelectorAll('h1, h2, h3, p, a, input, label')]
              .concat(root.matches('p') ? [root] : [])
              .filter((el) => el.closest('[data-sc-copy]') === root && el.getClientRects().length)
              .filter((el) => !el.closest('.visually-hidden'))
              .filter((el) => el.textContent !== '' || el.matches('input'))
              .filter((el) => {
                const b = el.getBoundingClientRect();
                return b.top < 0 || b.bottom > innerHeight || b.left < 0 || b.right > innerWidth;
              })
              .map((el) => (el.textContent || el.id).trim().slice(0, 40));
          }, i)),
        );
      }
    }
    expect(cut).toEqual([]);
  });

/** Lines of copy that are too faint (WCAG AA) against the pixels really behind them, at this moment of the film. */
async function faint(page: Page): Promise<string[]> {
  const lines = await page.evaluate(() => {
    const seen = (el: Element | null): number =>
      el ? Number(getComputedStyle(el).opacity) * seen(el.parentElement) : 1;
    const found: { text: string; box: number[]; color: string; least: number }[] = [];
    const walk = document.createTreeWalker(
      document.querySelector('.film__copy')!,
      NodeFilter.SHOW_TEXT,
    );
    while (walk.nextNode()) {
      const el = walk.currentNode.parentElement!;
      const text = walk.currentNode.textContent!.trim();
      if (!text || el.closest('.visually-hidden') || seen(el) < 0.95) continue;
      const { color, fontSize, fontWeight } = getComputedStyle(el);
      const size = parseFloat(fontSize);
      const large = size >= 24 || (size >= 18.66 && Number(fontWeight) >= 700);
      const range = document.createRange();
      range.selectNodeContents(walk.currentNode);
      for (const { left, top, width, height } of range.getClientRects())
        if (width > 3 && height > 3)
          found.push({
            text: text.slice(0, 40),
            box: [left, top, width, height],
            color,
            least: large ? 3 : 4.5,
          });
    }
    document.documentElement.classList.add('unlettered');
    return found;
  });
  const shot = (await page.screenshot()).toString('base64');
  return page.evaluate(
    async ([shot, lines]) => {
      document.documentElement.classList.remove('unlettered');
      const image = new Image();
      image.src = `data:image/png;base64,${shot}`;
      await image.decode();
      const options = { willReadFrequently: true };
      const canvas = new OffscreenCanvas(image.width, image.height).getContext('2d', options)!;
      canvas.drawImage(image, 0, 0);
      const pen = new OffscreenCanvas(1, 1).getContext('2d', options)!;
      const linear = (v: number) => (v <= 10.31 ? v / 3294.6 : ((v / 255 + 0.055) / 1.055) ** 2.4);
      const light = (d: Uint8ClampedArray, i = 0) =>
        0.2126 * linear(d[i]) + 0.7152 * linear(d[i + 1]) + 0.0722 * linear(d[i + 2]);
      return lines.flatMap(({ text, box, color, least }) => {
        pen.fillStyle = color;
        pen.fillRect(0, 0, 1, 1);
        const ink = light(pen.getImageData(0, 0, 1, 1).data);
        const [x, y] = [Math.max(0, Math.floor(box[0])), Math.max(0, Math.floor(box[1]))];
        const { data } = canvas.getImageData(x, y, Math.ceil(box[2]), Math.ceil(box[3]));
        const ratios: number[] = [];
        for (let i = 0; i < data.length; i += 16) {
          const paper = light(data, i);
          ratios.push((Math.max(ink, paper) + 0.05) / (Math.min(ink, paper) + 0.05));
        }
        // The weakest three in a hundred pixels may be a stray highlight.
        const ratio = ratios.sort((a, b) => a - b)[Math.floor(ratios.length * 0.03)];
        return ratio < least ? [`${ratio.toFixed(2)} < ${least} ${text}`] : [];
      });
    },
    [shot, lines] as const,
  );
}

for (const [width, height, reducedMotion] of [
  [1440, 900, 'no-preference'],
  [1024, 768, 'no-preference'],
  [390, 844, 'no-preference'],
  [1024, 768, 'reduce'],
] as const)
  test(`every line can be read on the picture behind it at ${width}x${height}, motion: ${reducedMotion}`, async ({
    page,
  }) => {
    await page.emulateMedia({ reducedMotion });
    await needsClips(page);
    test.setTimeout(180_000);
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await page.addStyleTag({
      content: `.unlettered .film__copy * { color: transparent !important; transition: none !important;
        text-decoration-color: transparent !important }
        .unlettered .film__copy ::placeholder { color: transparent !important }`,
    });
    const settled = () =>
      page.evaluate(async () => {
        const state = () =>
          [...document.querySelectorAll('video')]
            .filter((v) => getComputedStyle(v.closest('[data-leg]')!).visibility !== 'hidden')
            .filter((v) => matchMedia('(prefers-reduced-motion: no-preference)').matches || v.src)
            .map((v) => (v.seeking || v.readyState < 2 ? 'busy' : v.currentTime.toFixed(3)))
            .join();
        const before = state();
        await new Promise((r) => setTimeout(r, 200));
        return !before.includes('busy') && before === state();
      });
    const windows = await page
      .locator('[data-sc-copy]')
      .evaluateAll((els) => els.map((el) => el.getAttribute('data-sc-window')!));
    const weak: string[] = [];
    for (const window of windows) {
      const [from, to, fadeIn, fadeOut] = window.split(' ').map(Number);
      for (const at of [from + (to - from) * fadeIn, to - (to - from) * fadeOut]) {
        await filmTo(page, at * TRACK);
        await expect.poll(settled).toBe(true);
        weak.push(...(await faint(page)).map((line) => `at ${(at * TRACK).toFixed(2)}: ${line}`));
      }
    }
    expect([...new Set(weak)]).toEqual([]);
  });

test('the film keeps its place when the window changes', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  await filmTo(page, startOf('places') + 1.4);
  await expect.poll(() => legible(page)).toEqual(['guild']);
  for (const [width, height] of [
    [1100, 700],
    [900, 620],
    [800, 1000],
    [1440, 900],
  ]) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(200);
    expect(await legible(page), `${width}x${height}`).toEqual(['guild']);
  }
  await page.evaluate(() => scrollTo({ top: 1e6, behavior: 'instant' }));
  await expect.poll(() => legible(page)).toEqual(['close']); // And its end is still within reach.
});

/** While a window is changing, Safari gives a media query made earlier its old answer until its change event. */
const likeSafari = (page: Page) =>
  page.addInitScript(() => {
    const ask = matchMedia;
    window.matchMedia = (query) => {
      const list = ask.call(window, query);
      let answer = list.matches;
      list.addEventListener('change', (e) => (answer = e.matches));
      return Object.defineProperty(list, 'matches', { get: () => answer });
    };
  });

for (const browser of ['Chrome', 'Safari'])
  test.describe(`on a phone, media queries as in ${browser}`, () => {
    test.beforeEach(async ({ page }) => {
      if (browser === 'Safari') await likeSafari(page);
    });
    test.use({ viewport: { width: 390, height: 664 }, hasTouch: true, isMobile: true });

    test('laid on its side and back, the page stays at the same copy', async ({ page }) => {
      await page.goto('/');
      for (const [name, at] of [
        ['guild', startOf('places') + 1.4],
        ['labs-prop', startOf('home') + 1.4],
      ] as const) {
        await filmTo(page, at);
        await expect.poll(() => legible(page)).toEqual([name]);
        await page.setViewportSize({ width: 844, height: 390 });
        await expect(page.locator(`.${name} h2`).first()).toBeInViewport();
        await page.setViewportSize({ width: 390, height: 664 });
        await expect.poll(() => legible(page)).toEqual([name]);
      }
      // Growing taller without a new width must not lose the place on the ordinary page either.
      await page.setViewportSize({ width: 844, height: 390 });
      await page.evaluate(() => scrollTo({ top: 900, behavior: 'instant' }));
      await page.setViewportSize({ width: 844, height: 430 });
      await page.waitForTimeout(150);
      expect(await page.evaluate(() => scrollY)).toBeGreaterThan(700);
    });

    test('the address bar coming and going does not move the film', async ({ page }) => {
      await page.goto('/');
      await filmTo(page, startOf('places') + 1.4);
      await expect.poll(() => legible(page)).toEqual(['guild']);
      const at = () =>
        page.locator('[data-film]').evaluate((f) => f.style.getPropertyValue('--sc-segp'));
      const before = await at();
      for (const height of [745, 664]) {
        await page.setViewportSize({ width: 390, height });
        await page.evaluate(() => dispatchEvent(new Event('scroll')));
        await page.waitForTimeout(150);
        expect(await at(), `${height} px high`).toBe(before);
      }
    });

    test('turning it swaps the cut, and the still covers the wait', async ({ page }) => {
      await needsClips(page);
      await page.setViewportSize({ width: 820, height: 1180 });
      await page.goto('/');
      const leg = page.locator('[data-leg="desk"]');
      const wide = () =>
        leg.locator('video').evaluate((v: HTMLVideoElement) => v.videoWidth > v.videoHeight);
      await expect
        .poll(() => leg.locator('video').evaluate((v: HTMLVideoElement) => v.readyState))
        .toBeGreaterThan(1);
      expect(await wide()).toBe(false);
      await page.setViewportSize({ width: 1180, height: 820 });
      await expect(leg.locator('img')).toHaveCSS('opacity', '1');
      await expect.poll(wide).toBe(true);
      await page.setViewportSize({ width: 820, height: 1180 });
      await expect.poll(wide).toBe(false);
    });
  });

test('before the scripts arrive the footer waits below the film', async ({ page }) => {
  await page.route(/\.js$/, () => {}); // They never answer.
  await page.goto('/', { waitUntil: 'commit' });
  await expect(page.locator('h1')).toBeVisible();
  expect(
    await page.locator('.gfoot').evaluate((el) => el.getBoundingClientRect().top),
  ).toBeGreaterThan(5000);
  // The first screen's button works from the start.
  const button = page.locator('.hero .cta');
  await expect
    .poll(() =>
      button.evaluate((el) => {
        const r = el.getBoundingClientRect();
        return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === el;
      }),
    )
    .toBe(true);
});

test('if the scripts fail the page is still a whole page', async ({ page }) => {
  await page.route(/\.js$/, (r) => r.abort());
  await page.goto('/');
  for (const beat of await page.locator('.beat').all())
    await expect(beat).toHaveCSS('opacity', '1');
  const tops = await page
    .locator('.beat')
    .evaluateAll((els) => els.map((el) => el.getBoundingClientRect().top));
  expect(tops).toEqual([...tops].sort((a, b) => a - b));
  await expect(page.locator('.gfoot')).not.toBeInViewport();
  for (const dead of ['.peak__count', '.peak__try']) await expect(page.locator(dead)).toBeHidden();
});

test('on paper every section is there once', async ({ page }) => {
  await page.goto('/');
  await filmTo(page, startOf('chip') + 1);
  await page.emulateMedia({ media: 'print' });
  const beats = await page
    .locator('.beat')
    .evaluateAll((els) =>
      els.map((el) => [getComputedStyle(el).opacity, el.getBoundingClientRect().top] as const),
    );
  expect(beats.map(([opacity]) => opacity)).toEqual(beats.map(() => '1'));
  const tops = beats.map(([, top]) => top);
  expect(new Set(tops).size).toBe(tops.length);
  await expect(page.locator('[data-touched]')).toHaveText('65'); // The finished sentence, as its last word leaves it.
});
