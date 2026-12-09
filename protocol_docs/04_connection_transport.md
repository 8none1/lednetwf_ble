# Connection and Transport Layer

## BLE Connection Sequence

1. Discover device via BLE scanning (filter by name)
2. Initiate GATT connection: `bluetoothDevice.connectGatt()`
3. Wait for `onConnectionStateChange` with `STATE_CONNECTED`
4. Call `gatt.discoverServices()`
5. In `onServicesDiscovered`, request the MTU: 186, or 512 when the BLE version is 8 or above
6. In `onMtuChanged`, enable notifications on the notify characteristic (CCCD write)
7. Device ready for commands

**[java]** Dazzle Bright `com/zengge/hagallbjarkan/gatt/impl/HBConnectionImpl.java:53` (default 186), `:500-523` (MTU request in `onServicesDiscovered`), `:460-478` (CCCD in `onMtuChanged`). ZENGGE does the same. The values 255 and 512 that older notes gave here are the packet-size caps used when splitting long writes (see "Longer frames"), not the MTU request.

## Notification Enable (CCCD)

The `01 00` bytes seen in Wireshark are the standard BLE CCCD value, NOT a protocol command.

**CCCD UUID**: `00002902-0000-1000-8000-00805f9b34fb`

| Value | Meaning |
|-------|---------|
| 01 00 | Enable notifications |
| 02 00 | Enable indications |
| 00 00 | Disable |

Most BLE libraries handle this automatically when subscribing to notifications.

---

## Transport Layer Protocol

**All commands MUST be wrapped in the transport layer. Raw command bytes will NOT work.**

### Packet Format (Version 0)

Single-segment packet (most common):

| Byte | Field | Description |
|------|-------|-------------|
| 0 | Header | Flags: bits[0-1]=version, bit[6]=segmented |
| 1 | Sequence | Packet sequence number (0-255) |
| 2-3 | Frag Control | 0x8000 = single complete segment |
| 4-5 | Total Length | Total payload length (big-endian) |
| 6 | Payload Length | Length of payload + 1 (for cmdId) |
| 7 | cmdId | 10 (`0x0A`) or 11 (`0x0B`). Which one a device needs depends on the family, see below. |
| 8+ | Payload | Actual LED command data |

### The cmdId byte

Older notes described `0x0A` as "expects a response" and `0x0B` as "no response". The two vendor apps use different rules:

- **Dazzle Bright**: the byte is the `opcode` of the command's template, with a default of 10 (`0x0A`). Only `bright_value_v2` sets 11 **[asm]** `command_generated.dart:2941-2990`, **[json]** `ble_dp_cmd.json`.
- **ZENGGE** (`com.zengge.blev2`, the app that pairs `LEDnetWF` names): `0x0B` for a write that expects no reply, `0x0A` for a write that expects one, and `0x0A` forced for any payload that starts `81` **[java]** `FlutterBleControl.java:200-245`. The 0x0B on state-changing writes in older captures fits this rule.
- Captures of the IOTBT segment family show `0x0B` on every state-changing write and `0x0A` on the state query (issues #83, #97). On an IOTBT4B0 an `E1 01` scene sent with `0x0A` did nothing.
- Captures of the IOTBT curtain-light set, the E0 01 family and the v3 family show `0x0A` on every write.
- The integration sends `0x0B` for most writes to non-IOTBT devices and `0x0A` for queries.

Take the byte from a capture of the device in question. If a device ignores a write, sending the same payload with the other value is the first thing to try.

### Longer frames

The app's header has a two-byte length when the device BLE version is 8 or above (9-byte v1 header `01 SS 80 00 LH LL (L+1)H (L+1)L CC`, **[java]** `ZGHBWriteUtils.java:26-34` in both apps), and the app splits a payload longer than packetSize - 8 across several writes (see "Segmented frames"). The integration's normal path sends the 8-byte version-0 header in one write. This has not caused a known fault. The longest commands are `EC 13` with 30 entries (224 payload bytes, 232 with the header), `E1 03` with 20 entries (87 bytes) and `E1 21` with 8 colours (56 bytes). They depend on the link MTU being large enough.

### Segmented frames

Both apps split long payloads in the same Java encoder, `LowerTransportLayerEncoder.generator` (v0) and `generatorV1` (v1), **[java]** ZENGGE `com/zengge/hagallbjarkan/protocol/zgble/LowerTransportLayerEncoder.java:36-79` (v1 `:81-124`, header writers `:126-164`), Dazzle Bright the same file `:35-78`. The Dazzle Bright Dart stack used for its BLE-WiFi devices has the same layout **[asm]** `zg_ble_protocol/src/transport_protocol.dart` `createGattSendPackages`, `createPackageHeader`, `createSubPackageHeader`.

packetSize is the largest write, header included: `min(MTU field, 255)`, or 512 with the v1 header **[java]** `ZGHBWriteUtils.java:23-25`. The MTU field is the negotiated ATT MTU - 4 (`HBConnectionImpl.java:379` ZENGGE, `:470` Dazzle), and is the requested MTU (186, or 512 at BLE version 8 and above) until the exchange completes. A payload of at most packetSize - 8 goes out as the single packet above. A longer one (v0):

| Packet | Bytes |
|--------|-------|
| first | `40 SS 00 00 TH TL (P-7) CC` + payload[0 : P-8] (exactly P bytes) |
| middle | `40 SS IH IL LL` + up to P-5 payload bytes |
| last | `40 SS (IH OR 0x80) IL LL` + the rest |

P is packetSize, SS the sequence number (the same in every packet of the frame, one number per frame), TH TL the whole payload length, IH IL the segment index (1, 2, ...; 0x8000 is OR'd into the last one), LL the payload bytes in that packet. `0x40` is the control byte with only the segmented bit set; protect and ack are clear on normal writes (`ZGHBWriteUtils.write`). v1 uses `41`, a 9-byte first header `41 SS 00 00 TH TL (P-8)H (P-8)L CC` and a 6-byte continuation header `41 SS IH IL LH LL`.

The app writes the packets in order and waits for each write to complete before the next, with no added gap; the write type is the command's `waitGattResponse` (default write without response) **[java]** `ZGHBWriteUtils.java:31-42`, `FlutterBleControl.java:250`.

Differences: the Dart stack (Dazzle Bright BLE-WiFi devices) uses packetSize = ATT MTU - 6 with no 255/512 cap and 23 when the MTU is unknown, and always cmdId `0x0A` (**[asm]** `briturn_core/framework/protocol/ble_stack.dart` `createSendPackages`, `ble_wifi_mixin.dart` `sendData`). The older `com/example/blelibrary` encoder in ZENGGE (`y3/f.java:288`) uses MTU - 4 with an initial 256 and has no v1 header.

**Integration:** `protocol.segment_command` builds these packets (v0 and v1), `protocol.segment_size_for_mtu` picks packetSize as the Java apps do, assuming the app's request of 186 (packetSize 182) when bleak reports no MTU or the default 23. `LEDNetWFDevice._send_command_segmented` is the opt-in send path, always with the v0 header. No capture of a segmented write has been taken yet.

### Header Byte Structure

```
Bit Position: 7 6 5 4 3 2 1 0
              │ │ │ │ │ └─┴─── Version (bits 0-1): 00=v0
              │ │ │ │ └─┴───── Type (bits 2-3): 0=JSON, 1=HEX, 2=ACK
              │ │ │ └───────── Ack flag (bit 4): 1=expects ack
              │ │ └─────────── Protect flag (bit 5): 1=protected
              │ └───────────── Segmented (bit 6): 1=multi-segment
              └─────────────── Reserved (bit 7)
```

### Response Message Types

| Type | Purpose | Notes |
|------|---------|-------|
| 0 | JSON | JSON-encoded payloads |
| 1 | HEX | Binary payloads |
| 2 | ACK | Acknowledgment (filtered out) |

**Warning**: Type bits are unreliable for JSON detection. Only type=2 (ACK) is reliably used.
Detect JSON by inspecting payload for `{` (0x7B) or `[` (0x5B).

**cmdId of device frames.** Both apps key device-initiated pushes on the cmdId byte: `0x0C` for a JSON push and `0x16` for a binary state upload. A reply to a query comes back with cmdId `0x0A`, so the content test above (`{` at the start of the payload) is still what tells a JSON reply from a binary one. **[java]** `LowerTransportLayerDecoder.java` and the receive callbacks in both apps. Dazzle drops a JSON frame whose `code` is not 0; ZENGGE does not check `code`.

**Headers on replies.** Both apps' decoders take the payload from byte 9 when `(byte0 AND 3) == 1` (v1 header), and treat bit 6 as segmented (Dazzle `LowerTransportLayerDecoder.java:104-184`, ZENGGE `:99-170`) **[java]**. No capture has shown a v1-header or segmented reply yet; 27-byte `EA 81` replies have arrived whole.

---

## JSON-Wrapped Responses

Some devices wrap responses in JSON:

```json
{"code": 0, "payload": "8133242B231DED00ED000A000F36"}
```

- **`code`**: Status (0 = success)
- **`payload`**: Hex string of actual response (parse as binary)

### Detection and Parsing

```python
def parse_notification(data: bytes) -> bytes:
    """Parse notification, handling both binary and JSON formats."""
    if len(data) < 8:
        return None

    payload = data[8:]  # Skip transport header

    # Check if payload starts with JSON
    if payload and payload[0] in (0x7B, 0x5B):  # '{' or '['
        try:
            import json
            json_obj = json.loads(payload.decode('utf-8', errors='ignore'))
            if 'payload' in json_obj:
                return bytes.fromhex(json_obj['payload'])
        except:
            pass

    return payload  # Binary format
```

---

## Python Transport Layer Encoder

```python
def encode_transport_v0(cmd_bytes: bytes, seq: int, expect_response: bool) -> bytes:
    """Wrap command bytes in transport layer."""
    cmd_id = 10 if expect_response else 11
    payload_len = len(cmd_bytes)

    packet = bytearray(8 + payload_len)
    packet[0] = 0x00  # Header (version 0, not segmented)
    packet[1] = seq & 0xFF
    packet[2] = 0x80  # Frag control high
    packet[3] = 0x00  # Frag control low
    packet[4] = (payload_len >> 8) & 0xFF
    packet[5] = payload_len & 0xFF
    packet[6] = (payload_len + 1) & 0xFF
    packet[7] = cmd_id
    packet[8:] = cmd_bytes

    return bytes(packet)
```

### Example

Command `[0x81, 0x8A, 0x8B, 0x96]` (state query) with seq=1, expect_response=True:

```
Transport: 00 01 80 00 00 04 05 0A 81 8A 8B 96
           │  │  │     │     │  │  └─────────── Payload
           │  │  │     │     │  └───────────── cmdId=10 (0x0A)
           │  │  │     │     └─────────────── payload_len+1 = 5
           │  │  │     └───────────────────── total_len = 4
           │  │  └─────────────────────────── frag_ctrl = 0x8000
           │  └────────────────────────────── seq = 1
           └───────────────────────────────── header = 0x00
```
