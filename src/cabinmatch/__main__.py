"""Starts the app and opens it in the browser: python -m cabinmatch [--setup NAME]"""
import argparse
import socket
import sys
import threading
import webbrowser

import uvicorn

from cabinmatch import config, setup as setups
from cabinmatch.record import Refused
from cabinmatch.server import ROOT, Session, create_app


def load_models() -> tuple:
    from cabinmatch.appearance import Looks
    from cabinmatch.detector import RFDETRDetector
    return RFDETRDetector(), Looks()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m cabinmatch")
    parser.add_argument("--setup", help="start this saved setup at once, for example 3d-boarding")
    parser.add_argument("--port", type=int, default=8417)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    chosen = None
    if args.setup:
        path = ROOT / "setups" / f"{setups.file_name(args.setup)}.json"
        if not path.exists():
            names = ", ".join(sorted(p.stem for p in path.parent.glob("*.json"))) or "none yet"
            sys.exit(f"There is no setup called {args.setup}. Saved setups: {names}.")
        chosen = setups.load(path)
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", args.port)) == 0:
            sys.exit(f"Port {args.port} is in use. The app may already be open at http://127.0.0.1:{args.port}")
    session = Session(config.SESSIONS, load_models)
    address = f"http://127.0.0.1:{args.port}"

    def begin():
        try:
            if chosen:
                session.start(chosen)
        except Refused as e:
            print(e.message, file=sys.stderr)
        if not args.no_browser:
            webbrowser.open(address)
    print(f"Cabin bag match is at {address}. Press Control-C to close it.", flush=True)
    server = uvicorn.Server(uvicorn.Config(create_app(session, args.port), host="127.0.0.1", port=args.port,
                                           log_level="warning", timeout_graceful_shutdown=1))
    threading.Timer(1, begin).start()
    server.run()


if __name__ == "__main__":
    main()
