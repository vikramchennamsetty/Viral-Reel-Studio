import { execFileSync } from "node:child_process";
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

export function getBrowserVersionArgs(platform = process.platform) {
  if (platform !== "win32") {
    // Running Chromium/chrome-headless-shell as root in Linux containers requires --no-sandbox even for --version.
    return ["--no-sandbox", "--version"];
  }
  return ["--version"];
}

export function buildChromiumOptions(gl = "swiftshader", platform = process.platform) {
  // @remotion/renderer v4.0.242 ChromiumOptions supports { gl, headless, enableMultiProcessOnLinux,
  // ignoreCertificateErrors, disableWebSecurity, userAgent } (it does NOT accept a custom args array).
  // internalOpenBrowser() in @remotion/renderer/dist/open-browser.js injects '--no-sandbox',
  // '--disable-setuid-sandbox', '--disable-dev-shm-usage', and '--no-zygote' directly when spawning Chromium.
  if (platform === "win32") {
    return { gl };
  }
  return {
    gl,
    headless: true,
    enableMultiProcessOnLinux: true,
  };
}

export function assertUsableBrowser(
  browserPath,
  { platform = process.platform, execFileSyncFn = execFileSync } = {},
) {
  if (!browserPath || !fs.existsSync(browserPath)) {
    throw new Error(`Browser executable missing: ${browserPath}`);
  }
  const stat = fs.statSync(browserPath);
  if (stat.size <= 65536) {
    const txt = fs.readFileSync(browserPath, "utf-8").toLowerCase();
    if (txt.includes("requires the chromium snap") || txt.includes("snap install chromium")) {
      throw new Error(`Refusing Ubuntu Snap stub browser: ${browserPath}`);
    }
  }
  if (platform !== "win32") {
    const versionArgs = getBrowserVersionArgs(platform);
    try {
      const out = execFileSyncFn(browserPath, versionArgs, { encoding: "utf-8", timeout: 8000 });
      if (String(out || "").toLowerCase().includes("requires the chromium snap")) {
        throw new Error(`Refusing Snap stub browser on --version: ${browserPath}`);
      }
      return String(out || "").trim();
    } catch (err) {
      const detail = err?.stderr || err?.stdout || err?.message || String(err);
      throw new Error(`Browser version check (${versionArgs.join(" ")}) failed for ${browserPath}: ${detail}`);
    }
  }
  return "windows-skip-version-probe";
}

async function main() {
  const args = parseArgs(process.argv);
  const propsPath = path.resolve(args.props);
  const outPath = path.resolve(args.out);
  const concurrency = Math.max(1, Number(args.concurrency || 1));
  const gl = args.gl || "swiftshader";
  const browserExecutable = args.browser || process.env.ARS_BROWSER_EXECUTABLE || undefined;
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
  const versionOutput = assertUsableBrowser(resolvedBrowser);
  const chromiumOptions = buildChromiumOptions(gl);
  console.log(
    `[remotion] Version=${remotionPkg.version} BrowserType=${browserStatus.type} Executable=${resolvedBrowser} BrowserVersion=${versionOutput}`,
  );
  console.log(`[remotion] Platform=${process.platform} ChromiumOptions=${JSON.stringify(chromiumOptions)}`);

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
    chromiumOptions,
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
    chromiumOptions,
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

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (isMain) {
  main().catch((err) => {
    console.error("[remotion] Render failed:", err);
    process.exit(1);
  });
}
