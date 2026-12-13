# Livia Ukko LV129B (`BBQB1`) BLE Protocol & Hardware Reference

> [!NOTE]
> **Unofficial, independent community project.** This repository is not affiliated with, endorsed by, or supported by any thermometer manufacturer, importer, retailer, or mobile app developer. See [Legal Notice & Disclaimer](#legal-notice--disclaimer).

An independent, unofficial community reference for prospective buyers, makers, and smart-home developers looking into the **Livia Ukko LV129B** wireless meat thermometer.

This repository documents the thermometer hardware, OEM background, power/auto-off behavior, and the reverse-engineered Bluetooth Low Energy (BLE) GATT protocol verified against a physical unit.

---

## Quick Summary for Buyers & Makers

- **100% local BLE GATT:** Works directly over standard Bluetooth Low Energy with no cloud account, no pairing PIN, and no link-layer encryption. *(Security note: because BLE GATT access is unauthenticated and unencrypted, any device within Bluetooth radio range can connect when the dock is idle and powered on.)*
- **Dual-sensor probe:** Ships with **1 wireless stainless-steel probe** containing **2 sensors** (`Internal` meat core + `Ambient` grill/oven) at `0.1 °C` resolution, updating roughly every **2 seconds**, paired with an IP67 waterproof probe rating and a USB-C rechargeable LCD booster dock.
- **Active GATT connection required:** Temperature readings are **not** broadcast in passive BLE advertisements. Passive-only BLE listeners (such as passive ESPHome BLE trackers or passive Theengs advertisement decoders) will not see temperatures without opening a GATT connection and sending the initialization handshake.
- **One active BLE connection at a time:** The dock accepts only a single GATT client. Close or disconnect the official **Temprobe** mobile app before connecting custom scripts or bridges.
- **Full local control:** Switching the dock LCD unit (`°C` / `°F`), setting or clearing target temperature alarms, querying dual battery percentages, and triggering/silencing the dock's built-in buzzer all work over BLE.
- **Power & auto-off behavior:** There is **no remote BLE power-off command** (the official app has none either). The dock powers off only via a ~3 s hold of its physical power button, placing the probe back into the dock (~5 min inactivity), or automatic shutdown ~5–10 min after the BLE connection drops. During long cooks, ensure your host device does not enter OS sleep / Modern Standby, as dropping BLE triggers the dock's auto-off timer.
- **Bluetooth 4.0+ (BLE) required:** Legacy Bluetooth 2.1 / Classic-only adapters cannot see or connect to the thermometer.

---

## Hardware & OEM Background

| Property | Observed Value / Notes |
| --- | --- |
| **Retail model** | Livia Ukko LV129B wireless meat thermometer |
| **Advertised BLE name** | `BBQB1` |
| **Official mobile app** | **Temprobe** (Android / iOS; not included or distributed here) |
| **Probe capacity** | Underlying protocol addresses up to 4 dual-sensor probes (8 alarm slots); LV129B includes **1 physical probe** |
| **Chipset / SDK indicators** | Freqchip OTA GATT service (`02f00000-0000-0000-0000-00000000fe00` exposing `"ntf_enable"` and `"ota_tx_read"`), 5-byte SDK startup placeholder (`01 02 03 04 05`), and static manufacturer payload `0x0059: 01 01 11 22 33 44 05 09` |

> [!CAUTION]
> **Do not write to or subscribe to the OTA service (`02f00000-0000-0000-0000-00000000fe00`).**
> Characteristics `ff00`–`ff03` under that service belong to the Freqchip Over-The-Air firmware update interface. Writing arbitrary bytes to it can corrupt device firmware, and subscribing to `ff02` during discovery was observed to drop the BLE connection.

---

## Repository Contents

- [`docs/protocol.md`](docs/protocol.md) — Complete BLE GATT specification: advertising data, service/characteristic table, initialization handshake, RX temperature & battery decoding, TX commands (`0x22`, `0x23`, `0x24`, `0x28`), power management, and remaining unknowns.
- [`docs/reverse-engineering.md`](docs/reverse-engineering.md) — How the protocol was discovered and verified step by step (passive scanning, Bluetooth HCI traffic observation, and live hardware tests).
- [`captures/gatt_and_packets.txt`](captures/gatt_and_packets.txt) — Anonymized GATT table dump, observed wire-level GATT command/response sequence, and live-verified `fff5` temperature packet examples.
- [`examples/read_thermometer.py`](examples/read_thermometer.py) — Minimal standalone Python 3.10+ (`bleak`) script and reusable packet encoder/decoder functions to read live temperatures and battery levels from the thermometer.

---

## Quick Start (Python Example)

Install `bleak` and run the standalone reader script (make sure the **Temprobe** mobile app is closed first):

```bash
pip install bleak
python examples/read_thermometer.py
```

Or run directly with `uv`:

```bash
uv run --with bleak examples/read_thermometer.py
```

Optional flags:

```bash
python examples/read_thermometer.py --address AA:BB:CC:DD:EE:FF --unit C
```

---

## Legal Notice & Disclaimer

This is an independent, unofficial, community-maintained interoperability reference. It is **not** affiliated with, endorsed by, or supported by any device manufacturer, importer, retailer, chipset vendor, or app developer. All product, chipset, protocol, and application names mentioned in this repository (including "Livia Ukko LV129B", "BBQB1", "Temprobe", "Freqchip", "Inkbird", and "ThermoPro") are trademarks or trade names of their respective owners and are used strictly for nominative identification of compatibility and factual comparison.

This documentation and example code were produced independently to enable interoperability through black-box observation and testing of wire-level Bluetooth Low Energy traffic on the author's own physical device (EU Directive 2009/24/EC Art. 5(3); Finnish Copyright Act § 25 j(4); without requiring decompilation under Art. 6 / § 25 k). The vendor's mobile application was **not** decompiled, modified, or inspected, and this repository contains no vendor source code, binaries, firmware, images, or documentation. The device communicates over unencrypted BLE GATT with simple frame delimiters; no encryption or effective technological protection measure (Finnish Copyright Act § 50 a) is circumvented.

This software and documentation are provided "AS IS" without warranty of any kind (see [`LICENSE`](LICENSE)). Use at your own risk: incorrect BLE commands may disrupt device operation or affect warranty coverage, and you should never write to the device's OTA firmware service.

## License

All original documentation and example code in this repository are licensed under the [MIT License](LICENSE).
