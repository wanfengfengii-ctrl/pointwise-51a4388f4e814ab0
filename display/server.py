import argparse
import base64
import binascii
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from capture.records import CaptureStore
from capture.requests import request_capture
from capture.retrieve import capture_status, download
from display.device import SimulatedDisplay
from display.prepare import stage
from display.present import present
from display.receipts import ReceiptLedger
from display.session import ScreenStore, current
from display.trigger import PressStore
from frames.catalog import FrameCatalog
from frames.intake import intake
from handover.books import BookStore
from handover.close import close_show
from handover.retrieve import read_book
from program.drafts import require_text
from program.release import ShowBookStore, release
from screencheck.service import finish_band, inspect_check, open_check, report_band, start_band
from screencheck.store import CheckStore


_SCHEMA_OWNERS = (FrameCatalog, ShowBookStore, ScreenStore, ReceiptLedger,
                  SimulatedDisplay, PressStore, CaptureStore, BookStore, CheckStore)


def _connect(database: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(database, isolation_level=None)
    db.execute('PRAGMA foreign_keys = ON')
    return db


def _parameters(data: dict, texts: tuple[str, ...], raw: tuple[str, ...] = ()) -> tuple:
    if set(data) != set(texts + raw):
        raise ValueError('invalid_fields')
    return (*(require_text(data[name]) for name in texts), *(data[name] for name in raw))


def _decode_original(encoded: object) -> bytes:
    if not isinstance(encoded, str):
        raise ValueError('invalid_base64')
    try:
        return base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError('invalid_base64') from error


def _post(db: sqlite3.Connection, path: str, body: dict) -> dict:
    if path == '/intake':
        frame_id, source, width, height, encoded = _parameters(
            body, ('frame_id', 'source'), ('width', 'height', 'content_b64')
        )
        return intake(db, frame_id, source, width, height, _decode_original(encoded)).metadata()
    if path == '/release':
        return release(db, *_parameters(body, ('show_id',), ('scenes',))).view()
    if path == '/stage':
        show_id, screen, frame_id = _parameters(body, ('show_id', 'screen', 'frame_id'))
        return {'show_id': show_id, **asdict(stage(db, show_id, screen, frame_id))}
    if path == '/present':
        return asdict(present(db, *_parameters(body, ('show_id', 'screen', 'frame_id', 'operation_id'))))
    if path == '/request':
        return request_capture(db, *_parameters(body, ('show_id', 'capture_id'))).view()
    if path == '/close':
        return close_show(db, *_parameters(body, ('show_id', 'book_id'))).view()
    if path in ('/device/hold', '/device/release'):
        operation_id, = _parameters(body, ('operation_id',))
        device = SimulatedDisplay(db)
        if path == '/device/hold':
            device.hold_report(operation_id)
        else:
            device.release_report(operation_id)
        return {'operation_id': operation_id, 'available': device.report_available(operation_id)}
    if path == '/screen-check':
        return _screen_check(db, body)
    raise KeyError('unknown_route')


_SCREEN_CHECK_ACTIONS = {
    'open': open_check,
    'start': start_band,
    'finish': finish_band,
    'report': report_band,
    'inspect': inspect_check,
}
_ACTION_FIELDS = {
    'open': ('show_id', 'screen'),
    'start': ('band', 'sample_id'),
    'finish': ('sample_id',),
    'report': ('sample_id',),
    'inspect': (),
}


def _screen_check(db: sqlite3.Connection, body: dict) -> dict:
    action = body.get('action')
    if not isinstance(action, str) or action not in _SCREEN_CHECK_ACTIONS:
        raise ValueError('invalid_fields' if action is None else 'invalid_action')
    texts = ('action', 'check_id', *_ACTION_FIELDS[action])
    raw = ('rgb_b64',) if action == 'finish' else ()
    values = _parameters(body, texts, raw)
    _, check_id, *rest = values
    return _SCREEN_CHECK_ACTIONS[action](db, check_id, *rest).view()


def _get(db: sqlite3.Connection, path: str, query: dict) -> dict | None:
    if path == '/release':
        show_id, = _parameters(query, ('show_id',))
        return ShowBookStore(db).require(show_id).view()
    if path == '/current':
        return current(db, *_parameters(query, ('show_id', 'screen')))
    if path == '/status':
        capture_id, = _parameters(query, ('capture_id',))
        return capture_status(db, capture_id).view()
    if path == '/download':
        original = download(db, *_parameters(query, ('capture_id', 'screen')))
        return {
            'capture_id': original.capture_id,
            **asdict(original.proof),
            **original.frame.metadata(),
            'content_b64': base64.b64encode(original.frame.content.original).decode('ascii'),
        }
    if path == '/book':
        book_id, = _parameters(query, ('book_id',))
        return asdict(read_book(db, book_id))
    raise KeyError('unknown_route')


def _query_fields(query: str) -> dict[str, str]:
    fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, errors='strict')
    if any(len(values) != 1 for values in fields.values()):
        raise ValueError('invalid_fields')
    return {name: values[0] for name, values in fields.items()}


class ShowHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._handle('GET')

    def do_POST(self) -> None:
        self._handle('POST')

    def log_message(self, format: str, *args) -> None:
        return

    def _body(self) -> dict:
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if length < 1:
                raise ValueError('empty request')
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError('incomplete request')
            decoded = json.loads(body.decode('utf-8'))
        except (ValueError, RecursionError) as error:
            raise ValueError('invalid_json_body') from error
        if not isinstance(decoded, dict):
            raise ValueError('invalid_json_body')
        return decoded

    def _handle(self, method: str) -> None:
        try:
            target = urlsplit(self.path)
            if method == 'POST':
                if target.query:
                    raise ValueError('unexpected_query')
                data = self._body()
            else:
                data = _query_fields(target.query)
            # Status can finish a pending request. It shares the write order with presses,
            # display commits and report delivery, just like request and close.
            write = method == 'POST' or target.path == '/status'
            with closing(_connect(self.server.database)) as db, db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                dispatch = _post if method == 'POST' else _get
                result = dispatch(db, target.path, data)
        except KeyError as error:
            self._send(404, {'error': error.args[0]})
        except FileExistsError as error:
            self._send(409, {'error': str(error)})
        except ValueError as error:
            self._send(400, {'error': str(error)})
        else:
            self._send(200, result)

    def _send(self, status: int, result: dict | None) -> None:
        encoded = json.dumps(result, ensure_ascii=False).encode('utf-8')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            # The database transaction has already committed or rolled back.
            return


class _ShowServer(ThreadingHTTPServer):
    def __init__(self, database: str | Path, port: int):
        self.database = database
        super().__init__(('127.0.0.1', port), ShowHandler)


def open_runtime(database: str | Path, port: int = 0) -> ThreadingHTTPServer:
    if str(database) in ('', ':memory:'):
        raise ValueError('database_file_required')
    with closing(_connect(database)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        for owner in _SCHEMA_OWNERS:
            owner.ensure_schema(db)
    return _ShowServer(database, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Local dual-screen exhibition service')
    parser.add_argument('--db', type=Path, default=Path('show.sqlite3'))
    parser.add_argument('--port', type=int, default=8080)
    options = parser.parse_args()
    with open_runtime(options.db, options.port) as server:
        print(json.dumps({'host': server.server_address[0], 'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
