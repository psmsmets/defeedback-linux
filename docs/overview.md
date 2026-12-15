# Alpha Labs De-Feedback on Linux

Run the Windows De-Feedback VST3 with native Linux REAPER, yabridge, and a Wine build with Direct2D and DirectComposition patches. Start with a Focusrite Scarlett over USB at 48 kHz. Mono routing templates support up to eight independent paths.

```mermaid
flowchart LR
    Desktop["REAPER desktop shortcut, command, or autostart"] --> Reaper["Native REAPER"]
    Reaper --> Bridge["yabridge"]
    Bridge --> Wine["Patched Wine"]
    Wine --> Prefix["Permanent De-Feedback prefix"]
    Prefix --> VST["Windows De-Feedback VST3"]
```

## Validation status

**Test system for all interfaces** — Beelink EQ12, Intel N100, 16 GB DDR5, 500 GB SSD, dual Intel i226 2.5 GbE. Native Linux REAPER, ALSA, yabridge and De-Feedback VST3.

| USB interface | Active mono plugins | ALSA rate | Buffer (samples) | Round-trip latency |
| --- | ---: | ---: | ---: | ---: |
| Focusrite Scarlett Solo 4th Gen | 1 | 48 kHz | 64 | 8.1 ms |
| Behringer U-Phoria UMC202HD | 2 | 96 kHz | 64 | 7.43 ms |
| Behringer U-Phoria UMC202HD | 2 | 48 kHz | 64 | 10.88 ms |
| Behringer U-Phoria UMC202HD | 2 | 48 kHz | 32 | 9.42 ms |
| Audient EVO8 | 4 | 48 kHz | 64 | tbd |
| Allen & Heath CQ12T | 5 | 48 kHz | 64 | tbd |

`tbd` = pending remeasurement. All latency values include active De-Feedback processing.

**Pending tests** — UMC202HD sustained stability at 96 kHz, SQ insert operation (desk output fault), and eight simultaneous mono plugins.

## Prepare Ubuntu Studio

Use **Ubuntu Studio 26.04.1 LTS, amd64**, with its Plasma desktop. Download the ISO and verify its checksum from the [official release directory](https://cdimage.ubuntu.com/ubuntustudio/releases/resolute/release/). Write it to a USB drive of at least 8 GB with [balenaEtcher](https://etcher.balena.io/), boot the Beelink from USB, and choose **Minimal installation**. Writing the image erases the USB drive; installation erases the selected target disk.

## Install and run

Copy the [Linux bundle](../defeedback-linux/) to Ubuntu Studio and follow [setup and operation](setup.md). Use the Scarlett for the initial USB audio test. The launcher selects a supported USB device and generates its mono project; [manual templates](reaper-projects.md) are available for other routing, including AES67. Open the plugin editor with REAPER's **UI** button for [license management](setup.md#license-management-in-reaper).

## Measure stability and latency

### USB measurement setup

Open Sound Meter on a MacBook Pro (M1 Pro) sends the same white noise to two outputs of the measurement interface, usually an Audient EVO8.

- **Reference** — One output loops back directly to an input on the measurement interface via a physical cable.
- **Test** — The other output feeds the USB interface under test. REAPER on the Beelink processes the signal through De-Feedback and returns it through that interface to a second measurement input.

Open Sound Meter uses the impulse response to measure the delay of the processed signal relative to the hardware loopback.

### Stability and optimization

**yabridge investigation** — At 96 kHz and 64 samples, the UMC202HD round trip increased by 1.09 ms with processing enabled. The contribution from yabridge is unknown. Compare a native pass-through plugin with its bridged Windows build under identical settings to estimate bridge overhead.

- Start with the Scarlett at 64 samples. Smaller buffers caused clicks or dropouts. Change one setting per run. The next automatic launch restores the [device defaults](setup.md#automatic-usb-startup).
- For a PipeWire test, check `RATE` and `QUANT` on the active driver row in `pw-top`. Press `c` at the start of each run and monitor `ERR`. For direct ALSA, check the active format in REAPER and listen to or record the physical output. [PipeWire `pw-top`](https://docs.pipewire.org/devel/page_man_pw-top_1.html)
- Test the chosen setting for at least **30 minutes**, monitor glitches, and repeat after a cold boot. Record the audio backend, software versions, channel count, rate, buffer, and latency. Measure bypass and active processing separately; do not treat a block duration as round-trip latency.

## Optional AES67 test

The reference console is an **Allen & Heath Avantis Solo** with an **Allen & Heath Dante 64 V3** card. Use Dante/AES67 at **48 kHz**, matching the REAPER project.

Test four mono paths from Avantis Solo through Linux De-Feedback and back before trying eight. Follow [AES67 setup and testing](aes67.md). This audio path has not yet been validated on hardware.
