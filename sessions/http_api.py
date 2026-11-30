import argparse
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit

from catalog.publish import publish_wordbook
from catalog.versions import load_wordbook
from display.http_screen import LOOPBACK, JsonHandler, ScreenClient
from requests.dispatch import dispatch_card
from requests.intake import submit_request
from requests.membership import preview_card
from requests.withdrawal import withdraw_request
from review.lookup import lookup_operation
from review.receipts import load_frozen_report
from sessions.carry import apply_carry
from sessions.closing import close_reading
from sessions.console_store import BusinessError, ConsoleStore, identifier
from sessions.opening import open_reading


POST_ROUTES = {
    '/publish': (publish_wordbook, {'proof', 'words'}),
    '/open': (open_reading, {'session', 'version', 'segments', 'carry'}),
    '/request': (submit_request, {'number', 'card', 'word'}),
    '/withdraw': (withdraw_request, {'number', 'request'}),
    '/preview': (preview_card, {'card'}),
    '/carry': (apply_carry, {'number', 'from', 'to'}),
    '/emit': (dispatch_card, {'number', 'card'}),
    '/close': (close_reading, {'session', 'number'}),
}


class ConsoleHandler(JsonHandler):
    def _result(self, result):
        status = 202 if result.get('status') == 'pending' else 200
        self.send_json(status, result)

    def do_POST(self):
        route = POST_ROUTES.get(self.path)
        if route is None:
            self.problem(404, 'unknown_route', self.path)
            return
        action, fields = route
        try:
            payload = self.read_json()
            if self.path == '/open':
                if not payload.keys() <= fields:
                    raise ValueError('expected fields: ' + ', '.join(sorted(fields)))
                arguments = (self.server.store,)
                kwargs = payload
            elif self.path == '/carry':
                if fields != payload.keys():
                    raise ValueError('expected fields: ' + ', '.join(sorted(fields)))
                arguments = (self.server.store, self.server.screen)
                kwargs = {
                    'number': payload['number'],
                    'from_card': payload['from'],
                    'to_card': payload['to'],
                }
            else:
                if fields != payload.keys():
                    raise ValueError('expected fields: ' + ', '.join(sorted(fields)))
                arguments = (self.server.store,)
                if self.path in ('/emit', '/close'):
                    arguments += (self.server.screen,)
                kwargs = payload
            self._result(action(*arguments, **kwargs))
        except BusinessError as error:
            self.problem(error.status, error.code, str(error))
        except ValueError as error:
            self.problem(400, 'invalid_body', str(error))

    def do_GET(self):
        path = urlsplit(self.path).path
        store = self.server.store
        try:
            if path == '/lookup':
                self._result(lookup_operation(store, self.server.screen, self.query('number')))
            elif path == '/report':
                self._result(load_frozen_report(store, self.query('report')))
            elif path == '/wordbook':
                version = identifier(self.query('version'), 'version')
                with store.read() as connection:
                    book = load_wordbook(connection, version)
                self._result(book.as_dict())
            else:
                self.problem(404, 'unknown_route', path)
        except BusinessError as error:
            self.problem(error.status, error.code, str(error))
        except ValueError as error:
            self.problem(400, 'invalid_query', str(error))


def serve_console(store, screen, port=0):
    store.initialize()
    server = ThreadingHTTPServer((LOOPBACK, port), ConsoleHandler)
    server.store = store
    server.screen = screen
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the reading console on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8090)
    parser.add_argument('--screen-port', type=int, default=8091)
    args = parser.parse_args()
    with serve_console(ConsoleStore(args.db), ScreenClient(args.screen_port), args.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
