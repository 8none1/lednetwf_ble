# BLE Advertisement Data

**Updated**: 2 December 2026

This document covers the advertisement formats of LEDnetWF / Zengge devices: manufacturer data, service data, the state carried in each, and how Home Assistant delivers adverts.

Evidence labels: **[java]** `com/zengge/hagallbjarkan/device/ZGHBDevice.java` (jadx), **[asm]** `briturn_core/framework/protocol/ble_stack.dart` and `magichome2_home_data_provide/src/device/state/business.dart` (blutter, Dazzle Bright app), **[capture]** adverts from real devices.

## Byte offsets: raw AD versus Bleak

The vendor code indexes the raw AD structure, which starts with the 2-byte company ID (manufacturer data) or the 2-byte UUID (service data). Bleak and Home Assistant deliver the value without those two bytes, keyed by company ID or UUID. **Every offset in this document is the Bleak offset unless a table says "raw".** Raw offset = Bleak offset + 2.

## The two advert packets, and why Home Assistant can show old state

A light alternates two advert packets **[capture]** (product 0xA3, nine ESPHome proxies, 2 December 2026):

1. a **full** packet: flags, name, manufacturer data (and service data on newer firmware). This packet carries the state.
2. a **name-only** packet: flags and name.

When a scanner receives a name-only packet, Home Assistant's Bluetooth layer (habluetooth `base_scanner`) keeps the manufacturer and service data that scanner saw last, and dispatches that stored copy with a fresh time and RSSI. The stored copy can be hours old and survives a restart through `.storage/bluetooth.remote_scanners`. Each proxy holds its own copy, so Home Assistant used to jump between old states as different proxies reported.

Since 2.0.1-beta34 the advert callback skips any advert whose raw packet has no manufacturer data (AD type `0xFF`) and no service data (AD types `0x16`, `0x20`, `0x21`). `raw` is `None` for local BlueZ adapters. Those adverts are applied as before.

A BLE v7 device has a third kind of packet: **service data only**. Flags (3 bytes), a 14-byte service data value (18 bytes) and the 27 to 29-byte state manufacturer data (29 to 31 bytes) do not fit in one 31-byte packet, so identity and state travel in separate packets. Home Assistant delivers the identity packet with the scanner's stored manufacturer data, which is the same old-state path. The callback therefore uses the manufacturer data only when the raw packet itself has an `0xFF` structure, and takes identity alone from a service-data-only packet (`protocol.fresh_advert_data`, after 2.0.1-beta35). The stored service data is still passed along with a manufacturer-data packet: it is identity, and the parser needs to know the device advertises service data to read the manufacturer data as state.

One case is still unexplained: a proxy once relayed a full packet with an old state. Check the `Advert via ... raw=` debug lines before assuming a light never sends old data itself.

## Company IDs

| Company ID | Format |
|---|---|
| `0x5A00`-`0x5CFF` (23040-23807) | Zengge format. This is the range the integration accepts (`protocol.is_zengge_company_id`, since 3.0.2). |
| `0x1102` (4354) | Telink. Used by some older `IOTBT` devices. |

**[java]** The app accepts a high byte of `0x5A`, `0x5B` or `0x5C` for manufacturer data (`ZGHBDevice.java` `getManufacturer`, :380-385, Dazzle Bright and ZENGGE builds; the older Surplife build accepts `0x5A` and `0x5B` only). No device with `0x5Bxx` or `0x5Cxx` manufacturer data has been seen. Service UUIDs `0x5Axx` to `0x5Exx` are accepted for service data.

## Format B: manufacturer data only (27 bytes)

Used by BLE v5 and v6 devices that send no service data. Most `LEDnetWF` devices.

| Byte | Field | Notes |
|---|---|---|
| 0 | `sta` | Low byte of the company ID as the app sees it. Not a device type. |
| 1 | BLE version | |
| 2-7 | MAC address | |
| 8-9 | **Product ID**, big-endian | |
| 10 | Firmware version, low byte | **[java]** `ZGHBDevice.setDeviceInfo` (offset +2 there for the company ID). Read since 3.0.2-beta3; before, lights without service data had no firmware number. |
| 11 | LED version | The value compared with the database's minimum versions |
| 12 | Bits 0-1 check key, bits 2-7 firmware version high bits (v6+) | Firmware number = `byte10 OR ((byte12 >> 2) << 8)` from BLE v6 |
| 13 | Firmware flags, bits 0-4 | |
| 14-24 | **State** (11 bytes, BLE v5+) | Bytes 2-12 of the `0x81` state frame |
| 25-26 | Reserved | |

