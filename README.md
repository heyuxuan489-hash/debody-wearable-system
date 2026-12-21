# DeBody | Collaborative movement play

DeBody is a modular wearable system designed for children to play together during sensory integration activities. Each child contributes a movement to a shared challenge.

**The current demo supports two players.** One performs jumping jacks and the other spins. Each wearable recognises its player's movement and sends a prediction to the desktop controller. When the prediction meets the target, the controller advances the shared activity and sends a vibration command to that player's device. Support for larger groups is a design goal.

## Explore the code

- [Arduino code](arduino-code/) runs on the two wearable boards and the RFID station.
- [Python code](python-code/) runs on the coach's computer and coordinates the devices, on-screen cues and feedback.

| Component | What to look for |
| --- | --- |
| [Python controller](python-code/debody.py) | Bilingual coach interface, device registration, BLE communication, turn-taking and feedback |
| [Wearable 1](arduino-code/Nano_01/Nano_01.ino) and [wearable 2](arduino-code/Nano_02/Nano_02.ino) | Sensor sampling, on-device inference and vibration commands. The two boards advertise distinct Bluetooth names. |
| [RFID station](arduino-code/UNO_RFID/UNO_RFID.ino) | Reads tag IDs and sends button presses to the controller over USB serial |
| [Example device map](python-code/examples/devices.json) and [action assignments](python-code/examples/bindings.json) | Illustrate how the app associates a tag with a wearable and a movement. The tag IDs are placeholders. |

## How a round works

1. The coach registers each wearable's RFID tag against its Bluetooth name and configures the two movements in the setup screen.
2. The physical button advances the introduction. During the round, the order of the two scans determines the active assignments. The first tag selects the jumping-jack device and the second selects the spin device.
3. Each Nano sends a predicted label and confidence over Bluetooth Low Energy. The controller ignores the first 2.5 seconds of each action and predictions from the other player.
4. A matching label with confidence **above 80%** triggers a success clip and a vibration command to the active wearable. After the second success, the round is complete.

The threshold controls when the prototype advances. It does not measure movement quality or model accuracy. Cross-leg and vertical jumps appear as inactive options in this version.

## Local setup

The seven animation clips and the project-specific Edge Impulse model library are not included in this repository. Running a complete session requires these assets and the hardware below.

- **Wearables** — Two Arduino Nano 33 BLE Sense Rev2 boards with vibration modules on D3. Install the Arduino libraries `ArduinoBLE`, `Arduino_BMI270_BMM150`, `Arduino_LPS22HB`, `Arduino_HS300x` and `Arduino_APDS9960`. The sketches also require the Edge Impulse Arduino export containing `a20260819-__inferencing.h`. The controller expects the labels `kaihetiao` and `zhuanzhuan`. Flash one Nano sketch per board.
- **Station** — Arduino Uno with an MFRC522 reader over SPI (SS on D10, reset on D9) and an active-low button on D2. Install the MFRC522 library and upload the UNO_RFID sketch. Serial communication runs at 115200 baud.
- **Desktop** — Python 3 with Tkinter, Bluetooth LE, USB serial and a desktop installation of VLC matching the Python architecture. From the repository root, run the following commands.

```sh
python -m pip install -r requirements.txt
python python-code/debody.py
```

Select the Uno's serial port when prompted. Register both tags through the interface. The app creates local `devices.json` and `bindings.json` files inside `python-code/`.

To start the complete training sequence, supply the original clips locally as `python-code/video/1.mp4` through `python-code/video/7.mp4`. If they are absent, the controller stops at the media check before entering the game.
