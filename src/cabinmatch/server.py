"""The local web server: hands the crew screen the record and the live pictures, and passes on what crew decide.

Only this Mac can reach it. Pages from other websites are turned away as well: a browser tells us which site a
request comes from (Origin, Sec-Fetch-Site), and a site that points its own name at this Mac gives itself away in Host.
"""
import asyncio
import base64
import shutil
import subprocess
import threading
import uuid
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from cabinmatch import config, overlay, setup as setups
from cabinmatch.engine import Engine
from cabinmatch.lookup import find_owner
from cabinmatch.privacy import blur_heads
from cabinmatch.record import Record, Refused
from cabinmatch.sources import cameras, has_cuts

ROOT = Path(__file__).parents[2]
PICTURES = 15  # shown per second
LARGEST_PHOTO = 40_000_000  # bytes
NOTHING = {"phase": "none", "notice": "", "passengers": [], "bags": [], "checks": [], "views": []}
NO_FLIGHT = "No flight is open."
RULES = ("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; "
         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Session:
    """The one flight that can be open at a time."""

    def __init__(self, folder: Path, load_models: Callable[[], tuple], base: Path = ROOT):
        self.folder, self.base, self._load = folder, base, load_models
        self.record: Record | None = None
        self.engine: Engine | None = None
        self.version = uuid.uuid4().hex  # a new one whenever the snapshot may have changed
        self.models: tuple | None = None  # detector, looks
        self.trouble = ""
        self._lock = threading.Lock()
        self._loaded = threading.Event()

    def changed(self) -> None:
        self.version = uuid.uuid4().hex

    def prepare(self) -> None:
        """Loading the models takes several seconds, so it starts before anyone asks."""
        def load():
            try:
                self.models = self._load()
            except Exception as e:
                self.trouble = f"The recognition models couldn't be loaded: {e}"
            self._loaded.set()
            self.changed()
        threading.Thread(target=load, name="models", daemon=True).start()

    def ready(self) -> tuple:
        self._loaded.wait()
        if not self.models:
            raise Refused(self.trouble)
        return self.models

    def unfinished(self) -> Path | None:
        """The record of a flight that was open when the app closed."""
        if self.record and self.record.phase != "ended":
            return None
        return max((p.parent for p in self.folder.glob("*/record.db")), default=None)

    def start(self, s: setups.Setup) -> None:
        found = setups.problems(s)
        if found:
            raise Refused(" ".join(found))
        detector, looks = self.ready()
        with self._lock:
            if self.record and self.record.phase != "ended":
                raise Refused("A flight is already open. End it first.")
            if self.unfinished():
                raise Refused("The last flight wasn't ended. Resume it or delete its record first.")
            sources = [setups.open_source(v, self.base) for v in s.views]
            if all(source.state == "failed" for source in sources):
                raise Refused(sources[0].message)
            self.record = Record(self.folder / datetime.now().strftime("%Y-%m-%d-%H%M%S-%f"), s)
            self.record.on_change = self.changed
            self.engine = Engine(s, sources, detector, looks, self.record.apply, self.record.known, self.record.tags)
            self.engine.start()
        self.changed()

    def resume(self) -> None:
        with self._lock:
            folder = self.unfinished()
            if not folder:
                raise Refused("There is no earlier flight to resume.")
            self.record = Record.resume(folder)
            self.record.on_change = self.changed
        self.changed()

    def forget(self) -> None:
        with self._lock:
            folder = self.unfinished()
            if folder:
                shutil.rmtree(folder)
        self.changed()

    def end(self) -> None:
        with self._lock:
            engine, self.engine = self.engine, None
            if engine:
                engine.stop()
            if self.record:
                self.record.end_flight()
        self.changed()

    def close(self) -> None:
        """The app is closing. The record stays, so the flight can be resumed."""
        with self._lock:
            engine, self.engine = self.engine, None
            if engine:
                engine.stop()
            if self.record:
                self.record.close()

    def open_record(self) -> Record:
        if not self.record:
            raise Refused(NO_FLIGHT)
        return self.record

    def snapshot(self) -> dict:
        return self.record.snapshot() if self.record else NOTHING


def choose_file() -> str | None:
    """The Mac's own file window. A web page can't tell us where a chosen file is, and videos are too big to copy."""
    script = ('tell application "System Events" to activate\n'
              'POSIX path of (choose file with prompt "Choose a video" of type {"public.movie"})')
    done = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    return done.stdout.strip() or None


def create_app(session: Session, port: int, setup_folder: Path = ROOT / "setups", web: Path = ROOT / "web") -> FastAPI:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        session.prepare()
        yield
        await run_in_threadpool(session.close)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def allowed(request: Request) -> bool:
        origin, comes_from = request.headers.get("origin"), request.headers.get("sec-fetch-site")
        elsewhere = comes_from in ("cross-site", "same-site") and request.headers.get("sec-fetch-mode") != "navigate"
        return request.headers.get("host") in hosts and (origin is None or origin.removeprefix("http://") in hosts) and not elsewhere

    @app.middleware("http")
    async def only_this_app(request: Request, call_next):
        if not allowed(request):
            return JSONResponse({"message": "This app can only be opened on this Mac."}, 403)
        response = await call_next(request)
        response.headers.update({"Cache-Control": "no-store", "Content-Security-Policy": RULES,
                                 "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
        return response

    @app.exception_handler(Refused)
    async def refused(_: Request, e: Refused):
        return JSONResponse({"message": e.message}, 409)

    # ----- setting up -----
    def read_setup(d: dict) -> setups.Setup:
        try:
            return setups.from_dict(d)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Refused("This setup is incomplete. Set it up again.") from None

    @app.get("/api/setups")
    def list_setups():
        found = []
        for path in sorted(setup_folder.glob("*.json")):
            try:
                found.append(asdict(setups.load(path)))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue  # not a setup, or damaged
        unfinished = session.unfinished()
        return {"setups": found, "cameras": [{"source": f"camera:{i}", "name": name} for i, name in cameras()],
                "unfinished": bool(unfinished), "ready": session.models is not None, "trouble": session.trouble}

    @app.post("/api/setups")
    def save_setup(body: dict = Body()):
        s = read_setup(body)
        found = setups.problems(s)
        if found:
            raise Refused(" ".join(found))
        setups.save(s, setup_folder)
        return {}

    @app.post("/api/problems")
    def list_problems(body: dict = Body()):
        return {"problems": setups.problems(read_setup(body))}

    @app.post("/api/choose")
    def choose():
        return {"path": choose_file()}

    @app.post("/api/still")
    def still(body: dict = Body()):
        """The first picture of a video or camera, with heads blurred, to draw the areas on."""
        s = read_setup({"name": "still", "views": [{"role": body.get("role", "gate"), "source": str(body.get("source", ""))}]})
        source = setups.open_source(s.views[0], session.base)
        try:
            image = source.still()
        except OSError as e:
            raise Refused(str(e)) from None
        detector, _ = session.ready()
        heads = [d.box for d in detector.detect(image) if d.kind == "person"]
        picture = overlay.jpeg(blur_heads(image, heads), quality=88)
        cuts = not s.views[0].source.startswith("camera:") and has_cuts(source.path)
        return {"image": "data:image/jpeg;base64," + base64.b64encode(picture).decode(), "cuts": cuts}

    @app.post("/api/session")
    def start(body: dict = Body()):
        session.start(read_setup(body))
        return {}

    @app.post("/api/session/resume")
    def resume():
        session.resume()
        return {}

    @app.post("/api/session/forget")
    def forget():
        session.forget()
        return {}

    # ----- the record -----
    @app.get("/api/record")
    def record(seen: str = ""):
        """The page asks for this several times a second and gets the record only when it has changed."""
        version = session.version  # before the snapshot, so a change in between is sent next time
        return {"version": version, "snapshot": None if seen == version else session.snapshot()}

    @app.get("/video/{view}")
    async def video(view: str):
        engine = session.engine
        if not engine or view not in engine.history():
            raise HTTPException(404)

        async def pictures():
            shown, since = None, 0
            while session.engine is engine:
                picture = await run_in_threadpool(engine.picture, view)
                since += 1
                if picture and (picture is not shown or since >= PICTURES):
                    shown, since = picture, 0
                    # The boundary goes at the end: a browser shows a picture once it sees where it stops.
                    yield b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%b\r\n--picture\r\n" % (len(picture), picture)
                await asyncio.sleep(1 / PICTURES)

        async def stream():
            yield b"--picture\r\n"
            async for part in pictures():
                yield part
        return StreamingResponse(stream(), media_type="multipart/x-mixed-replace; boundary=picture")

    @app.get("/api/stats")
    def stats():
        return session.engine.stats() if session.engine else {}

    @app.get("/photos/{bag_id}")
    def photo(bag_id: str):
        path = session.record and session.record.photo(bag_id)
        if not path or not path.exists():
            raise HTTPException(404)
        return FileResponse(path, media_type="image/jpeg")

    # ----- what crew decide -----
    def crew(path: str, act: Callable[[Record, str, dict], None]) -> None:
        def run(id: str, body: dict = Body(default={})):
            try:
                act(session.open_record(), id, body)
            except (KeyError, TypeError, AttributeError):
                raise HTTPException(422) from None
            return {}
        app.post(path)(run)

    crew("/api/checks/{id}/keep", lambda r, id, b: r.keep(id))
    crew("/api/bags/{id}/move", lambda r, id, b: r.move_bag(id, b["passenger"]))
    crew("/api/bags/{id}/not-a-bag", lambda r, id, b: r.not_a_bag(id))
    crew("/api/bags/{id}/tick", lambda r, id, b: r.tick(id, bool(b["removed"])))
    crew("/api/bags/{id}/answer", lambda r, id, b: r.answer(id, b["passenger"], bool(b["theirs"])))
    crew("/api/people/{id}", lambda r, id, b: r.set_person(id, b["passenger"]))
    crew("/api/passengers/{id}/offload/start", lambda r, id, b: r.start_offload(id))
    crew("/api/passengers/{id}/offload/cancel", lambda r, id, b: r.cancel_offload(id))
    crew("/api/passengers/{id}/offload/confirm", lambda r, id, b: r.confirm_offload(id, str(b["name"]), list(b["bags"])))

    @app.post("/api/lookup")
    async def lookup(request: Request):
        """The photo is the body of the request, so it stays in memory."""
        data = bytearray()
        async for part in request.stream():
            data += part
            if len(data) > LARGEST_PHOTO:
                raise Refused("This photo is too large. Use one under 40 MB.")

        def find():
            bags = session.open_record().known_bags()
            detector, looks = session.ready()
            return asdict(find_owner(bytes(data), bags, looks, detector))
        return await run_in_threadpool(find)

    @app.post("/api/end")
    def end():
        session.end()
        return {}

    app.mount("/", StaticFiles(directory=web, html=True, check_dir=False))
    return app
