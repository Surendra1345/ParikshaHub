import type { AddressInfo } from "node:net";
import { createApp } from "../src/shared";
import { describe, expect, it } from "vitest";
import { serviceStatus } from "../src/services/gateway/status";

describe("gateway service status", () => {
  it("shows a dead service without hiding the healthy ones", async () => {
    const server = createApp({ name: "up" }).listen(0);
    const { port } = server.address() as AddressInfo;
    try {
      const status = await serviceStatus({ up: `http://127.0.0.1:${port}`, down: "http://127.0.0.1:1" });
      expect(status).toEqual({ up: "ready", down: "unavailable" });
    } finally {
      server.close();
    }
  });
});
