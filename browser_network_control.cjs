// Compare Chromium network reporting without loading the product or modifying navigator.
const assert = require('node:assert/strict');
const http = require('node:http');
const { chromium } = require(process.argv[2]);
const topology = process.argv[3];
assert(['LO_ONLY', 'LO_DUMMY'].includes(topology));

async function main() {
  const server = http.createServer((_req, res) => {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
    res.end('<!doctype html><title>loopback control</title>');
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const origin = `http://127.0.0.1:${server.address().port}`;
  let browser;
  try {
    browser = await chromium.launch({ headless: true, executablePath: process.argv[4], timeout: 10000 });
    const page = await browser.newPage({ viewport: { width: 360, height: 800 } });
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const response = await page.goto(origin, { timeout: 10000 });
    assert.equal(response.status(), 200);
    const state = await page.evaluate(() => navigator.onLine === true ? 'ONLINE' : navigator.onLine === false ? 'OFFLINE' : 'UNKNOWN');
    assert(['ONLINE', 'OFFLINE', 'UNKNOWN'].includes(state));
    console.log(`DSHA_NET_CONTROL=${topology}:LOOPBACK_HTTP_200:${state}`);
  } finally {
    try { await browser?.close(); } finally { server.close(); }
  }
}
main().catch(() => { process.exitCode = 1; });
