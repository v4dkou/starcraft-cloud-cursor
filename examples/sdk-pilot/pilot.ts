import { execFileSync } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { Client } from "@run-cloud/sdk";

type Point = [number, number];
type Action =
  | { action: "snap"; args: [string] }
  | { action: "click"; args: [number, number, number?] }
  | { action: "drag"; args: [number, number, number, number] }
  | { action: "glide"; args: Point }
  | { action: "key"; args: [string, number?] };
type Step = Action & { at?: number; wait?: number; mark?: string };
type Opening = {
  recordedSurface: { left: number; top: number; width: number; height: number };
  hudBox: [number, number, number, number];
  start: Point;
  steps: Step[];
  openingSeconds: number;
  cursorMotion: { center: Point; radius: Point; samples: number; interval: number; hold: number };
};

const width = 640;
const height = 480;
const opening: Opening = JSON.parse(await readFile(new URL("../opening.json", import.meta.url), "utf8"));
const shellQuote = (value: string) => "'" + value.replaceAll("'", "'\\''") + "'";
const micros = (seconds: number) => Math.round(seconds * 1_000_000);

function point(x: number, y: number): Point {
  const surface = opening.recordedSurface;
  return [
    Math.round((x - surface.left) * width / surface.width),
    Math.round((y - surface.top) * height / surface.height),
  ];
}

function move(x: number, y: number) {
  return `mousemove ${point(x, y).join(" ")}`;
}

function command(action: Action, glide: (x: number, y: number) => string): string {
  switch (action.action) {
    case "snap":
      return `snap ${shellQuote(action.args[0])}`;
    case "drag": {
      const [x1, y1, x2, y2] = action.args;
      return `xdotool ${glide(x1, y1)} sleep .04 mousedown 1 ${glide(x2, y2)} mouseup 1`;
    }
    case "click": {
      const [x, y, button = 1] = action.args;
      return `xdotool ${glide(x, y)} sleep .045 mousedown ${button} sleep .032 mouseup ${button}`;
    }
    case "glide":
      return `xdotool ${glide(...action.args)}`;
    case "key": {
      const [name, duration = 0.028] = action.args;
      const key = shellQuote(name);
      return `xdotool keydown ${key} sleep ${duration} keyup ${key}`;
    }
  }
}

function guestCommands() {
  let pointer = opening.start;
  function glide(x: number, y: number) {
    const [fromX, fromY] = pointer;
    pointer = [x, y];
    const distance = Math.hypot(x - fromX, y - fromY);
    if (distance < 5) return move(x, y);
    const duration = Math.min(.22, .08 + distance / 2000);
    const count = Math.ceil(duration * 90);
    return Array.from({ length: count }, (_, index) => {
      const t = (index + 1) / count;
      const eased = t * t * (3 - 2 * t);
      return `sleep ${(duration / count).toFixed(6)} ${move(fromX + (x - fromX) * eased, fromY + (y - fromY) * eased)}`;
    }).join(" ");
  }

  const motion = opening.cursorMotion;
  const path = Array.from({ length: motion.samples }, (_, index) => {
    const time = index * motion.interval;
    return move(motion.center[0] + motion.radius[0] * Math.sin(15 * time),
                motion.center[1] + motion.radius[1] * Math.sin(28 * time));
  });
  return [
    command({ action: "click", args: opening.start }, move),
    "wait_for_hud",
    'started=${EPOCHREALTIME/./}',
    "mark 'game HUD visible'",
    ...opening.steps.flatMap((step) => [
      ...(step.at === undefined ? [] : [`at ${micros(step.at)}`]),
      ...(step.wait === undefined ? [] : [`sleep ${step.wait}`]),
      command(step, glide),
      ...(step.mark === undefined ? [] : [`mark ${shellQuote(step.mark)}`]),
    ]),
    `at ${micros(opening.openingSeconds)}`,
    "mark 'opening complete'",
    `xdotool ${path.join(` sleep ${motion.interval} `)}`,
    `sleep ${motion.hold}`,
    "mark 'cursor motion complete'",
    "trap - EXIT",
    "stop_recording",
  ].join("\n");
}

