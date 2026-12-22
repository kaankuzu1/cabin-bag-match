import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_engine import DOOR, GATE, FakeSource, Stage, head_of, sharp
from walk import Walk

from cabinmatch import server, setup as setups
from cabinmatch.events import BagLinked, BagSeen, Scanned
from cabinmatch.server import Session, create_app
from cabinmatch.setup import Setup

HOST = "http://127.0.0.1:8417"
OWN = {"Origin": HOST}
SETUP = {"name": "Test", "labels": "invented", "views": [
    {"role": "gate", "source": "gate.mp4", "scanner": GATE.scanner}, {"role": "door", "source": "door.mp4", "door_line": DOOR.door_line}]}


@pytest.fixture
def stage():
    return Stage(Walk(1, "person", lambda t: 0.5))


@pytest.fixture
def session(tmp_path, stage, monkeypatch):
    sources = {}
    monkeypatch.setattr(server.setups, "open_source", lambda v, base: sources.setdefault(v.role, FakeSource(v.role, stage)))
    s = Session(tmp_path / "sessions", lambda: (stage, stage), tmp_path)
    s.sources = sources
    return s


@pytest.fixture
def client(session, tmp_path):
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<h1>Crew screen</h1>")
    with TestClient(create_app(session, 8417, tmp_path / "setups", tmp_path / "web"), base_url=HOST) as c:
        yield c


def post(client, path, **body):
    return client.post(path, json=body, headers=OWN)


