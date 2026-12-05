import express, { type Express } from "express";

export type ReadinessCheck = () => Promise<void>;

export interface ServiceOptions {
  name: string;
  checks?: Record<string, ReadinessCheck>;
}

/** Base HTTP app: /health says the process is up, /ready says its dependencies answer. */
export function createApp({ name, checks = {} }: ServiceOptions): Express {
  const app = express();
  app.disable("x-powered-by");

  app.get("/health", (_req, res) => {
    res.json({ service: name, status: "ok" });
  });

  app.get("/ready", async (_req, res) => {
    const results = await Promise.all(
      Object.entries(checks).map(async ([check, run]) => {
        try {
          await run();
          return [check, "ok"] as const;
        } catch {
          // The reason is left out of the response so connection details never leak.
          return [check, "failed"] as const;
        }
      }),
    );
    const ready = results.every(([, state]) => state === "ok");
    res
      .status(ready ? 200 : 503)
      .json({ service: name, status: ready ? "ready" : "not-ready", checks: Object.fromEntries(results) });
  });

  return app;
}
