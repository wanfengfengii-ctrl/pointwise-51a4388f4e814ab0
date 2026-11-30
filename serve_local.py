import argparse
from pathlib import Path

from display.server import ShowHandler, open_runtime


class ReadyShowHandler(ShowHandler):
    def do_GET(self):
        if self.path == "/healthz":
            self._send(200, {"ready": True})
        else:
            super().do_GET()


def main():
    parser = argparse.ArgumentParser(description="Start the local exhibition API")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", type=Path, default=Path("show.sqlite3"))
    args = parser.parse_args()
    with open_runtime(args.db, args.port) as server:
        server.RequestHandlerClass = ReadyShowHandler
        server.serve_forever()


if __name__ == "__main__":
    main()
