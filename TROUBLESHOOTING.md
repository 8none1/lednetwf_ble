# Troubleshooting

This page covers debug logs, common problems, and how to install or leave a beta release.

## Capturing a debug log

A debug log is the first thing asked for on any bug report.

### Method 1: from the integration page

Use this method if the light is already added to Home Assistant.

1. Go to **Settings** > **Devices & services**.
2. Open the **LEDnetWF BLE** integration.
3. Open the three-dot menu and click **Enable debug logging**.

![image](https://github.com/user-attachments/assets/3023e178-738b-4a2b-b4f8-c906c6ff1bc0)

4. Reproduce the problem. Send at least one command, for example turn the light on, then try the actions that do not work.
5. Go back to the integration and click **Disable debug logging**.
6. The log file downloads automatically.

### Method 2: from configuration.yaml

Use this method if the light cannot be added at all, or if the log has to cover Home Assistant startup.

1. Add this to `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.lednetwf_ble: debug
```

2. Restart Home Assistant.
3. Reproduce the problem.
4. Go to **Settings** > **System** > **Logs** and download the full log.

### What a useful log contains

Check that the file has these lines before you attach the file:

| Line starts with | What the line tells us |
|---|---|
| `Device identity for` | Product IDs, firmware versions, the protocol override and the raw advertisement data. The integration writes the line before the first command of each debug session, so a command must be sent while debug logging is on. |
| `Sending to` | The exact bytes of each command sent to the light. |
| `Advert via ... raw=` | Each advertisement received from the light, the proxy or adapter that heard the advert, the raw packet, the state read from the advert, and whether that state was applied (`applied`, or `skipped` with the reason). Identical adverts are logged at most once every 30 seconds. A light stops advertising while connected, so a short log may have none of these lines. |

## Downloading diagnostics

From 3.0.2-beta3, each light has a diagnostics file. The file holds the light's identity, settings, capabilities, LED configuration (LED count, segments, chip type, colour order, and the IC type and wiring type an IOTBT segment lamp reports), last known state and last advertisement, so you can attach it to an issue alongside the debug log.

1. Go to **Settings** > **Devices & services** > **LEDnetWF BLE**.
2. Open the three-dot menu on the light and click **Download diagnostics**.

The file contains the light's Bluetooth MAC address.

## Attaching a log to an issue

1. Read the log before posting. The log can contain Bluetooth MAC addresses and lines from other Home Assistant components. Remove anything you do not want to share.
2. Go to the [issues page](https://github.com/8none1/lednetwf_ble/issues) and open a new issue, or open your existing issue.
3. Drag the file into the comment box. GitHub accepts `.log`, `.txt` and `.zip` files. Zip a large log first.
4. For a short snippet, paste the lines inside a code block.

Please also include:

- the Bluetooth name of the light (for example `IOTBT65C`), where you bought the light and which phone app controls it
- what works and what does not: power, colour, brightness, white, effects
- your Home Assistant version and the integration version, including the beta number
- how Bluetooth reaches the light: USB adapter, ESPHome proxy, Shelly scanner, and whether Home Assistant runs in a virtual machine

## Common problems

### The light is not discovered

- Check that Bluetooth works in Home Assistant (**Settings** > **Devices & services** > **Bluetooth**).
- The Bluetooth name of the light must start with `LEDnetWF`, `IOTWF` or `IOTB`.
- Close the vendor app. A light that is connected to a phone stops advertising.
- Move the light closer to the adapter or proxy.

### "No backend with an available connection slot"

Home Assistant could not open a Bluetooth connection.

- ESPHome proxies have a small number of connection slots. Shorten the disconnect delay on your lights, or add a proxy.
- Bluetooth passed through to a virtual machine can be unreliable.
- Try a different USB port or adapter.

### Power works, but colour or effects do nothing

- For a light named `IOTBT...`, open **Configure** on the device and try the `segment`, `telink` and `v3` values of the **IOTBT protocol** option in turn. See the [README](README.md#iotbt-protocol).
- If no value works, the light is probably a model the integration does not know yet. Please send a debug log.

### Colours are wrong, or only part of the strip lights up

The LED settings do not match the hardware. Open **Configure** on the device and correct the LED count, chip type and colour order. See the [README](README.md#led-settings).

**IOTBT segment lights have no colour order option.** If red shows as green on one of those, the lamp
itself is converting the colour into the wrong channel order, and no Home Assistant setting can correct
it. Open the light in the vendor app (Surplife, Magic Home or Zengge), find the **colour calibration**
page in the device's settings, and run through it once. The app walks you through the channels one at a
time and writes the result into the lamp, so the correction holds afterwards in Home Assistant as well.
You can uninstall the app again once the lamp is right.

If your lamp has no colour calibration page, please open an issue saying which light it is and attach the
diagnostics file, whose `led_config` block carries the IC type and wiring type the lamp reports.

### Home Assistant shows an old state

- With several Bluetooth proxies, update to 2.0.1-beta34 or later. Earlier releases could apply an old state that a proxy had remembered.
- A light takes a moment to report a change. State replies that arrive within half a second of a command are held back until commands stop.
- Brightness changed with a remote while an effect is running is not reported by most lights, so Home Assistant cannot follow that change.
- State from advertisements is not used while Home Assistant is connected to the light, nor for 60 seconds after the connection closes.

**What to send us** when a change made with the remote or the vendor app does not show up: turn on debug logging, wait until Home Assistant has been disconnected from the light for more than a minute, change the light with the remote, wait 10 seconds, then download the log. Say what you changed and when. The `Advert via` lines show what the light advertised and whether Home Assistant applied it.

### A light shows as unavailable

A light shows as unavailable when Home Assistant has not heard it for a few minutes and is not connected to it. See [Availability](README.md#availability).

- Check that the light has power, and that the vendor app is not connected to it.
- If the light still works but goes unavailable now and then, its adverts are being missed: add an adapter or ESPHome proxy closer to the light, or turn on **Always show as available** in the light's options.

### An IOTBT light shows "Retrying setup"

Home Assistant has not heard an advertisement from the light since it started, so the integration cannot tell which model the light is. Setup waits rather than create the light with the wrong controls. Setup finishes by itself as soon as Home Assistant hears the light. If it never does, check that the light has power, close the vendor app, and move the light closer to an adapter or proxy.

### The vendor app cannot connect

Only one device can be connected to the light at a time. With the disconnect delay set to 0, Home Assistant holds the connection all the time. Set a delay above 0, or disable the device in Home Assistant while you use the app.

### A light stopped working after the upgrade from 1.x

Delete the device in Home Assistant and add the device again. From 3.0.2, **Settings** > **Repairs** lists each light still set up by 1.x.

## Installing a beta release

1. Open HACS.
2. Open the LEDnetWF BLE integration.
3. In the three-dot menu choose **Redownload**.
4. Tick **Show beta versions**.
5. Pick the beta release in the version list and click **Download**.
6. Restart Home Assistant.

![image](https://github.com/user-attachments/assets/14f81259-c68a-4ad9-a077-5c16c926ac40)

Home Assistant may offer an "update" back to the previous stable release while a beta is installed. Ignore the offer while you are testing.

If you find a bug in a beta, please log an issue and say which beta you are running.

## Going back to a stable release

1. Open HACS.
2. Open the LEDnetWF BLE integration.
3. In the three-dot menu choose **Redownload**.
4. Untick **Show beta versions**.
5. Pick the stable release in the version list and click **Download**.
6. Restart Home Assistant.
