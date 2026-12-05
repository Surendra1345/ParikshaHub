import { createApp, databaseCheck, requiredEnv, startService } from "../../shared";

const database = databaseCheck(requiredEnv("DATABASE_URL"));
const app = createApp({ name: "results", checks: { database: database.check } });

startService("results", app, database.close);
