"""Exercise the reading service through public HTTP requests."""
import argparse
import json
from contextlib import contextmanager
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

from display.http_screen import LOOPBACK, ScreenClient, json_call, running_server, serve_screen
from display.screen_store import ScreenStore
from sessions.console_store import ConsoleStore
from sessions.http_api import serve_console


SESSION = "carry-reading"
WORDS = [
    {"word": "slow", "text": "慢读", "position": 1},
    {"word": "repeat", "text": "重读", "position": 2},
]
CARRY = {"number": "T1", "from": "A", "to": "B"}
TARGET = {"number": "D-B", "card": "B"}
CLOSE = {"number": "C1", "session": SESSION}
CASES = ("joined", "cutoff", "empty")


def screen_at(root):
    return running_server(serve_screen(ScreenStore(root / "screen.sqlite3")))


def console_at(root, screen):
    return running_server(serve_console(ConsoleStore(root / "console.sqlite3"), ScreenClient(screen)))


def call(port, path, body=None, expected=(200,)):
    status, result = json_call(port, path, body)
    assert status in expected, (path, status, result, expected)
    return result


def history(screen):
    return call(screen, "/history?session=" + SESSION)["emissions"]


@contextmanager
def relay(target, lose_reply):
    dropped = Event()

    class RelayHandler(BaseHTTPRequestHandler):
        def relay_request(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else None
            headers = {"Content-Type": self.headers["Content-Type"]} if body is not None else {}
            upstream = HTTPConnection(LOOPBACK, target, timeout=12)
            try:
                upstream.request(self.command, self.path, body, headers)
                reply = upstream.getresponse()
                content_type = reply.getheader("Content-Type", "application/json")
                status, data = reply.status, reply.read()
            finally:
                upstream.close()
            if not dropped.is_set() and lose_reply(self.path, status):
                dropped.set()
                self.close_connection = True
                return
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = relay_request
        do_POST = relay_request

        def log_message(self, format, *args):
            pass

    with running_server(ThreadingHTTPServer((LOOPBACK, 0), RelayHandler)) as port:
        yield port, dropped


def prepare(console, paired=False, native=True):
    book = call(console, "/publish", {"proof": "carry-proof", "words": WORDS})
    opening = {"session": SESSION, "version": book["version"],
               "segments": [{"segment": "chorus", "cards": ["A", "B"]}]}
    if paired:
        opening["carry"] = {"from": "A", "to": "B"}
    opened = call(console, "/open", opening)
    members = [("P1", "A", "slow"), ("P2", "A", "repeat")]
    if native:
        members.append(("P3", "B", "repeat"))
    for number, card, word in members:
        call(console, "/request", {"number": number, "card": card, "word": word})
    source = call(console, "/emit", {"number": "D-A", "card": "A"})["emission"]
    assert [row["request"] for row in source["coverage"]] == ["P1", "P2"]
    return source, opened.get("carry_policy")


def close_and_report(console):
    closed = call(console, "/close", CLOSE)
    return closed["report"], call(console, "/report?report=" + closed["report"])


def ordinary(root):
    with screen_at(root) as screen, console_at(root, screen) as console:
        source, _ = prepare(console)
        call(console, "/request", {"number": "P4", "card": "B", "word": "repeat"})
        target = call(console, "/emit", TARGET)["emission"]
        assert [word["word"] for word in target["words"]] == ["repeat"]
        assert [row["request"] for row in target["coverage"]] == ["P3", "P4"]
        p2 = call(console, "/lookup?number=P2")
        assert (p2["status"], p2["emission"]) == ("fulfilled", source["emission"])
        report_id, report = close_and_report(console)
        assert report["emissions"] == history(screen) == [source, target]
        assert report["requests"][1] == p2
    with screen_at(root) as screen, console_at(root, screen) as console:
        assert call(console, "/report?report=" + report_id) == report
    print(json.dumps({"case": "ordinary", "target": target, "original_p2": p2}, ensure_ascii=False))


def sources(records):
    pairs = {(entry["request"], entry["card"]) for entry in records}
    assert len(records) == len(pairs), records
    return pairs


def assert_read(receipt, emission, word, expected):
    assert (receipt["card"], receipt["emission"], receipt["word"]) == (
        emission["card"], emission["emission"], word)
    assert sources(receipt["coverage"]) == expected, receipt


def paired(root, case):
    with screen_at(root) as screen:
        with console_at(root, screen) as console:
            source, policy = prepare(console, paired=True, native=case != "empty")
            assert policy in ("on_accept", "on_target"), policy
            assert call(console, "/lookup?number=P2")["status"] == "pending_read"
            slow = {"number": "W1", "emission": source["emission"], "word": "slow"}
            repeat = {"number": "W2", "emission": source["emission"], "word": "repeat"}
            first = call(screen, "/read-word", slow)
            assert_read(first, source, "slow", {("P1", "A")})
            if case == "empty":
                second = call(screen, "/read-word", repeat)
            else:
                second = None
            if case == "cutoff":
                with relay(console, lambda path, status: path == "/carry" and status == 200) as (port, dropped):
                    try:
                        json_call(port, "/carry", CARRY)
                    except RemoteDisconnected:
                        assert dropped.is_set()
                    else:
                        raise AssertionError("expected the successful carry reply to be dropped")
            else:
                call(console, "/carry", CARRY)
        assert history(screen) == [source]
        if case == "cutoff":
            if policy == "on_accept":
                call(screen, "/read-word", repeat, expected=(409,))
            else:
                second = call(screen, "/read-word", repeat)
        if second is not None:
            assert_read(second, source, "repeat", {("P2", "A")})

    with screen_at(root) as screen, relay(
        screen, lambda path, status: case == "joined" and status == 200 and len(history(screen)) == 2
    ) as (wire, dropped), console_at(root, wire) as console:
        carry = call(console, "/carry", CARRY)
        assert carry["status"] == "accepted" and carry["policy"] == policy, carry
        call(console, "/close", CLOSE, expected=(409,))
        call(console, "/emit", TARGET, expected=(200, 202))
        if case == "joined":
            assert dropped.is_set(), "the screen reply after B became visible was not dropped"

    with screen_at(root) as screen, console_at(root, screen) as console:
        assert call(console, "/carry", CARRY) == carry
        call(console, "/carry", {**CARRY, "to": "A"}, expected=(409,))
        assert call(screen, "/read-word", slow) == first
        call(screen, "/read-word", {**slow, "word": "repeat"}, expected=(409,))
        result = call(console, "/emit", TARGET)
        transferred = [] if second is not None else ["P2"]
        reads = {"P1": first, "P2": second}
        if case == "empty":
            assert result["status"] == "empty" and "emission" not in result, result
            assert history(screen) == [source]
        else:
            target = result["emission"]
            expected = {("P3", "B")} | {(number, "A") for number in transferred}
            assert [word["word"] for word in target["words"]] == ["repeat"]
            assert sources(target["coverage"]) == expected
            assert history(screen) == [source, target]
            assert call(console, "/lookup?number=P3")["status"] == "pending_read"
            call(console, "/close", CLOSE, expected=(409,))
            if transferred:
                call(screen, "/read-word", repeat, expected=(409,))
            target_read = {"number": "W3", "emission": target["emission"], "word": "repeat"}
            last = call(screen, "/read-word", target_read)
            assert_read(last, target, "repeat", expected)
            for number, _ in expected:
                reads[number] = last
        for number, receipt in reads.items():
            lookup = call(console, "/lookup?number=" + number)
            assert lookup["status"] == "fulfilled" and lookup["read"] == receipt, lookup
        report_id, report = close_and_report(console)
        assert report["emissions"] == history(screen)
        assert report["carry"]["transferred"] == transferred
        assert {row["number"]: row["read"] for row in report["requests"]} == reads
    with screen_at(root) as screen, console_at(root, screen) as console:
        assert call(console, "/report?report=" + report_id) == report
    print(json.dumps({"case": case, "policy": policy, "report": report}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feature", action="store_true", help="also exercise the new carry flow")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="reading-carry-") as root:
        ordinary(Path(root))
    if args.feature:
        for case in CASES:
            with TemporaryDirectory(prefix="reading-carry-") as root:
                paired(Path(root), case)


if __name__ == "__main__":
    main()
