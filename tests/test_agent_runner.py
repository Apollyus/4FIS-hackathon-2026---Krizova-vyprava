"""Testy agentní smyčky (story2data/agent.py) s napodobeným modelem – žádné volání API."""
from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from story2data import agent
from story2data.api import main
from test_agent import GOOD_SQL, _answer, run_dir  # noqa: F401  (run_dir je fixture)

ANSWER = {**_answer(), "alternatives_rejected": []}


def _call(name, args=None, ident="t1"):
    return SimpleNamespace(type="tool_use", id=ident, name=name, input=args or {})


def _reply(*blocks, stop="tool_use"):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=200, cache_creation_input_tokens=0, cache_read_input_tokens=0)
    return SimpleNamespace(content=list(blocks), stop_reason=stop, usage=usage)


class FakeClient:
    """Vrací připravené odpovědi a pamatuje si, co smyčka poslala."""

    def __init__(self, *replies, gate: threading.Event | None = None):
        self.replies, self.requests, self.gate = list(replies), [], gate
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        if self.gate:
            self.gate.wait(5)
        self.requests.append(json.loads(json.dumps(kwargs, default=lambda o: vars(o))))
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def _happy():
    return FakeClient(
        _reply(_call("dataset_info"), _call("run_sql", {"query": GOOD_SQL}, "t2"), _call("run_sql", {"query": "DROP TABLE x"}, "t3")),
        _reply(_call("submit_answer", {"answer": ANSWER}, "t4")),
    )


