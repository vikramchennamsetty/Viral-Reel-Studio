import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { bundle } from "@remotion/bundler";
import { ensureBrowser, renderMedia, selectComposition } from "@remotion/renderer";

function parseArgs(argv) {
  const args = {};
  for (let i = 2; i < argv.length; i += 2) {
    const key = argv[i].replace(/^--/, "");
    args[key] = argv[i + 1];
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv);
  const propsPath = path.resolve(args.props);
  const outPath = path.resolve(args.out);
  const concurrency = Math.max(1, Number(args.concurrency || 1));
  const gl = args.gl || (process.platform === "win32" ? "angle" : "swiftshader");
  const browserExecutable = args.browser || undefined;
  const crf = Number(args.crf || 21);

  const inputProps = JSON.parse(fs.readFileSync(propsPath, "utf-8"));
  const __dirname = path.dirname(fileURLToPath(import.meta.url));
  const entryPoint = path.resolve(__dirname, "web/src/index.ts");
  const publicDir = path.resolve(__dirname, "web/public");

  const remotionPkg = JSON.parse(fs.readFileSync(path.resolve(__dirname, "node_modules/remotion/package.json"), "utf-8"));
  const browserStatus = await ensureBrowser({
    browserExecutable: browserExecutable || null,
    logLevel: "info",
  });
  const resolvedBrowser = "path" in browserStatus ? browserStatus.path : browserExecutable;
  console.log(`[remotion] Version=${remotionPkg.version} BrowserType=${browserStatus.type} Executable=${resolvedBrowser}`);

  console.log(`[remotion] Bundling entry=${entryPoint}`);
  const bundleLocation = await bundle({
    entryPoint,
    publicDir,
  });
  console.log(`[remotion] Bundle ready: ${bundleLocation}`);

  const composition = await selectComposition({
    serveUrl: bundleLocation,
    id: "AnimatedReel",
    inputProps,
    browserExecutable: resolvedBrowser,
    chromiumOptions: { gl },
  });

  console.log(`[remotion] Rendering ${composition.durationInFrames} frames (${composition.width}x${composition.height} @ ${composition.fps}fps, gl=${gl}, concurrency=${concurrency})`);
  fs.mkdirSync(path.dirname(outPath), { recursive: true });

  let lastPct = -1;
  await renderMedia({
    composition,
    serveUrl: bundleLocation,
    codec: "h264",
    crf,
    pixelFormat: "yuv420p",
    outputLocation: outPath,
    inputProps,
    concurrency,
    browserExecutable: resolvedBrowser,
    chromiumOptions: { gl },
    timeoutInMilliseconds: 180000,
    onProgress: ({ progress }) => {
      const pct = Math.floor(progress * 100);
      if (pct >= lastPct + 10) {
        lastPct = pct;
        console.log(`[remotion] Progress: ${pct}%`);
      }
    },
  });

  console.log(`[remotion] Render complete: ${outPath}`);
  process.exit(0);
}

main().catch((err) => {
  console.error("[remotion] Render failed:", err);
  process.exit(1);
});
