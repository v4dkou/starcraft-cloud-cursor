import { Client } from "@run-cloud/sdk";

const [sandboxId, lifetime] = process.argv.slice(2);
const tunnel = await new Client().sandboxes.openTunnel(sandboxId, 6902, {
  ttlSeconds: Number(lifetime),
});
console.log(JSON.stringify({ hostname: tunnel.hostname, url: tunnel.url }));