State bytes, with the matching byte of the `0x81` reply ([08_state_query_response_parsing.md](08_state_query_response_parsing.md)):

| Advert byte | `0x81` byte | Field |
|---|---|---|
| 14 | 2 | Power: `23` on, `24` off |
| 15 | 3 | Mode type: `61` static, `25` effect, or a SIMPLE effect ID 37-56 |
| 16 | 4 | Sub-mode |
| 17 | 5 | Value 1: white brightness, or effect speed on SIMPLE devices |
| 18-20 | 6-8 | R, G, B |
| 21 | 9 | Warm white |
| 22 | 10 | Version (not brightness) |
| 23 | 11 | Cool white |
| 24 | 12 | Colour type |

**[asm]** The app turns this 11-byte state into a reply-shaped frame `81 <product> <state> 00` and runs the ordinary V1 parser on the result.

For a SIMPLE device running an effect (mode byte 37-56), byte 16 echoes the power state, byte 17 is the effect speed (inverted 1-31) and brightness is not reported. **[capture]** issue #99, product 0x08: `23 38 23 10 FF 00 00 00 03 00 F0`, unchanged when the brightness went from 100% to 15%. In Sound Reactive mode (mode byte `5D` or `62`) byte 17 is the microphone sensitivity, 1-100, read as it is.

## Service data plus manufacturer data (BLE v6 / v7 and above)

Newer firmware sends both. Identity is in the service data. The manufacturer data holds state only.

### Service data: 14 bytes

**[asm]** The app requires exactly one service data entry, a UUID matching `00005A..`, `00005B..` or `00005C..`, and a value of exactly 14 bytes. **[java]** The Java scanner also accepts a 27-byte value.

| Byte | Field | Notes |
|---|---|---|
| 0 | Low byte of the manufacturer code | `0x80`, `0x52`, `0x56`, `0x5B` seen. Older notes called this byte a status byte ("IOTBT = 0x80"). The byte is not a status and not a product ID. ZENGGE calls it the chip ID and uses it only to pick OTA files (**[java]** `FlutterOTAPlugin.java:212`). Neither app routes on it. |
| 1 | BLE version | |
| 2-7 | MAC address | On some chips this is the Wi-Fi MAC, and the BLE MAC is one higher |
| 8-9 | **Product ID**, big-endian | Once mislabelled "mesh address" |
| 10 | Firmware version, low byte | Once mislabelled "led_version". Moved from 14 to 29 across a firmware update on an IOTBT812. |
| 11 | LED version | Once mislabelled "mode". Equals byte 5 of the `EA 81` state frame. |
| 12 | Bits 0-1 check key. On BLE v6+, bits 2-7 are the high bits of the firmware version. Bits 0-4 are the firmware tag. | **[asm]** `fwVersion = ((b12 >> 2) << 8) OR b10`, `fwTag = b12 & 0x1F` (`ble_stack.dart` `_parseZGBleDevice`). The integration reads both: the version high bits since 3.0.2-beta3, and `b12 & 0x1F` as `firmware_flag` (since 3.0.2; it used to report the whole byte). |
| 13 | `flags2` | Bit `0x08` is the integration's last-resort hint for the segment family, see [19_iotbt_families_and_routing.md](19_iotbt_families_and_routing.md). The two app layers disagree about where the firmware tag is (byte 12 in Dart, byte 13 in Java). ZENGGE reads this byte as `firmwareFlag`, for OTA files only (**[java]** `FlutterOTAPlugin.java:212`); neither app routes on it. |

Captures:

```
52 07 A8 17 10 66 31 BB 00 41 E0 04 01 00    IOTWF1BB, product 0x41 dimmer (issue #119)
5B 07 <mac x6>          00 3E 44 0A 01 01    product 62, v3 family (PR #101)
5B 07 <mac x6>          00 C5 42 08 01 2A    product 197, E0 01 family (issue #126)
5B 07 <mac x6>          00 64 26 05 01 05    product 100, E0 01 family
```

`protocol.parse_service_data` handles the 14-byte form. For a device named `IOTBT*` the parser returns `product_id: 0` (the capability lookup key) and the real value as `advertised_product_id`.

**The 16-byte and 29-byte "service data" layouts in older notes are the raw AD structure including the 2-byte UUID.** Bleak never delivers those. `parse_service_data` reads a 14-byte or a 27-byte value with the offsets above (identity is in the first 14 bytes; the app reads no state from service data), and keeps a branch for raw AD input, recognised by `5A` / `5B` in byte 1. No capture of a 27-byte value exists.