def test_successful_run_writes_log_answer_and_usage(run_dir):
    client = _happy()
    status = agent.run_agent(run_dir, client)
    assert status["state"] == "done" and status["turns"] == 2 and status["error"] is None
    assert status["input_tokens"] == 2000 and status["cost_usd"] == pytest.approx((2000 * 4 + 400 * 20) / 1e6)
    assert json.loads((run_dir / "agent_answer.json").read_text(encoding="utf-8"))["primary_cause"]["entity"] == "SUP02"
    log = [json.loads(line) for line in (run_dir / "agent_log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [entry["tool"] for entry in log] == ["dataset_info", "run_sql", "run_sql", "submit_answer"]
    assert not (run_dir / agent.RUNNING_LOG).exists()
    # výsledky všech nástrojů jdou zpět v jedné zprávě a chyba je označená
    results = client.requests[1]["messages"][2]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2", "t3"]
    assert [r["is_error"] for r in results] == [False, False, True]


def test_model_never_sees_truth_or_paths(run_dir):
    client = _happy()
    agent.run_agent(run_dir, client)
    sent = json.dumps(client.requests, ensure_ascii=False)
    for forbidden in ("_truth", "ground_truth", str(run_dir).replace("\\", "\\\\"), "scenario.json", "decoy"):
        assert forbidden not in sent


def test_request_uses_supported_parameters(run_dir):
    client = _happy()
    agent.run_agent(run_dir, client)
    request = client.requests[0]
    assert request["model"] == "claude-opus-5-5" and request["fallbacks"] == "default"
    assert "tool_choice" not in request and "thinking" not in request     # vynucený nástroj by Opus 5.5 odmítl
    submit = next(tool for tool in request["tools"] if tool["name"] == "submit_answer")
    assert submit["strict"] is True and submit["input_schema"]["additionalProperties"] is False


@pytest.mark.parametrize("reply, message", [
    (_reply(stop="refusal"), "odmítl"),
    (_reply(stop="max_tokens"), "limitu délky"),
    (_reply(SimpleNamespace(type="text", text="hotovo"), stop="end_turn"), "aniž by odevzdal"),
    (_reply(_call("dataset_info")), "ani po"),
])
def test_failed_run_keeps_previous_recording(run_dir, monkeypatch, reply, message):
    monkeypatch.setattr(agent, "MAX_TURNS", 6)
    (run_dir / "agent_answer.json").write_text('{"old": true}', encoding="utf-8")
    (run_dir / "agent_log.jsonl").write_text('{"old": true}\n', encoding="utf-8")
    status = agent.run_agent(run_dir, FakeClient(reply))
    assert status["state"] == "error" and message in status["error"]
    assert json.loads((run_dir / "agent_answer.json").read_text(encoding="utf-8")) == {"old": True}
    assert (run_dir / "agent_log.jsonl").read_text(encoding="utf-8") == '{"old": true}\n'


def test_cost_limit_stops_the_run(run_dir, monkeypatch):
    monkeypatch.setattr(agent, "MAX_COST_USD", 0.01)
    status = agent.run_agent(run_dir, FakeClient(_reply(_call("dataset_info"))))
    assert status["state"] == "error" and "pojistku ceny" in status["error"] and status["turns"] < 4


def test_unexpected_crash_is_reported_not_left_running(run_dir):
    class Broken(FakeClient):
        def create(self, **kwargs):
            raise KeyError("boom")

    assert agent.run_agent(run_dir, Broken(_reply()))["state"] == "error"
    assert agent.read_status(run_dir)["state"] == "error"


def test_stale_running_status_is_reported_as_error(run_dir):
    (run_dir / agent.STATUS_FILE).write_text(json.dumps({"state": "running", "updated": "2020-01-01T00:00:00+00:00"}), encoding="utf-8")
    assert agent.read_status(run_dir)["state"] == "error"


def _wait_done(path):
    for _ in range(200):
        if agent.read_status(path)["state"] != "running":
            return
        time.sleep(0.05)
    raise AssertionError("agent nedoběhl")


def _api_run(tmp_path, monkeypatch, run_dir):
    monkeypatch.setattr("story2data.config.RUNS_DIR", tmp_path)
    (run_dir / "meta.json").write_text("{}", encoding="utf-8")
    monkeypatch.delenv("S2D_ALLOW_AGENT", raising=False)
    monkeypatch.setattr(agent, "check_available", lambda: None)


def test_api_is_refused_from_another_computer(tmp_path, monkeypatch, run_dir):
    _api_run(tmp_path, monkeypatch, run_dir)
    started = []
    monkeypatch.setattr(agent, "start", lambda directory: started.append(directory) or {"state": "running"})
    remote = TestClient(main.app, client=("172.18.0.1", 5000))
    assert remote.post("/api/runs/run/agent").status_code == 403 and not started
    monkeypatch.setenv("S2D_ALLOW_AGENT", "1")
    assert remote.post("/api/runs/run/agent").status_code == 202 and len(started) == 1


def test_api_runs_agent_in_background_and_blocks_second_one(tmp_path, monkeypatch, run_dir):
    _api_run(tmp_path, monkeypatch, run_dir)
    gate = threading.Event()
    fake = _happy()
    fake.gate = gate
    real_start = agent.start
    monkeypatch.setattr(agent, "start", lambda directory: real_start(directory, fake))
    local = TestClient(main.app, client=("127.0.0.1", 5000))
    (run_dir / "agent_answer.json").write_text(json.dumps(ANSWER), encoding="utf-8")

    assert local.post("/api/runs/run/agent").json()["state"] == "running"
    during = local.get("/api/runs/run/agent").json()
    assert during["status"]["state"] == "running" and during["answer"] is None and during["score"] is None
    assert local.post("/api/runs/run/agent").status_code == 409
    gate.set()
    _wait_done(run_dir)
    after = local.get("/api/runs/run/agent").json()
    assert after["status"]["state"] == "done" and after["answer"]["start_date"] == "2026-02-16"
    assert after["score"]["total"] > 0 and len(after["log"]) == 4


def test_api_reports_missing_key(tmp_path, monkeypatch, run_dir):
    _api_run(tmp_path, monkeypatch, run_dir)

    def unavailable(directory):
        raise agent.AgentError("Chybí ANTHROPIC_API_KEY v souboru .env.")

    monkeypatch.setattr(agent, "start", unavailable)
    response = TestClient(main.app, client=("127.0.0.1", 5000)).post("/api/runs/run/agent")
    assert response.status_code == 503 and "ANTHROPIC_API_KEY" in response.json()["detail"]
