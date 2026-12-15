import pytest

from .conftest import store_exploration, wait_for


def states(client):
    return {i["stop_id"]: i["state"] for i in client.get("/api/queue").json()}


def test_state_with_router(router_client):
    state = router_client.get("/api/state").json()
    assert state["router"] is True and state["paused"] is True and state["concurrency"] == 2
    assert state["profile"] == "test" and state["images"] == "browser"
    assert state["capture"] == {"connected": True, "slots": 4}


def test_add_text_reports_every_id(router_client, run):
    store_exploration(run, "s5")
    report = router_client.post("/api/queue", json={"text": "stop_id\ns0\ns1\nnope\ns5\ns4\ns0", "again": False}).json()
    assert report == {"queued": ["s0", "s1"], "unknown": ["nope"], "explored": ["s5"], "already_queued": [],
                      "not_ingested": ["s4"]}
    again = router_client.post("/api/queue", json={"text": "s0 s5", "again": True}).json()
    assert again["already_queued"] == ["s0"] and again["queued"] == ["s5"]
    assert list(states(router_client)) == ["s0", "s1", "s5"]


def test_add_empty_text(router_client):
    report = router_client.post("/api/queue", json={"text": "# nothing", "again": False}).json()
    assert report == {"queued": [], "unknown": [], "explored": [], "already_queued": [], "not_ingested": []}


def test_queue_items(router_client):
    router_client.post("/api/queue", json={"text": "s0,s1", "again": False})
    items = router_client.get("/api/queue").json()
    assert [i["stop_id"] for i in items] == ["s0", "s1"]
    assert items[0]["name"] == "Stop 0" and items[0]["state"] == "queued" and items[0]["cancelling"] is False
    assert items[0]["lat"] == pytest.approx(41.9)
    assert router_client.get("/api/state").json()["counts"]["queued"] == 2


def test_reorder_and_remove(router_client):
    router_client.post("/api/queue", json={"text": "s0 s1 s2", "again": False})
    assert router_client.post("/api/queue/order", json={"stop_ids": ["s2", "s1"]}).status_code == 204
    assert [i["stop_id"] for i in router_client.get("/api/queue").json()] == ["s2", "s1", "s0"]
    response = router_client.request("DELETE", "/api/queue", json={"stop_ids": ["s1", "s9"]})
    assert response.json() == {"removed": 1}
    assert list(states(router_client)) == ["s2", "s0"]


def test_pause_resume_concurrency(router_client):
    assert router_client.post("/api/control/resume").json()["paused"] is False
    assert router_client.post("/api/control/pause").json()["paused"] is True
    assert router_client.put("/api/control/concurrency", json={"concurrency": 1}).json()["concurrency"] == 1
    assert router_client.put("/api/control/concurrency", json={"concurrency": 99}).json()["concurrency"] == 16
    assert router_client.put("/api/control/concurrency", json={"concurrency": 0}).json()["concurrency"] == 1


def test_run_cancel_retry(router_client, run):
    router_client.post("/api/queue", json={"text": "s0", "again": False})
    router_client.post("/api/control/resume")
    wait_for(lambda: states(router_client) == {"s0": "running"})
    running = router_client.get("/api/running").json()
    assert [r["stop_id"] for r in running] == ["s0"] and running[0]["turns"] == 0
    assert router_client.get("/api/state").json()["counts"]["running"] == 1
    assert router_client.get("/api/stops/s0").json()["live"] is True
    assert router_client.request("DELETE", "/api/queue", json={"stop_ids": ["s0"]}).json() == {"removed": 0}
    assert router_client.post("/api/running/s0/cancel", json={"requeue": False}).status_code == 204
    wait_for(lambda: states(router_client) == {"s0": "cancelled"})
    assert router_client.post("/api/control/pause").status_code == 200
    assert router_client.post("/api/queue/retry", json={"stop_ids": ["s0", "s3"]}).json() == {"retried": 1}
    assert states(router_client) == {"s0": "queued"}


def test_cancel_not_running_is_404(router_client):
    assert router_client.post("/api/running/s0/cancel", json={"requeue": False}).status_code == 404
    assert router_client.post("/api/running/s0/cancel").status_code == 404


def test_running_picks_up_live_work(router_client, run):
    from .conftest import write_live
    router_client.post("/api/queue", json={"text": "s0", "again": False})
    router_client.post("/api/control/resume")
    wait_for(lambda: states(router_client) == {"s0": "running"})
    write_live(run.root, "s0", photos=3, lines=2)
    running = router_client.get("/api/running").json()[0]
    assert running["photos"] == 3 and running["turns"] == 2
    detail = router_client.get("/api/stops/s0").json()
    assert detail["queue"]["state"] == "running" and len(detail["photos"]) == 3


def test_finished_stop_leaves_queue_and_stays_explored(router_client, gate):
    router_client.post("/api/queue", json={"text": "s0", "again": False})
    router_client.post("/api/control/resume")
    wait_for(lambda: states(router_client) == {"s0": "running"})
    gate.set()
    wait_for(lambda: states(router_client) == {})


def test_search_marks_queue_state(router_client):
    router_client.post("/api/queue", json={"text": "s2", "again": False})
    hits = router_client.get("/api/stops/search?q=s2").json()
    assert hits[0]["in_queue"] == "queued"
