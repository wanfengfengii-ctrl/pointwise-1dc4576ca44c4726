import argparse
import json
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit

from display.attempts import AttemptConflict, settle_attempt
from display.emit import emit_card
from display.history import list_session_emissions, load_emission
from display.reading import (
    ReadConflict, list_session_reads, read_displayed_word, register_carry,
)
from display.screen_store import ScreenStore
from sessions.console_store import BusinessError


LOOPBACK = '127.0.0.1'


def json_call(port, path, body=None, timeout=12):
    connection = HTTPConnection(LOOPBACK, port, timeout=timeout)
    try:
        if body is None:
            connection.request('GET', path)
        else:
            encoded = json.dumps(body, ensure_ascii=True).encode('ascii')
            connection.request('POST', path, encoded, {'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


class ScreenClient:
    def __init__(self, port, timeout=10):
        self.port = port
        self.timeout = timeout

    def _call(self, path, envelope):
        try:
            status, body = json_call(self.port, path, envelope, self.timeout)
        except (OSError, HTTPException, ValueError):
            return None
        if status != 200 or not isinstance(body, dict):
            return None
        return body

    def deliver(self, envelope):
        return self._call('/deliver', envelope)

    def settle_attempt(self, envelope):
        return self._call('/settle', envelope)

    def register_carry(self, payload):
        return self._call('/carry-register', payload)

    def read_word(self, payload):
        return self._call('/read-word', payload)

    def read_history(self, session):
        query = urlencode({'session': session})
        status, body = json_call(self.port, '/read-history?' + query)
        if status != 200 or not isinstance(body, dict):
            return None
        return body


class JsonHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def read_json(self):
        length = int(self.headers.get('Content-Length', '0'))
        if length <= 0:
            raise ValueError('expected a JSON object')
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise ValueError('truncated JSON body')
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError('expected a JSON object')
        return payload

    def send_json(self, status, body):
        encoded = json.dumps(body, ensure_ascii=True).encode('ascii')
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def problem(self, status, error, detail):
        self.send_json(status, {'error': error, 'detail': detail})

    def query(self, name):
        values = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        if values.keys() != {name} or len(values[name]) != 1 or not values[name][0]:
            raise ValueError(f'expected one {name} query parameter')
        return values[name][0]


class ScreenHandler(JsonHandler):
    def deliver(self, envelope):
        return emit_card(self.server.store, envelope)

    def do_POST(self):
        if self.path not in (
            '/deliver', '/settle', '/read-word', '/carry-register',
        ):
            self.problem(404, 'unknown_route', self.path)
            return
        try:
            payload = self.read_json()
            if self.path == '/deliver':
                outcome = self.deliver(payload)
            elif self.path == '/settle':
                outcome = settle_attempt(self.server.store, payload)
            elif self.path == '/read-word':
                outcome = read_displayed_word(
                    self.server.store, payload['number'], payload['emission'], payload['word'],
                )
            else:
                outcome = register_carry(
                    self.server.store, payload['session'], payload['from'], payload['to'],
                    payload['policy'], bool(payload['cutoff']),
                )
        except KeyError as error:
            self.problem(400, 'invalid_body', f'missing field: {error.args[0]}')
        except ValueError as error:
            self.problem(400, 'invalid_delivery', str(error))
        except (AttemptConflict, ReadConflict) as error:
            self.problem(409, 'attempt_conflict', str(error))
        except BusinessError as error:
            self.problem(error.status, error.code, str(error))
        else:
            if outcome is None:
                self.close_connection = True
            else:
                self.send_json(200, outcome)

    def do_GET(self):
        path = urlsplit(self.path).path
        try:
            if path == '/history':
                session = self.query('session')
                with self.server.store.read() as connection:
                    records = list_session_emissions(connection, session)
                self.send_json(200, {'session': session, 'emissions': [item.as_dict() for item in records]})
            elif path == '/emission':
                self._get_emission()
            elif path == '/read-history':
                session = self.query('session')
                with self.server.store.read() as connection:
                    reads = list_session_reads(connection, session)
                self.send_json(200, {'session': session, 'reads': reads})
            else:
                self.problem(404, 'unknown_route', path)
        except ValueError as error:
            self.problem(400, 'invalid_query', str(error))

    def _get_emission(self):
        emission = self.query('emission')
        prefix, _, number = emission.partition('-')
        if prefix != 'E' or not number.isascii() or not number.isdecimal():
            raise ValueError('invalid emission identifier')
        sequence = int(number)
        if not 1 <= sequence <= 2**63 - 1 or emission != f'E-{sequence}':
            raise ValueError('invalid emission identifier')
        with self.server.store.read() as connection:
            record = load_emission(connection, sequence)
        if record is None:
            self.problem(404, 'unknown_emission', emission)
        else:
            self.send_json(200, record.as_dict())


def serve_screen(store, port=0, handler=ScreenHandler):
    store.initialize()
    server = ThreadingHTTPServer((LOOPBACK, port), handler)
    server.store = store
    return server


@contextmanager
def running_server(server):
    worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    try:
        worker.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            worker.join()
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description='Run the reading screen on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8091)
    args = parser.parse_args()
    with serve_screen(ScreenStore(args.db), args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
