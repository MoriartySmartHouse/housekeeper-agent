import itertools
import json
import signal
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import agent
import checks

NOW = datetime(2026, 10, 8, 18, 0, tzinfo=UTC)


def test_one_broken_check_does_not_kill_the_card(monkeypatch):
    """HIGH-2: a check that raises becomes UNKNOWN; the rest of the card still goes out."""
    def boom(*a, **k):
        raise TypeError("surprise")
    monkeypatch.setattr(checks, "check_batteries", boom)
    out = agent.run_checks({"errors": {}, "states": []}, {"watch": []}, NOW)
    by_id = {c["id"]: c["status"] for c in out}
    assert by_id["devices.battery"] == "UNKNOWN" and len(out) == 18   # + alarms, maintenance, selfheal


def test_bad_watch_entries_become_unknown_not_crash():
    rules = agent.parse_watch(['["sensor.x"]', "not json", '{"entity": "sensor.ok", "bad": ["Fault"]}'])
    out = agent.run_checks({"errors": {}, "states": []}, {"watch": rules}, NOW)
    ids = [c["id"] for c in out if c["id"].startswith("watch")]
    assert ids.count("watch.invalid") == 2 and "watch.sensor.ok" in ids


def test_central_empty_household_list_is_respected():
    """MEDIUM-6: [] from central means 'all silenced/fine', not 'no answer'."""
    local = [{"household": "battery low", "status": "WARN", "audience": "household"},
             {"household": "8 thing(s) in maintenance", "status": "WARN", "audience": "operator"}]
    assert agent.household_list({"household": []}, local) == []
    assert agent.household_list(None, local) == ["battery low"]      # B-0095: operator wording stays out


def test_central_url_rules():
    assert agent.central_url_allowed("https://hk.example.ca")
    assert agent.central_url_allowed("http://192.168.0.57:8080")
    assert agent.central_url_allowed("http://100.100.1.2:8080")
    assert not agent.central_url_allowed("http://hk.example.ca")
    assert not agent.central_url_allowed("ftp://192.168.0.57")


def test_load_options_rejects_short_key_and_public_http(tmp_path):
    import pytest
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"site_id": "x", "site_key": "short", "central_url": "https://a.ca"}))
    with pytest.raises(SystemExit):
        agent.load_options(p)
    p.write_text(json.dumps({"site_id": "x", "site_key": "k" * 40, "central_url": "http://a.ca"}))
    with pytest.raises(SystemExit):
        agent.load_options(p)


def test_watch_entities_form_fields():
    rules = agent.parse_watch_entities([{"entity": "sensor.alarm_status", "bad_states": "Fault, Offline",
                                         "for_minutes": 30}, {"bad_states": "x"}])
    assert rules[0] == {"entity": "sensor.alarm_status", "bad": ["Fault", "Offline"], "for_min": 30}
    assert "invalid" in rules[1]


def test_memory_round_trip_and_corrupt_file(tmp_path):
    p = tmp_path / "m.json"
    agent.save_memory({"silent_since": {"d1": "2026-10-01T00:00:00+00:00"}}, p)
    assert agent.load_memory(p)["silent_since"]["d1"].startswith("2026-10-01")
    p.write_text("{not json")
    assert agent.load_memory(p) == {}


def test_version_matches_config():
    cfg = (Path(__file__).resolve().parents[1] / "config.yaml").read_text(encoding="utf-8")
    assert f'version: "{agent.VERSION}"' in cfg


def test_sigterm_stops_cleanly(monkeypatch):
    """As PID 1 the agent must handle SIGTERM itself, or Supervisor SIGKILLs it after 10 s (exit 137)."""
    handlers = {}
    monkeypatch.setattr(agent.signal, "signal", lambda sig, fn: handlers.__setitem__(sig, fn))
    monkeypatch.setattr(agent, "load_options", lambda: {"site_id": "test", "interval_minutes": 60})
    monkeypatch.setattr(agent, "cycle", lambda opts, token: (None, None, None))
    monkeypatch.setenv("SUPERVISOR_TOKEN", "t")
    monkeypatch.setattr(agent.time, "sleep", lambda s: handlers[signal.SIGTERM](signal.SIGTERM, None))
    with pytest.raises(SystemExit) as exc:
        agent.main()
    assert exc.value.code == 0


