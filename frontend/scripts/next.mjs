import process from 'node:process';

process.env.NEXT_TELEMETRY_DISABLED = '1';
if (process.env.TAINTTRACE_MANAGED === '1') {
  process.stdin.resume();
  process.stdin.once('end', () => {
    if (!process.emit('SIGTERM', 'SIGTERM')) process.exit(0);
  });
}
await import('next/dist/bin/next');