### Manufacturer data: the 25-byte V2 state

**[java]** `state = raw[3:28]` when `bleVersion >= 7`, so Bleak `data[1:26]`. The copy needs 26 Bleak bytes or more; a 27th byte, when present, is the icon flag (`ZGHBDevice.java:150-160`). At BLE v5 and v6 the state is `raw[3:]`, Bleak `data[1:]`. **[asm]** The Dart layer uses the V2 path from `bleVersion >= 6`. The integration accepts a state-only entry of 26 bytes or more (it used to need exactly 27); Format B still needs exactly 27.

| Byte | Field |
|---|---|
| 0 | Low byte of the manufacturer code |
| 1-25 | **State**: the content array of the `EA 81` frame. Byte `1 + c` is `EA 81` frame byte `c + 6`. |
| 26 | Icon flag (v7+) |

So for these devices the advert carries the whole V2 state: power at byte 1, mode at 2, mode value at 3, speed at 4, colour type at 5, hue and saturation at 6-7, colour value at 8, colour temperature at 9, white brightness at 10, and the family tail after that (LED count at 12-13 for Symphony and curtain products, point count at 20-21 for the E0 01 family). Layout in [08_state_query_response_parsing.md](08_state_query_response_parsing.md).

**[asm]** The app rebuilds a frame from the advert by prepending `EA 81 00 <product hi> <product lo> <ledVersion>` and runs the product's V2 parser.

Reading such an advert as Format B gives nonsense: the state bytes land in the product ID field. Issue #119: a dimmer at 100% produced "product 100". The first state byte is the power marker (`23` or `24`), which is never a real BLE version, and that is how the two layouts are told apart.

Real capture, IOTWF1BB, off, at 100%:

```
52 | 24 61 01 50 0F 00 00 00 64 64 00 ... 00 | 00
     |  |  |  |  |  |__|  |  |  |
     |  |  |  |  |  hue   |  |  data[10] white brightness % (0x64)
     |  |  |  |  |  +sat  |  data[9] colour temperature % (0x64)
     |  |  |  |  |        data[8] colour value
     |  |  |  |  data[5] colour type: 0F white, F0 colour
     |  |  |  data[4] speed
     |  |  data[3] mode value
     |  data[2] mode
     data[1] power
```

`data[9]` is the colour temperature and `data[10]` the white brightness **[asm]**. This settles an older "unverified" note: the dimmer brightness read from `data[10]` is right.

What the integration decodes from this format:

| Device | Decoded |
|---|---|
| Not named `IOTBT`, with service data (`format: "v7_state"`) | Power, and dimmer brightness from `data[10]` |
| Named `IOTBT` | Power. With no service data and a 27-byte Format B entry, also the product ID from bytes 8-9 (and power from byte 14 at BLE v5+), as ZENGGE `ZGHBDevice.newDevice` does (3.0.1) |
| Any BLE v6+ device with service data and a state-only entry (since 3.0.2) | The V2 frame below, through the same `EA 81` parser as notifications |

### V2 advert state through the `EA 81` parser (3.0.2)

As the app does (Dazzle Bright `DeviceStateBusiness._onBLEChannelDeviceUpdate`, `business.dart:8539` and `8757-8840`), the integration builds `EA 81 00 <product hi> <product lo> <ledVersion>` + state and passes the frame to `_parse_device_state2_response` directly (`protocol.advert_v2_state`, `protocol.build_advert_state_frame`). The own-command drop and the settle hold in `_handle_state_frame` are for notifications and are not used, and the frame never counts as a reply to a state query.

| Advert byte (Bleak) | `EA 81` byte | Field | Source |
|---|---|---|---|
| `data[1]` | 6 | Power, `23` on | [asm] shared V2 prefix |
| `data[2]` | 7 | Mode (per product, `const.IOTBT_E0_READBACK_MODES` on E0 01) | [asm] |
| `data[3]` | 8 | Mode value (fx) | [asm] |
| `data[4]` | 9 | Speed | [asm] |
| `data[5]` | 10 | Colour type, `F0` colour, `0F` white | [asm] |
| `data[6:8]` | 11-12 | Hue and saturation, `hue = b11 << 1 OR b12 >> 7`, `sat = b12 & 0x7F` | [asm] |
| `data[8]` | 13 | Colour value 0-100 | [asm] |
| `data[9]`, `data[10]` | 14, 15 | Colour temperature, white brightness | [asm] |
| `data[11]` | 16 | IC type id (segment family, read only) | [asm] `symphony_device_info.dart` |
| `data[12:14]` | 17-18 | LEDs per segment (segment family) or LED count (Symphony, curtain) | [asm] |
| `data[18]` | 23 | Segment count (segment family) | [asm] |
| `data[20:22]` | 25-26 | Point count (CarrierWave layout) | [asm], not read by the integration |

