import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { createApp, type ServiceOptions } from "../src/shared/app";

const closers: Array<() => void> = [];
afterEach(() => closers.splice(0).forEach((close) => close()));

async function get(options: ServiceOptions, path: string) {
  const server = createApp(options).listen(0);
  closers.push(() => server.close());
  const { port } = server.address() as AddressInfo;
  const response = await fetch(`http://127.0.0.1:${port}${path}`);
  return { status: response.status, body: await response.json() };
}

describe("service base app", () => {
  it("reports health without touching dependencies", async () => {
    const result = await get({ name: "demo", checks: { database: () => Promise.reject(new Error("down")) } }, "/health");
    expect(result).toEqual({ status: 200, body: { service: "demo", status: "ok" } });
  });

  it("is ready when every check passes", async () => {
    const result = await get({ name: "demo", checks: { database: async () => {} } }, "/ready");
    expect(result.status).toBe(200);
  });

  it("is not ready when a check fails, without leaking the reason", async () => {
    const checks = { database: () => Promise.reject(new Error("password=secret")) };
    const result = await get({ name: "demo", checks }, "/ready");
    expect(result.status).toBe(503);
    expect(JSON.stringify(result.body)).not.toContain("secret");
  });
});
