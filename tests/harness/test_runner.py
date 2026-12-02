import json
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import psutil
import pytest

from observability_mcp_bench.config import Variant
from observability_mcp_bench.harness import AuthenticationUnavailable, claude_code, run_session
from observability_mcp_bench.harness.normalizer import SessionContext
from observability_mcp_bench.harness.runner import execute_owned, session_prompt


def running(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def test_wall_stop_preserves_sigint_result_and_cleans_detached_children(tmp_path: Path) -> None:
    script = tmp_path / "interrupt.py"
    script.write_text("""
import json,signal,subprocess,sys,time
child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"],start_new_session=True)
print(json.dumps({"child_pid":child.pid}),flush=True)
def interrupt(signum,frame):
 print(json.dumps({"type":"result","subtype":"interrupted"}),flush=True)
 sys.exit(0)
signal.signal(signal.SIGINT,interrupt)
while True: time.sleep(.05)
""")
    result = execute_owned(
        (sys.executable, str(script)),
        cwd=tmp_path,
        environment={"PATH": "/usr/bin:/bin"},
        wall_clock_seconds=0.3,
        interrupt_grace_seconds=1,
        terminate_grace_seconds=0.1,
    )
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    assert lines[-1] == {"type": "result", "subtype": "interrupted"}
    assert result.stop_reason == "wall_clock" and result.signals[0] == "SIGINT"
    assert not running(lines[0]["child_pid"])


def test_wall_stop_escalates_only_after_interrupt_and_terminate_grace(tmp_path: Path) -> None:
    script = tmp_path / "stubborn.py"
    script.write_text("""
import os,signal,time
signal.signal(signal.SIGINT,signal.SIG_IGN)
signal.signal(signal.SIGTERM,signal.SIG_IGN)
print(os.getpid(),flush=True)
while True: time.sleep(.05)
""")
    result = execute_owned(
        (sys.executable, str(script)),
        cwd=tmp_path,
        environment={"PATH": "/usr/bin:/bin"},
        wall_clock_seconds=0.2,
        interrupt_grace_seconds=0.1,
        terminate_grace_seconds=0.1,
    )
    assert result.signals == ("SIGINT", "SIGTERM", "SIGKILL")
    assert result.returncode == -signal.SIGKILL
    assert not running(int(result.stdout))


def test_normal_exit_also_cleans_a_child_that_inherited_the_session_group(tmp_path: Path) -> None:
    script = tmp_path / "leaky.py"
    script.write_text("""
import subprocess,sys
child=subprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"])
print(child.pid,flush=True)
""")
    result = execute_owned(
        (sys.executable, str(script)),
        cwd=tmp_path,
        environment={"PATH": "/usr/bin:/bin"},
        terminate_grace_seconds=0.1,
    )
    assert result.returncode == 0
    assert result.stop_reason is None
    assert not running(int(result.stdout))


def test_prompt_omits_private_reference_sql(context: SessionContext) -> None:
    context.question.reference_queries["secret-path"] = "SELECT private_answer_key"
    prompt = session_prompt(context.question, context.started_at)
    assert "private_answer_key" not in prompt
    assert context.question.text in prompt and "Nobody can answer follow-up questions" in prompt
    assert "2026-10-27T00:00:00Z" in prompt


@pytest.mark.skipif(
    not claude_code.pinned_binary().is_file(),
    reason="pinned Claude Code not installed; run observability-mcp-bench install-claude-code",
)
def test_missing_bare_auth_makes_no_model_call_and_removes_session_files(
    variant: Variant,
    context: SessionContext,
) -> None:
    root = Path(__file__).parents[2]
    with tempfile.TemporaryDirectory(prefix=".harness-test-", dir=root) as directory:
        work = Path(directory)
        with pytest.raises(AuthenticationUnavailable, match="ANTHROPIC_API_KEY"):
            run_session(
                variant, context.question, run_id="no-auth", work_root=work, source_environment={}
            )
        assert list(work.iterdir()) == []
    assert not Path(directory).exists()
    assert os.name == "posix"


@pytest.mark.parametrize("via_symlink", [False, True])
def test_session_runner_relocates_repository_workspaces_and_isolates_the_child(
    variant: Variant,
    context: SessionContext,
    tmp_path: Path,
    via_symlink: bool,
) -> None:
    from observability_mcp_bench.harness.command import REQUIRED_FLAGS

    stream = (Path(__file__).parents[1] / "fixtures/harness/synthetic-stream.jsonl").read_text()
    repository = tmp_path / "repository"
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    work = repository / "sessions"
    if via_symlink:
        alias = tmp_path / "linked-repository"
        alias.symlink_to(repository, target_is_directory=True)
        work = alias / "sessions"
    caller_home = tmp_path / "caller-home"
    caller_home.mkdir()
    (caller_home / "private-answer-key").write_text("PRIVATE_HOME_CANARY")
    binary = tmp_path / "fake-claude"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json,os,sys,subprocess\n"
        "from pathlib import Path\n"
        f"if '--version' in sys.argv:\n print('{claude_code.VERSION} (Claude Code)')\n"
        f"elif '--help' in sys.argv:\n print({' '.join(REQUIRED_FLAGS)!r}"
        "+' dontAsk stream-json ')\n"
        "else:\n"
        " prompt=sys.stdin.read()\n"
        " assert 'private_answer_key' not in prompt\n"
        " assert 'ANTHROPIC_BASE_URL' not in os.environ\n"
        " assert 'ENABLE_TOOL_SEARCH' not in os.environ\n"
        " assert '--strict-mcp-config' in sys.argv\n"
        " assert sys.argv[sys.argv.index('--permission-mode')+1]=='dontAsk'\n"
        f" assert not Path.cwd().is_relative_to(Path({str(repository)!r}))\n"
        " assert Path.home()==Path.cwd().parent/'home'\n"
        " assert not (Path.home()/'private-answer-key').exists()\n"
        " assert 'GIT_DIR' not in os.environ\n"
        " assert os.environ['CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS']=='1'\n"
        " discovered=subprocess.run(['git','rev-parse','--show-toplevel'],capture_output=True)\n"
        " assert discovered.returncode and not discovered.stdout\n"
        " print(os.environ['ANTHROPIC_API_KEY'],file=sys.stderr)\n"
        f" for line in {stream!r}.splitlines():\n"
        "  event=json.loads(line)\n"
        "  if event.get('subtype')=='init': event['cwd']=os.getcwd()\n"
        "  print(json.dumps(event))\n"
    )
    binary.chmod(0o700)
    variant.client.binary_path = binary
    result = run_session(
        variant,
        context.question,
        run_id="fake-run",
        work_root=work,
        source_environment={
            "ANTHROPIC_API_KEY": "synthetic-runner-secret",
            "ANTHROPIC_BASE_URL": "http://proxy.invalid",
            "ENABLE_TOOL_SEARCH": "false",
            "HOME": str(caller_home),
            "GIT_DIR": str(repository / ".git"),
            "GIT_CEILING_DIRECTORIES": "/",
            "CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS": "0",
        },
    )
    assert result.record.final_answer == "café had 42 requests."
    assert result.record.cost_usd == 0.012
    assert result.record.stderr == "[REDACTED]\n"
    assert result.record.command_line[0] == str(binary)
    assert result.record.stop_reason == "completed"
    assert not work.exists()
    cwd = result.record.init_event["cwd"]
    assert isinstance(cwd, str)
    workspace = Path(cwd)
    assert not workspace.parent.exists()


