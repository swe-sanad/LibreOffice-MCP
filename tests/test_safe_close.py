# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Sanad Arousi
"""Offline unit tests for main-thread safe document close and Safe Mode checks."""

import os
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mcp"))

from loconn import core                       # noqa: E402
from loconn.tools import shared_recovery      # noqa: E402


class DisposedException(Exception):
    """Stand-in for com.sun.star.lang.DisposedException."""


class _FakeURL:
    def __init__(self):
        self.Complete = ""
        self.Main = ""
        self.Protocol = ""
        self.Path = ""


class _FakeParser:
    def __init__(self, ok=True):
        self.ok = ok
        self.parsed = []

    def parseStrict(self, url):
        self.parsed.append(url.Complete)
        if self.ok:
            url.Protocol = ".uno:"
            url.Path = url.Complete.split(":", 1)[-1]
        return self.ok, url


class _FakeSmgr:
    def __init__(self, parser=None, path_settings=None):
        self.parser = parser or _FakeParser()
        self.path_settings = path_settings

    def createInstanceWithContext(self, service, _ctx):
        if service == "com.sun.star.util.URLTransformer":
            return self.parser
        if service == "com.sun.star.util.PathSettings" and self.path_settings is not None:
            return self.path_settings
        raise RuntimeError("unexpected service: %s" % service)


class _FakeWindow:
    def __init__(self, visible=True):
        self._visible = visible

    def isVisible(self):
        return self._visible


class _FakeDispatcher:
    def __init__(self, on_dispatch=None):
        self.calls = []
        self._on_dispatch = on_dispatch

    def dispatch(self, url, args):
        self.calls.append((url.Complete, args))
        if self._on_dispatch:
            self._on_dispatch(url, args)


class _FakeFrame:
    def __init__(self, win=None, dispatcher=None):
        self._win = win
        self._dispatcher = dispatcher
        self.queries = []

    def getContainerWindow(self):
        return self._win

    def queryDispatch(self, url, target, flags):
        self.queries.append((url.Complete, target, flags))
        return self._dispatcher

    def activate(self):
        pass


class _FakeController:
    def __init__(self, frame=None):
        self._frame = frame

    def getFrame(self):
        return self._frame


class _FakeDoc:
    def __init__(self, controller=None, url="file:///tmp/demo.odt", title="demo.odt",
                 modified=True, on_is_modified=None):
        self._controller = controller
        self._url = url
        self._title = title
        self._modified = modified
        self._on_is_modified = on_is_modified
        self.events = []
        self.close_calls = []

    def getCurrentController(self):
        return self._controller

    def getURL(self):
        return self._url

    def getTitle(self):
        return self._title

    def setModified(self, flag):
        self._modified = bool(flag)
        self.events.append(("setModified", bool(flag)))

    def isModified(self):
        if self._on_is_modified:
            return self._on_is_modified()
        return self._modified

    def hasLocation(self):
        return bool(self._url)

    def close(self, deliver):
        self.close_calls.append(deliver)
        self.events.append(("close", deliver))


class _FakeDesktop:
    def __init__(self):
        self.loaded = []

    def loadComponentFromURL(self, url, target, flags, props):
        self.loaded.append((url, target, flags, props))
        return _FakeDoc(url=url, title="reopened.odt", modified=False)


