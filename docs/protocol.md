# Livia Ukko LV129B (`BBQB1`) BLE Protocol Specification

This document specifies the Bluetooth Low Energy (BLE) GATT protocol used by the **Livia Ukko LV129B** wireless meat thermometer (advertised as `BBQB1`, companion app **Temprobe**). All commands, packet layouts, and timings below were derived from wire-level BLE traffic observation and verified live against a physical unit.

---

## 1. Advertising Data

During passive BLE scanning, the thermometer dock advertises:

- **Local Name:** `BBQB1`
- **Service UUIDs:** `0000ffe0-0000-1000-8000-00805f9b34fb`
- **Manufacturer Data:** `0x0059: 01 01 11 22 33 44 05 09` (Company ID `0x0059`)

Key characteristics:
- The `0x0059` manufacturer payload is **static** and does **not** change when probe temperatures change.
- Temperature readings are **never** broadcast in advertising packets; an active GATT connection and initialization sequence are required.
- No BLE pairing PIN or link-layer encryption is required.
- The dock stops advertising while a client is connected, so other devices cannot see it until that connection ends.

---

## 2. GATT Services & Characteristics

### Primary Data & Control Service: `0000fff0-0000-1000-8000-00805f9b34fb`

| Characteristic UUID | Handle | Properties | Descriptors | Purpose |
| --- | --- | --- | --- | --- |
| `0000fff1-0000-1000-8000-00805f9b34fb` | 23 | `read`, `notify` | `0x2902` (25), `0x2901` (26) | **Command responses & battery packets (`24 ...`).** Initial read returns `00 01 02 03 04`. Enabling notifications emits a 5-byte SDK placeholder `01 02 03 04 05` (ignore). Echoes accepted `fff4` commands. |
| `0000fff2-0000-1000-8000-00805f9b34fb` | 27 | `write`, `write-without-response`, `read` | `0x2901` (29) | Initial read is empty (`0` bytes). Unused during normal temperature monitoring. |
| `0000fff3-0000-1000-8000-00805f9b34fb` | 30 | `read`, `notify` | `0x2902` (32), `0x2901` (33) | Initial read is empty. Subscribed during initialization (`start_notify`). |
| `0000fff4-0000-1000-8000-00805f9b34fb` | 34 | `write`, `write-without-response` | `0x2901` (36) | **TX command channel.** Write commands here using `write-without-response` (`response=False`), falling back to `response=True` if required by the host BLE stack. |
| `0000fff5-0000-1000-8000-00805f9b34fb` | 37 | `read`, `notify` | `0x2902` (39), `0x2901` (40) | **RX real-time temperature stream.** Initial read is empty. Enabling notifications emits `01 02 03 04 05` (ignore), followed after initialization by 8-byte temperature notifications roughly every `2.0 s`. |

### Firmware OTA Service: `02f00000-0000-0000-0000-00000000fe00`

| Characteristic UUID | Handle | Properties | Descriptors | Observed Read Value |
| --- | --- | --- | --- | --- |
| `02f00000-0000-0000-0000-00000000ff03` | 42 | `read` | – | Empty (`0` bytes) |
| `02f00000-0000-0000-0000-00000000ff02` | 44 | `read`, `notify` | `0x2902` (46), `0x2901` (47) | `6e 74 66 5f 65 6e 61 62 6c 65` (`"ntf_enable"`) |
| `02f00000-0000-0000-0000-00000000ff00` | 48 | `read` | – | `6f 74 61 5f 74 78 5f 72 65 61 64` (`"ota_tx_read"`) |
| `02f00000-0000-0000-0000-00000000ff01` | 50 | `write`, `write-without-response` | – | – |

> [!CAUTION]
> **Never write to or subscribe to `02f00000-0000-0000-0000-00000000fe00`.**
> This is the Freqchip BLE SoC Over-The-Air (OTA) firmware update service. Writing invalid data can brick the thermometer, and subscribing to `ff02` during capture testing caused the device to disconnect.

---

## 3. Connection & Initialization Sequence

Because the dock only accepts one active BLE client at a time, ensure any official mobile app (**Temprobe**) is closed before connecting.

After establishing a GATT connection:

1. Enable notifications (`start_notify`) in order on:
   - `0000fff1-0000-1000-8000-00805f9b34fb`
   - `0000fff3-0000-1000-8000-00805f9b34fb`
   - `0000fff5-0000-1000-8000-00805f9b34fb`
   *(Ignore the initial 5-byte `01 02 03 04 05` notification frames emitted on `fff1` and `fff5`.)*
2. Wait `0.4 s`.
3. Write the display unit command to `0000fff4`:
   - Celsius (`°C`): `23 00 05 00 00 00 00 23`
   - Fahrenheit (`°F`): `23 01 05 00 00 00 00 23`