def test_an_oversized_result_is_kept_though_the_client_deletes_its_file_on_exit(
    variant: Variant, context: SessionContext, tmp_path: Path
) -> None:
    # Claude Code 2.1.323 and later remove a session's saved tool results when it ends. The
    # stand-in client saves one, names it in the tool result as the real one does, works on for
    # a moment and deletes it before exiting.
    from observability_mcp_bench.harness.command import REQUIRED_FLAGS

    events = [
        json.loads(line)
        for line in (Path(__file__).parents[1] / "fixtures/harness/synthetic-stream.jsonl")
        .read_text()
        .splitlines()
    ]
    full = "large-result-line\n" * 4000
    binary = tmp_path / "fake-claude"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import json,os,sys,time\n"
        "from pathlib import Path\n"
        f"if '--version' in sys.argv:\n print('{claude_code.VERSION} (Claude Code)')\n"
        f"elif '--help' in sys.argv:\n print({' '.join(REQUIRED_FLAGS)!r}"
        "+' dontAsk stream-json ')\n"
        "else:\n"
        " sys.stdin.read()\n"
        " session=sys.argv[sys.argv.index('--session-id')+1]\n"
        " saved=Path(os.environ['CLAUDE_CONFIG_DIR'])/'projects'/'workspace'/session"
        "/'tool-results'/'mcp-probe-query-1.txt'\n"
        " saved.parent.mkdir(parents=True)\n"
        f" saved.write_text({full!r})\n"
        f" for event in {events!r}:\n"
        "  if event.get('subtype')=='init': event['cwd']=os.getcwd()\n"
        "  for block in event.get('message',{}).get('content',[]):\n"
        "   if isinstance(block,dict) and block.get('tool_use_id')=='call_3':\n"
        "    block['content']=f'Error: result (72,000 characters) exceeds maximum allowed"
        " tokens. Output has been saved to {saved}.'\n"
        "  print(json.dumps(event),flush=True)\n"
        " time.sleep(0.7)\n"
        " saved.unlink()\n"
    )
    binary.chmod(0o700)
    variant.client.binary_path = binary
    result = run_session(
        variant,
        context.question,
        run_id="oversized-result",
        source_environment={"ANTHROPIC_API_KEY": "synthetic-runner-secret"},
    )
    call = next(c for c in result.record.tool_calls if c.id == "call_3")
    assert call.raw_result_text == full
    assert call.result_size_bytes == len(full.encode())
    assert list(result.result_files.values()) == [full]


