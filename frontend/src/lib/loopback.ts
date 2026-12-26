// The isolated browser harness can coexist with a user's running local application.
const isolatedTest = process.env.TAINTTRACE_BROWSER_TEST === 'isolated';
export const frontendHost = isolatedTest ? '127.0.0.1:13000' : '127.0.0.1:3000';
export const frontendOrigin = 'http://' + frontendHost;
export const apiOrigin = isolatedTest ? 'http://127.0.0.1:18000' : 'http://127.0.0.1:8000';
export const writeHeader = 'X-TaintTrace-Request';
export const maxImportBytes = 2 * 1024 * 1024;
