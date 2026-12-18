"""Tests: Der Server beendet sich, wenn kein Dashboard-Tab mehr offen ist."""

import socket
import threading
import unittest

from server import TabTracker
from tests import test_server   # Modul-Import, damit dessen Tests nicht doppelt laufen


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def tick(self, seconds, tracker=None, step=2.0):
        """Zeit vergehen lassen und dabei wie der Wächter regelmäßig prüfen."""
        stopped = False
        end = self.now + seconds
        while self.now < end:
            self.now = min(end, self.now + step)
            if tracker is not None:
                stopped = tracker.should_stop(step) or stopped
        return stopped


class TabTrackerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.t = TabTracker(grace=10, timeout=150, clock=self.clock)

    def test_never_stops_before_a_tab_connected(self):
        self.assertFalse(self.clock.tick(600, self.t))

    def test_closing_the_dashboard_tab_stops_after_grace(self):
        self.t.seen("tab-aaaaaaaa")
        self.t.closed("tab-aaaaaaaa")
        self.assertFalse(self.clock.tick(8, self.t))
        self.assertTrue(self.clock.tick(4, self.t))

    def test_reload_does_not_stop(self):
        # F5: alter Tab meldet sich ab, die neu geladene Seite meldet sich gleich wieder an
        self.t.seen("tab-aaaaaaaa")
        self.t.closed("tab-aaaaaaaa")
        self.clock.tick(2, self.t)
        self.t.seen("tab-bbbbbbbb")
        self.assertFalse(self.clock.tick(60, self.t))

    def test_runs_until_the_last_dashboard_tab_is_closed(self):
        self.t.seen("tab-aaaaaaaa")
        self.t.seen("tab-bbbbbbbb")
        self.t.closed("tab-aaaaaaaa")
        for _ in range(4):                       # zweiter Dashboard-Tab bleibt offen
            self.assertFalse(self.clock.tick(30, self.t))
            self.t.seen("tab-bbbbbbbb")
        self.t.closed("tab-bbbbbbbb")
        self.assertTrue(self.clock.tick(12, self.t))

    def test_crashed_browser_stops_after_timeout(self):
        self.t.seen("tab-aaaaaaaa")              # danach kein Lebenszeichen, keine Abmeldung
        self.assertFalse(self.clock.tick(140, self.t))
        self.assertTrue(self.clock.tick(30, self.t))

    def test_heartbeats_keep_it_running(self):
        for _ in range(20):                      # 10 Minuten, Lebenszeichen alle 30 s
            self.t.seen("tab-aaaaaaaa")
            self.assertFalse(self.clock.tick(30, self.t))

    def test_sleeping_computer_is_not_silence(self):
        self.t.seen("tab-aaaaaaaa")
        self.clock.tick(4, self.t)
        self.clock.now += 3600                   # Rechner schlief eine Stunde
        self.assertFalse(self.t.should_stop(2.0))
        self.assertFalse(self.clock.tick(60, self.t))   # der Tab hat nach dem Aufwachen Zeit
        self.t.seen("tab-aaaaaaaa")
        self.assertFalse(self.clock.tick(20, self.t))


class HeartbeatServerTests(unittest.TestCase):
    setUp = test_server.ServerTests.setUp
    tearDown = test_server.ServerTests.tearDown
    request = test_server.ServerTests.request

    def test_heartbeat_and_closing(self):
        status, _ = self.request("POST", "/api/heartbeat", {"tab": "tab-aaaaaaaa"})
        self.assertEqual(status, 200)
        self.assertEqual(self.app.tabs.active(), 1)
        status, _ = self.request("POST", "/api/heartbeat", {"tab": "tab-aaaaaaaa", "closing": True})
        self.assertEqual(status, 200)
        self.assertEqual(self.app.tabs.active(), 0)

    def test_heartbeat_needs_token_and_valid_tab(self):
        status, _ = self.request("POST", "/api/heartbeat", {"tab": "tab-aaaaaaaa"},
                                 {"X-Dashboard-Token": "falsch"})
        self.assertEqual(status, 401)
        status, _ = self.request("POST", "/api/heartbeat", {"tab": "x"})
        self.assertEqual(status, 409)
        self.assertEqual(self.app.tabs.active(), 0)   # fremde Anfragen zählen nicht als Tab

    def test_watchdog_shuts_server_down_and_frees_port(self):
        import dashboard
        self.app.tabs = TabTracker(grace=0.2, timeout=150)
        stopped = threading.Event()
        dashboard.start_tab_watchdog(self.app, self.httpd, stopped, interval=0.05)
        self.request("POST", "/api/heartbeat", {"tab": "tab-aaaaaaaa"})
        self.request("POST", "/api/heartbeat", {"tab": "tab-aaaaaaaa", "closing": True})
        self.assertTrue(stopped.wait(5))
        # wie im echten Betrieb: erst schließen, wenn der Server ganz heruntergefahren ist
        # (shutdown() wartet darauf; ein zweiter Aufruf ist unschädlich)
        self.httpd.shutdown()
        self.httpd.server_close()
        # Port nimmt keine Verbindungen mehr an. (Sofort neu belegen prüfen wir nicht: Linux gibt
        # den Port erst frei, wenn auch die Verbindungen der Testanfragen ganz geschlossen sind –
        # im echten Betrieb endet ohnehin das ganze Programm.)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=5).close()


if __name__ == "__main__":
    unittest.main()
