import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode

from display.http_screen import ScreenClient, json_call, running_server, serve_screen
from display.screen_store import ScreenStore
from sessions.console_store import ConsoleStore
from sessions.http_api import serve_console


def run_workday(sample, call_console, call_screen):
    published = call_console('/publish', sample['publication'])
    opened = call_console('/open', {**sample['opening'], 'version': published['version']})
    accepted = [call_console('/request', request) for request in sample['requests']]
    preview = call_console('/preview', sample['preview'])
    edits = [
        call_console('/withdraw', sample['withdrawal']),
        call_console('/request', sample['addition']),
    ]
    dispatches = [call_console('/emit', dispatch) for dispatch in sample['dispatches']]
    numbers = [item['number'] for item in sample['requests']] + [sample['addition']['number']]
    requests = [call_console('/lookup?' + urlencode({'number': number})) for number in numbers]
    history = call_screen('/history?' + urlencode({'session': opened['session']}))['emissions']
    closed = call_console('/close', sample['closing'])
    frozen = call_console('/report?' + urlencode({'report': closed['report']}))
    return {
        'published': published, 'opened': opened, 'accepted': accepted, 'preview': preview,
        'edits': edits, 'dispatches': dispatches, 'requests': requests, 'history': history,
        'closed': closed, 'report': frozen,
    }


def _checked_call(port, path, body=None):
    status, result = json_call(port, path, body)
    if status != 200:
        raise RuntimeError(f'{path} returned HTTP {status}: {result}')
    return result


def main():
    parser = argparse.ArgumentParser(description='Run a reading workday against temporary SQLite stores')
    parser.add_argument('--sample', type=Path, default=Path(__file__).parent / 'samples' / 'saturday.json')
    args = parser.parse_args()
    sample = json.loads(args.sample.read_text(encoding='utf-8'))
    with ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory()))
        screen = serve_screen(ScreenStore(directory / 'screen.sqlite3'))
        screen_port = stack.enter_context(running_server(screen))
        console = serve_console(ConsoleStore(directory / 'console.sqlite3'), ScreenClient(screen_port))
        console_port = stack.enter_context(running_server(console))
        result = run_workday(
            sample,
            lambda path, body=None: _checked_call(console_port, path, body),
            lambda path: _checked_call(screen_port, path),
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
