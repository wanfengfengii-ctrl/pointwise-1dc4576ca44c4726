from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from urllib.parse import urlencode
from unittest import TestCase

from display.http_screen import ScreenClient, ScreenHandler, json_call, running_server, serve_screen
from display.screen_store import ScreenStore
from sessions.console_store import ConsoleStore
from sessions.http_api import serve_console


WORDS = [
    {'word': 'repeat', 'text': '重读', 'position': 1},
    {'word': 'slow', 'text': '放慢', 'position': 2},
]


class DeliveryStep:
    def __init__(self, stage, pause):
        self.stage = stage
        self.pause = pause
        self.arrived = Event()
        self.release = Event()
        self.envelope = None

    def proceed(self):
        self.arrived.set()
        if not self.pause:
            return False
        if not self.release.wait(8):
            raise RuntimeError('test did not release the paused delivery')
        return True


class ScreenSchedule:
    def __init__(self):
        self.lock = Lock()
        self.steps = {}

    def arrange(self, dispatch, stage, pause=False):
        step = DeliveryStep(stage, pause)
        with self.lock:
            if dispatch in self.steps:
                raise ValueError('dispatch already has a scheduled delivery')
            self.steps[dispatch] = step
        return step

    def take(self, dispatch):
        with self.lock:
            return self.steps.pop(dispatch, None)


class ScheduledScreenHandler(ScreenHandler):
    def deliver(self, envelope):
        step = self.server.schedule.take(envelope['dispatch'])
        if step is None:
            return super().deliver(envelope)
        step.envelope = envelope
        if step.stage == 'before' and not step.proceed():
            return None
        outcome = super().deliver(envelope)
        if step.stage == 'after' and not step.proceed():
            return None
        return outcome


class ReadingTest(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.console_store = ConsoleStore(directory / 'console.sqlite3')
        self.screen_store = ScreenStore(directory / 'screen.sqlite3')
        self.schedule = ScreenSchedule()
        self.servers = self.enterContext(ExitStack())
        self.start_services()

    def start_services(self):
        screen = serve_screen(self.screen_store, handler=ScheduledScreenHandler)
        screen.schedule = self.schedule
        self.screen_port = self.servers.enter_context(running_server(screen))
        console = serve_console(self.console_store, ScreenClient(self.screen_port))
        self.console_port = self.servers.enter_context(running_server(console))

    def restart(self):
        self.servers.close()
        self.start_services()

    def console(self, path, body=None, status=200):
        actual, result = json_call(self.console_port, path, body)
        self.assertEqual(actual, status, result)
        return result

    def screen(self, path, body=None, status=200):
        actual, result = json_call(self.screen_port, path, body)
        self.assertEqual(actual, status, result)
        return result

    def publish(self, proof='Saturday', words=None, status=200):
        return self.console('/publish', {'proof': proof, 'words': WORDS if words is None else words}, status)

    def open(self, session, version, *cards, status=200):
        segments = [
            {'segment': f'segment-{index}', 'cards': [card]}
            for index, card in enumerate(cards, start=1)
        ]
        return self.console('/open', {'session': session, 'version': version, 'segments': segments}, status)

    def prepare(self, *cards):
        version = self.publish()['version']
        return self.open('reading', version, *cards)

    def request(self, number, card, word, status=200):
        return self.console('/request', {'number': number, 'card': card, 'word': word}, status)

    def withdraw(self, number, request, status=200):
        return self.console('/withdraw', {'number': number, 'request': request}, status)

    def preview(self, card, status=200):
        return self.console('/preview', {'card': card}, status)

    def emit(self, number, card, status=200):
        return self.console('/emit', {'number': number, 'card': card}, status)

    def lookup(self, number, status=200):
        return self.console('/lookup?' + urlencode({'number': number}), status=status)

    def history(self, session='reading'):
        return self.screen('/history?' + urlencode({'session': session}))['emissions']

    def close(self, number='close-reading', session='reading', status=200):
        return self.console('/close', {'number': number, 'session': session}, status)

    def report(self, report, status=200):
        return self.console('/report?' + urlencode({'report': report}), status=status)


def texts(result):
    return [word['text'] for word in result['words']]


def covered(result):
    return [entry['request'] for entry in result['coverage']]
