import { createApp, databaseCheck, requiredEnv, startService } from "../../shared";

const database = databaseCheck(requiredEnv("DATABASE_URL"));
const app = createApp({ name: "notify", checks: { database: database.check } });

startService("notify", app, database.close);