What each family takes is what its notification path takes from the same frame: the E0 01 family gets colour, mode, scene and speed through `_apply_iotbt_e0_state` (per-product mode table, music guard), the segment family gets white brightness, scene speed and the LED configuration (colour bytes are not applied, they lag), and other devices get power. The product ID and LED version in the frame come from the advert and are not stored again.

### When advert state is applied (freshness rules, 3.0.2)

The apps have no counter byte and no time window. They ignore adverts while connected to the light (**[java]** Dazzle Bright `ZGHBDeviceHandler.java:165-185`) and skip an advert whose status and state bytes equal the last state pushed, last value only (**[java]** `BleDeviceManagerServer.java:226, 1359-1364`). The integration applies advert state (power, colour, mode, effect, speed, brightness, LED count) only when all of these hold:

1. No live connection, and no connection being opened.
2. At least `ADVERT_STATE_IGNORE_AFTER_DISCONNECT_SECONDS` (60) since the last disconnect. A maintainer choice, not from the apps: the light can keep advertising the state from before our last commands for a while.
3. At least `ADVERT_STATE_IGNORE_AFTER_COMMAND_SECONDS` (5) since our last command.
4. The raw packet carries manufacturer data (`protocol.fresh_advert_data`), and that data differs from the last advert applied (last value only; the beta29 "seen set" is not used).

Identity (product ID, versions, `flags2`) is taken from every advert. Each advert gets one `Advert via <source> (rssi N): ble_v=... manu=... svc=... raw=... state: ... -> <decision>` debug line, where the decision is `applied` or `skipped (connected)`, `skipped (N s after disconnect)`, `skipped (N s after our last command)`, `skipped (same as last)` or `skipped (no state in packet)`. Identical raw bytes with the same decision are logged at most once every 30 seconds.

Sound Reactive from a Format B advert (mode `5D` / `62`) is applied only on products with a built-in mic, as on the `0x81` reply path (audit item `music-07`).

**[inferred]** Whether the advert state is live or one command behind on the E0 01 and segment families has not been captured yet (issue #166 asks for a log). The 60-second window keeps a lagging advert from undoing a change HA has just made.

An older branch treats manufacturer data with zero in bytes 8-9 and a power marker in byte 1 as an `IOTBT` device without service data (`format: "iotbt_5axx"`). Since 2.0.1-beta33 that branch does not run when service data is present, because bytes 8-9 of a V2 state are the colour value and colour temperature and are both zero for a light in warm white. Since 3.0.1 that branch reports no product ID (it used to store 0x00), and the config flow falls back to the product ID in the long `LEDnetWF` name, or probes.

## Telink format (company ID `0x1102`)

Some older `IOTBT` devices advertise under Telink's company ID. Two layouts are handled **[java]** / v1 integration:

| Layout | Byte | Field |
|---|---|---|
| IOTBT custom (byte 1 is `23` or `24`) | 1 | Power |
| | 2 | Mode: `66` solid colour, `67` effect, `69` music |
| | 3 | Effect ID |
| Telink mesh (fallback) | 8 | Status: non-zero is on |
| | 9-10 | Mesh address, little-endian |

Both resolve to product `0x00`. Nothing in the Flutter app covers these layouts, so the layouts rest on the v1 integration and old captures.

The Telink company ID says nothing about the command set. The command family this integration calls "telink" is the vendor's curtain-light set, see doc 19.

## Key points

1. Product ID: Format B bytes 8-9, or service data bytes 8-9. Big-endian.
2. With service data present, manufacturer data is state only.
3. Power: `23` on, `24` off.
4. The first byte of either value is a manufacturer code byte. Do not use that byte to identify a device.
5. An advert without manufacturer or service data in its raw packet carries no state of its own. An advert without manufacturer data in its raw packet carries identity only.

## Open items

- A capture showing whether V2 advert state is live or one command behind (issue #166). Format B adverts of BLE v6 devices without service data still use the older Format B decode, not the V2 frame.
- No capture of manufacturer data under `0x5Bxx` / `0x5Cxx` yet (accepted since 3.0.2).
- Which advert byte carries the Sound Reactive sensitivity is not confirmed from the app (its state mixins were not dumped). Byte 17 is what the integration reads.
