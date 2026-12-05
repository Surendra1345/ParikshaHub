import pg from "pg";

export function databaseCheck(connectionString: string) {
  const pool = new pg.Pool({ connectionString, max: 2, connectionTimeoutMillis: 2000 });
  // Without this handler a dropped idle connection would crash the process.
  pool.on("error", () => {});
  return {
    check: async () => {
      await pool.query("select 1");
    },
    close: () => pool.end(),
  };
}
