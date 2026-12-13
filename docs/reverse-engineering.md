# Reverse-Engineering Methodology

This note documents how the **Livia Ukko LV129B** (`BBQB1`) BLE protocol was uncovered and verified without disassembling the hardware.

---

## 1. Passive BLE Scan & GATT Enumeration

Initial discovery scanned nearby BLE advertisements and enumerated the device's GATT table:

- The device advertised as **`BBQB1`** with service UUID `0000ffe0-0000-1000-8000-00805f9b34fb` and manufacturer data `0x0059: 01 01 11 22 33 44 05 09`.
- Watching advertisements over time showed that `01 01 11 22 33 44 05 09` never changed, proving that temperature readings are **not** sent in passive advertisements.
- Connecting over GATT exposed two services:
  - `0000fff0-0000-1000-8000-00805f9b34fb` with characteristics `fff1` (`read, notify`), `fff2` (`write, write-without-response, read`), `fff3` (`read, notify`), `fff4` (`write, write-without-response`), and `fff5` (`read, notify`).
  - `02f00000-0000-0000-0000-00000000fe00` with `ff00`–`ff03`.

## 2. Passive Notification Observations

Before sending any commands:
- Reading `0000fff1` returned `00 01 02 03 04`; `fff2`, `fff3`, and `fff5` returned empty reads.
- Reading the `02f00000` characteristics returned ASCII strings `"ntf_enable"` (`ff02`) and `"ota_tx_read"` (`ff00`), identifying `02f00000-...fe00` as a **Freqchip OTA firmware service** rather than sensor data. Subscribing to `ff02` during initial discovery also triggered a disconnect.
- Subscribing only to `fff1`, `fff3`, and `fff5` kept the connection stable, and `fff1` / `fff5` immediately emitted the 5-byte SDK placeholder `01 02 03 04 05`, but no temperature notifications arrived—even with the probe removed from the dock and warmed by hand. This showed that an explicit initialization handshake on `fff4` (or `fff2`) was required.

## 3. Eliminating Common BBQ Handshakes

Known initialization sequences used by other `fff0`-based cooking thermometers (such as Inkbird iBBQ, ThermoPro, and generic BLE UART probes) were tested against `fff4` and `fff2`. None started temperature streaming, confirming a vendor-specific frame format.

## 4. Bluetooth HCI Traffic Observation

To observe the exact bytes exchanged over the radio interface during initial GATT connection and normal operation with the **Temprobe** mobile app, Bluetooth HCI snoop logging was enabled on the author's own Android phone during a short session with the thermometer (connect, wait for readings, switch display unit, set a target temperature, stop cook mode).

The mobile application itself was **not** decompiled, reverse-engineered at the binary/code level, or modified—only the wire-level BLE packets exchanged with the thermometer were observed. Raw HCI snoop logs (`btsnoop`) are intentionally excluded from this repository to avoid publishing unrelated nearby device identifiers; only minimal, anonymized wire-level examples are kept in [`captures/gatt_and_packets.txt`](../captures/gatt_and_packets.txt). Inspecting the captured GATT reads, writes, and notifications revealed the complete protocol in clear text:
- Enabling notifications on `fff1`, `fff3`, `fff5` (and ignoring the initial 5-byte `01 02 03 04 05` placeholder frame where start and end bytes differ / length is not 8).
- Sending the `0x23` display unit command (`23 01 05 00 00 00 00 23` for °F, `23 00 05 00 00 00 00 23` for °C).
- Clearing all 8 alarm slots (`22 01 00 ... 22` through `22 08 00 ... 22`).
- Polling battery with `24 00 00 00 00 00 00 24` and receiving `24 64 64 00 00 00 00 24` on `fff1`.
- Setting a `52.0 °C` meat target (`126 °F` = `0x007E`), encoded as `22 01 01 7E 00 00 00 22`.
- Toggling cook/alarm mode with `28 01 01 00 00 00 00 28` (enable) and `28 01 00 00 00 00 00 28` (disable).
- Receiving 8-byte `fff5` temperature notifications (e.g. `E2 00 EC 00 F6 FF F6 FF`) encoding four signed 16-bit little-endian values in tenths of °C (`22.6 °C` / `23.6 °C`), with `-10` (`0xFFF6`, `65526` unsigned) marking unpopulated or disconnected probe channels.

## 5. Live Hardware Verification

Every finding was then verified directly over BLE from a desktop host (`bleak`) against the physical Livia Ukko LV129B unit:
1. **Live temperature stream:** Subscribing to `fff1`/`fff3`/`fff5` and sending the `0x23` + `0x22` + `0x24` sequence immediately triggered 8-byte `fff5` temperature packets every ~`2 s` (e.g., `2b 01 2b 01 f6 ff f6 ff` → `29.9 °C` / `29.9 °C`, cooling to `29.3 °C` / `29.6 °C`).
2. **LCD unit echo (`0x23`):** Sending `23 00 05 00 00 00 00 23` echoed back on `fff1` and switched the dock's physical LCD back from `°F` to `°C`, while `fff5` continued streaming tenths of °C.
3. **Buzzer & alarm test (`0x22` + `0x28`):** Sending `22 01 01 44 00 00 00 22` (`68 °F` = `20 °C`) followed by `28 01 01 00 00 00 00 28` triggered the dock buzzer at room temperature; sending `22 01 00 00 00 00 00 22` + `28 01 00 00 00 00 00 28` cleared it cleanly.
4. **Endurance & power behavior:** A continuous 21+ minute test logged 632 uninterrupted readings at 2 s intervals. Later power logs showed that when a laptop enters OS sleep (Windows Modern Standby) and drops the BLE link for ~12 minutes, the dock powers itself off via its built-in ~5–10 min auto-off timer.
