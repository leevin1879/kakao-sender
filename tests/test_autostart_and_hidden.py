"""Unit tests for autostart, single instance socket, and hidden mode."""
import socket
import sys
import unittest
from unittest.mock import MagicMock, patch

import kakao_sender
from config import APP_VERSION
import login_window


class AutostartAndHiddenTests(unittest.TestCase):
    def test_launched_by_autostart_flags(self):
        cases = [
            (["KakaoSender.exe", "--autostart"], True),
            (["KakaoSender.exe", "--hidden"], True),
            (["KakaoSender.exe", "--minimized"], True),
            (["KakaoSender.exe", "-hidden"], True),
            (["KakaoSender.exe", "/autostart"], True),
            (["KakaoSender.exe"], False),
            (["KakaoSender.exe", "--other-arg"], False),
        ]
        for argv, expected in cases:
            with patch.object(sys, "argv", argv):
                self.assertEqual(kakao_sender._launched_by_autostart(), expected, f"Failed for {argv}")

    def test_single_instance_acquisition_and_duplicate(self):
        # Bind the test port temporarily
        test_port = kakao_sender.SINGLE_INSTANCE_PORT
        # First acquisition should succeed
        s1 = kakao_sender._check_and_acquire_single_instance(autostart_launch=True)
        self.assertIsNotNone(s1)
        try:
            # Second acquisition with autostart should exit 0 without exception
            with self.assertRaises(SystemExit) as ctx:
                kakao_sender._check_and_acquire_single_instance(autostart_launch=True)
            self.assertEqual(ctx.exception.code, 0)
        finally:
            s1.close()

    def test_login_window_hidden_mode(self):
        root = MagicMock()
        mock_tray = MagicMock()

        with patch("login_window.PreLoginAgent") as mock_agent_cls, \
             patch("tray.TrayIcon", return_value=mock_tray), \
             patch.object(login_window.LoginWindow, "_build_ui"), \
             patch("login_window.auto_update_if_available"):
            mock_agent = MagicMock()
            mock_agent_cls.return_value = mock_agent

            # When start_hidden=True
            lw = login_window.LoginWindow(root, on_success=MagicMock(), start_hidden=True)
            self.assertTrue(lw.start_hidden)
            root.withdraw.assert_called()
            mock_tray.start.assert_called_once()

            # Calling _show_window should deiconify and mark _user_opened
            self.assertFalse(lw._user_opened)
            lw._show_window()
            self.assertTrue(lw._user_opened)
            root.deiconify.assert_called()

            # Calling _on_window_close should withdraw back to tray
            root.withdraw.reset_mock()
            lw._on_window_close()
            root.withdraw.assert_called_once()
            self.assertFalse(lw._user_opened)

            # Calling _cancel should stop tray and agent
            lw._cancel()
            mock_tray.stop.assert_called_once()
            mock_agent.stop.assert_called()


if __name__ == "__main__":
    unittest.main()
