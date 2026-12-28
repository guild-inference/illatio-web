// The film is made by scripts in film/ and played by the page in src/. A few numbers live in both, and nothing would
// break loudly if they drifted apart: the light would jump, or a clip would run at the wrong speed.
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import test from 'node:test';

const read = (path) => readFile(new URL(`../${path}`, import.meta.url), 'utf8');
const [film, encode, legs, chip, page] = await Promise.all(
  [
    'film/film.py',
    'film/encode.sh',
    'src/lib/legs.ts',
    'src/scripts/chip.ts',
    'src/pages/index.astro',
  ].map(read),
);
const numbers = (text) => text.match(/[\d.]+/g).map(Number);
const found = (text, pattern) => {
  const hit = text.match(pattern);
  assert.ok(hit, `${pattern} is not there any more`);
  return hit[1];
};

test('every clip has the frames its leg has in film.py', async () => {
  const length = Object.fromEntries(
    [...found(film, /^LEGS = \{\n([\s\S]*?)^\}/m).matchAll(/"(\w+)": ([\d.]+)/g)].map(
      ([, name, units]) => [name, Math.round(units * 60)],
    ),
  );
  const cuts = [...encode.matchAll(/^clip (\w+) (in|out) (\d+) (\d+)/gm)];
  assert.deepEqual(
    cuts.map(([, name]) => name),
    Object.keys(length),
  );
  const next = { in: 0, out: 0 };
  for (const [, name, run, first, last] of cuts) {
    assert.equal(Number(first), next[run], `${name} starts where the leg before it ends`);
    assert.equal(last - first, length[name], name);
    next[run] = Number(last);
    for (const cut of ['desk', 'desk-fine', 'phone', 'phone-fine']) {
      const file = await readFile(
        new URL(`../src/assets/film/${name}-${cut}.mp4`, import.meta.url),
      );
      const samples = file.indexOf('stsz'); // The box that lists the size of every frame.
      assert.equal(
        file.readUInt32BE(samples + 12),
        last - first + 1,
        `frames in ${name}-${cut}.mp4`,
      );
    }
  }
});

test('daybreak runs at the speed of the scroll', () => {
  const scroll = found(film, /^SCROLL = \{(.*)\}/m);
  for (const name of ['home', 'morning'])
    assert.equal(
      Number(found(scroll, new RegExp(`"${name}": ([\\d.]+)`))),
      Number(found(legs, new RegExp(`name: '${name}', weight: ([\\d.]+)`))),
      name,
    );
});

test('the film and the page light the chip for the same words, equally strongly', () => {
  const words = (text) =>
    text
      .toLowerCase()
      .replace(/[^a-z]+/g, ' ')
      .trim()
      .split(' ');
  assert.deepEqual(
    words(found(film, /^SENTENCE = [([](.*)[)\]]/m)),
    words(found(page, /const sentence = \[(.*)\]/)),
  );
  assert.deepEqual(
    numbers(found(film, /^TRACE = \[(.*?)\]/m)),
    numbers(found(chip, /^const TRACE = \[(.*?)\]/m)),
  );
});

test('nothing in the film folder is there for nothing', async () => {
  const used = new Set(['geometry.json']);
  for (const [, name] of encode.matchAll(/^clip (\w+)/gm)) used.add(`${name}.mp4`);
  for (const [, , picture] of legs.matchAll(/(poster|calm): '(\w+)'/g)) used.add(`${picture}.webp`);
  for (const picture of ['chip', 'chip-lit']) used.add(`${picture}.webp`);
  for (const file of await readdir(new URL('../src/assets/film/', import.meta.url)))
    assert.ok(used.has(file.replace(/-(desk|phone)(-fine)?\./, '.')), `${file} is used by no page`);
});