def with_a_bag(session):
    r = session.record
    look = np.array([1, 0, 0, 0], np.float32)
    r.apply(Scanned(1, "gate-71", "p7", look))
    r.apply(BagSeen(2, "gate-70", "suitcase", "Black", look, np.zeros((20, 20, 3), np.uint8)))
    r.apply(BagLinked(2, "gate-70", "gate-71", None, True))


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Host": "evil.example:8417"}, {"Origin": "http://evil.example"},
                                     {"Origin": "null"}, {"Origin": "http://127.0.0.1:9999"},
                                     {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"},
                                     {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors"}])
def test_other_websites_are_turned_away(client, headers):
    assert client.get("/api/record", headers=headers).status_code == 403
    assert client.post("/api/end", headers=headers).status_code == 403
    assert client.get("/video/gate", headers=headers).status_code == 403


def test_a_link_to_the_app_may_be_followed(client):
    assert client.get("/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}).status_code == 200


def test_page_may_load_nothing_from_elsewhere(client):
    page = client.get("/")
    assert "Crew screen" in page.text and "default-src 'self'" in page.headers["content-security-policy"]
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


def now(client):
    return client.get("/api/record").json()["snapshot"]


def test_a_correction_reaches_every_open_screen(client, session):
    ask = lambda seen: client.get("/api/record", params={"seen": seen}).json()
    owner = lambda answer: next(b["owner"] for b in answer["snapshot"]["bags"] if b["id"] == "gate-70")
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    session.engine.stop()  # nothing else changes the record from here on
    one, two = ask(""), ask("")
    assert owner(one) == owner(two) == "p7"
    assert ask(one["version"])["snapshot"] is None
    assert post(client, "/api/bags/gate-70/move", passenger="p9").status_code == 200
    assert owner(ask(one["version"])) == owner(ask(two["version"])) == "p9"
    post(client, "/api/end")
    assert ask(one["version"])["snapshot"]["phase"] == "ended"


def test_over_a_real_connection(session, tmp_path):
    """As the browser reaches it, not through the test client: every kind of answer the page needs."""
    import socket
    import threading
    import httpx
    import uvicorn
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = uvicorn.Server(uvicorn.Config(create_app(session, port, tmp_path / "setups", tmp_path), port=port, log_level="error",
                                        timeout_graceful_shutdown=1))
    thread = threading.Thread(target=app.run)
    thread.start()
    try:
        while not app.started:
            time.sleep(0.02)
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5) as browser:
            assert browser.post("/api/session", json=SETUP).status_code == 200
            assert browser.get("/api/record").json()["snapshot"]["phase"] == "boarding"
            with browser.stream("GET", "/video/gate") as video:
                assert b"image/jpeg" in next(part for part in video.iter_bytes() if len(part) > 200)
            assert browser.post("/api/end").status_code == 200
    finally:
        app.should_exit = True
        thread.join(5)
    assert not thread.is_alive()


def test_a_refusal_says_why(client, session):
    assert post(client, "/api/bags/gate-70/tick", removed=True).json() == {"message": "No flight is open."}
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    answer = post(client, "/api/bags/gate-70/tick", removed=True)
    assert answer.status_code == 409 and answer.json() == {"message": "Choose “Passenger is leaving” first."}
    assert post(client, "/api/bags/gate-70/tick").status_code == 422
    assert "Draw the scanner area" in post(client, "/api/session", name="x", views=[{"role": "gate", "source": "a.mp4"}]).json()["message"]
    assert post(client, "/api/session", name="x").json()["message"] == "This setup is incomplete. Set it up again."


def test_offload_through_the_server(client, session):
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    for path, body in (("/api/passengers/p7/offload/start", {}), ("/api/bags/gate-70/tick", {"removed": True}),
                       ("/api/passengers/p7/offload/confirm", {"name": "Deniz", "bags": ["gate-70"]})):
        assert post(client, path, **body).status_code == 200, path
    assert next(p for p in now(client)["passengers"] if p["id"] == "p7")["status"] == "offloaded"


def test_end_stops_the_videos_and_deletes_the_session(client, session, tmp_path):
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    assert client.get("/photos/gate-70").headers["content-type"] == "image/jpeg"
    engine = session.engine
    assert post(client, "/api/end").status_code == 200
    assert all(s.stopped for s in session.sources.values()) and not engine._thread.is_alive()
    assert list((tmp_path / "sessions").iterdir()) == [] and now(client)["phase"] == "ended"
    assert client.get("/photos/gate-70").status_code == client.get("/video/gate").status_code == 404


def test_heads_in_the_video_are_blurred(client, session, stage):
    post(client, "/api/session", **SETUP)
    time.sleep(1.2)
    data = b"".join(part for part, _ in zip(stream(client, session), range(4)))
    start = data.index(b"\xff\xd8")
    assert data.startswith(b"--picture\r\nContent-Type: image/jpeg")
    box = stage.walks[0].track.box
    assert sharp(head_of(data[start:data.index(b"\r\n--picture", start)], box)) < 12


def stream(client, session):
    """The test client waits for the end of an answer, so end the flight after a moment."""
    import threading
    threading.Timer(0.6, session.end).start()
    with client.stream("GET", "/video/gate") as answer:
        yield from answer.iter_bytes()


def test_a_flight_left_open_can_be_resumed_or_deleted(client, session, tmp_path):
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    assert not client.get("/api/setups").json()["unfinished"]
    session.close()
    session.record = None  # as after opening the app again
    assert client.get("/api/setups").json()["unfinished"]
    assert "wasn't ended" in post(client, "/api/session", **SETUP).json()["message"]
    assert post(client, "/api/session/resume").status_code == 200
    assert now(client)["bags"][0]["id"] == "gate-70"
    session.close()
    session.record = None
    post(client, "/api/session/forget")
    assert not client.get("/api/setups").json()["unfinished"] and list((tmp_path / "sessions").iterdir()) == []


def test_setups_are_saved_and_listed(client, tmp_path):
    assert post(client, "/api/setups", **SETUP).status_code == 200
    (tmp_path / "setups" / "broken.json").write_text("{")
    listed = client.get("/api/setups").json()["setups"]
    assert [s["name"] for s in listed] == ["Test"] and listed[0]["views"][0]["scanner"] == list(GATE.scanner)


def test_lookup_through_the_server(client, session):
    import io
    from PIL import Image
    post(client, "/api/session", **SETUP)
    with_a_bag(session)
    session.models = (Stage(), session.models[1])
    session.models[1].walks = [Walk(1, "bag", lambda t: 0.5)]
    out = io.BytesIO()
    Image.new("RGB", (90, 90), "red").save(out, "PNG")
    assert client.post("/api/lookup", content=out.getvalue(), headers=OWN).json()["matches"] == [["gate-70", "Closest match"]]
    assert "couldn't be read" in client.post("/api/lookup", content=b"hello", headers=OWN).json()["message"]


def test_setup_file_and_flight_use_the_same_shape():
    assert setups.from_dict(SETUP) == Setup("Test", [setups.ViewSetup("gate", "gate.mp4", scanner=GATE.scanner),
                                                    setups.ViewSetup("door", "door.mp4", door_line=DOOR.door_line)], "invented")
