import asyncio
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import pytest
from idea_vault_mcp import Vault
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError

TODAY = date.today().isoformat()
IDEA = """---
id: {slug}
created: 2020-01-01
last_changed: 2020-01-01
last_recalled: 2020-01-01
recall_count: 4
change_count: 2
tags: [{tag}]
---

# {title}

{body}
"""
SLEEP = """---
last_slept: null
sleeping: false
sleep_started_at: null
sleep_started_by: null
buffer_threshold_lines: 3
max_days_between_sleep: 3
---

# Sleep Log
"""


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "vault"
    (root / "ideas").mkdir(parents=True)
    (root / "INDEX.md").write_text("# Index\n\n- [Tea](ideas/tea.md)\n")
    (root / "buffer.md").write_text("# Buffer\n\n- 2020-01-01 10:00 — made tea\n")
    (root / "sleep.md").write_text(SLEEP)
    tea = IDEA.format(slug="tea", tag="drinks", title="Tea", body="Needs [[water]].")
    water = IDEA.format(slug="water", tag="basics", title="Water", body="Boils. Good for tea.")
    (root / "ideas/tea.md").write_text(tea)
    (root / "ideas/water.md").write_text(water)
    return root


@pytest.fixture
def vault(root):
    return Vault(root, "testbox")


def read(vault, slug):
    return vault.read_ideas([slug])["ideas"][0]


def test_requires_a_vault(tmp_path):
    with pytest.raises(ValueError, match="not an idea vault"):
        Vault(tmp_path)


def test_works_through_a_symlink_to_the_vault(tmp_path, root):
    (tmp_path / "link").symlink_to(root)
    assert read(Vault(tmp_path / "link"), "tea")


def test_search(vault):
    assert [i["slug"] for i in vault.search("TEA", 20)["ideas"]] == ["tea", "water"]
    assert [i["slug"] for i in vault.search("[[water]]", 20)["ideas"]] == ["tea"]
    assert vault.search("basics", 20)["ideas"][0]["slug"] == "water"
    assert vault.search("coffee", 20) == {"total": 0, "ideas": []}
    everything = vault.search("", 1)
    assert everything["total"] == 2 and len(everything["ideas"]) == 1


def test_read_updates_the_recall_counters(vault, root):
    result = vault.read_ideas(["tea", "nope", "tea"])
    assert result["missing"] == ["nope"]
    assert len(result["ideas"]) == 1
    text = (root / "ideas/tea.md").read_text()
    assert result["ideas"][0]["content"] == text
    assert "recall_count: 5\n" in text and f"last_recalled: {TODAY}\n" in text
    assert "change_count: 2\n" in text


def test_create(vault, root):
    vault.write_idea("milk", "---\ntags: [drinks]\n---\n\n# Milk\n", None)
    text = (root / "ideas/milk.md").read_text()
    for line in ("id: milk", f"created: {TODAY}", "recall_count: 0", "change_count: 1"):
        assert f"{line}\n" in text
    with pytest.raises(ToolError, match="changed since"):
        vault.write_idea("milk", "again", None)


def test_change_keeps_the_history_fields(vault, root):
    idea = read(vault, "tea")
    vault.write_idea("tea", "---\ncreated: 1999-01-01\nrecall_count: 0\ntags: [x]\n---\nNew\n", idea["hash"])
    text = (root / "ideas/tea.md").read_text()
    for line in ("created: 2020-01-01", "recall_count: 5", "change_count: 3", "tags: [x]", "New"):
        assert f"{line}\n" in text


def test_change_without_frontmatter_keeps_the_tags(vault, root):
    vault.write_idea("tea", "Only a body\n", read(vault, "tea")["hash"])
    text = (root / "ideas/tea.md").read_text()
    assert "tags: [drinks]\n" in text and text.endswith("---\nOnly a body\n")


def test_stale_write_is_rejected(vault, root):
    idea = read(vault, "tea")
    path = root / "ideas/tea.md"
    path.write_text(path.read_text() + "A local edit.\n")
    before = path.read_text()
    with pytest.raises(ToolError, match="changed since"):
        vault.write_idea("tea", "overwrite", idea["hash"])
    with pytest.raises(ToolError, match="changed since"):
        vault.delete_idea("tea", idea["hash"])
    assert path.read_text() == before


def test_a_recall_does_not_invalidate_a_pending_write(vault):
    idea = read(vault, "tea")
    read(vault, "tea")
    vault.write_idea("tea", idea["content"], idea["hash"])


