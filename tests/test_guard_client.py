"""The client-folder guardrail (.claude/hooks/guard_client.py): G9."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "guard_client.py"


@pytest.fixture()
def client(tmp_path):
    folder = tmp_path / "Área de Trabalho" / "Clientes" / "acme"
    for sub in ("entrada", "privado", "requisitos", "avaliacao", "entrega"):
        (folder / sub).mkdir(parents=True)
    (folder / "autorizacao.md").write_text("---\n---\n", encoding="utf-8")
    return folder


def run(tool, **tool_input):
    res = subprocess.run([sys.executable, str(HOOK)],
                         input=json.dumps({"tool_name": tool, "tool_input": tool_input}).encode("utf-8"),
                         capture_output=True, env={**os.environ})
    return res.returncode, res.stderr.decode("utf-8")


@pytest.mark.parametrize("sub", ["entrada", "privado", "entrega"])
def test_sealed_folders_are_blocked_for_every_file_tool(client, sub):
    for tool, key in (("Read", "file_path"), ("Write", "file_path"), ("Grep", "path"), ("Glob", "path")):
        code, err = run(tool, **{key: str(client / sub / "x.docx")})
        assert code == 2 and "G9" in err, (tool, sub)


def test_windows_spelling_is_blocked(client):
    path = str(client / "Entrada" / "Contrato.docx").replace("/", "\\")
    assert run("Read", file_path=path)[0] == 2


def test_the_map_is_blocked_anywhere():
    assert run("Read", file_path="C:/anything/mapa.json")[0] == 2


@pytest.mark.parametrize("cmd", ["type C:\\x\\acme\\entrada\\doc.docx", "cat ../acme/privado/mapa.json",
                                 "Get-Content acme/entrega/relatorio.md"])
def test_shell_commands_that_name_them_are_blocked(cmd):
    assert run("Bash", command=cmd)[0] == 2


def test_the_pipeline_reads_the_gaps_in_avaliacao(client):
    assert run("Read", file_path=str(client / "requisitos" / "requirements.yaml"))[0] == 0
    assert run("Write", file_path=str(client / "avaliacao" / "reports" / "results.json"))[0] == 0
    assert run("Bash", command="python -m checks run requisitos/requirements.yaml avaliacao/snapshots/x")[0] == 0


def test_folders_with_those_names_outside_a_client_folder_are_not_blocked(tmp_path):
    (tmp_path / "entrada").mkdir()
    assert run("Read", file_path=str(tmp_path / "entrada" / "notes.md"))[0] == 0


def test_malformed_input_is_blocked():
    res = subprocess.run([sys.executable, str(HOOK)], input=b"not json", capture_output=True)
    assert res.returncode == 2


def test_hook_is_wired_for_file_and_shell_tools():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    entries = [e for e in settings["hooks"]["PreToolUse"]
               if any("guard_client.py" in a for h in e["hooks"] for a in h.get("args", []))]
    assert entries, "guard_client.py is not wired"
    for tool in ("Bash", "PowerShell", "Read", "Write", "Edit", "Grep", "Glob"):
        assert tool in entries[0]["matcher"]
    assert entries[0]["hooks"][0]["onFailure"] == "block"