class SafeCloseTest(unittest.TestCase):
    def test_visible_gui_doc_dispatches_close_on_main_thread(self):
        open_list = []
        parser = _FakeParser(ok=True)
        smgr = _FakeSmgr(parser=parser)
        poll_count = [0]

        def on_dispatch(_url, _args):
            # Simulate async close completing on the 2nd poll
            pass

        disp = _FakeDispatcher(on_dispatch=on_dispatch)
        frame = _FakeFrame(win=_FakeWindow(visible=True), dispatcher=disp)
        doc = _FakeDoc(controller=_FakeController(frame), modified=True)
        open_list.append(doc)

        def fake_open_docs():
            poll_count[0] += 1
            return list(open_list) if poll_count[0] < 2 else []

        with mock.patch.object(core, "_connect", return_value={"smgr": smgr, "ctx": object()}), \
             mock.patch.object(core, "_uno_struct", side_effect=lambda _t: _FakeURL()), \
             mock.patch.object(core, "_open_docs", side_effect=fake_open_docs):
            mode = core._close_doc_safe(doc, timeout=1.0)

        self.assertEqual(mode, "dispatch")
        self.assertEqual(doc.events[0], ("setModified", False))
        self.assertEqual(parser.parsed, [".uno:CloseDoc"])
        self.assertEqual(frame.queries, [(".uno:CloseDoc", "_self", 0)])
        self.assertEqual(disp.calls, [(".uno:CloseDoc", ())])
        self.assertEqual(doc.close_calls, [])
        self.assertGreaterEqual(poll_count[0], 2)

    def test_visible_gui_doc_treats_disposed_exception_as_closed(self):
        parser = _FakeParser(ok=True)
        smgr = _FakeSmgr(parser=parser)
        disp = _FakeDispatcher()
        frame = _FakeFrame(win=_FakeWindow(visible=True), dispatcher=disp)

        def raise_disposed():
            raise DisposedException("component already disposed")

        doc = _FakeDoc(controller=_FakeController(frame), on_is_modified=raise_disposed)

        with mock.patch.object(core, "_connect", return_value={"smgr": smgr, "ctx": object()}), \
             mock.patch.object(core, "_uno_struct", side_effect=lambda _t: _FakeURL()), \
             mock.patch.object(core, "_open_docs", return_value=[doc]):
            mode = core._close_doc_safe(doc, timeout=1.0)

        self.assertEqual(mode, "dispatch")
        self.assertEqual(doc.close_calls, [])

    def test_urp_bridge_disposed_falls_back_instead_of_claiming_clean_close(self):
        parser = _FakeParser(ok=True)
        smgr = _FakeSmgr(parser=parser)
        disp = _FakeDispatcher()
        frame = _FakeFrame(win=_FakeWindow(visible=True), dispatcher=disp)

        def raise_bridge_lost():
            raise DisposedException("Binary URP bridge already disposed")

        doc = _FakeDoc(controller=_FakeController(frame), on_is_modified=raise_bridge_lost)

        with mock.patch.object(core, "_connect", return_value={"smgr": smgr, "ctx": object()}), \
             mock.patch.object(core, "_uno_struct", side_effect=lambda _t: _FakeURL()), \
             mock.patch.object(core, "_open_docs", return_value=[doc]):
            mode = core._close_doc_safe(doc, timeout=1.0)

        self.assertEqual(mode, "close")
        self.assertEqual(doc.close_calls, [False])

    def test_hidden_or_headless_doc_falls_back_to_close(self):
        cases = [
            ("hidden_window", _FakeController(_FakeFrame(win=_FakeWindow(visible=False)))),
            ("no_controller", None),
            ("no_frame", _FakeController(None)),
            ("no_dispatcher", _FakeController(_FakeFrame(win=_FakeWindow(visible=True), dispatcher=None))),
        ]
        parser = _FakeParser(ok=True)
        smgr = _FakeSmgr(parser=parser)
        for label, ctrl in cases:
            with self.subTest(label=label):
                doc = _FakeDoc(controller=ctrl)
                with mock.patch.object(core, "_connect", return_value={"smgr": smgr, "ctx": object()}), \
                     mock.patch.object(core, "_uno_struct", side_effect=lambda _t: _FakeURL()):
                    mode = core._close_doc_safe(doc, timeout=0.2)
                self.assertEqual(mode, "close")
                self.assertEqual(doc.close_calls, [False])

    def test_dispatch_timeout_falls_back_to_close(self):
        parser = _FakeParser(ok=True)
        smgr = _FakeSmgr(parser=parser)
        disp = _FakeDispatcher()
        frame = _FakeFrame(win=_FakeWindow(visible=True), dispatcher=disp)
        doc = _FakeDoc(controller=_FakeController(frame))

        with mock.patch.object(core, "_connect", return_value={"smgr": smgr, "ctx": object()}), \
             mock.patch.object(core, "_uno_struct", side_effect=lambda _t: _FakeURL()), \
             mock.patch.object(core, "_open_docs", return_value=[doc]):
            mode = core._close_doc_safe(doc, timeout=0.06)

        self.assertEqual(mode, "close")
        self.assertEqual(disp.calls, [(".uno:CloseDoc", ())])
        self.assertEqual(doc.close_calls, [False])

    def test_checkpoint_restore_calls_close_doc_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            ckpt_dir = pathlib.Path(tmp) / "ckpts"
            ckpt_dir.mkdir()
            src = ckpt_dir / "snap.odt"
            src.write_bytes(b"checkpoint-bytes")
            dst = pathlib.Path(tmp) / "live.odt"
            dst.write_bytes(b"old-bytes")

            doc = _FakeDoc(url=str(dst), title="live.odt")
            desktop = _FakeDesktop()
            fake_unohelper = mock.MagicMock()
            fake_unohelper.fileUrlToSystemPath.side_effect = lambda u: u

            with mock.patch.dict(sys.modules, {"unohelper": fake_unohelper}), \
                 mock.patch.object(shared_recovery, "_checkpoint_dir", return_value=str(ckpt_dir)), \
                 mock.patch.object(shared_recovery, "_select_doc", return_value=doc), \
                 mock.patch.object(shared_recovery, "_close_doc_safe", return_value="dispatch") as m_close, \
                 mock.patch.object(shared_recovery, "_desktop", return_value=desktop), \
                 mock.patch.object(shared_recovery, "_to_url", side_effect=lambda p: "file://" + p), \
                 mock.patch.object(shared_recovery, "_doc_info", return_value={"title": "live.odt"}):
                res = shared_recovery.tool_checkpoint_document(
                    {"action": "restore", "checkpoint_id": "snap.odt"})

            m_close.assert_called_once_with(doc)
            self.assertEqual(doc.close_calls, [])
            self.assertEqual(dst.read_bytes(), b"checkpoint-bytes")
            self.assertEqual(res["from_checkpoint"], "snap.odt")


