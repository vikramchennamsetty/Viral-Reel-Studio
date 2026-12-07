"""Tests for Remotion browser detection, Snap-stub rejection, installer handling, notebook guard, and retry."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

STUDIO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STUDIO_ROOT))

from app.common import (  # noqa: E402
    diagnose_browser,
    find_browser_executable,
    is_snap_stub,
)
from app.queue.drive_queue import (  # noqa: E402
    discover_inbox_topic_files,
    ensure_animated_drive_structure,
    process_drive_queue,
    retry_failed_jobs,
    submit_job,
)
from app.renderer.remotion_renderer import render_animated_reel  # noqa: E402
from scripts.install_remotion_browser import install_remotion_browser  # noqa: E402


def test_snap_stub_detection_and_rejection(tmp_path, monkeypatch):
    fake_snap = tmp_path / "chromium-browser"
    fake_snap.write_text("#!/bin/sh\necho 'Command requires the chromium snap to be installed.'\nexit 1\n", encoding="utf-8")
    assert is_snap_stub(fake_snap) is True

    # Explicit ARS_BROWSER_EXECUTABLE pointing to Snap stub must be rejected
    monkeypatch.setenv("ARS_BROWSER_EXECUTABLE", str(fake_snap))
    assert find_browser_executable() is None

    diag = diagnose_browser(fake_snap, studio_root=STUDIO_ROOT)
    assert diag["exists"] is True
    assert diag["is_snap_stub"] is True
    assert diag["headless_launch_ok"] is False

    # Renderer must never pass a Snap stub to Remotion
    dummy_wav = tmp_path / "dummy.wav"
    dummy_wav.write_bytes(b"RIFF")
    res = render_animated_reel(
        project_id="snap_stub_block_test",
        storyboard={
            "topic": "Test",
            "category": "Technology and AI",
            "style": "CYBER_EXPLAINER",
            "hook": "Hook",
            "ending_cta": "CTA",
            "estimated_duration_sec": 5,
            "scenes": [],
        },
        subtitles_info={"cues": []},
        mixed_wav=dummy_wav,
        browser_executable=str(fake_snap),
    )
    assert res["ok"] is False
    assert "snap" in res["error"].lower() or "headless" in res["error"].lower()


def test_browser_detection_and_missing_browser_fail_fast(tmp_path, monkeypatch):
    monkeypatch.delenv("ARS_BROWSER_EXECUTABLE", raising=False)
    detected = find_browser_executable(STUDIO_ROOT)
    assert detected is not None and Path(detected).exists()

    diag = diagnose_browser(detected, studio_root=STUDIO_ROOT)
    assert diag["exists"] is True
    assert diag["is_snap_stub"] is False
    assert diag["headless_launch_ok"] is True
    assert diag["remotion_version"] != "not_installed"

    # Explicit missing path fails fast before bundling/rendering
    missing = tmp_path / "nonexistent_chrome"
    monkeypatch.setenv("ARS_BROWSER_EXECUTABLE", str(missing))
    assert find_browser_executable(STUDIO_ROOT) is None

    dummy_wav = tmp_path / "dummy.wav"
    dummy_wav.write_bytes(b"RIFF")
    res = render_animated_reel(
        project_id="missing_browser_test",
        storyboard={
            "topic": "Test",
            "category": "Technology and AI",
            "style": "CYBER_EXPLAINER",
            "hook": "Hook",
            "ending_cta": "CTA",
            "estimated_duration_sec": 5,
            "scenes": [],
        },
        subtitles_info={"cues": []},
        mixed_wav=dummy_wav,
    )
    assert res["ok"] is False
    assert "ARS_BROWSER_EXECUTABLE" in res["error"] or "browser" in res["error"].lower()


def test_explicit_remotion_browser_path_detection(tmp_path, monkeypatch):
    from app.common import (
        diagnose_browser,
        find_remotion_downloaded_browser,
        get_browser_version,
        get_remotion_version,
        is_snap_stub,
        test_browser_headless,
    )

    fake_studio = tmp_path / "studio"
    exe_name = "chrome-headless-shell.exe" if sys.platform.startswith("win") else "chrome-headless-shell"
    fake_bin = (
        fake_studio
        / "node_modules"
        / ".remotion"
        / "chrome-headless-shell"
        / "linux64"
        / "chrome-headless-shell-linux64"
        / exe_name
    )
    fake_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_bin.write_bytes(b"MZ_FAKE_EXECUTABLE" + b"\x00" * 20480)
    if not sys.platform.startswith("win"):
        os.chmod(fake_bin, 0o755)

    # Also provide a Remotion package.json so get_remotion_version works for both str and Path
    remotion_pkg = fake_studio / "node_modules" / "remotion" / "package.json"
    remotion_pkg.parent.mkdir(parents=True, exist_ok=True)
    remotion_pkg.write_text('{"version": "4.0.0"}', encoding="utf-8")

    monkeypatch.delenv("ARS_BROWSER_EXECUTABLE", raising=False)

    # Verify both Path and str inputs work across all browser/version helpers
    assert find_remotion_downloaded_browser(fake_studio) == fake_bin
    assert find_remotion_downloaded_browser(str(fake_studio)) == fake_bin
    assert find_browser_executable(studio_root=fake_studio) == str(fake_bin)
    assert find_browser_executable(studio_root=str(fake_studio)) == str(fake_bin)
    assert get_remotion_version(fake_studio) == "4.0.0"
    assert get_remotion_version(str(fake_studio)) == "4.0.0"
    assert is_snap_stub(fake_bin) is False
    assert is_snap_stub(str(fake_bin)) is False

    # Check headless/version/diagnose with fake subprocess response for both str and Path
    class _FakeCompleted:
        def __init__(self, returncode=0, stdout="", stderr=""):
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr

    def _fake_run(cmd, **kwargs):
        if "--version" in cmd:
            return _FakeCompleted(0, "Google Chrome for Testing 134.0.6998.35\n", "")
        if "--dump-dom" in cmd:
            return _FakeCompleted(0, "<html><head></head><body></body></html>", "")
        return _FakeCompleted(1, "", "unexpected args")

    monkeypatch.setattr("app.common.subprocess.run", _fake_run)

    assert get_browser_version(fake_bin) == "Google Chrome for Testing 134.0.6998.35"
    assert get_browser_version(str(fake_bin)) == "Google Chrome for Testing 134.0.6998.35"
    assert test_browser_headless(fake_bin)[0] is True
    assert test_browser_headless(str(fake_bin))[0] is True

    diag_path = diagnose_browser(fake_bin, studio_root=fake_studio)
    diag_str = diagnose_browser(str(fake_bin), studio_root=str(fake_studio))
    for diag in (diag_path, diag_str):
        assert diag["executable"] == str(fake_bin)
        assert diag["exists"] is True
        assert diag["is_executable"] is True
        assert diag["is_snap_stub"] is False
        assert diag["headless_launch_ok"] is True
        assert diag["remotion_version"] == "4.0.0"
        assert "134.0.6998.35" in diag["version"]

    # Verify ARS_BROWSER_EXECUTABLE gets populated with the resolved path when used
    monkeypatch.setenv("ARS_BROWSER_EXECUTABLE", find_browser_executable(studio_root=str(fake_studio)) or "")
    assert os.environ["ARS_BROWSER_EXECUTABLE"] == str(fake_bin)
    assert find_browser_executable(studio_root=str(fake_studio)) == str(fake_bin)


def test_installer_failure_handling(monkeypatch):
    def _fake_fail(*args, **kwargs):
        return subprocess.CompletedProcess(args=["node"], returncode=1, stdout="", stderr="network download failed")

    monkeypatch.setattr(subprocess, "run", _fake_fail)
    with pytest.raises(RuntimeError, match="ensureBrowser\\(\\) failed"):
        install_remotion_browser()


def test_notebook_empty_topic_and_no_retry_creates_no_job(tmp_path):
    nb_path = STUDIO_ROOT / "notebooks" / "AI_Animated_Reel_Studio_Colab.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    cell_sources = "\n".join("".join(c.get("source", [])) for c in nb["cells"])

    # Verify notebook removes chromium-browser Snap stub and uses fresh subprocess execution
    assert "chromium-browser\" not in verified_browser" in cell_sources
    assert "\"apt-get\", \"install\", \"-y\", \"-qq\",\n" in cell_sources or "install_remotion_browser.py" in cell_sources
    assert "run_animated_reel.py" in cell_sources

    drive_root = tmp_path / "AI-Animated-Reel-Studio-Cloud"
    work_root = tmp_path / "work"
    dirs = ensure_animated_drive_structure(drive_root)

    # Empty or whitespace-only topic must raise ValueError and create zero jobs
    with pytest.raises(ValueError):
        submit_job(drive_root, topic="   ")

    # Whitespace/punctuation INBOX file must be ignored
    (dirs["inbox"] / "blank_note.txt").write_text("#   \n", encoding="utf-8")
    assert discover_inbox_topic_files(drive_root, wait_sec=0.0) == []

    # Running queue with no new topic and retry_failed=False must not submit or process anything
    summary = process_drive_queue(drive_root, work_root, retry_failed=False, wait_sec=0.0)
    assert summary["processed_count"] == 0
    assert list(dirs["jobs"].glob("*.json")) == []


def test_retry_failed_drive_job_without_duplicate(tmp_path):
    drive_root = tmp_path / "AI-Animated-Reel-Studio-Cloud"
    dirs = ensure_animated_drive_structure(drive_root)
    job_id = "How_artificial_intelligence_20261207_153520_b962b8"

    sub = submit_job(drive_root, topic="How artificial intelligence works", style="CYBER_EXPLAINER")
    assert sub["created"] is True
    orig_file = Path(sub["job_file"])
    job_data = json.loads(orig_file.read_text(encoding="utf-8"))
    fp = job_data["fingerprint"]
    job_data["job_id"] = job_id
    job_data["status"] = "failed"
    job_data["error"] = "Command '/usr/bin/chromium-browser' requires the chromium snap to be installed."
    orig_file.unlink()

    failed_file = dirs["jobs"] / f"{job_id}.json"
    failed_file.write_text(json.dumps(job_data, indent=2), encoding="utf-8")
    reg_file = dirs["archive"] / "job_registry.json"
    reg_file.write_text(json.dumps({"fingerprints": {fp: {"job_id": job_id, "status": "failed"}}}), encoding="utf-8")

    # Submitting the same topic again must be blocked as duplicate
    dup = submit_job(drive_root, topic="How artificial intelligence works", style="CYBER_EXPLAINER")
    assert dup["created"] is False and dup["duplicate"] is True

    # Retrying failed job restores exact job_id to pending with error cleared
    requeued = retry_failed_jobs(drive_root, job_id=job_id)
    assert requeued == [job_id]
    updated = json.loads(failed_file.read_text(encoding="utf-8"))
    assert updated["status"] == "pending"
    assert updated["retry_count"] == 0
    assert updated["error"] is None


def test_python_and_node_root_version_probe_and_platform_settings(tmp_path, monkeypatch):
    import shutil

    from app.common import (
        get_browser_headless_args,
        get_browser_version,
        get_browser_version_args,
    )
    from app.renderer.remotion_renderer import get_remotion_chromium_launch_settings

    # Python helpers: Linux disables sandbox for root compatibility; Windows preserves existing behavior
    assert get_browser_version_args("Linux") == ["--no-sandbox", "--version"]
    assert get_browser_version_args("Windows") == ["--version"]

    linux_hl = get_browser_headless_args("Linux")
    assert "--no-sandbox" in linux_hl
    assert "--disable-setuid-sandbox" in linux_hl
    assert "--disable-dev-shm-usage" in linux_hl
    assert "--no-zygote" in linux_hl

    win_hl = get_browser_headless_args("Windows")
    assert "--disable-setuid-sandbox" not in win_hl
    assert "--no-zygote" not in win_hl
    assert win_hl == [
        "--headless",
        "--no-sandbox",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--dump-dom",
        "about:blank",
    ]

    linux_cfg = get_remotion_chromium_launch_settings("swiftshader", "Linux")
    assert linux_cfg["sandbox_disabled"] is True
    assert linux_cfg["chromiumOptions"] == {
        "gl": "swiftshader",
        "headless": True,
        "enableMultiProcessOnLinux": True,
    }
    assert "args" not in linux_cfg["chromiumOptions"]
    assert "--no-sandbox" in linux_cfg["remotion_builtin_linux_flags"]

    win_cfg = get_remotion_chromium_launch_settings("swiftshader", "Windows")
    assert win_cfg["sandbox_disabled"] is False
    assert win_cfg["chromiumOptions"] == {"gl": "swiftshader"}

    # Verify installed Remotion v4 open-browser implementation matches these exact API contracts
    open_browser_js = STUDIO_ROOT / "node_modules" / "@remotion" / "renderer" / "dist" / "open-browser.js"
    open_browser_dts = STUDIO_ROOT / "node_modules" / "@remotion" / "renderer" / "dist" / "open-browser.d.ts"
    if open_browser_js.exists() and open_browser_dts.exists():
        js_txt = open_browser_js.read_text(encoding="utf-8")
        dts_txt = open_browser_dts.read_text(encoding="utf-8")
        assert "'--no-sandbox'" in js_txt
        assert "'--disable-setuid-sandbox'" in js_txt
        assert "args?:" not in dts_txt and "args:" not in dts_txt

    # Verify get_browser_version passes --no-sandbox on Linux and fails cleanly with diagnostics on error
    fake_bin = tmp_path / "chrome-headless-shell"
    fake_bin.write_bytes(b"\x7fELF" + b"\x00" * 70000)

    seen_cmds: list[list[str]] = []

    class _FakeProc:
        def __init__(self, rc=0, stdout="", stderr=""):
            self.returncode = rc
            self.stdout = stdout
            self.stderr = stderr

    def _fake_linux_ok(cmd, **kwargs):
        seen_cmds.append(list(cmd))
        return _FakeProc(0, "Google Chrome for Testing 134.0.6998.35\n", "")

    real_subprocess_run = subprocess.run
    monkeypatch.setattr("app.common.platform.system", lambda: "Linux")
    monkeypatch.setattr("app.common.subprocess.run", _fake_linux_ok)
    assert get_browser_version(fake_bin) == "Google Chrome for Testing 134.0.6998.35"
    assert seen_cmds[-1] == [str(fake_bin), "--no-sandbox", "--version"]

    def _fake_linux_fail(cmd, **kwargs):
        return _FakeProc(1, "", "Running as root without --no-sandbox is not supported.")

    monkeypatch.setattr("app.common.subprocess.run", _fake_linux_fail)
    err_ver = get_browser_version(fake_bin)
    assert err_ver.startswith("version-check-error (rc=1):")
    assert "Running as root" in err_ver
    monkeypatch.undo()

    # Node render.mjs verification (importable without launching main())
    node_bin = shutil.which("node")
    assert node_bin, "Node.js must be installed to test render.mjs"
    render_mjs_url = (STUDIO_ROOT / "render.mjs").as_uri()
    fake_bin_json = json.dumps(str(fake_bin))
    node_script = f"""