4. Wait `0.05 s`, then clear all 8 OEM alarm slots (`pos = 1..8`, spacing writes by `0.05 s`):
   - `22 01 00 00 00 00 00 22` through `22 08 00 00 00 00 00 22`
   - Clearing `pos = 1` erases the target stored on the dock (see [Target Persistence](#target-persistence)). To keep it, skip `pos = 1`: on another LV129B, the temperature stream started as soon as `pos = 2` was written (cleared or set). Writing only the other slots, the unit, the buzzer or the battery query did not start it.
5. Request the initial battery status:
   - `24 00 00 00 00 00 00 24`
6. During the session:
   - Poll battery every `15 s` with `24 00 00 00 00 00 00 24`.
   - Optionally read BLE RSSI periodically (the official app reads RSSI every `5 s`).
   - **Data watchdog recommendation:** Implement a receive timeout (e.g., `15–20 s` without an 8-byte `fff5` notification) that forces a clean disconnect and reconnect. Some host BLE stacks (such as Windows WinRT across Modern Standby) do not always raise a disconnect callback when the dock powers off or goes out of range.

---

## 4. RX Packet Decoding

### Temperature Stream (`0000fff5`, 8 bytes)

Once initialized, `0000fff5` sends an 8-byte notification approximately every `2.0 s`.

The payload consists of **4 signed 16-bit little-endian integers** (`struct.unpack("<4h", data)`), each representing tenths of a degree Celsius (`raw / 10.0`):

| Byte Offset | Type | Field | Scaling / Meaning |
| --- | --- | --- | --- |
| `0..1` | `int16 LE` | **Probe 1 — Internal** | `raw / 10.0` (°C) |
| `2..3` | `int16 LE` | **Probe 1 — Ambient** | `raw / 10.0` (°C) |
| `4..5` | `int16 LE` | Probe 2 — Internal | Unused on LV129B (always `-10` / `f6 ff`) |
| `6..7` | `int16 LE` | Probe 2 — Ambient | Unused on LV129B (always `-10` / `f6 ff`) |

Decoding rules:
- **Framing filter:** Reject any frame whose length is not `8` bytes (including the initial 5-byte `01 02 03 04 05` SDK placeholder).
- **Disconnected / missing sensor sentinel:** Raw value `-10` (`0xFFF6`, bytes `f6 ff` little-endian, `65526` unsigned) indicates an unpopulated or disconnected channel (`None`).
- **Valid range:** `-500 .. 5000` (`-50.0 °C .. 500.0 °C`). Values outside this range are treated as invalid (`None`).
- **Below 0 °C:** On another LV129B, negative values were not sent as two's complement. The highest bit is the sign, and the other 15 bits are the size: `04 80` = `-0.4 °C`, `64 80` = `-10.0 °C`. Checked in a freezer for both sensors, against the display. Both stayed at exactly `-10.0 °C`, which seems to be the lowest value. The sentinel `f6 ff` is still a missing sensor.
- **Always Celsius:** The `fff5` notification stream **always** transmits values in degrees Celsius regardless of whether the dock's LCD is configured to `°C` or `°F`.

#### Worked Examples

| Raw Hex (`0000fff5`) | Words (`int16 LE`) | Decoded Internal | Decoded Ambient | Probe 2 |
| --- | --- | --- | --- | --- |
| `2b 01 2b 01 f6 ff f6 ff` | `299, 299, -10, -10` | `29.9 °C` | `29.9 °C` | Disconnected |
| `e2 00 ec 00 f6 ff f6 ff` | `226, 236, -10, -10` | `22.6 °C` | `23.6 °C` | Disconnected |
| `17 01 0b 01 f6 ff f6 ff` | `279, 267, -10, -10` | `27.9 °C` | `26.7 °C` | Disconnected |

### Command Echo & Battery Reply (`0000fff1`, 8 bytes)

Every valid `0000fff1` frame is `8` bytes long with `data[0] == data[7]`; frames where start and end bytes differ (such as `01 02 03 04 05`) are ignored.

- **Command echoes:** When commands `0x22`, `0x23`, or `0x28` are written to `0000fff4`, the dock echoes the 8-byte packet back on `0000fff1`.
- **Battery reply (`0x24`):**
  - Format: `24 <b1> <b2> 00 00 00 00 24`
  - Validation: `len(data) == 8`, `data[0] == 0x24`, `data[7] == 0x24`, and `0 <= b1 <= 100`, `0 <= b2 <= 100`.
  - `b1` and `b2` are battery percentages (`0–100 %`) for the dock/booster and the probe (for example, `24 64 64 00 00 00 00 24` = `100 % / 100 %`).

---

## 5. TX Commands (`0000fff4`, 8 bytes)

All known TX frames are `8` bytes long and use the command ID as both the first and last byte (`byte[0] == byte[7]`).

| Command ID | Hex Payload | Description | Notes & Verified Examples |
| --- | --- | --- | --- |
| `0x23` | `23 00 05 00 00 00 00 23` | Set dock LCD to **Celsius (°C)** | Echoed on `fff1`. Recommended during initialization. |
| `0x23` | `23 01 05 00 00 00 00 23` | Set dock LCD to **Fahrenheit (°F)** | Default sent by an unconfigured Temprobe app (`0x01` switches LCD to °F). |
| `0x22` | `22 <pos> 00 00 00 00 00 22` | Clear target temperature alarm at slot `pos` (`0x01`–`0x08`) | `pos=0x01` is Probe 1 Internal; `pos=0x02` is Probe 1 Ambient (positions `0x03`–`0x08` map to probes 2–4 in the OEM stack). |
| `0x22` | `22 <pos> 01 <F_lo> <F_hi> 00 00 22` | Set target temperature alarm (`enable=1`) | **Target temperature is encoded as integer Fahrenheit (`uint16 LE`)**, even when the dock LCD is in °C!<br>• `52.0 °C` → `round(52 * 9 / 5 + 32) = 126 °F` (`0x007E`) → `22 01 01 7E 00 00 00 22` (observed in BLE capture)<br>• `20.0 °C` → `68 °F` (`0x0044`) → `22 01 01 44 00 00 00 22` (live-verified) |
| `0x24` | `24 00 00 00 00 00 00 24` | Query battery level | Dock responds on `fff1` with `24 <b1> <b2> 00 00 00 00 24`. |
| `0x28` | `28 01 01 00 00 00 00 28` | Enable cook mode / dock buzzer | Live-verified: combined with `22 01 01 44 00 00 00 22` (20 °C target at room temp), activates the dock buzzer. |
| `0x28` | `28 01 00 00 00 00 00 28` | Disable cook mode / silence buzzer | Live-verified: stops active cook alarm/buzzer state. On another LV129B, sending only this packet did not stop a buzzer that was already sounding. It stopped when the target was cleared as well (`22 01 00 00 00 00 00 22`). |

### Target Persistence

The dock stores the probe 1 internal target (`pos = 1`) and handles its alarm on its own. Live-verified:

- The target stays on the dock after the BLE client disconnects, and after the dock was switched off for about a minute and on again.
- With the buzzer enabled (`28 01 01 00 00 00 00 28`), the dock sounds at the target without any BLE connection.
- A client that connects and skips `pos = 1` during initialization leaves the target and its alarm in place.

### Alarm Behavior

Live-verified:

- Pressing the dock's button silences a sounding alarm and keeps the target.
- The buzzer stops by itself when the temperature falls below the target.
- After an alarm was silenced, it sounds again when the temperature falls below the target and then reaches it again. No command is needed for this, and changes of less than `0.5 °C` are enough.
- A target at `pos = 2` follows the ambient sensor and also sounds the buzzer, but the display does not show it. With only `pos = 2` set, the display shows three dashes, the same as without any target, and the dashes disappear while the alarm sounds.

---

## 6. Power Management & Known Unknowns

### Power-Off Behavior

No remote BLE power-off command has been observed in the protocol or companion app. The physical dock turns off only through:
1. Holding the dock's power button for ~`3` seconds.
2. Placing the probe back into the charging dock (~`5` minutes inactivity timeout).
3. Automatic power-off (~`5–10` minutes after BLE disconnects with no active connection). Another LV129B was still on after `40` minutes without a connection, with the probe outside of the dock and a target set.

Because dropping BLE causes the dock to shut down after its idle timeout, long cooks monitored from a laptop or PC require disabling OS sleep / Modern Standby while monitoring.

### Open / Untested Protocol Details

- **`0x23` byte 2 (`0x05`):** Remained `0x05` in every observed unit-switch command (`23 00 05 00 00 00 00 23` and `23 01 05 00 00 00 00 23`). It may represent a pre-alarm or settings parameter, but other values were not tested.
- **Ambient temperature range (`pos = 2`):** Clearing `pos=2` (`22 02 00 00 00 00 00 22`) was observed directly during initialization. Setting a min/max ambient range on `pos=2` was not captured or tested live.
- **Characteristics `0000fff2` & `0000fff3`:** `fff3` is subscribed during init and `fff2` is writable, but neither carried traffic during single-probe LV129B monitoring. Their behavior on multi-probe OEM models (probes 2–4) was not tested.
- **Battery byte order (`b1` vs. `b2`):** Both bytes returned `100 %` (`0x64 0x64`) during testing, so which byte maps to the probe versus the charging dock has not yet been differentiated by draining one independently. On another LV129B, `b1` moved up and down between `69 %` and `74 %` over about 50 minutes, while `b2` was `100 %` in all 247 replies. `b2` has not been seen below `100 %` on that unit so far, so it may not be a measured value.
