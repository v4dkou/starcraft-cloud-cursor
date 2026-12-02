import { execFileSync } from "node:child_process";
import { mkdtemp, readFile, realpath, rm, stat } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Client } from "@run-cloud/sdk";

const [gamePath, discPath, option, ...extra] = process.argv.slice(2);
if (!gamePath || !discPath || (option && option !== "--gpu") || extra.length) {
  console.error("Usage: npm run play -- GAME_DIRECTORY DISC_ISO [--gpu]");
  process.exit(2);
}

const game = await realpath(gamePath);
const disc = await realpath(discPath);
if (!(await stat(game)).isDirectory() || !(await stat(disc)).isFile()) {
  throw new Error("Supply an installed game directory and an ISO file.");
}

const cloud = new Client();
const scratch = await mkdtemp(join(tmpdir(), "starcraft-"));
const archive = join(scratch, "game.tar.gz");
const guest = "/root/starcraft";
let sandbox;

try {
  execFileSync("tar", ["-czf", archive, "-C", game, "."], { stdio: "inherit" });
  sandbox = await cloud.sandboxes.create({
    image: option === "--gpu" ? "runcloud/desktop-gpu" : "runcloud/desktop",
    cpu: 2,
    memory: 4096,
    timeoutSeconds: 3600,
    onTimeout: "destroy",
    idlePauseSeconds: 0,
    secrets: "none",
    orgId: process.env.RUN_CLOUD_ORG_ID,
    region: process.env.RUN_CLOUD_REGION,
  });
  console.log(`Sandbox ${sandbox.id}. Uploading your private game files…`);

  const run = async (cmd) => {
    const result = await cloud.sandboxes.exec(sandbox.id, cmd, {
      timeoutSeconds: 600,
      onStdout: (bytes) => process.stdout.write(bytes),
      onStderr: (bytes) => process.stderr.write(bytes),
      bufferOutput: false,
    });
    if (result.exitCode !== 0) throw new Error(`${cmd[0]} failed (${result.exitCode}).`);
  };

  await run(["install", "-d", "-m", "700", guest]);
  for (const file of ["starcraft-cursor.sh", "patch_game.py", "cursor_bridge.py"]) {
    const source = new URL(file, import.meta.url);
    await cloud.sandboxes.writeFile(sandbox.id, `${guest}/${file}`, await readFile(source), { mode: 0o600 });
  }
  await cloud.sandboxes.writeFile(sandbox.id, `${guest}/game.tar.gz`, await readFile(archive), { mode: 0o600 });
  await cloud.sandboxes.writeFile(sandbox.id, `${guest}/disc.iso`, await readFile(disc), { mode: 0o600 });

  console.log("Installing Wine and starting StarCraft…");
  await run(["bash", `${guest}/starcraft-cursor.sh`]);
  const viewer = await cloud.sandboxes.desktop(sandbox.id);
  console.log(`Open this private viewer in Chrome: ${viewer.url}`);
  console.log(`Stop now: runcloud sandbox rm ${sandbox.id}  (automatically destroyed after one hour)`);
} catch (error) {
  if (sandbox) {
    await cloud.sandboxes.destroy(sandbox.id).catch(() => {
      console.error(`Cleanup failed. Stop the sandbox with: runcloud sandbox rm ${sandbox.id}`);
    });
  }
  throw error;
} finally {
  await rm(scratch, { recursive: true, force: true });
}
