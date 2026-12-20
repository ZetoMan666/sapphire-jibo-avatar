# Jibo Avatar

![Jibo](jibo-avatar-256.png)

Jibo the robot as the body of whoever you talk to in [Sapphire](https://github.com/ddxfish/sapphire): their voice from his speaker, their wake word heard by his ears, their feelings on his eye and light ring, his cameras, and his moves.

There are two halves, and both are in this package:

- a **plugin** for Sapphire, on your computer
- a **skill** called Sapphire Avatar, on Jibo

They talk to each other over your home network only.

> **Status:** this is a community plugin. I am currently working towards making it an official Sapphire plugin.

## Screenshots

Click a picture to see it full size. The robot's name and address are covered, and the camera's picture is blurred.

**The test page** (Apps > Jibo Avatar), to try each of Jibo's parts by hand:

| Voice | Body |
|---|---|
| [![Voice](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-voice.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-voice.png) | [![Body](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-body.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-body.png) |

| Eye | Camera |
|---|---|
| [![Eye](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-eye.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-eye.png) | [![Camera](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-camera.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-camera.png) |

| Light Ring | Ears |
|---|---|
| [![Light Ring](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-light-ring.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-light-ring.png) | [![Ears](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-ears.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/app-ears.png) |

<details>
<summary><b>The device's settings</b> (8 tabs)</summary>

| Status | Ears |
|---|---|
| [![Status](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-status.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-status.png) | [![Ears](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-ears.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-ears.png) |

| Camera | Body |
|---|---|
| [![Camera](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-camera.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-camera.png) | [![Body](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-body.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-body.png) |

| Voice | Touch |
|---|---|
| [![Voice](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-voice.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-voice.png) | [![Touch](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-touch.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-touch.png) |

| Light Ring | Eye |
|---|---|
| [![Light Ring](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-light-ring.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-light-ring.png) | [![Eye](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-eye.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/device-eye.png) |

</details>

<details>
<summary><b>The skill on Jibo's own web page</b></summary>

[![The Sapphire Avatar skill in the list of skills](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/robot-skills-page.png)](https://raw.githubusercontent.com/ZetoMan666/sapphire-jibo-avatar/screenshots/robot-skills-page.png)

</details>

## What you need

- **Sapphire 2.16 or newer**, working on your Windows or Linux computer, with a voice and speech recognition set up.
- A Jibo with **root SSH access**, and its root password. This package does not unlock a robot.
- Jibo's Skills page opening at `http://<robot ip>:8779`.
- Any Jibo software that has what the skill needs. Run `check` to find out: it changes nothing, and names anything that is missing. Tested on the 2018 software (SDK 13) and the 2019 software (SDK 15).
- Jibo and the computer on the same network.
- Windows 10 or 11, macOS or Linux to run the robot installer.
- If Sapphire runs inside WSL: Python for Windows as well ([python.org](https://www.python.org)).

## Install

### 1. The plugin, in Sapphire

1. Open **Settings > Plugins** and switch the banner to **Unsigned plugins ALLOWED**. This is a community plugin, so it is not signed.
2. Press **+ Install Plugin** and give it this page's GitHub address, or the .zip.
3. Turn on **Jibo Avatar**.
4. Open **System > Devices**, press **+ Add Device** and choose **Jibo Avatar**.

If Windows asks whether Python may use the network, allow it on private networks. Jibo cannot join without it.

### 2. The skill, on Jibo

Download this package (**Code > Download ZIP**) and unzip the whole folder.

**Windows:** double-click `Install_on_Jibo.bat`, type Jibo's IP address, then `check`. If it ends with `OK: ready.`, run it again and type `apply`.

**macOS or Linux:** open a terminal in the folder.

```sh
sh install-on-jibo.sh <robot ip> check
sh install-on-jibo.sh <robot ip> apply
```

The first time, SSH asks whether you trust the robot: type `yes`. Then type the root password. Nothing shows while you type it.

### 3. Start

1. **Restart Jibo once.** Until then he cannot hear you.
2. Open `http://<robot ip>:8779` and press **Launch** on Sapphire Avatar. His motors find their center first, so give him some room.
3. When he has joined, his light ring flashes green.
4. Say the wake word, "Hey Sapphire" unless you change it, and talk.

His settings are in **System > Devices > Jibo Avatar**. To try each part by hand, open **Apps > Jibo Avatar**.

## Good to know

- **Cameras and microphone are on by default** while the skill runs, and he looks around by himself now and then. The pictures and sound go to your Sapphire, and from there to whichever AI and speech services you chose in it. Each has its own switch in the device's settings.
- **The first time he joins**, he sends the plugin the list of his animations and his own laughs. That takes a few seconds, and until then he cannot play them.
- Anyone on your network can reach the plugin's port, so keep Jibo on a network you trust.

## Update

- **Plugin:** if you installed it from the GitHub address, Settings > Plugins > **Check Updates**. If you used a .zip, install the new .zip the same way; your settings stay.
- **Skill:** press **Stop** on the Skills page, download the new package and run `apply` again.

## Take it off

Press **Stop** on the Skills page, then run the same file with `undo`. Restart Jibo once afterwards. Remove the plugin in Settings > Plugins. Uninstalling it there also deletes what it saved, such as voice moods you tuned, so to update it install the new version over the old one instead.

## If something goes wrong

| What you see | What to do |
|---|---|
| `Connection refused` or `timed out` | Check the IP address, that Jibo is on, and that SSH access is enabled. |
| `Permission denied` | The root password is wrong. |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | Normal if another robot or device had this address before. If you are sure it is your Jibo, run `ssh-keygen -R <robot ip>` and try again. |
| `does not have what the skill needs` | This Jibo's software is too old: the message names the missing parts. Nothing was changed. |
| `Sapphire Avatar is running` | Press **Stop** on the Skills page first. |
| Jibo keeps saying `Looking for Sapphire Plugin…` | Check that the plugin is on and the device is added, and that your firewall lets Python in. Then give him the computer's address: add it after `apply`, for example `sh install-on-jibo.sh <robot ip> apply 192.168.1.20`. On Windows, run `Install_on_Jibo.bat <robot ip> apply 192.168.1.20` in a terminal. |
| He speaks but never hears you | Restart Jibo once after installing: `check` tells you if he still needs it. Then check that **Ears on** is set. |
| Live video is slow, like a row of photos | On a Jibo with 2018 software, restart him once after installing, then run `check`: it says whether live video is possible. If not, he sends photos one after another instead. |
| His motors do not move | Press **Re-Index** in the device's Body settings. |
| Anything else | Sapphire's log has lines starting with `[JIBO]` that say what happened. |

Ports, if you need them for a firewall: TCP 8797 on the computer with Sapphire (8798 if Sapphire runs inside WSL), and UDP 47474 from the computer to Jibo.

## What it changes on the robot

- adds one folder, `/opt/jibo/Jibo/Skills/sapphire-avatar`
- adds two lines to `/etc/asound.conf`, so that skills may use the microphone. The original is kept in `/var/jibo/sapphire-avatar-backup`
- on 2018 software only: adds two GStreamer plugins to `/usr/lib/gstreamer-1.0`, because his live video needs them
- writes `/var/jibo/sapphire-avatar.json` with your computer's address, only if you gave it or Jibo's firewall would hide the computer from him

No other skill, service or setting is changed. `undo` takes all of it back.

Jibo's own software is not in this package. The skill uses the SDK that is already on your robot, and the robot supplies his own animations and laughs.

## For developers

The plugin is the top folder; the skill and its installer are in `robot/src`. `robot/sapphire-avatar.tar.gz` is what is sent to the robot: `install.sh`, `skill/` and `gst/` from `robot/src`, packed.

Sapphire's image server can start and stop together with Jibo. This is off unless you set it up: see the top of `sdserver.py`.

This is a community project, not made or supported by Jibo Inc. or by Sapphire's makers. It moves a real robot: use it at your own risk.

## License

[MIT](LICENSE), copyright (c) 2026 ZetoMan666. This covers the files in this repository, not the software already on your Jibo, and not the two GStreamer plugins in `robot/src/gst`. Those are open source under the LGPL, taken unchanged from Ubuntu 16.04; `robot/src/gst/README.txt` says where their source code is.
