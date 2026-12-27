// The isolated browser harness can coexist with a user's running local application.
const isolatedTest = process.env.TAINTTRACE_BROWSER_TEST === 'isolated';
export const frontendHost = isolatedTest ? '127.0.0.1:13000' : '127.0.0.1:3000';
export const frontendOrigin = 'http://' + frontendHost;
// The container image sets this to `container`. Only these two API addresses exist, and any other value is an error.
const runtime = process.env.TAINTTRACE_RUNTIME ?? 'native';
if (runtime !== 'native' && runtime !== 'container') throw new Error('TAINTTRACE_RUNTIME must be native or container.');
export const scriptedDemonstration = runtime === 'container';
export const apiOrigin = scriptedDemonstration ? 'http://api:8000'
  : isolatedTest ? 'http://127.0.0.1:18000' : 'http://127.0.0.1:8000';
export const writeHeader = 'X-TaintTrace-Request';
export const maxImportBytes = 2 * 1024 * 1024;