class SafeModeDetectionTest(unittest.TestCase):
    def test_lo_health_flags_safe_mode_marker_from_path_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = pathlib.Path(tmp) / "user"
            cfg_dir = user_dir / "config"
            cfg_dir.mkdir(parents=True)
            marker = user_dir / "SafeMode"
            marker.mkdir()

            ps = types.SimpleNamespace(UserConfig=str(cfg_dir))
            smgr = _FakeSmgr(path_settings=ps)
            fake_state = {"transport": "socket", "smgr": smgr, "ctx": object(), "desktop": object()}

            with mock.patch.dict(shared_recovery._state, fake_state, clear=False), \
                 mock.patch.dict(os.environ, {"APPDATA": str(pathlib.Path(tmp) / "no_appdata")}, clear=False), \
                 mock.patch.object(shared_recovery, "_connect", return_value=fake_state), \
                 mock.patch.object(shared_recovery, "_open_docs", return_value=[]), \
                 mock.patch.object(shared_recovery, "_recovery_state",
                                   return_value={"crashed": False, "autosave_enabled": True, "pending": []}), \
                 mock.patch.object(shared_recovery, "_find_safe_mode_window", return_value=False):
                report = shared_recovery.tool_lo_health({})

            self.assertEqual(report["safe_mode_marker"], os.path.normpath(str(marker)))
            self.assertFalse(report["safe_mode_dialog"])
            self.assertFalse(report["healthy"])
            self.assertTrue(any("SafeMode marker" in p for p in report["problems"]))

    def test_lo_health_flags_safe_mode_dialog_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_state = {"transport": "socket", "smgr": None, "ctx": None, "desktop": object()}
            with mock.patch.dict(shared_recovery._state, fake_state, clear=False), \
                 mock.patch.dict(os.environ, {"APPDATA": tmp}, clear=False), \
                 mock.patch.object(shared_recovery, "_connect", return_value=fake_state), \
                 mock.patch.object(shared_recovery, "_open_docs", return_value=[]), \
                 mock.patch.object(shared_recovery, "_recovery_state",
                                   return_value={"crashed": False, "autosave_enabled": True, "pending": []}), \
                 mock.patch.object(shared_recovery, "_find_safe_mode_window", return_value=True):
                report = shared_recovery.tool_lo_health({})

            self.assertTrue(report["safe_mode_dialog"])
            self.assertFalse(report["healthy"])
            self.assertTrue(any("LibreOffice (Safe Mode)" in p for p in report["problems"]))

    def test_lo_health_clean_when_no_safe_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _FakeDoc(modified=False, url="")
            fake_state = {"transport": "pipe", "smgr": None, "ctx": None, "desktop": object()}
            with mock.patch.dict(shared_recovery._state, fake_state, clear=False), \
                 mock.patch.dict(os.environ, {"APPDATA": tmp}, clear=False), \
                 mock.patch.object(shared_recovery, "_connect", return_value=fake_state), \
                 mock.patch.object(shared_recovery, "_open_docs", return_value=[doc]), \
                 mock.patch.object(shared_recovery, "_doc_info",
                                   return_value={"title": "ok.odt", "type": "writer", "url": ""}), \
                 mock.patch.object(shared_recovery, "_recovery_state",
                                   return_value={"crashed": False, "autosave_enabled": True, "pending": []}), \
                 mock.patch.object(shared_recovery, "_find_safe_mode_window", return_value=False):
                report = shared_recovery.tool_lo_health({})

            self.assertIsNone(report["safe_mode_marker"])
            self.assertFalse(report["safe_mode_dialog"])
            self.assertTrue(report["healthy"])

    def test_lo_recover_clear_safe_mode_removes_marker_and_refuses_if_dialog_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            user_dir = pathlib.Path(tmp) / "user"
            cfg_dir = user_dir / "config"
            cfg_dir.mkdir(parents=True)
            marker = user_dir / "SafeMode"
            marker.write_text("", encoding="utf-8")

            ps = types.SimpleNamespace(UserConfig=str(cfg_dir))
            smgr = _FakeSmgr(path_settings=ps)
            fake_state = {"transport": "pipe", "smgr": smgr, "ctx": object(), "desktop": object()}
            with mock.patch.dict(shared_recovery._state, fake_state, clear=False), \
                 mock.patch.dict(os.environ, {"APPDATA": str(pathlib.Path(tmp) / "no_appdata")}, clear=False):
                with mock.patch.object(shared_recovery, "_find_safe_mode_window", return_value=True):
                    with self.assertRaises(RuntimeError) as ctx:
                        shared_recovery.tool_lo_recover({"action": "clear_safe_mode"})
                    self.assertIn("Safe Mode", str(ctx.exception))
                    self.assertTrue(marker.exists())

                with mock.patch.object(shared_recovery, "_find_safe_mode_window", return_value=False):
                    res = shared_recovery.tool_lo_recover({"action": "clear_safe_mode"})
                    self.assertEqual(res["count"], 1)
                    self.assertEqual(res["cleared"], [os.path.normpath(str(marker))])
                    self.assertFalse(marker.exists())

    def test_error_messages_mention_safe_mode_and_module_line_caps(self):
        core_src = (ROOT / "mcp" / "loconn" / "core.py").read_text(encoding="utf-8")
        rec_src = (ROOT / "mcp" / "loconn" / "tools" / "shared_recovery.py").read_text(encoding="utf-8")
        self.assertLess(len(core_src.splitlines()), 1200)
        self.assertLess(len(rec_src.splitlines()), 1200)
        self.assertGreaterEqual(core_src.count("LibreOffice (Safe Mode)"), 2)
        self.assertIn("_close_doc_safe", core.__all__)


if __name__ == "__main__":
    unittest.main()
