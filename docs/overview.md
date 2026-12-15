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

## Test hardware

The reference system is a **Beelink EQ12** with a 12th Gen Intel Alder Lake-N100 processor (4 cores, 4 threads, up to 3.40 GHz), 16 GB DDR5 RAM, a 500 GB SSD, and two Intel i226 2.5 GbE network interfaces.

[Alpha Labs recommends Scarlett for Windows](https://alphalabsaudio.com/defeedback/). The Linux tests below are independent.

## Validation status

USB round-trip latency on the Beelink EQ12, with De-Feedback bypassed or active. Rate and buffer are ALSA settings. **tbd** means pending remeasurement. A dash means no result was reported.

| USB device | Tested paths¹ | Rate / buffer | Bypassed | Active | Test notes |
| --- | ---: | --- | ---: | ---: | --- |
| Focusrite Scarlett Solo 3rd Gen | 2 | 48 kHz / 64 samples | — | 8.1 ms | Setup default. Smaller buffers caused clicks or dropouts. |
| Behringer U-PHORIA UMC202HD | 2 | **96 kHz / 64 samples** | 6.34 ms | 7.43 ms | Profile default. Sustained stability still needs testing. |
| UMC202HD | 2 | 48 kHz / 64 samples | 10.88 ms | 10.88 ms | Comparison run |
| UMC202HD | 2 | 48 kHz / 32 samples | 7.73 ms | 9.42 ms | Comparison run |
| Audient EVO8 | 4 | 48 kHz / 64 samples | tbd | tbd | Autostart confirmed with the activated plugin in the [four-path project](images/defeedback-reaper-evo8-4ch.png). |
| Allen & Heath CQ12T | 5 | 48 kHz / 64 samples | tbd | tbd | Activated plugin loaded on [inputs 6–10 → outputs 1–5](images/defeedback-reaper-cq12t-5ch.png). |
| Allen & Heath SQ | — | — | — | — | USB audio tested. A desk output fault blocked the insert test. |

¹ Mono path counts apply to each device. Individual latency runs did not specify the number of active paths.

The Scarlett test reported on 25 November 2026 used pink noise and an impulse response in Open Sound Meter v1.55 on a MacBook M1 Pro with an EVO8 as the measurement interface. The UMC202HD results were reported on 15 December 2026.

- **Capacity** — Four stereo instances ran stably. The software supports up to eight mono paths. Testing at that limit is still pending.
- **Startup** — The Beelink booted without a monitor. [Automatic recovery and AES67 service startup](setup.md#startup-selection) are unavailable. The early AES67 launch option is for testing only.

## Prepare Ubuntu Studio

Use **Ubuntu Studio 26.04.1 LTS, amd64**, with its Plasma desktop. Download the ISO and verify its checksum from the [official release directory](https://cdimage.ubuntu.com/ubuntustudio/releases/resolute/release/). Write it to a USB drive of at least 8 GB with [balenaEtcher](https://etcher.balena.io/), boot the Beelink from USB, and choose **Minimal installation**. Writing the image erases the USB drive; installation erases the selected target disk.

## Install and run

Copy the [Linux bundle](../defeedback-linux/) to Ubuntu Studio and follow [setup and operation](setup.md). Use the Scarlett for the initial USB audio test. The launcher selects a supported USB device and generates its mono project; [manual templates](reaper-projects.md) are available for other routing, including AES67. Open the plugin editor with REAPER's **UI** button for [license management](setup.md#license-management-in-reaper).

## Measure stability and latency

- Start with the Scarlett at 64 samples. Change one setting per run. The next automatic launch restores the [device defaults](setup.md#automatic-usb-startup).
- For a PipeWire test, check `RATE` and `QUANT` on the active driver row in `pw-top`. Press `c` at the start of each run and monitor `ERR`. For direct ALSA, check the active format in REAPER and listen to or record the physical output. [PipeWire `pw-top`](https://docs.pipewire.org/devel/page_man_pw-top_1.html)
- Test the chosen setting for at least **30 minutes**, monitor glitches, and repeat after a cold boot. Record the audio backend, software versions, channel count, rate, buffer, and latency. Measure bypass and active processing separately; do not treat a block duration as round-trip latency.

## Optional AES67 test

The reference console is an **Allen & Heath Avantis Solo** with an **Allen & Heath Dante 64 V3** card. Use Dante/AES67 at **48 kHz**, matching the REAPER project.

Test four mono paths from Avantis Solo through Linux De-Feedback and back before trying eight. Follow [AES67 setup and testing](aes67.md). This audio path has not yet been validated on hardware.
