import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import ring_doorbell

from simplemonitor.Monitors.ring import MonitorRingDoorbell


class TestMonitorRingDoorbell(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.cache_file = Path(self._tmpdir.name) / "ring_token.cache"
        self.base_config = {
            "device_name": "Front Door",
            "username": "user@example.com",
            "password": "secret",
            "cache_file": str(self.cache_file),
        }

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def _write_cache(self) -> None:
        self.cache_file.write_text(json.dumps({"access_token": "tok"}))

    def _make_mock_ring(
        self,
        doorbells: list | None = None,
        stickup_cams: list | None = None,
    ) -> MagicMock:
        devices = SimpleNamespace(
            doorbells=doorbells or [],
            stickup_cams=stickup_cams or [],
        )
        mock_ring = MagicMock()
        mock_ring.async_update_data = AsyncMock()
        mock_ring.devices.return_value = devices
        return mock_ring

    def test_doorbell_battery_ok_with_cached_token(self) -> None:
        self._write_cache()
        mock_auth = MagicMock()
        mock_auth.async_close = AsyncMock()
        mock_ring = self._make_mock_ring(
            doorbells=[SimpleNamespace(name="Front Door", battery_life=80)]
        )

        with (
            patch("ring_doorbell.Auth", return_value=mock_auth) as auth_cls,
            patch("ring_doorbell.Ring", return_value=mock_ring),
        ):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))
            result = mon.run_test()

        self.assertTrue(result)
        self.assertEqual(mon.last_result, "Battery is at 80% (limit: 25%)")
        auth_cls.assert_called_once()
        mock_ring.async_update_data.assert_awaited_once()
        mock_auth.async_close.assert_awaited_once()

    def test_doorbell_battery_low_fails(self) -> None:
        self._write_cache()
        mock_auth = MagicMock()
        mock_auth.async_close = AsyncMock()
        mock_ring = self._make_mock_ring(
            doorbells=[SimpleNamespace(name="Front Door", battery_life=15)]
        )

        with (
            patch("ring_doorbell.Auth", return_value=mock_auth),
            patch("ring_doorbell.Ring", return_value=mock_ring),
        ):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))
            result = mon.run_test()

        self.assertFalse(result)
        self.assertEqual(mon.last_result, "Battery is at 15% (limit: 25%)")
        mock_auth.async_close.assert_awaited_once()

    def test_camera_device_type(self) -> None:
        self._write_cache()
        config = dict(
            self.base_config, device_type="camera", device_name="Backyard Cam"
        )
        mock_auth = MagicMock()
        mock_auth.async_close = AsyncMock()
        mock_ring = self._make_mock_ring(
            stickup_cams=[SimpleNamespace(name="Backyard Cam", battery_life=60)]
        )

        with (
            patch("ring_doorbell.Auth", return_value=mock_auth),
            patch("ring_doorbell.Ring", return_value=mock_ring),
        ):
            mon = MonitorRingDoorbell("ring_cam", config)
            result = mon.run_test()

        self.assertTrue(result)
        self.assertEqual(mon.last_result, "Battery is at 60% (limit: 25%)")

    def test_none_battery_life_fails(self) -> None:
        self._write_cache()
        mock_auth = MagicMock()
        mock_auth.async_close = AsyncMock()
        mock_ring = self._make_mock_ring(
            doorbells=[SimpleNamespace(name="Front Door", battery_life=None)]
        )

        with (
            patch("ring_doorbell.Auth", return_value=mock_auth),
            patch("ring_doorbell.Ring", return_value=mock_ring),
        ):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))
            result = mon.run_test()

        self.assertFalse(result)
        self.assertIn("No battery level", mon.last_result)

    def test_missing_device_fails(self) -> None:
        self._write_cache()
        mock_auth = MagicMock()
        mock_auth.async_close = AsyncMock()
        mock_ring = self._make_mock_ring(doorbells=[])

        with (
            patch("ring_doorbell.Auth", return_value=mock_auth),
            patch("ring_doorbell.Ring", return_value=mock_ring),
        ):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))
            result = mon.run_test()

        self.assertFalse(result)
        self.assertEqual(mon.last_result, "Could not find doorbell named Front Door")

    def test_init_fetches_token_without_cache(self) -> None:
        mock_auth = MagicMock()
        mock_auth.async_fetch_token = AsyncMock(return_value={"access_token": "new"})
        mock_auth.async_close = AsyncMock()

        with patch("ring_doorbell.Auth", return_value=mock_auth):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))

        mock_auth.async_fetch_token.assert_awaited_once_with(
            "user@example.com", "secret"
        )
        mock_auth.async_close.assert_awaited_once()
        self.assertIs(mon._ring_auth, mock_auth)

    def test_init_handles_2fa_required(self) -> None:
        mock_auth = MagicMock()
        mock_auth.async_fetch_token = AsyncMock(
            side_effect=ring_doorbell.Requires2FAError
        )
        mock_auth.async_close = AsyncMock()

        with patch("ring_doorbell.Auth", return_value=mock_auth):
            mon = MonitorRingDoorbell("ring", dict(self.base_config))
            result = mon.run_test()

        self.assertIsNone(mon._ring_auth)
        self.assertFalse(result)
        self.assertIn("Not authenticated", mon.last_result)
        mock_auth.async_close.assert_awaited_once()