import assert from "node:assert/strict";
import {{ assertUsableBrowser, buildChromiumOptions, getBrowserVersionArgs }} from {json.dumps(render_mjs_url)};

assert.deepEqual(getBrowserVersionArgs("linux"), ["--no-sandbox", "--version"]);
assert.deepEqual(getBrowserVersionArgs("win32"), ["--version"]);

assert.deepEqual(buildChromiumOptions("swiftshader", "linux"), {{
  gl: "swiftshader",
  headless: true,
  enableMultiProcessOnLinux: true,
}});
assert.deepEqual(buildChromiumOptions("swiftshader", "win32"), {{ gl: "swiftshader" }});

let capturedArgs = null;
const ver = assertUsableBrowser({fake_bin_json}, {{
  platform: "linux",
  execFileSyncFn: (_bin, args) => {{
    capturedArgs = args;
    if (!args.includes("--no-sandbox")) {{
      const err = new Error("Command failed");
      err.stderr = "Running as root without --no-sandbox is not supported.";
      throw err;
    }}
    return "Google Chrome for Testing 134.0.6998.35\\n";
  }},
}});
assert.deepEqual(capturedArgs, ["--no-sandbox", "--version"]);
assert.match(ver, /134\\.0\\.6998\\.35/);

assert.throws(
  () => assertUsableBrowser({fake_bin_json}, {{
    platform: "linux",
    execFileSyncFn: () => {{
      const err = new Error("Command failed");
      err.stderr = "Running as root without --no-sandbox is not supported.";
      throw err;
    }},
  }}),
  /Running as root without --no-sandbox is not supported/,
);

