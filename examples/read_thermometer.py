# SPDX-License-Identifier: MIT
"""Minimal standalone BLE reader and protocol helpers for Livia Ukko LV129B (BBQB1).

Independent, unofficial interoperability example — not affiliated with or endorsed
by any device manufacturer or mobile app developer. Provided "AS IS" without warranty;
see LICENSE.

Requires Python 3.10+ and ``bleak``::

    pip install bleak
    python examples/read_thermometer.py
"""

from __future__ import annotations

import argparse
import asyncio
import struct
import sys
import time
from datetime import datetime
from typing import Any

DEFAULT_NAME = "BBQB1"

SERVICE_FFF0 = "0000fff0-0000-1000-8000-00805f9b34fb"
CHAR_FFF1 = "0000fff1-0000-1000-8000-00805f9b34fb"
CHAR_FFF3 = "0000fff3-0000-1000-8000-00805f9b34fb"
CHAR_FFF4 = "0000fff4-0000-1000-8000-00805f9b34fb"
CHAR_FFF5 = "0000fff5-0000-1000-8000-00805f9b34fb"

CMD_BATTERY = bytes.fromhex("2400000000000024")

DISCONNECTED_RAW = -10  # 0xFFF6 signed 16-bit
MIN_VALID_RAW = -500    # -50.0 C
MAX_VALID_RAW = 5000    # 500.0 C


def _decode_tenths(raw: int) -> float | None:
    """Convert raw tenths-of-Celsius int16 to float, or None if disconnected/out of range."""
    if raw == DISCONNECTED_RAW or not (MIN_VALID_RAW <= raw <= MAX_VALID_RAW):
        return None
    return raw / 10.0


def parse_temperature_packet(data: bytes) -> tuple[float | None, float | None] | None:
    """Decode an 8-byte ``fff5`` notification into ``(internal_c, ambient_c)``.

    Returns ``None`` for non-temperature frames such as the 5-byte ``01 02 03 04 05``
    SDK startup placeholder. Only probe 1 (words 0 and 1) is decoded.
    """
    if len(data) != 8:
        return None
    internal_raw, ambient_raw, _, _ = struct.unpack("<4h", data)
    return _decode_tenths(internal_raw), _decode_tenths(ambient_raw)


def parse_battery_packet(data: bytes) -> tuple[int, int] | None:
    """Decode an 8-byte ``fff1`` battery reply ``24 b1 b2 00 00 00 00 24``."""
    if len(data) != 8 or data[0] != 0x24 or data[7] != 0x24:
        return None
    b1, b2 = data[1], data[2]
    if not (0 <= b1 <= 100 and 0 <= b2 <= 100):
        return None
    return b1, b2


def build_unit_command(celsius: bool = True) -> bytes:
    """Build the 8-byte ``0x23`` LCD display unit command (``°C`` or ``°F``)."""
    unit_byte = 0x00 if celsius else 0x01
    return bytes((0x23, unit_byte, 0x05, 0x00, 0x00, 0x00, 0x00, 0x23))


def build_clear_alarm_command(pos: int) -> bytes:
    """Build the 8-byte ``0x22`` command to clear target alarm slot ``pos`` (1..8)."""
    if not 1 <= pos <= 8:
        raise ValueError(f"Alarm slot pos must be 1..8, got {pos}")
    return bytes((0x22, pos, 0x00, 0x00, 0x00, 0x00, 0x00, 0x22))


def build_set_target_command(pos: int, target_c: float) -> bytes:
    """Build the 8-byte ``0x22`` command to set target temperature (encoded in °F)."""
    if not 1 <= pos <= 8:
        raise ValueError(f"Alarm slot pos must be 1..8, got {pos}")
    target_f = round(target_c * 9.0 / 5.0 + 32.0)
    if not 0 <= target_f <= 0xFFFF:
        raise ValueError(f"Target temperature out of uint16 range: {target_f} F")
    f_lo, f_hi = struct.pack("<H", target_f)
    return bytes((0x22, pos, 0x01, f_lo, f_hi, 0x00, 0x00, 0x22))


def build_cook_control_command(enable: bool, probe: int = 1) -> bytes:
    """Build the 8-byte ``0x28`` cook/buzzer control command."""
    if not 1 <= probe <= 4:
        raise ValueError(f"Probe index must be 1..4, got {probe}")
    return bytes((0x28, probe, 0x01 if enable else 0x00, 0x00, 0x00, 0x00, 0x00, 0x28))


async def _write_command(client: Any, payload: bytes) -> None:
    """Write a command to ``fff4`` without response, falling back to write-with-response."""
    try:
        await client.write_gatt_char(CHAR_FFF4, payload, response=False)
    except Exception:
        await client.write_gatt_char(CHAR_FFF4, payload, response=True)


