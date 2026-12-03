const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const assert = require("node:assert/strict");
const { createApiClient } = require("../api");

const BASE_URL = "http://127.0.0.1:3900";
const TOKEN = "a".repeat(40);

test("rotas de tarefas (subagentes) usam GET/POST locais esperados e validam o ID", async () => {
  const calls = [];
  const client = createApiClient({
    baseUrl: BASE_URL,
    token: TOKEN,
    fetchImpl: async (url, init) => {
      calls.push({ url, method: init.method, body: init.body });
      return {
        ok: true,
        status: 200,
        text: async () => JSON.stringify({ tarefas: [], ativas: 0 }),
      };
    },
  });

  await client.tarefasListar();
  await client.tarefaCancelar("abcdef123456");

  assert.equal(calls.length, 2);
  assert.equal(calls[0].url, `${BASE_URL}/api/v1/tarefas`);
  assert.equal(calls[0].method, "GET");
  assert.equal(calls[1].url, `${BASE_URL}/api/v1/tarefas/cancelar`);
  assert.equal(calls[1].method, "POST");
  assert.deepEqual(JSON.parse(calls[1].body), { id: "abcdef123456" });

  assert.throws(() => client.tarefaCancelar("invalido!"), /Identificador de tarefa inválido/);
  assert.throws(() => client.tarefaCancelar("../123456789012"), /Identificador de tarefa inválido/);
  assert.equal(calls.length, 2);

  await client.telemetriaResumo();
  assert.equal(calls.length, 3);
  assert.equal(calls[2].url, `${BASE_URL}/api/v1/telemetria`);
  assert.equal(calls[2].method, "GET");
});

test("main.js garante restauração e topo do Orbe/HUD após sair de tela cheia ou minimizar", () => {
  const src = fs.readFileSync(path.join(__dirname, "..", "main.js"), "utf8");
  assert.match(src, /backgroundThrottling:\s*false/);
  assert.match(src, /function garantirOrbeVisivel\(/);
  assert.match(src, /miniWindow\.setAlwaysOnTop\(true,\s*'screen-saver'\)/);
  assert.match(src, /miniWindow\.moveTop\(\)/);
  assert.match(src, /screen\.on\('display-metrics-changed'/);
  assert.match(src, /miniWindow\.on\('minimize'/);
});
