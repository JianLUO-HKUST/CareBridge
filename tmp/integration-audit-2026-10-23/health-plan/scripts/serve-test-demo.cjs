// Isolated UI fixture. Never sends data to a real model or modifies the project ledger.
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const root = path.resolve(__dirname, "..");
const tempDir = fs.mkdtempSync(path.join(os.tmpdir(), "wang-ui-test-"));
process.env.HEALTH_PLAN_DATA_FILE = path.join(tempDir, "state.json");
process.env.OPENAI_API_KEY = "local-ui-test-only";
process.env.OPENAI_BASE_URL = "http://127.0.0.1:1";
const snapshot = JSON.parse(fs.readFileSync(path.join(root, "mock-data/wang-grandma/05_health_plan/health_plan_snapshots.json"), "utf8")).at(-1);
snapshot.output.generated_daily_tasks[0].status = "completed";
fs.writeFileSync(process.env.HEALTH_PLAN_DATA_FILE, JSON.stringify({ residents: [snapshot.input.resident], tasks: snapshot.output.generated_daily_tasks, feedbacks: [], planDrafts: [], planHistory: [] }));
const { server } = require("../server.js");
server.listen(4187, "127.0.0.1", () => console.log("UI test: http://127.0.0.1:4187; ledger: " + process.env.HEALTH_PLAN_DATA_FILE));