assert.equal(assertUsableBrowser({fake_bin_json}, {{ platform: "win32" }}), "windows-skip-version-probe");
console.log("NODE_RENDER_CHECKS_OK");
"""
    proc = real_subprocess_run([node_bin, "--input-type=module", "-e", node_script], capture_output=True, text=True, check=True)
    assert "NODE_RENDER_CHECKS_OK" in proc.stdout


def test_render_failure_returns_actionable_browser_diagnostics(tmp_path, monkeypatch):
    fake_bin = tmp_path / "chrome.exe"
    fake_bin.write_bytes(b"MZ" + b"\x00" * 70000)
    dummy_wav = tmp_path / "voice.wav"
    dummy_wav.write_bytes(b"RIFF")

    monkeypatch.setattr("app.renderer.remotion_renderer.shutil.which", lambda name: "node")
    monkeypatch.setattr(
        "app.renderer.remotion_renderer.diagnose_browser",
        lambda *_args, **_kwargs: {
            "executable": str(fake_bin),
            "exists": True,
            "is_executable": True,
            "is_snap_stub": False,
            "version": "134.0.6998.35",
            "headless_launch_ok": True,
            "headless_error": None,
            "launch_flags": ["--headless", "--no-sandbox"],
            "remotion_version": "4.0.242",
        },
    )

    class _FakePopen:
        def __init__(self, *args, **kwargs):
            import io
            self.stdout = io.StringIO("Simulated Remotion failure\nRunning as root without --no-sandbox\n")

        def wait(self, timeout=None):
            return 1

    monkeypatch.setattr("app.renderer.remotion_renderer.subprocess.Popen", _FakePopen)
    res = render_animated_reel(
        project_id="diag_failure_test",
        storyboard={
            "topic": "Test",
            "category": "Technology and AI",
            "style": "CYBER_EXPLAINER",
            "hook": "Hook",
            "ending_cta": "CTA",
            "estimated_duration_sec": 5,
            "scenes": [],
        },
        subtitles_info={"cues": []},
        mixed_wav=dummy_wav,
        browser_executable=str(fake_bin),
    )
    assert res["ok"] is False
    assert "Running as root" in res["error"]
    assert res["browser_diagnostics"]["executable"] == str(fake_bin)
    assert res["browser_diagnostics"]["headless_launch_ok"] is True
    assert "launch_settings" in res