# ---- Watson's sensor comes back after an HA restart (states set over the API are not kept by HA)

LAST = {"state": "all_good", "attributes": {"friendly_name": "Watson", "messages": [], "summary": "Watson: all good"}}


def _fake_ha(monkeypatch, get):
    """Stand-in for agent.http: GETs answer via `get()`, writes are recorded."""
    posts = []

    def http(method, url, token=None, body=None, timeout=30):
        if method == "GET":
            return get()
        posts.append((method, url, body))
    monkeypatch.setattr(agent, "http", http)
    return posts


def _http_error(code):
    return agent.urllib.error.HTTPError("http://supervisor", code, "x", {}, None)


def test_status_missing_after_restart_is_reposted_once_unchanged(monkeypatch):
    def get():
        raise _http_error(404)
    posts = _fake_ha(monkeypatch, get)
    assert agent.repost_status("t", LAST) is True
    assert posts == [("POST", f"{agent.SUPERVISOR}/core/api/states/{agent.STATUS_ENTITY}", LAST)]


def test_status_unknown_is_reposted(monkeypatch):
    posts = _fake_ha(monkeypatch, lambda: {"entity_id": agent.STATUS_ENTITY, "state": "unknown"})
    assert agent.repost_status("t", LAST) is True and len(posts) == 1


def test_status_present_is_left_alone(monkeypatch):
    posts = _fake_ha(monkeypatch, lambda: {"entity_id": agent.STATUS_ENTITY, "state": "attention"})
    assert agent.repost_status("t", LAST) is False and posts == []


def test_ha_down_no_post_no_exception(monkeypatch):
    for err in (_http_error(502), ConnectionRefusedError("down"), TimeoutError("slow")):
        def get(err=err):
            raise err
        posts = _fake_ha(monkeypatch, get)
        assert agent.repost_status("t", LAST) is False and posts == []


def test_no_status_yet_does_nothing(monkeypatch):
    def get():
        raise AssertionError("must not even look before the first run has written a status")
    posts = _fake_ha(monkeypatch, get)
    assert agent.repost_status("t", None) is False and posts == []


def test_repost_write_failure_does_not_raise(monkeypatch):
    def http(method, url, token=None, body=None, timeout=30):
        if method == "GET":
            raise _http_error(404)
        raise ConnectionResetError("HA went away again")
    monkeypatch.setattr(agent, "http", http)
    assert agent.repost_status("t", LAST) is False


