import { createApp, startService } from "@parikshahub/platform";
import { serviceStatus } from "./status";

const names = ["registration", "allocation", "exam", "results", "notify"];
const services = Object.fromEntries(names.map((name) => [name, `http://${name}:3000`]));

const app = createApp({ name: "gateway" });
app.get("/status", async (_req, res) => {
  res.json(await serviceStatus(services));
});

startService("gateway", app);