def test_session_runner_fails_before_launch_when_the_fallback_is_also_inside_git(
    variant: Variant, context: SessionContext, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository = tmp_path / "repository"
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    monkeypatch.setattr(tempfile, "tempdir", str(repository))
    work = repository / "sessions"
    with pytest.raises(ValueError, match="outside Git repositories"):
        run_session(
            variant, context.question, run_id="unsafe-root", work_root=work, source_environment={}
        )
    assert not work.exists()


def test_a_hook_that_refuses_at_launch_starts_no_client(
    variant: Variant, context: SessionContext, tmp_path: Path
) -> None:
    """`before_launch` gets the prompt's moment once the session is set up and the client checked;
    if it refuses, the client is never started."""
    from datetime import UTC, datetime

    from observability_mcp_bench.harness.command import REQUIRED_FLAGS

    started = tmp_path / "client-started"
    binary = tmp_path / "fake-claude"
    binary.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        f"if '--version' in sys.argv:\n print('{claude_code.VERSION} (Claude Code)')\n"
        f"elif '--help' in sys.argv:\n print({' '.join(REQUIRED_FLAGS)!r}"
        "+' dontAsk stream-json ')\n"
        f"else:\n open({str(started)!r}, 'w').write(sys.stdin.read())\n"
    )
    binary.chmod(0o700)
    variant.client.binary_path = binary
    seen: list[datetime] = []

    def refuse(moment: datetime) -> None:
        seen.append(moment)
        raise ValueError("not asked: late")

    before = datetime.now(UTC)
    with pytest.raises(ValueError, match="not asked: late"):
        run_session(
            variant,
            context.question,
            run_id="late",
            source_environment={"ANTHROPIC_API_KEY": "synthetic"},
            before_launch=refuse,
        )
    assert not started.exists()
    assert len(seen) == 1 and before <= seen[0] <= datetime.now(UTC)
