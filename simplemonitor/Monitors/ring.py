"""
Ring doorbell battery monitoring for SimpleMonitor
"""

import asyncio
import json
from pathlib import Path
from typing import Any, Optional, Sequence, cast

import ring_doorbell

from ..Monitors.monitor import Monitor, register
from ..version import VERSION

RING_USER_AGENT = "SimpleMonitor/{}".format(VERSION)


@register
class MonitorRingDoorbell(Monitor):
    """Monitor the battery life on a Ring doorbell."""

    monitor_type = "ring_doorbell"

    def __init__(self, name: str, config_options: dict) -> None:
        if "gap" not in config_options:
            config_options["gap"] = 21600  # 6 hours
        super().__init__(name, config_options)
        self.device_name = cast(str, self.get_config_option("device_name"))
        self.device_type = cast(
            str, self.get_config_option("device_type", default="doorbell")
        )
        self.minimum_battery = cast(
            int,
            self.get_config_option("minimum_battery", required_type="int", default=25),
        )
        self.ring_username = cast(
            str, self.get_config_option("username", required=True)
        )
        self.ring_password = cast(
            str, self.get_config_option("password", required=True)
        )
        self.cache_file = Path(
            cast(str, self.get_config_option("cache_file", default=".ring_token.cache"))
        )
        self._ring_auth: Optional[ring_doorbell.Auth] = None
        if self.cache_file.is_file():
            self.monitor_logger.info("Using token cache file for Ring")
            self._ring_auth = ring_doorbell.Auth(
                RING_USER_AGENT,
                json.loads(self.cache_file.read_text()),
                self._token_updated,
            )
        else:
            auth = ring_doorbell.Auth(
                RING_USER_AGENT, token_updater=self._token_updated
            )
            try:
                self.monitor_logger.info("Logging in to Ring")
                asyncio.run(self._async_fetch_token(auth))
                self._ring_auth = auth
            except ring_doorbell.Requires2FAError:
                self.monitor_logger.critical("MFA logins are not supported")
            except ring_doorbell.AuthenticationError as err:
                self.monitor_logger.critical("Failed to log in to Ring: %s", err)
        self.ring: Optional[ring_doorbell.Ring] = None

    async def _async_fetch_token(self, auth: ring_doorbell.Auth) -> None:
        try:
            await auth.async_fetch_token(self.ring_username, self.ring_password)
        finally:
            await auth.async_close()

    async def _async_update_ring(
        self, auth: ring_doorbell.Auth, ring: ring_doorbell.Ring
    ) -> None:
        try:
            await ring.async_update_data()
        finally:
            await auth.async_close()

    def _token_updated(self, token: dict[str, Any]) -> None:
        self.cache_file.write_text(json.dumps(token))

    def run_test(self) -> bool:
        if self._ring_auth is None:
            return self.record_fail("Not authenticated with Ring")
        if self.ring is None:
            self.ring = ring_doorbell.Ring(self._ring_auth)
        try:
            asyncio.run(self._async_update_ring(self._ring_auth, self.ring))
        except ring_doorbell.RingError as err:
            return self.record_fail(f"Ring error: {err}")
        devices = self.ring.devices()
        # doorbells combines owned doorbots and shared authorized_doorbots
        if self.device_type == "doorbell":
            doorbells: Sequence[ring_doorbell.RingDoorBell] = devices.doorbells
        elif self.device_type == "camera":
            doorbells = devices.stickup_cams
        else:
            return self.record_fail(f"Unknown device type {self.device_type}")
        for doorbell in doorbells:
            if doorbell.name == self.device_name:
                if doorbell.battery_life is None:
                    return self.record_fail(
                        f"No battery level reported for {self.device_name}"
                    )
                battery = int(doorbell.battery_life)
                if battery < self.minimum_battery:
                    return self.record_fail(
                        f"Battery is at {battery}% (limit: {self.minimum_battery}%)"
                    )
                return self.record_success(
                    f"Battery is at {battery}% (limit: {self.minimum_battery}%)"
                )
        return self.record_fail(
            f"Could not find {self.device_type} named {self.device_name}"
        )
