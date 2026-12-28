"""Runs an agent once per case, outside the repo, with only the case's MCP server."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from cfi.eval.common import REPO, case_paths, read_json, write_json
from cfi.labels import CAUSES
from cfi.mcp.server import DESCRIPTIONS

PROMPT = f"""You are investigating one EV charging station after a complaint. You have a week of data from a small
fleet, available only through the tools of the "cfi" server. Start with fleet_overview. Find out what, if anything,
is wrong with the station in question, then call submit_diagnosis exactly once and stop.

The cause must be one of these labels: {", ".join(CAUSES)}, insufficient_evidence.
no_fault means nothing is wrong. insufficient_evidence means you cannot tell.
Cite the message ids that support your answer."""

DEFAULT_COMMAND = [
    "claude", "-p",
    "--mcp-config", "{mcp_config}", "--strict-mcp-config",
    "--tools", "",
    "--allowedTools", ",".join(f"mcp__cfi__{name}" for name in DESCRIPTIONS),
    "--permission-mode", "dontAsk",
    "--setting-sources", "",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--max-turns", "{max_turns}",
    "--output-format", "stream-json", "--verbose",
]

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


# Names, matched without case (Windows folds them; proxy names come in both cases).
ALLOWED_ENV = frozenset(name.upper() for name in (
    # operating system
    "PATH", "HOME", "USER", "LOGNAME", "SHELL", "TERM", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "TZ",
    "TMPDIR", "TMP", "TEMP", "LD_LIBRARY_PATH",
    # Windows
    "SystemRoot", "SystemDrive", "windir", "ComSpec", "PATHEXT", "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
    "APPDATA", "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "CLAUDE_CODE_GIT_BASH_PATH",
    # Python
    "PYTHONUTF8", "PYTHONIOENCODING",
    # proxies and certificates
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
    # claude sign-in
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CONFIG_DIR",
))

def agent_env() -> dict[str, str]:
    """Only the variables in ALLOWED_ENV reach the agent, so nothing about the calling session leaks into it."""
    env = {name: value for name, value in os.environ.items() if name.upper() in ALLOWED_ENV}
    env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] = "1"
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    env["ENABLE_TOOL_SEARCH"] = "false"
    return env


def parse_transcript(text: str) -> dict[str, Any]:
    """Tool calls and token use from stream-json output. Lines that are not JSON are skipped."""
    calls: dict[str, str] = {}
    by_message: dict[str, dict[str, int]] = {}
    final: dict[str, Any] | None = None
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "result":
            final = event
        elif event.get("type") == "assistant":
            message = event.get("message") or {}
            if message.get("usage"):
                by_message[message.get("id", str(len(by_message)))] = message["usage"]
            for block in message.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    calls[block.get("id", str(len(calls)))] = block.get("name", "?")
    usages = [final["usage"]] if final and final.get("usage") else list(by_message.values())
    return {
        "tool_calls": len(calls),
        "tool_calls_by_name": dict(Counter(calls.values())),
        "tokens": {key: sum(u.get(key) or 0 for u in usages) for key in USAGE_KEYS},
        "cost_usd": final.get("total_cost_usd") if final else None,
        "turns": final.get("num_turns") if final else None,
        "end_reason": final.get("subtype") if final else None,
    }


def stop_tree(process: subprocess.Popen) -> None:
    """Stops the process this run started, with its children."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def run_case(db: Path, out: Path, command: list[str], timeout: float, max_turns: int, model: str | None,
             keep_config: bool = False, prompt: str = PROMPT, labels: tuple[str, ...] = CAUSES) -> dict[str, Any]:
    if out.exists():
        shutil.rmtree(out)  # left over from an interrupted or retried run
    out.mkdir(parents=True)
    tmp = Path(tempfile.mkdtemp(prefix="cfi-")).resolve()
    try:
        if tmp.is_relative_to(REPO):
            raise SystemExit("the temporary directory is inside the repo; set TMP elsewhere")
        case, diagnosis, config, work = tmp / "case.db", tmp / "diagnosis.json", tmp / "mcp.json", tmp / "work"
        shutil.copyfile(db, case)
        work.mkdir()
        env = agent_env()
        if not keep_config:
            # The account file in the user's config folder puts their email address into the agent's context.
            env["CLAUDE_CONFIG_DIR"] = str(tmp / "config")
            (tmp / "config").mkdir()
        config.write_text(json.dumps({"mcpServers": {"cfi": {
            "command": sys.executable,
            "args": ["-m", "cfi.mcp", "--db", str(case), "--out", str(diagnosis),
                     "--labels", ",".join(labels)],
            "env": {"PYTHONPATH": str(REPO)},
        }}}), encoding="utf-8")
        values = {"{mcp_config}": str(config), "{max_turns}": str(max_turns)}
        argv = [values.get(part, part) for part in command]
        if model:
            argv += ["--model", model]
        argv[0] = shutil.which(argv[0]) or argv[0]

        transcript, stderr = out / "transcript.jsonl", out / "stderr.txt"
        started = time.monotonic()
        status, code = None, None
        with transcript.open("wb") as stdout_file, stderr.open("wb") as stderr_file:
            try:
                process = subprocess.Popen(argv, cwd=work, env=env, stdin=subprocess.PIPE,
                                           stdout=stdout_file, stderr=stderr_file,
                                           start_new_session=os.name != "nt")
            except OSError as exc:
                status = "error"
                stderr_file.write(str(exc).encode())
            else:
                try:
                    process.communicate(prompt.encode(), timeout=timeout)
                    code = process.returncode
                except subprocess.TimeoutExpired:
                    stop_tree(process)
                    status = "timeout"
                except BaseException:
                    stop_tree(process)
                    raise
        wall = time.monotonic() - started
        stats = parse_transcript(transcript.read_text(encoding="utf-8", errors="replace"))
        submitted = read_json(diagnosis)
        if submitted is not None:
            write_json(out / "diagnosis.json", submitted)
            status = "ok"  # a diagnosis made before a timeout or turn limit still counts
        elif status is None:
            ran_out = stats["end_reason"] == "error_max_turns"
            status = "no_diagnosis" if code == 0 or ran_out else "error"
        result = {"case_id": db.stem, "status": status, "returncode": code, "wall_s": round(wall, 2), **stats}
        write_json(out / "result.json", result)
        return result
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_split(cases_dir: Path, run_dir: Path, command: list[str] = DEFAULT_COMMAND, jobs: int = 1,
              limit: int | None = None, timeout: float = 900, max_turns: int = 40, model: str | None = None,
              retry_errors: bool = False, keep_config: bool = False, prompt: str = PROMPT,
              labels: tuple[str, ...] = CAUSES) -> list[dict[str, Any]]:
    """Runs the cases without a saved result. `limit` counts cases of the split, finished ones included."""
    todo = []
    for db in case_paths(cases_dir, limit):
        previous = read_json(run_dir / db.stem / "result.json")
        if previous is None or (retry_errors and previous.get("status") == "error"):
            todo.append(db)

    def one(db: Path) -> dict[str, Any]:
        try:
            result = run_case(db, run_dir / db.stem, command, timeout, max_turns, model, keep_config,
                              prompt, labels)
        except Exception as exc:  # one broken case must not stop the others
            result = {"case_id": db.stem, "status": "error", "detail": f"{type(exc).__name__}: {exc}"}
            (run_dir / db.stem).mkdir(parents=True, exist_ok=True)
            write_json(run_dir / db.stem / "result.json", result)
        print(f"{db.stem} {result['status']}", flush=True)
        return result

    with ThreadPoolExecutor(max_workers=max(jobs, 1)) as pool:
        return list(pool.map(one, todo))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="cfi.eval.run_agent")
    parser.add_argument("--split", required=True, choices=("dev", "test"))
    parser.add_argument("--name", required=True)
    parser.add_argument("--cases-dir", type=Path)
    parser.add_argument("--runs-dir", type=Path, default=REPO / "runs")
    parser.add_argument("--command", type=json.loads, default=DEFAULT_COMMAND,
                        help='JSON list; "{mcp_config}" and "{max_turns}" are replaced; the task is sent on stdin')
    parser.add_argument("--model")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--max-turns", type=int, default=40)
    parser.add_argument("--retry-errors", action="store_true")
    parser.add_argument("--keep-config", action="store_true",
                        help="use your own claude config folder, if your sign-in is stored there")
    args = parser.parse_args(argv)
    run_split(args.cases_dir or REPO / "data" / "cases" / args.split, args.runs_dir / args.name, args.command,
              args.jobs, args.limit, args.timeout, args.max_turns, args.model, args.retry_errors,
              args.keep_config)


if __name__ == "__main__":
    main()
