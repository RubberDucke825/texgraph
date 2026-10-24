import { defineConfig, devices } from '@playwright/test';

// BASE_URL unset  -> Vite dev server with the mock data (port 9001, started here if not running)
// BASE_URL set    -> any running app, e.g. `texgraph serve` on http://127.0.0.1:9000
// Specs that need a differently configured server read its URL themselves and skip when unset:
//   CLIENT_MATH_BASE_URL    `texgraph serve <book> --math client`          (client-math.spec.ts)
//   EMPTY_LIBRARY_BASE_URL  `texgraph serve` in library mode, empty cache   (library.spec.ts)
//   WIDE_BASE_URL           `texgraph serve tests/corpus/wide`              (stress.spec.ts)
// See README.md; CI starts all of them (.github/workflows/ci.yml).
const external = process.env.BASE_URL;
const baseURL = external ?? 'http://127.0.0.1:9001';

export default defineConfig({
  testDir: '.',
  testMatch: /.*\.spec\.ts$/,
  globalSetup: './global-setup.ts',
  timeout: 45_000,
  expect: { timeout: 5_000 },
  // one worker: the < 500 ms layout assertion should not compete with parallel browsers
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium' }],
  webServer: external
    ? undefined
    : {
        // --host: Vite's default "localhost" may bind only ::1 on macOS
        command: 'npm run dev -- --host 127.0.0.1',
        cwd: '../frontend',
        url: baseURL,
        reuseExistingServer: true,
        timeout: 60_000,
      },
});