def test_wait_glances_between_runs_then_returns(monkeypatch):
    """A 60-min interval: the sensor is looked at every few minutes until the next run is due."""
    clock = [0.0]
    monkeypatch.setattr(agent.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(agent.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    seen = []
    monkeypatch.setattr(agent, "repost_status", lambda token, body: seen.append(body))
    agent.wait_for_next_run("t", LAST, 0.0, 3600)
    assert clock[0] == 3600 and len(seen) == 3600 // agent.STATUS_WATCH_S - 1 and seen[0] is LAST


def test_cycle_keeps_the_status_it_wrote(monkeypatch):
    monkeypatch.setattr(agent, "gather", lambda token: ({"errors": {}, "states": None}, "2026.10.0"))
    monkeypatch.setattr(agent, "load_memory", lambda: {})
    posts = _fake_ha(monkeypatch, lambda: None)
    _, _, status = agent.cycle({"site_id": "x", "central_url": "https://c.example", "site_key": "k",
                                "watch": []}, "t")
    assert status["attributes"]["friendly_name"] == "Watson"
    assert posts[-1] == ("POST", f"{agent.SUPERVISOR}/core/api/states/{agent.STATUS_ENTITY}", status)


def test_house_facts_is_opt_in():
    from datetime import UTC, datetime
    now = datetime(2026, 10, 11, tzinfo=UTC)
    assert "house.facts" not in {c["id"] for c in agent.run_checks({"states": [], "errors": {}}, {}, now)}
    opts = {"facts_entity": "sensor.house_facts"}
    assert "house.facts" in {c["id"] for c in agent.run_checks({"states": [], "errors": {}}, opts, now)}


def test_maintenance_label_hides_a_device_from_the_device_checks():
    reg = [{"entity_id": "sensor.garage_battery", "device_id": "g", "platform": "mqtt", "labels": []},
           {"entity_id": "sensor.ok_battery", "device_id": "o", "platform": "mqtt", "labels": []}]
    devs = [{"id": "g", "name": "Garage Weather", "labels": ["maintenance"]}, {"id": "o", "name": "Ok", "labels": []}]
    bat = {"device_class": "battery", "unit_of_measurement": "%"}
    states = [{"entity_id": "sensor.garage_battery", "state": "0", "last_reported": NOW.isoformat(),
               "attributes": {**bat, "friendly_name": "Garage Weather Battery"}},
              {"entity_id": "sensor.ok_battery", "state": "90", "last_reported": NOW.isoformat(),
               "attributes": {**bat, "friendly_name": "Ok Battery"}}]
    out = {c["id"]: c for c in agent.run_checks({"errors": {}, "states": states, "entity_registry": reg,
                                                 "device_registry": devs}, {"watch": []}, NOW)}
    assert out["devices.battery"]["status"] == "PASS"
    assert "Garage Weather" in out["devices.maintenance"]["reason"]


def test_idle_outlets_reach_the_status_sensor_but_not_central():
    reg = [{"entity_id": "switch.plug", "device_id": "p", "unique_id": "U1", "platform": "tplink", "labels": []},
           {"entity_id": "sensor.plug_power", "device_id": "p", "unique_id": "U1_current_power_w", "labels": []},
           {"entity_id": "switch.kept", "device_id": "k", "unique_id": "U2", "platform": "tplink",
            "labels": ["keep_on"]},
           {"entity_id": "sensor.kept_power", "device_id": "k", "unique_id": "U2_current_power_w", "labels": []}]
    old = (NOW - timedelta(hours=8)).isoformat()
    pw = {"device_class": "power", "unit_of_measurement": "W"}
    states = [{"entity_id": "switch.plug", "state": "on", "last_changed": old, "attributes": {"friendly_name": "Plug"}},
              {"entity_id": "sensor.plug_power", "state": "0.0", "last_changed": old, "attributes": pw},
              {"entity_id": "switch.kept", "state": "on", "last_changed": old, "attributes": {"friendly_name": "Kept"}},
              {"entity_id": "sensor.kept_power", "state": "0.0", "last_changed": old, "attributes": pw}]
    data = {"errors": {}, "states": states, "entity_registry": reg, "device_registry": [{"id": "p"}, {"id": "k"}]}
    out = {c["id"]: c for c in agent.run_checks(data, {"watch": []}, NOW)}
    assert data["idle_outlets"] == {"switch.plug": {"meter": "sensor.plug_power", "hours": 8.0}}
    assert "switch.plug" not in json.dumps(out["devices.zero_power"])          # names only go to central
    body = agent.house_status(None, list(out.values()), "Watson", data["idle_outlets"])
    assert body["attributes"]["idle_outlets"] == [{"switch": "switch.plug", "meter": "sensor.plug_power", "hours": 8.0}]


def test_rarely_used_label_keeps_an_automation_off_the_stopped_list():
    gaps = [NOW - timedelta(days=16) + timedelta(days=i) for i in range(6)]       # daily, on 6 days (HK-12)
    mem = {"triggers": {"automation.cube": [t.isoformat() for t in gaps]}}
    st = [{"entity_id": "automation.cube", "state": "on",
           "attributes": {"friendly_name": "Cube", "last_triggered": gaps[-1].isoformat()}}]
    reg = [{"entity_id": "automation.cube", "labels": []}]
    data = {"errors": {}, "states": st, "entity_registry": reg, "device_registry": []}
    out = {c["id"]: c for c in agent.run_checks(data, {"watch": []}, NOW, mem)}
    assert out["automations.stopped"]["status"] == "WARN"
    reg[0]["labels"] = ["rarely_used"]
    out = {c["id"]: c for c in agent.run_checks(data, {"watch": []}, NOW, mem)}
    assert out["automations.stopped"]["status"] == "PASS"


def _chk(cid, status, household=None, **ev):
    return checks.result(cid, status, f"{cid} reason", household, "household" if household else "operator", ev)


def test_sensor_lists_each_concern_with_its_items_worst_first():
    res = [_chk("core.reachable", "PASS"),
           _chk("devices.silent", "WARN", "1 device stopped.",
                silent=[{"name": "Garage", "silent_h": 48}], not_heard=[]),
           _chk("system.disk", "FAIL"),
           _chk("devices.battery", "UNKNOWN")]
    got = agent.house_status({"household": ["1 device stopped."]}, res)["attributes"]["checks"]
    assert [c["id"] for c in got] == ["system.disk", "devices.silent", "devices.battery"]
    assert got[1]["items"] == [{"name": "Garage", "days": 2.0}] and got[1]["silenced"] is False
    assert got[1]["household"] == "1 device stopped." and got[0]["household"] is None


def test_sensor_marks_what_central_silenced_only_when_central_answered():
    res = [_chk("devices.silent", "WARN", "1 device stopped.", silent=[], not_heard=[])]
    assert agent.check_details({"household": []}, res)[0]["silenced"] is True
    assert agent.check_details(None, res)[0]["silenced"] is False


def test_sensor_lists_parked_things_even_when_the_check_passes():
    ok = [_chk("devices.maintenance", "PASS", parked=[{"name": "Sauna", "days": 3.0, "over": False,
                                                        "until": "2027-05-01"}])]
    assert agent.check_details(None, ok)[0]["items"] == [
        {"name": "Sauna", "days": 3.0, "until": "2027-05-01", "over": False}]
    assert agent.check_details(None, [_chk("devices.maintenance", "PASS", parked=[])]) == []


def test_sensor_detail_stays_small_and_counts_what_it_dropped():
    many = [{"name": "N" * 200, "silent_h": 30} for _ in range(40)]
    res = [_chk(f"watch.{i}", "WARN") for i in range(5)] + [_chk("devices.silent", "WARN", silent=many, not_heard=[])]
    got = agent.check_details(None, res)
    assert len(json.dumps(got)) <= agent.DETAIL_MAX_BYTES
    s = next(c for c in got if c["id"] == "devices.silent")
    assert len(s["items"]) == agent.DETAIL_ITEMS and s["more"] == 28 and len(s["items"][0]["name"]) == 60
    huge = [_chk(f"watch.{i}", "WARN") for i in range(200)]
    assert len(json.dumps(agent.check_details(None, huge))) <= agent.DETAIL_MAX_BYTES


# ---- a report that cannot be sent is tried again

def _central(monkeypatch, answer):
    """cycle() against a fake central on a fake clock: `answer(clock)` returns a reply or raises."""
    clock, tries = [0.0], []
    monkeypatch.setattr(agent, "gather", lambda token: ({"errors": {}, "states": None}, "2026.10.0"))
    monkeypatch.setattr(agent, "load_memory", lambda: {})
    monkeypatch.setattr(agent.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))

    def http(method, url, token=None, body=None, timeout=30):
        if url.endswith("/v1/report"):
            tries.append((clock[0], body["report_id"]))
            return answer(clock[0])
    monkeypatch.setattr(agent, "http", http)
    card, reply, status = agent.cycle({"site_id": "x", "central_url": "https://c.example", "site_key": "k",
                                       "watch": []}, "t")
    return clock, tries, card, reply, status


def test_central_down_for_a_minute_the_report_still_arrives_once(monkeypatch):
    arrived = []

    def answer(now):
        if now < 60:
            raise agent.urllib.error.URLError("connection refused")
        arrived.append(now)
        return {"household": []}
    _, tries, card, reply, status = _central(monkeypatch, answer)
    assert len(arrived) == 1 and reply == {"household": []} and status["attributes"]["central_reached"] is True
    assert {rid for _, rid in tries} == {card["report_id"]}       # the same card, so central can spot a duplicate


@pytest.mark.parametrize("code", [400, 401, 403, 409, 413, 422])
def test_a_report_central_refuses_is_not_retried(monkeypatch, code):
    def answer(now):
        raise _http_error(code)
    clock, tries, _, reply, _ = _central(monkeypatch, answer)
    assert len(tries) == 1 and clock[0] == 0 and reply is None


def test_central_stays_down_growing_jittered_gaps_then_gives_up(monkeypatch):
    def answer(now):
        raise _http_error(503)
    monkeypatch.setattr(agent.random, "uniform", lambda low, high: high)
    clock, tries, _, reply, status = _central(monkeypatch, answer)
    gaps = [b[0] - a[0] for a, b in itertools.pairwise(tries)]
    assert gaps == [s * 1.25 for s in agent.SEND_RETRY_S] and gaps == sorted(gaps)
    assert clock[0] < 600 and reply is None and status["attributes"]["central_reached"] is False
