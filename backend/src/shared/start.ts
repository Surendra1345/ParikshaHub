import type { Express } from "express";
import { pino } from "pino";

export function startService(name: string, app: Express, onStop: () => Promise<void> = async () => {}) {
  const log = pino({ base: { service: name } });
  const port = Number(process.env.PORT ?? 3000);
  const server = app.listen(port, () => log.info({ port }, "service started"));

  const stop = (signal: string) => {
    log.info({ signal }, "service stopping");
    server.close(async () => {
      await onStop();
      process.exit(0);
    });
  };
  process.once("SIGTERM", () => stop("SIGTERM"));
  process.once("SIGINT", () => stop("SIGINT"));
}