def test_delete(vault, root):
    result = vault.delete_idea("water", read(vault, "water")["hash"])
    assert result == {"deleted": "water", "still_linked_from": ["tea"], "in_index": False}
    assert not (root / "ideas/water.md").exists()


@pytest.mark.parametrize("slug", ["../INDEX", "/etc/passwd", "a/b", "..", ".hidden", "", "a\n", "a\0"])
def test_paths_are_not_slugs(vault, slug):
    with pytest.raises(ToolError, match="Invalid slug"):
        vault.read_ideas([slug])
    with pytest.raises(ToolError, match="Invalid slug"):
        vault.write_idea(slug, "x", None)


def test_symlinks_are_not_followed(vault, root, tmp_path):
    (tmp_path / "secret.md").write_text("secret")
    (root / "ideas/leak.md").symlink_to(tmp_path / "secret.md")
    with pytest.raises(ToolError, match="symlink"):
        vault.read_ideas(["leak"])
    assert vault.search("secret", 20)["total"] == 0


def test_append_buffer(vault, root):
    vault.append_buffer("two\nlines")
    (root / "buffer.md").write_text((root / "buffer.md").read_text().rstrip("\n"))
    status = vault.append_buffer("another")["sleep"]
    lines = (root / "buffer.md").read_text().splitlines()
    assert lines[-2].endswith("— two lines (via testbox)")
    assert lines[-1].endswith("— another (via testbox)")
    assert status["should_propose_sleep"] and "4 lines" in status["reasons"][0]


def test_sleep_is_due_after_some_days(vault, root):
    assert not vault.sleep_status()["should_propose_sleep"]
    for days, due in ((3, False), (4, True)):
        slept = date.today() - timedelta(days=days)
        (root / "sleep.md").write_text(SLEEP.replace("last_slept: null", f"last_slept: {slept}"))
        assert vault.sleep_status()["should_propose_sleep"] is due


def test_sleep_cycle(vault, root):
    buffer = vault.begin_sleep("claude: x\n", False)["buffer"]
    assert "made tea" in buffer["content"]
    assert vault.sleep_status()["sleep_started_by"] == "claude x via testbox"
    with pytest.raises(ToolError, match="Already sleeping"):
        vault.begin_sleep("other", False)
    vault.begin_sleep("other", True)

    vault.append_buffer("late entry")
    with pytest.raises(ToolError, match="changed since"):
        vault.end_sleep("done", buffer["hash"])
    assert vault.sleep_status()["sleeping"]

    vault.end_sleep("merged\ntwo ideas", vault.read_buffer()["hash"])
    assert (root / "buffer.md").read_text() == "# Buffer\n\n"
    status = vault.sleep_status()
    assert not status["sleeping"] and status["last_slept"].startswith(TODAY)
    assert (root / "sleep.md").read_text().endswith(
        f"# Sleep Log\n- {TODAY} — merged two ideas (via testbox)\n"
    )
    with pytest.raises(ToolError, match="No sleep cycle"):
        vault.end_sleep("again", "x")


def test_abort_sleep_keeps_the_buffer(vault, root):
    before = (root / "buffer.md").read_text()
    vault.begin_sleep("claude", False)
    vault.abort_sleep()
    assert (root / "sleep.md").read_text() == SLEEP
    assert (root / "buffer.md").read_text() == before


@pytest.fixture
def port(root):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    script = Path(__file__).with_name("idea_vault_mcp.py")
    process = subprocess.Popen([sys.executable, script, "--vault", root, "--port", str(port)])
    try:
        for _ in range(100):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.1)
        yield port
    finally:
        process.terminate()
        process.wait()


def test_over_http(port):
    async def run():
        async with Client(f"http://127.0.0.1:{port}/mcp") as client:
            assert len((await client.list_tools()).tools) == 12
            appends = [client.call_tool("append_buffer", {"text": f"n{i}"}) for i in range(8)]
            assert not any(r.is_error for r in await asyncio.gather(*appends))
            buffer = await client.call_tool("read_buffer", {})
            assert all(f"— n{i} (" in buffer.structured_content["content"] for i in range(8))
            error = await client.call_tool("write_idea", {"slug": "tea", "content": "x"})
            assert error.is_error and "changed since" in error.content[0].text

    asyncio.run(run())


@pytest.mark.parametrize("header", [{"Host": "evil.example"}, {"Origin": "https://evil.example"}])
def test_websites_cannot_reach_it(port, header):
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/mcp", b"{}", headers | header, method="POST"
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request)
    assert error.value.code in (403, 421)