async function run(sandboxId: string, output: string) {
  const recording = new URL("../../media/starcraft-opening.mp4", import.meta.url);
  const [left, top, right, bottom] = opening.hudBox;
  const [x, y] = point(left, top);
  const [endX, endY] = point(right, bottom);
  const hudWidth = endX - x;
  const hudHeight = endY - y;
  const reference = execFileSync("ffmpeg", [
    "-v", "error", "-ss", "2", "-i", fileURLToPath(recording), "-frames:v", "1",
    "-vf", `format=rgb24,crop=${right - left}:${bottom - top}:${left}:${top},scale=${hudWidth}:${hudHeight}`,
    "-threads", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
  ]).toString("base64");
  if (!reference) throw new Error("Could not read the mineral HUD from the published recording.");

  const { sandboxes } = new Client();
  const screen = await sandboxes.computer(sandboxId, { action: "screenshot" });
  if (screen.error || !screen.image) throw new Error(screen.error || "Sandbox screenshot missing.");
  const png = Buffer.from(screen.image, "base64");
  if (png.length < 24 || png.subarray(0, 8).toString("hex") !== "89504e470d0a1a0a" ||
      png.readUInt32BE(16) !== width || png.readUInt32BE(20) !== height) {
    throw new Error("Start the game with play.sh. This pilot expects its 640×480 desktop.");
  }

  await mkdir(output);
  await writeFile(join(output, "briefing.png"), png);
  const created = await sandboxes.execOnce(sandboxId, ["mktemp", "-d", "/tmp/starcraft-sdk-pilot.XXXXXXXX"]);
  const directory = created.stdout.trim();
  if (created.exitCode !== 0 || !/^\/tmp\/starcraft-sdk-pilot\.[a-zA-Z0-9]{8}$/.test(directory)) {
    throw new Error("Could not make a recording directory in the sandbox.");
  }
  try {
    const guest = await readFile(new URL("./guest.sh", import.meta.url), "utf8");
    const result = await sandboxes.exec(
      sandboxId,
      ["bash", "-c", `${guest}\n${guestCommands()}`, "sdk-pilot", directory, reference,
       `${hudWidth}x${hudHeight}`, `${x},${y}`],
      { timeoutSeconds: 75, onStdout: (chunk) => { process.stdout.write(chunk); } },
    );
    if (result.exitCode !== 0) throw new Error(result.stderr.trim() || `Guest pilot exited with ${result.exitCode}.`);

    const screenshots = opening.steps.filter((step) => step.action === "snap").map((step) => step.args[0]);
    for (const name of ["opening.mp4", ...screenshots]) {
      await writeFile(join(output, name), await sandboxes.readFile(sandboxId, `${directory}/${name}`));
    }
    const trace = Buffer.from(await sandboxes.readFile(sandboxId, `${directory}/trace.tsv`)).toString("utf8");
    const events = trace.trim().split("\n").map((line) => {
      const [seconds, action] = line.split("\t");
      return { seconds: Number(seconds), action };
    });
    await writeFile(join(output, "trace.json"), JSON.stringify({ events }, null, 2) + "\n");
  } finally {
    try {
      const removed = await sandboxes.execOnce(sandboxId, ["rm", "-rf", "--", directory]);
      if (removed.exitCode !== 0) console.error(`Could not remove ${directory} from the sandbox.`);
    } catch {
      console.error(`Could not remove ${directory} from the sandbox.`);
    }
  }
}

const [sandboxId, output] = process.argv.slice(2);
if (!sandboxId || !output || process.argv.length !== 4) {
  console.error("Usage: node --experimental-strip-types examples/sdk-pilot/pilot.ts SANDBOX_ID NEW_OUTPUT_DIRECTORY");
  process.exitCode = 2;
} else {
  try {
    await run(sandboxId, output);
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
