# DeBody | Collaborative movement play

DeBody is a modular wearable prototype for children's sensory integration activities. Two players take turns contributing a movement to a shared challenge. One performs jumping jacks and the other spins. The system uses each wearable's own motion prediction to decide when to advance and which player should feel a vibration.

**Source code for the two-player prototype.** The seven animation clips and the project-specific Edge Impulse model library are not included. You can review the interaction logic here. Running a full session requires those assets and the hardware below.

## Explore the prototype

| Component | What to look for |
| --- | --- |
| [Python controller](app/debody.py) | Bilingual coach interface, device registration, BLE communication, turn-taking and feedback |
| [Wearable 1](firmware/Nano_01/Nano_01.ino) and [wearable 2](firmware/Nano_02/Nano_02.ino) | Sensor sampling, on-device inference and vibration commands. The two boards advertise distinct Bluetooth names. |
| [RFID station](firmware/UNO_RFID/UNO_RFID.ino) | Reads tag IDs and sends button presses to the controller over USB serial |
| [Example device map](app/examples/devices.json) and [action assignments](app/examples/bindings.json) | Illustrate how the app associates a tag with a wearable and a movement. The tag IDs are placeholders. |

## How a round works

1. The coach registers each wearable's RFID tag against its Bluetooth name and configures the two movements in the setup screen.
2. The physical button advances the introduction. During the round, the order of the two scans determines the active assignments. The first tag selects the jumping-jack device and the second selects the spin device.
3. Each Nano sends a predicted label and confidence over Bluetooth Low Energy. The controller ignores the first 2.5 seconds of each action and predictions from the other player.
4. A matching label with confidence **above 80%** triggers a success clip and a vibration command to the active wearable. After the second success, the round is complete.

The threshold controls when the prototype advances. It does not measure movement quality or model accuracy. Cross-leg and vertical jumps appear as inactive options in this version.

## Local setup

- **Wearables** — Two Arduino Nano 33 BLE Sense Rev2 boards with vibration modules on D3. Install the Arduino libraries `ArduinoBLE`, `Arduino_BMI270_BMM150`, `Arduino_LPS22HB`, `Arduino_HS300x` and `Arduino_APDS9960`. The sketches also require the Edge Impulse Arduino export containing `a20260819-__inferencing.h`. The controller expects the labels `kaihetiao` and `zhuanzhuan`. Flash one Nano sketch per board.
- **Station** — Arduino Uno with an MFRC522 reader over SPI (SS on D10, reset on D9) and an active-low button on D2. Install the MFRC522 library and upload the UNO_RFID sketch. Serial communication runs at 115200 baud.
- **Desktop** — Python 3 with Tkinter, Bluetooth LE, USB serial and a desktop installation of VLC matching the Python architecture. From the repository root, run the following commands.

```sh
python -m pip install -r requirements.txt
python app/debody.py
```

Select the Uno's serial port when prompted. Register both tags through the interface. The app creates local `devices.json` and `bindings.json` files inside `app/`.

To start the complete training sequence, supply the original clips locally as `app/video/1.mp4` through `app/video/7.mp4`. If they are absent, the controller stops at the media check before entering the game.