async def find_thermometer(name: str, scan_time: float) -> str:
    """Scan for a BLE device matching ``name`` and return its address."""
    from bleak import BleakScanner

    print(f"Scanning for BLE device '{name}' ({scan_time:g} s)...")
    devices = await BleakScanner.discover(timeout=scan_time, return_adv=True)
    needle = name.lower()
    matches = [
        (dev, adv)
        for dev, adv in devices.values()
        if needle in (adv.local_name or dev.name or "").lower()
    ]
    if not matches:
        raise RuntimeError(
            f"No BLE device matching '{name}' found. "
            "Make sure the thermometer is powered on, the probe is out of the dock, "
            "and the official Temprobe app is closed."
        )
    matches.sort(key=lambda pair: pair[1].rssi, reverse=True)
    dev, adv = matches[0]
    print(f"Found {adv.local_name or dev.name} at {dev.address} (RSSI {adv.rssi} dBm)")
    return dev.address


async def stream_readings(
    address: str | None,
    name: str,
    scan_time: float,
    celsius: bool,
    battery_interval: float,
) -> None:
    """Connect to the thermometer, run the initialization handshake, and print readings."""
    from bleak import BleakClient

    target_address = address or await find_thermometer(name, scan_time)
    disconnected = asyncio.Event()
    battery_pair: tuple[int, int] | None = None

    def on_disconnect(_client: Any) -> None:
        disconnected.set()

    def on_fff1(_char: Any, data: bytearray) -> None:
        nonlocal battery_pair
        batt = parse_battery_packet(bytes(data))
        if batt is not None:
            battery_pair = batt

    def on_fff3(_char: Any, _data: bytearray) -> None:
        return

    def on_fff5(_char: Any, data: bytearray) -> None:
        temps = parse_temperature_packet(bytes(data))
        if temps is None:
            return
        internal_c, ambient_c = temps
        stamp = datetime.now().strftime("%H:%M:%S")
        int_str = f"{internal_c:5.1f} °C" if internal_c is not None else "  ---  "
        amb_str = f"{ambient_c:5.1f} °C" if ambient_c is not None else "  ---  "
        batt_str = f"{min(battery_pair):3d}% ({battery_pair[0]}/{battery_pair[1]})" if battery_pair else "n/a"
        print(f"[{stamp}] Internal: {int_str} | Ambient: {amb_str} | Battery: {batt_str}", flush=True)

    print(f"Connecting to {target_address}...")
    async with BleakClient(target_address, disconnected_callback=on_disconnect, timeout=15.0) as client:
        await client.start_notify(CHAR_FFF1, on_fff1)
        await client.start_notify(CHAR_FFF3, on_fff3)
        await client.start_notify(CHAR_FFF5, on_fff5)
        await asyncio.sleep(0.4)

        await _write_command(client, build_unit_command(celsius=celsius))
        await asyncio.sleep(0.05)
        for pos in range(1, 9):
            await _write_command(client, build_clear_alarm_command(pos))
            await asyncio.sleep(0.05)
        await _write_command(client, CMD_BATTERY)

        print("Connected and streaming (press Ctrl+C to stop)...")
        last_battery_poll = time.monotonic()
        while not disconnected.is_set() and client.is_connected:
            try:
                await asyncio.wait_for(disconnected.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                pass
            if disconnected.is_set() or not client.is_connected:
                break
            now = time.monotonic()
            if now - last_battery_poll >= battery_interval:
                await _write_command(client, CMD_BATTERY)
                last_battery_poll = now

        for ch in (CHAR_FFF5, CHAR_FFF3, CHAR_FFF1):
            try:
                await client.stop_notify(ch)
            except Exception:
                pass
    print("Disconnected.")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Read live temperatures from a Livia Ukko LV129B (BBQB1) thermometer over BLE."
    )
    parser.add_argument("--address", help="BLE MAC/UUID address (if omitted, scans by --name)")
    parser.add_argument("--name", default=DEFAULT_NAME, help=f"BLE device name filter (default: {DEFAULT_NAME})")
    parser.add_argument("--scan-time", type=float, default=10.0, help="BLE scan duration in seconds (default: 10.0)")
    parser.add_argument("--unit", choices=("C", "F"), default="C", help="Dock LCD unit to set on connect (default: C)")
    parser.add_argument(
        "--battery-interval",
        type=float,
        default=15.0,
        help="Battery query interval in seconds (default: 15.0)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)
    try:
        asyncio.run(
            stream_readings(
                address=args.address,
                name=args.name,
                scan_time=args.scan_time,
                celsius=(args.unit == "C"),
                battery_interval=args.battery_interval,
            )
        )
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
