import { createApp, databaseCheck, requiredEnv, startService } from "@parikshahub/platform";

const database = databaseCheck(requiredEnv("DATABASE_URL"));
const app = createApp({ name: "registration", checks: { database: database.check } });

startService("registration", app, database.close);
