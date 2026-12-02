# Sniffing BLE Traffic for Protocol Analysis

This guide will help you capture Bluetooth Low Energy (BLE) traffic from the official LEDnetWF/Zengge app to analyze the protocol and add support for new devices.

## Why Sniff BLE Traffic?

When a device isn't supported by this integration, we need to understand how the official app communicates with the device. The vendor app can also be decompiled (see [Reading the Vendor App](#alternative-reading-the-vendor-app)), but a capture from a real light is still the best evidence. By capturing and analyzing the BLE packets, we can:

- Identify command structures (power on/off, colors, brightness, effects)
- Understand packet formats and checksums
- Map effect IDs and speed values
- Discover device-specific features

## Method 1: nRF52840 USB Dongle (Recommended)

This is the most reliable and comprehensive method for capturing BLE traffic.

### Hardware Requirements

- **nRF52840 USB Dongle** (~$10-15 USD)
  - Official: [Nordic Semiconductor nRF52840 Dongle (PCA10059)](https://www.nordicsemi.com/Products/Development-hardware/nRF52840-Dongle)
  - Compatible alternatives available from various vendors (search "nRF52840 dongle")
- USB-A port on your computer (or USB-C adapter)

### Software Requirements

- **Wireshark** (latest version with BLE support)
  - Download from [wireshark.org](https://www.wireshark.org/download.html)
- **nRF Sniffer for Bluetooth LE**
  - Download from [Nordic's website](https://www.nordicsemi.com/Products/Development-tools/nRF-Sniffer-for-Bluetooth-LE)
- **nrfutil** (for flashing the dongle)
  - Install via pip: `pip install nrfutil`

### Setup Instructions

#### Step 1: Flash the Sniffer Firmware

1. Download the nRF Sniffer for Bluetooth LE package from Nordic
2. Extract the package and locate the firmware hex file:
   - Usually in `nrf_sniffer_for_bluetooth_le/hex/sniffer_nrf52840dongle_nrf52840_<version>.hex`
3. Put the dongle into DFU (Device Firmware Update) mode:
   - Plug in the dongle
   - Press and hold the small button on the side
   - While holding, unplug and replug the USB dongle
   - Release the button - the LED should pulse red
4. Flash the firmware:
   ```bash
   nrfutil dfu usb-serial -pkg sniffer_nrf52840dongle_nrf52840_<version>.zip -p /dev/ttyACM0
   ```
   - On Windows, replace `/dev/ttyACM0` with the appropriate COM port (e.g., `COM3`)
   - On macOS, use `/dev/cu.usbmodem<number>`
5. After successful flashing, unplug and replug the dongle

#### Step 2: Install Wireshark Plugin

1. Extract the nRF Sniffer package
2. Locate the Wireshark extcap plugin:
   - `nrf_sniffer_for_bluetooth_le/extcap/`
3. Copy the plugin files to Wireshark's extcap directory:
   - **Linux**: `~/.config/wireshark/extcap/` or `/usr/lib/wireshark/extcap/`
   - **Windows**: `%APPDATA%\Wireshark\extcap\` or `C:\Program Files\Wireshark\extcap\`
   - **macOS**: `/Applications/Wireshark.app/Contents/MacOS/extcap/`
4. Make the plugin executable (Linux/macOS):
   ```bash
   chmod +x ~/.config/wireshark/extcap/nrf_sniffer_ble.sh
   ```
5. Restart Wireshark

#### Step 3: Capture BLE Traffic

1. **Start Wireshark**
2. **Select the nRF Sniffer interface**:
   - Look for "nRF Sniffer for Bluetooth LE" in the interface list
   - Click the gear icon next to it to configure
3. **Configure the sniffer**:
   - **Device**: Select your nRF52840 dongle (e.g., `/dev/ttyACM0` or `COM3`)
   - **Advertising Channel**: Leave as "All advertising channels" (37, 38, 39)
   - **BLE PHY**: Leave as "Auto" or select "1M" for most devices
4. **Start capture**:
   - Click "Start" to begin capturing
   - The dongle LED should turn green
5. **Identify your device**:
   - Look for advertising packets in Wireshark
   - Filter by device name or MAC address:
     ```
     bluetooth.device_name contains "LEDnet" or btle.advertising_address == aa:bb:cc:dd:ee:ff
     ```
6. **Follow the device**:
   - Right-click on an advertising packet from your device
   - Select "Follow" → "Bluetooth LE Connection"
   - This will track the connection automatically
7. **Control the device**:
   - Open the official app on your phone
   - Connect to the LED device
   - Perform various actions (see "What to Capture" section below)
8. **Stop and save**:
   - Stop the capture in Wireshark
   - Save as `.pcap` or `.pcapng` file
   - File → Save As → choose location

#### Tips for nRF Sniffer

- **Distance matters**: Keep the dongle relatively close to your LED device (within 1-2 meters)
- **Reduce interference**: Turn off other Bluetooth devices if possible
- **Multiple captures**: If you miss the connection, restart the capture and reconnect the app
- **LED indicators**:
  - Green: Capturing
  - Red pulsing: DFU mode
  - Off: Not powered or not running

### Analyzing the Capture

Once you have the capture:

1. **Filter for writes**:
   ```wireshark
   btatt.opcode == 0x52 || btatt.opcode == 0x12
   ```
   - `0x52` = Write Request
   - `0x12` = Write Command
2. **Look for the control characteristic**:
   - Usually `0000ff01-0000-1000-8000-00805f9b34fb` (write)
   - Notifications come from `0000ff02-0000-1000-8000-00805f9b34fb` (read/notify)
3. **Export packet data**:
   - Right-click on a packet → Copy → "...as Hex Dump"
   - Or use File → Export Packet Dissections → as JSON/CSV

---

## Method 2: Android HCI Snoop

This method uses Android's built-in Bluetooth HCI (Host Controller Interface) logging. It's easier to set up but requires an Android device.

### Requirements

- Android device (phone or tablet)
- USB cable for connecting to computer
- ADB (Android Debug Bridge) installed on your computer
  - Download: [Android SDK Platform Tools](https://developer.android.com/studio/releases/platform-tools)
- Official LEDnetWF/Zengge app installed

### Setup Instructions

#### Step 1: Enable Developer Options

1. Open **Settings** on your Android device
2. Navigate to **About Phone** (or **About Device**)
3. Find **Build Number**
4. Tap **Build Number** 7 times rapidly
5. You should see a message: "You are now a developer!"
6. Go back to main Settings

#### Step 2: Enable HCI Snoop Log

1. Go to **Settings** → **System** → **Developer Options**
   - On some devices: **Settings** → **Developer Options**
2. Scroll down to the Debugging section
3. Enable **Bluetooth HCI snoop log**
   - Some devices show "Enable Bluetooth HCI snoop log"
   - Others show "Bluetooth HCI snoop log" with On/Off toggle
4. Some devices will ask you to restart - do so if prompted

#### Step 3: Capture Traffic

1. **Ensure HCI logging is enabled** (green/on)
2. **Forget the device** in Bluetooth settings (if previously paired)
3. **Open the official app** (LEDnetWF, Zengge, Magic Hue, etc.)
4. **Connect to your LED device**
5. **Perform actions** (see "What to Capture" section below)
6. **Disconnect** when done

#### Step 4: Retrieve the Log File

The log file location varies by Android version and manufacturer:

On modern Android, the snoop log lives at `/data/misc/bluetooth/logs/btsnoop_hci.log`, which is **not readable without root** via a normal `adb pull` or a file manager. The bugreport method below works around this without root, so try it first.

**Common locations** (older Android / some manufacturers, for the manual methods):
- `/sdcard/btsnoop_hci.log` (some Samsung, older Android)
- `/sdcard/Android/data/btsnoop_hci.log`
- `/data/misc/bluetooth/logs/btsnoop_hci.log` (root-only via normal tools)
- `/data/misc/bluedroid/btsnoop_hci.log` (older Android)

**Method A: ADB Bugreport (Recommended - no root, no path guessing)**

`adb bugreport` invokes Android's `dumpstate` service, which runs as a privileged
system process. That lets it read the root-only snoop log and bundle it into a zip
for you, so you don't need root and don't need to know where the log lives. This is
the most reliable method on stock unrooted devices, and the path is the same
regardless of manufacturer. (Confirmed working with identical in-zip paths across
Android 10 through 16 on Nexus, Pixel and Motorola devices.)

> **Important**: `bugreport` only *retrieves* what was already logged - it does not
> start logging. You must have **Bluetooth HCI snoop log** enabled in Developer
> Options *before* you connect the app and perform your actions (see Step 3).

1. **Connect your device** to the computer via USB
2. **Enable USB Debugging** in Developer Options and **authorize the computer** (popup on phone)
3. **Do your capture first** (Step 3 above) with HCI snoop logging already enabled
4. **Generate and pull the bugreport** immediately afterwards (the snoop log is a
   fixed-size rotating buffer, so don't wait):
   ```bash
   adb bugreport capture.zip
   ```
   This can take 1-3 minutes and produces a zip of tens of MB - that's normal.
5. **Extract the snoop log** from the zip. It is found at:
   ```
   FS/data/misc/bluetooth/logs/btsnoop_hci.log
   ```
   (there may be rotated siblings such as `btsnoop_hci.log.last`). For example:
   ```bash
   unzip -o capture.zip "FS/data/misc/bluetooth/logs/btsnoop_hci.log*"
   ```
   Open `btsnoop_hci.log` directly in Wireshark (Step 5 below).
6. **Disable HCI snoop** after capturing (it can fill storage)

> **Note**: The main `.txt` file inside the bugreport also contains a small embedded,
> compressed "btsnooz" snippet. Ignore that - you want the full `btsnoop_hci.log`
> file under `FS/data/...`, which is the complete capture.

If `adb bugreport` is restricted on your device (rare, mostly heavily customised
ROMs), fall back to one of the methods below.

**Method B: Using ADB Pull (older Android, or logs on /sdcard)**

1. **Connect your device** to computer via USB
2. **Enable USB Debugging** in Developer Options
3. **Authorize computer** (popup on phone)
4. **Pull the log file**:
   ```bash
   # Try common locations
   adb pull /sdcard/btsnoop_hci.log btsnoop_hci.log
   adb pull /sdcard/Android/data/btsnoop_hci.log btsnoop_hci.log

   # If you have root access
   adb shell su -c "cp /data/misc/bluetooth/logs/btsnoop_hci.log /sdcard/"
   adb pull /sdcard/btsnoop_hci.log btsnoop_hci.log
   ```
5. **Disable HCI snoop** after capturing (it can fill storage)

**Method C: Using File Manager App**

1. Install a file manager app (e.g., [Solid Explorer](https://play.google.com/store/apps/details?id=pl.solidexplorer2))
2. Navigate to the log location
3. Copy the file to a location you can access
4. Transfer to your computer (USB, cloud, email, etc.)

**Method D: Android Studio**

1. Open **Android Studio**
2. Go to **View** → **Tool Windows** → **Device File Explorer**
3. Navigate to log location
4. Right-click file → **Save As**

#### Step 5: Open in Wireshark

1. **Launch Wireshark**
2. **Open the log**: File → Open → select `btsnoop_hci.log`
3. **Filter for your device**:
   ```wireshark
   bluetooth.addr == aa:bb:cc:dd:ee:ff
   ```
   Replace with your device's MAC address
4. **Filter for ATT writes**:
   ```wireshark
   btatt.opcode == 0x52 || btatt.opcode == 0x12
   ```

### Troubleshooting HCI Snoop

**Problem**: Can't find the log file (or `adb pull` gives "Permission denied")
- **Solution**: Use the **ADB Bugreport** method (Method A) - it reads the root-only log for you, so you don't need to locate it or have root
- **Solution**: Try all common locations listed above
- **Solution**: Check if HCI logging is actually enabled
- **Solution**: Some devices save to different locations - check XDA forums for your device model

**Problem**: Log file is empty
- **Solution**: Ensure you performed Bluetooth actions after enabling logging
- **Solution**: Restart Bluetooth or reboot device after enabling
- **Solution**: Some devices require Bluetooth to be turned off and on again

**Problem**: ADB not authorized
- **Solution**: Check phone for authorization popup
- **Solution**: Revoke USB debugging authorizations in Developer Options, then try again
- **Solution**: Run `adb kill-server` then `adb start-server`

**Problem**: File too large
- **Solution**: The log captures ALL Bluetooth traffic - filter in Wireshark
- **Solution**: Clear the log before capturing: Turn HCI logging off, delete old log, turn back on

---

## Method 3: iOS Packet Logging (Advanced)

**Note**: iOS BLE sniffing is significantly more difficult than Android and generally not recommended unless you have specific expertise.

### Requirements

- iOS device
- macOS computer with Xcode installed
- Device must be in developer mode

### Brief Overview

1. Connect iOS device to macOS
2. Open **Xcode** → **Window** → **Devices and Simulators**
3. Select your device
4. Click **gear icon** → **Start Logging**
5. Reproduce the actions
6. Stop logging and save the file
7. The log format is different from standard packet captures and requires parsing

**Recommendation**: Use the nRF52840 dongle method instead for iOS devices - it's much simpler and more reliable.

---

## What to Capture

To help us analyze the protocol, please perform these actions **in order** and note what you're doing:

### Basic Controls

1. **Power ON** - Turn the lights on
2. **Power OFF** - Turn the lights off  
3. **Power ON** again - Turn back on
4. Wait 2-3 seconds between each action

### Colors (Full Brightness)

5. **Pure RED** - RGB (255, 0, 0)
6. **Pure GREEN** - RGB (0, 255, 0)
7. **Pure BLUE** - RGB (0, 0, 255)
8. **Pure WHITE** - RGB (255, 255, 255)
9. **Yellow** - RGB (255, 255, 0)
10. **Cyan** - RGB (0, 255, 255)
11. **Magenta** - RGB (255, 0, 255)

### Brightness

12. **Brightness 100%** - Maximum brightness
13. **Brightness 50%** - Mid-level
14. **Brightness 25%** - Low brightness
15. **Brightness 10%** - Very dim
16. **Brightness 100%** - Back to full

### Effects (if available)

17. **Effect 1** - Select first effect
18. **Effect Speed Slow** - Slowest speed setting
19. **Effect Speed Fast** - Fastest speed setting
20. **Effect Speed Medium** - Middle speed
21. **Effect 2** - Select second effect (if available)
22. **Effect 5** - Select fifth effect (if available)
23. **Effect OFF** - Return to solid color mode

### Special Features (if your device has them)

24. **White/Color Temperature** mode (if separate from RGB)
25. **Segments** (if device has multiple sections)
26. **Music reactive** mode (if available)
27. **Custom effects** or patterns

### Important Notes

- **Wait 2-3 seconds** between each action so packets are clearly separated
- **Make notes** of the timestamp or packet number for each action
- **Try edge cases**: 
  - Brightness 0% (off vs. dim)
  - Rapid changes
  - Multiple quick color changes
  - Disconnecting and reconnecting

---

## Analyzing the Protocol

Once you have the capture, here's what to look for. The full protocol is documented in [protocol_docs/INDEX.md](protocol_docs/INDEX.md).

### Packet Structure

Every write to characteristic `ff01` is one command wrapped in an 8-byte transport header:

```
[0]   [1]   [2-3]        [4-5]          [6]             [7]     [8+]
00    seq   80 00        payload length  payload length  cmdId   payload
            (not split)  (16-bit)        + 1
```

**Examples** (payload after the 8-byte header in brackets):

```
State query:  00 01 80 00 00 04 05 0a [81 8a 8b 96]
Power on:     00 02 80 00 00 0d 0e 0b [3b 23 00 00 00 00 00 00 00 32 00 00 90]
```

### Key Observations

1. **Sequence** (byte 1): goes up by one with each packet
2. **Length** (bytes 4-5): length of the payload
3. **cmdId** (byte 7): `0a` or `0b`. Please note which one the app uses, because some lights ignore a command sent with the other value.
4. **Payload** (byte 8 onwards): the first byte or two are the command (`3b`, `31`, `e0 01`, `e1 21`, ...)
5. **Checksum**: on many commands the last payload byte is the sum of the other payload bytes AND 0xFF. Commands that start `e0`, `e1`, `e2` or `ec` have no checksum.

### Common Patterns

**Power State**:
- `0x23` = ON
- `0x24` = OFF

**Colour**:
- Three bytes `[R] [G] [B]` in the older `31` command
- Hue and saturation packed into two bytes, then a brightness byte, in the newer commands (`3b a1`, `e0 01 00 a1`, `e1 03`). See [protocol_docs/05_basic_commands.md](protocol_docs/05_basic_commands.md).

**Effects**:
- Effect ID (1 byte)
- Speed (1 byte): the range varies (0x01-0x64, 0x01-0x1F). On some commands the speed is inverted (a higher value is slower).

**Brightness**:
- Usually 0-100 (0x00-0x64)
- Sometimes separate from colour, sometimes scaled into the RGB values

### Look for Notifications

Lights send status updates back:
- Check packets on characteristic `0000ff02-0000-1000-8000-00805f9b34fb`
- Replies start `81` (older lights) or `ea 81` (newer lights), sometimes wrapped in a JSON string
- A reply sent right after each command shows what the command changed

---

## Sharing Your Captures

Once you have captured the traffic, please share:

### What to Include

1. **The capture file** (`.pcap`, `.pcapng`, or `btsnoop_hci.log`)
2. **Device information**:
   - Firmware version (from manufacturer data or app)
   - Product ID, if you know it (the `Device identity for` line of a debug log has it)
   - Device name as advertised
   - Where you bought it / brand name
   - Link to product page if available
3. **Your notes**:
   - What action corresponds to which packets
   - Timestamp or packet number for each action
   - Any special features the device has
4. **App information**:
   - App name and version
   - Download link (Play Store / App Store)

### How to Share

**Option 1: GitHub Issue**
1. Create a new issue at [github.com/8none1/lednetwf_ble/issues](https://github.com/8none1/lednetwf_ble/issues)
2. Title: "New device support: [Device Name]"
3. Attach the capture file (GitHub allows up to 25MB)
4. Include all the information listed above

**Option 2: Cloud Storage**
1. Upload to Google Drive, Dropbox, WeTransfer, etc.
2. Share the link in a GitHub issue
3. Include your notes and device info in the issue

**Option 3: Pull Request**
If you've already worked out the protocol:
1. Fork the repository and work in a branch
2. Add the product to `custom_components/lednetwf_ble/const.py` (`PRODUCT_CAPABILITIES`, or one of the IOTBT product ID sets) and any new command builder to `protocol.py`. There are no per-model files in version 2.
3. Run `python3 -m pytest tests -q`
4. Submit a pull request, with the capture file and notes in the description

---

## Privacy Considerations

### What's in the Capture

BLE captures may contain:
- **MAC addresses** of your devices and phone
- **Device names** you've set
- **WiFi credentials** if the device does WiFi provisioning over BLE
- All Bluetooth traffic from your device during the capture period

### Before Sharing

1. **Filter the capture** to only your LED device:
   - In Wireshark: `bluetooth.addr == aa:bb:cc:dd:ee:ff`
   - File → Export Specified Packets → Displayed
2. **Check for sensitive data**:
   - Review the exported file
   - Look for any data you don't want to share
3. **Anonymize if needed**:
   - You can change MAC addresses in the description
   - Remove any personal device names from your notes

---

## Alternative: Reading the Vendor App

A capture shows what one light was sent. The vendor app shows what every light is sent, with field names. Both are useful: bytes read from the app still need a test on a real light.

The current apps (Surplife, Dazzle Bright and other white labels of the same code) are written in Flutter, so the command builders are compiled Dart inside `libapp.so`. jadx only shows the thin Java shell. The route that works:

1. **Unpack the APK** (an APK is a zip file). The interesting parts are `lib/arm64-v8a/libapp.so` and `assets/flutter_assets/`.
2. **Run jadx** on the APK for the Java side. The advertisement scanner is `com/zengge/hagallbjarkan/device/ZGHBDevice.java`.
3. **Run [blutter](https://github.com/worawit/blutter)** on the `lib/arm64-v8a` folder: `python3 blutter.py <apk>/lib/arm64-v8a <out>`. The output has:
   - `asm/`: one file per Dart library, with function names and annotated arm64. The command builders are under `magichome2_send_command/src/`, `command_protocol_lib/wifi&ble/` and `app_common_command_lib/`. The product to page routing is under `magichome2_control_page/framework/launcher/`.
   - `pp.txt`: the object pool (string constants)
   - `objs.txt`: constant objects, including enum values
4. **Read the JSON templates** in `assets/flutter_assets/packages/magichome2_home_data_provide/assets/`: `ble_devices.json`, `wifi_dp_cmd.json`, `ble_dp_cmd.json`, `wifi_device_panel.json`. The integration ships copies of the first three in `custom_components/lednetwf_ble/data/`.
5. **Decode the device database** at `assets/flutter_assets/packages/briturn_core/assets/zg_device_db/data.mdb`. The file is an LMDB store of ObjectBox (FlatBuffers) rows: products, command protocols with minimum firmware, state protocols and control panels. The database lists more products than `ble_devices.json`.

Reading tips for the blutter asm:

- Small integers are stored doubled (Dart Smi), so `0xE1` shows as 450 and `0x21` as 66.
- Some methods are named but have no body under `asm/` (mixin methods that the compiler de-duplicated). Those can be disassembled straight from `libapp.so` at the address blutter prints.
- "No call site found" often means the caller is one of those missing bodies. Search the asm for the `bl` target address before giving up.
- Parameter names are mostly lost. Field names in the protocol docs come from JSON templates, from `toJson` methods and from log strings.

The maintainer's working copy of this analysis is kept outside this repository, at `/home/will/source/jadx/projects/dazzlebright/` (`blutter-out/` for the asm, `analysis/` for the written reports with file and line references, `tools/` for the helper scripts). Helper scripts in `tools/`: `fb.py` (decoder for `data.mdb`), `mixin_dis.py` (capstone disassembler for the missing method bodies) and `scenes.py` (scene table extractor). The results are written up in [protocol_docs/19_iotbt_families_and_routing.md](protocol_docs/19_iotbt_families_and_routing.md) and [protocol_docs/20_scene_and_music_commands.md](protocol_docs/20_scene_and_music_commands.md).

---

## Tools and Resources

### Software

- **Wireshark**: [wireshark.org](https://www.wireshark.org/)
- **nRF Sniffer**: [Nordic Semiconductor](https://www.nordicsemi.com/Products/Development-tools/nRF-Sniffer-for-Bluetooth-LE)
- **Android SDK Platform Tools**: [developer.android.com](https://developer.android.com/studio/releases/platform-tools)
- **nrfutil**: `pip install nrfutil`

### Hardware

- **nRF52840 Dongle**: [nordicsemi.com](https://www.nordicsemi.com/Products/Development-hardware/nRF52840-Dongle)
- Generic nRF52840 dongles: Search Amazon, AliExpress, etc.

### Documentation

- **Bluetooth Core Specification**: [bluetooth.com](https://www.bluetooth.com/specifications/specs/)
- **BLE Advertising**: Understanding how devices announce themselves
- **ATT Protocol**: Attribute Protocol used for reading/writing characteristics
- **GATT Services**: Generic Attribute Profile for BLE services

### Community

- **GitHub Issues**: [github.com/8none1/lednetwf_ble/issues](https://github.com/8none1/lednetwf_ble/issues)
- **Home Assistant Community**: [community.home-assistant.io](https://community.home-assistant.io/)
- **Reddit**: r/homeassistant, r/bluetooth

---

## Example Analysis

Here's a quick example of analyzing a simple capture.

### Packet: Turn On

```
00 02 80 00 00 0d 0e 0b 3b 23 00 00 00 00 00 00 00 32 00 00 90
```

**Breakdown**:
- `00` - header flags
- `02` - sequence number
- `80 00` - not split into fragments
- `00 0d` - payload length (13 bytes)
- `0e` - payload length + 1
- `0b` - cmdId
- `3b 23` - command `3b`, mode `23` = power on
- `00 00 00 00 00` - unused in a power command
- `00 00 32` - fade time
- `00 00` - unused
- `90` - checksum: the sum of the 12 payload bytes before, AND 0xFF

### Packet: Set Red (older RGB controller)

```
00 05 80 00 00 09 0a 0b 31 ff 00 00 00 00 f0 0f 2f
```

**Breakdown**:
- `00 05 80 00 00 09 0a 0b` - transport header, 9-byte payload
- `31` - RGB colour command
- `ff 00 00` - red 255, green 0, blue 0
- `00 00` - warm white, cool white
- `f0` - mode: RGB
- `0f` - terminator
- `2f` - checksum

The first capture of a new light rarely decodes this cleanly. Make a guess, compare several packets where only one thing changed, and refine.

---

## Frequently Asked Questions

**Q: How long should I capture for?**  
A: Just long enough to perform all the actions listed above - usually 2-5 minutes total.

**Q: The capture file is huge (hundreds of MB)**  
A: Filter it in Wireshark to only your device's MAC address before exporting. Most of the data is probably from other Bluetooth devices.

**Q: Can I capture from multiple devices at once?**  
A: Yes, but it's clearer to capture one device at a time to avoid confusion in analysis.

**Q: My device uses WiFi, not Bluetooth**  
A: This guide is specifically for BLE devices. WiFi-based LEDnetWF devices are different and not covered by this integration.

**Q: The official app won't connect during capture**  
A: Try moving the sniffer dongle further away, or try the Android HCI method instead which doesn't interfere with connections.

**Q: I already have Wireshark experience - any shortcuts?**  
A: Look for writes to UUID `ff01`, extract just those packets, focus on the value field of ATT Write Request/Command packets.

**Q: Can I help even if I can't capture traffic?**  
A: Yes! If someone else provides a capture, you can help analyze it. Programming knowledge of Python is helpful.

---

## Next Steps

Once traffic is captured:

1. **Open an issue** with the capture and your notes
2. **Test a beta release** when support is added, and report what works
3. **Help others** who have the same device

Thank you for helping expand device support!
