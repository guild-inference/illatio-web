// Lays the first words of the home page over the render from `film.py -- share`. The result, public/share.jpg, is the
// picture that chats and social networks show beside a link to the site.
//   node film/share.mjs <work dir>
import { execFileSync } from 'node:child_process';
import { readFile, writeFile } from 'node:fs/promises';
import { chromium } from '@playwright/test';
import sharp from 'sharp';

const root = new URL('../', import.meta.url);
const [work = new URL('../film-work', root).pathname] = process.argv.slice(2);
const font = async (file) =>
  `url(data:font/woff2;base64,${await readFile(new URL(`node_modules/@fontsource-variable/${file}`, root), 'base64')})`;
// The shadows a little more open than they were rendered, as in the film itself.
const grade = (await readFile(new URL('encode.sh', import.meta.url), 'utf8')).match(
  /^grade="(.*)"$/m,
)[1];
const render = execFileSync(
  'ffmpeg',
  `-v error -i ${work}/share.png -frames:v 1 -f image2pipe -c:v png -pix_fmt rgb24 -vf`
    .split(' ')
    .concat(grade, '-'),
  { maxBuffer: 1e8 },
);

const page = `<!doctype html><meta charset="utf-8"><style>
@font-face { font-family: Archivo; src: ${await font('archivo/files/archivo-latin-wdth-normal.woff2')}; font-weight: 100 900; font-stretch: 62% 125%; }
@font-face { font-family: Geist; src: ${await font('geist/files/geist-latin-wght-normal.woff2')}; font-weight: 100 900; }
* { margin: 0; box-sizing: border-box; }
body { width: 1200px; height: 630px; padding: 58px 62px; display: flex; flex-direction: column; justify-content: space-between; color: #ebede8;
  background: linear-gradient(90deg, rgb(15 17 16 / 0.5), rgb(15 17 16 / 0.36) 30%, transparent 58%), url(data:image/png;base64,${render.toString('base64')}) 0 0 / 100% 100%; }
p { font: 500 31px/1.2 Geist; letter-spacing: -0.01em; }
h1 { font: 800 113px/0.86 Archivo; font-stretch: 78%; letter-spacing: -0.038em; word-spacing: 0.06em; }
span { display: block; }
span:first-child { margin-left: -0.05em; }
b { font-weight: inherit; color: #ff6a1f; }
</style>
<p>The Guild Inference Project</p>
<h1><span>Intelligence,</span><span>within reach<b>.</b></span></h1>`;

const browser = await chromium.launch();
const tab = await browser.newPage({
  viewport: { width: 1200, height: 630 },
  deviceScaleFactor: 2,
});
await tab.setContent(page);
await tab.evaluate(() => document.fonts.ready);
const picture = await tab.screenshot();
await browser.close();

// Some chats skip a picture over 300 KB.
let quality = 90;
let jpeg;
do
  jpeg = await sharp(picture)
    .jpeg({ quality, mozjpeg: true, chromaSubsampling: '4:4:4' })
    .toBuffer();
while (jpeg.length > 295_000 && (quality -= 2) > 60);
await writeFile(new URL('public/share.jpg', root), jpeg);
console.log(
  `public/share.jpg: 2400 x 1260, quality ${quality}, ${Math.round(jpeg.length / 1000)} KB`,
);
