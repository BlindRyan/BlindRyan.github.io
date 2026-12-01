# PS22 Accessible Mixer
Version 1.0.0, for Windows 10 and 11, 64-bit.

**Download:** [PS22-Accessible-Mixer.zip](https://blindryan.github.io/downloads/PS22-Accessible-Mixer.zip) (the program and a short guide). Extract it and run `PS22 Accessible Mixer.exe`. Nothing needs installing.

## What this is

Maono Pro Studio, the control software for the Maono PS22 audio interfaces, draws its whole window itself, so JAWS, NVDA and Narrator can't read any of it. PS22 Accessible Mixer does the same job with standard Windows controls. Every control has a name, Tab and the arrow keys work, and your screen reader tells you what each control is and what it's set to.

It was made for and tested with the **PS22 Lite**. It is written to work with the PS22 and PS22 Live too, but those haven't been tested yet.

This program isn't made by or connected with Maono. It talks to the interface through the driver that Maono Pro Studio installs.

## Before you start

- Install Maono Pro Studio from Maono's website, if you haven't already. This program needs its driver.
- Close Maono Pro Studio, including its icon in the system tray, so the two programs don't change the same settings at once. When Maono Pro Studio starts again, it puts back its own saved routing.
- Plug in the PS22.

If Windows says "Windows protected your PC" when you run the program, choose **More info**, then **Run anyway**. The program isn't code-signed.

## The window, in Tab order

**Device** shows the name of the connected interface. **Refresh** looks for it again, for example if you plugged it in after starting the program.

### Routing

The PS22 has a mixer inside it that decides which sounds go to which outputs. You set it one output at a time.

1. **Send to:** choose an output with the arrow keys:
   - Headphones (HP Out 1/2)
   - Computer recording from Maono MIC In 1/2
   - Computer recording from Maono VC In 1/2
   - Computer recording from Maono VC In 3/4
   - Computer recording from Maono Loopback 1/2
   - Phone (OTG Out 1/2), on models with a phone connection

   The "computer recording" outputs are the recording devices that Windows, OBS, Zoom or your DAW see.
2. **Sources heard on this output:** one checkbox for each source. Checked means that source goes to the output you chose.
   - Microphones (MIC In 1/2)
   - Computer sound played to Maono HP Out 1/2
   - Computer sound played to Maono VC Out 1/2
   - Computer sound played to Maono VC Out 3/4
   - Computer sound played to Maono Loopback 1/2
   - Phone (OTG In 1/2), on models with a phone connection

   The "computer sound" sources are the playback devices Windows shows for the PS22.
3. **Volume of this output:** 0 to 100. The arrow keys move by 1, Page Up and Page Down by 10.
4. **Mute this output.** Unmuting goes back to the volume you had.

**Route headphones to phone** appears only on models with a phone (OTG) connection. The PS22 Lite doesn't have one.

#### Examples

- **Hear yourself in your headphones:** in Send to, choose Headphones, then check Microphones.
- **Send music from your computer into OBS along with your voice:** play the music to Maono VC Out 1/2 in Windows. In Send to, choose Computer recording from Maono MIC In 1/2, then check Computer sound played to Maono VC Out 1/2. OBS, using Maono MIC In 1/2, now gets your voice and the music together.

### Routing presets

- **Preset:** choose a saved preset.
- **Load preset** puts that preset's routing and volumes back.
- **Save as new preset** saves the current routing and volumes under a name of up to 20 characters.
- **Delete preset** removes the chosen preset.
- **Maono defaults** puts the routing and volumes back the way Maono sets them up.

### Audio settings

- **Sample rate:** 44.1 to 192 kHz.
- **ASIO buffer size:** 8 to 2048 samples. Smaller means lower latency, but more chance of clicks.
- **Safe mode:** adds extra buffering, for fewer clicks and a little more latency.
- **Apply audio settings:** applies the three settings above.
- **Latency** shows the current input and output latency.

Close any program that is using the PS22 for audio before changing the sample rate.

### Keys

Alt plus the underlined letter jumps to a control, for example Alt+S for Send to, Alt+V for the volume and Alt+P for presets. Escape closes the program.

Presets and volumes are saved in `%APPDATA%\PS22 Accessible Mixer\settings.ini`.

## If something goes wrong

- **"No Maono interface found":** plug the PS22 in, wait a few seconds, then press Refresh.
- **A change is refused with "invalid device state":** unplug the PS22, plug it back in, and press Refresh.
- **The routing changes back by itself:** Maono Pro Studio is probably running. Close it, including its tray icon.

## For developers

The program is a single C file using the Win32 API. It loads `MaonoProStudio2x2api_x64.dll`, Maono's build of the Thesycon TUSBAudio API, from `C:\Program Files (x86)\Maono\MaonoProStudio2x2`. That DLL is Maono's and isn't included here.

- Mixer: `TUSBAUDIO_GetDspProperty` and `TUSBAUDIO_SetDspProperty` with a buffer that starts `{0x4D, command}`.
  - `0xC8` sets routing points. Each entry is 8 bytes: input type, input number, output type and output number, one byte each, then a 32-bit value. `0x01000000` means 100%.
  - `0xC9` sets output levels. Each entry is a 16-bit node (type, plus number shifted left 8) and a 32-bit value.
  - `0x64` to `0x69` read the channel counts.
  - Types: 0 is the phone (OTG), 1 is the interface's own inputs and headphone outputs, 2 is the channels to and from the computer.
- Phone (OTG) routing: a class request to wValue `0x2200`, wIndex `0x0100`. Don't send it to the PS22 Lite (USB product ID `0x0004`). It times out, and afterwards the driver refuses mixer changes until the interface is reconnected.
- ASIO buffer and safe mode: `TUSBAUDIO_SetASIOBufferPreferredSize(instance, sampleRate, size, flags)`. Flag `0x10000` is safe mode.

To build it with MinGW-w64, run `source/build.sh`. The guide with the same instructions in web form is at https://blindryan.github.io/ps22-mixer.html
