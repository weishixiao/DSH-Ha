// iOS host-root operations are separate from guest/root-grants.mjs (Linux only).
export const names = Object.freeze(['probe', 'file_list', 'file_read', 'file_write', 'exec']);
const invalid = message => Object.assign(new Error(message), { code: 'ERR_IOS_ROOT_INPUT' });
const text = (value, max, empty = false) => {
  if (typeof value !== 'string' || (!empty && !value.length) || Buffer.byteLength(value) > max || value.includes('\0')) throw invalid('Invalid UTF-8 value.');
  return value;
};
const path = value => {
  const result = text(value, 4096);
  if (!result.startsWith('/')) throw invalid('An absolute iOS host path is required.');
  return result;
};
const integer = (value, defaultValue, max) => {
  const result = value ?? defaultValue;
  if (!Number.isSafeInteger(result) || result < 1 || result > max) throw invalid(`Expected an integer 1..${max}.`);
  return result;
};
export function actionFor(name, args) {
  if (!names.includes(name) || !args || typeof args !== 'object' || Array.isArray(args)) throw invalid('Unknown root operation or arguments.');
  const allowed = { probe: [], file_list: ['path', 'limit'], file_read: ['path', 'maxBytes'], file_write: ['path', 'content'], exec: ['executable', 'argv', 'cwd', 'timeoutMs'] }[name];
  if (Object.keys(args).some(key => !allowed.includes(key))) throw invalid('Unexpected root argument.');
  let value;
  if (name === 'probe') value = {};
  else if (name === 'file_list') value = { path: path(args.path), limit: integer(args.limit, 100, 200) };
  else if (name === 'file_read') value = { path: path(args.path), maxBytes: integer(args.maxBytes, 65536, 65536) };
  else if (name === 'file_write') value = { path: path(args.path), content: text(args.content, 65536, true) };
  else {
    if (!Array.isArray(args.argv) || args.argv.length > 64) throw invalid('argv must contain at most 64 strings.');
    const argv = args.argv.map(value => text(value, 8192, true));
    if (argv.reduce((size, value) => size + Buffer.byteLength(value), 0) > 65536) throw invalid('argv exceeds 65536 UTF-8 bytes.');
    value = { executable: path(args.executable), argv, cwd: path(args.cwd), timeoutMs: integer(args.timeoutMs, 10000, 30000) };
  }
  return { kind: `root-${name}`, params: JSON.stringify(value) };
}
export function resultFor(answer) {
  const value = JSON.parse(answer);
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw invalid('Invalid native root result.');
  return { data: value, trust: 'untrusted-device-content' };
}
