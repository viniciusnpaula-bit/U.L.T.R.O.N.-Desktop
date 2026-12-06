const fs = require("node:fs");
const path = require("node:path");
const { EventEmitter } = require("node:events");
const test = require("node:test");
const assert = require("node:assert/strict");
const { createApiClient, parseSseChunk } = require("../api");

const BASE_URL = "http://127.0.0.1:3900";
const TOKEN = "a".repeat(40);

test("parseSseChunk trata frames partidos, multiplos eventos e comentarios keep-alive", () => {
  const state = { buffer: "", event: "", id: "", dataLines: [] };
  const frames = [];

  parseSseChunk(state, ": connected\n\nid: 1\nevent: island:lifecycle\ndata: {\"state\":", f => frames.push(f));
  assert.equal(frames.length, 0);

  parseSseChunk(
    state,
    "\"compact\"}\r\n\r\n: ping\r\n\r\nid: 2\nevent: island:system_badges\ndata: {\"mic_muted\":true}\n\n",
    f => frames.push(f),
  );

  assert.deepEqual(frames, [
    { id: "1", event: "island:lifecycle", data: "{\"state\":\"compact\"}" },
    { id: "2", event: "island:system_badges", data: "{\"mic_muted\":true}" },
  ]);
});

test("openEventStream aplica req.setTimeout(0), envia token e reconecta com backoff", async () => {
  const requests = [];
  const timeouts = [];
  const statuses = [];
  const received = [];
  let attempt = 0;

  const mockHttp = {
    request(options, onResponse) {
      attempt += 1;
      requests.push(options);
      const req = new EventEmitter();
      req.setTimeout = ms => timeouts.push(ms);
      req.destroy = () => { req.destroyed = true; };
      req.end = () => {
        const res = new EventEmitter();
        res.statusCode = 200;
        res.setEncoding = () => {};
        res.resume = () => {};
        res.destroy = () => {};
        res.socket = { setTimeout: ms => timeouts.push(`sock:${ms}`) };
        queueMicrotask(() => {
          onResponse(res);
          if (attempt === 1) {
            res.emit("data", ": connected\n\nid: 10\nevent: island:lifecycle\ndata: {\"fullscreen\":false}\n\n");
            res.emit("end");
          } else {
            res.emit("data", ": connected\n\nid: 11\nevent: island:system_badges\ndata: {\"cpu_percent\":12}\n\n");
          }
        });
      };
      return req;
    },
  };

  const client = createApiClient({ baseUrl: BASE_URL, token: TOKEN, fetchImpl: async () => ({ ok: true, status: 200, text: async () => "{}" }) });
  const ac = new AbortController();
  const stream = client.openEventStream({
    streamHttpImpl: mockHttp,
    backoffMs: [15, 30],
    signal: ac.signal,
    onStatus: s => statuses.push(s),
    onEvent: ev => received.push(ev),
  });

  await new Promise(resolve => setTimeout(resolve, 90));
  stream.close();

  assert.ok(requests.length >= 2);
  assert.equal(requests[0].path, "/api/v1/stream");
  assert.equal(requests[0].headers["X-ULTRON-Token"], TOKEN);
  assert.equal(requests[1].headers["Last-Event-ID"], "10");
  assert.ok(timeouts.includes(0));
  assert.ok(timeouts.includes("sock:0"));
  assert.deepEqual(statuses.slice(0, 3), ["online", "offline", "online"]);
  assert.equal(received[0].event, "island:lifecycle");
  assert.equal(received[1].event, "island:system_badges");
  assert.equal(received[1].data.cpu_percent, 12);
});

test("main.js aplica 5 flags Chromium antes de app.whenReady e mantem click-through/hit_rects", () => {
  const mainSrc = fs.readFileSync(path.join(__dirname, "..", "main.js"), "utf8");
  const whenReadyIdx = mainSrc.indexOf("app.whenReady()");
  assert.ok(whenReadyIdx > 0);
  const beforeReady = mainSrc.slice(0, whenReadyIdx);
  for (const flag of [
    "disable-background-networking",
    "disable-component-update",
    "disable-sync",
    "no-pings",
    "renderer-process-limit",
  ]) {
    assert.ok(beforeReady.includes(flag), `Flag ${flag} deve ser aplicada antes de app.whenReady()`);
  }

  assert.match(mainSrc, /setIgnoreMouseEvents\(true,\s*\{\s*forward:\s*true\s*\}\)/);
  assert.match(mainSrc, /ipcMain\.on\('hud:hit-rects'/);
  assert.match(mainSrc, /ipcMain\.on\('hud:mouse-passthrough'/);
  assert.match(mainSrc, /miniWindow\.on\('blur',\s*\(\)\s*=>\s*setMiniMousePassthrough\(true\)\)/);
  assert.match(mainSrc, /api\.openEventStream\(/);

  const miniHudSrc = fs.readFileSync(path.join(__dirname, "..", "site", "mini-hud.js"), "utf8");
  assert.match(miniHudSrc, /setHitRects/);
  assert.match(miniHudSrc, /setMousePassthrough/);
  assert.match(miniHudSrc, /onIslandEvent/);
  assert.match(miniHudSrc, /fullscreenLocked/);
});
