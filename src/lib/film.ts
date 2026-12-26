// The film's files, and which cut a window gets.
/** Windows taller than this get the upright cut of the film. */
export const PORTRAIT = '(max-aspect-ratio: 9/10)';
/**
 * Windows too short for copy over a picture get an ordinary page. The wide layout needs a little more height, and a small,
 * nearly square one more still. In em, so that somebody who reads with larger letters gets the ordinary page sooner; on a
 * phone that is what the last line is for. Paper gets it as well.
 */
export const PLAIN = [
  'print',
  '(max-height: 32.5em)',
  '(min-aspect-ratio: 9/10) and (max-height: 38.125em)',
  '(min-aspect-ratio: 9/10) and (max-width: 54em) and (max-height: 42em)',
  '(max-width: 18em)',
].join(', ');
export type Cut = 'desk' | 'phone';

const files = import.meta.glob<string>('../assets/film/*.{mp4,webp}', {
  query: '?url',
  import: 'default',
  eager: true,
});
const file = (path: string) => {
  const url = files[`../assets/film/${path}`];
  if (!url) throw new Error(`The film has no ${path}. See film/README.md.`);
  return url;
};
export const clip = (name: string, cut: Cut) => file(`${name}-${cut}.mp4`);
export const still = (name: string, cut: Cut) => file(`${name}-${cut}.webp`);
