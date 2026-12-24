# The XENIO charm

A small astronaut, about 8 cm tall, with XENIO's face in its helmet, its own ears and its own voice. Say "Hey XENIO" and it wakes
up, listens and answers. It looks around when nothing happens, glows red when XENIO calls, shows a red dot for each thing that waits
for you, and likes to be petted on its head.

<img src="media/charm-astronaut.webp" alt="A white toy astronaut with a round face of dots in its helmet, a speaker grille and a red button on its chest; below it listening, calling in red, enjoying music, and from behind with its backpack" width="100%">

The picture is a drawing, not a photo. Open `native/charm/look.html` in a browser to turn it around and try its moods.

<img src="media/charm-faces.png" alt="Eight round faces made of dots: resting with three red dots, listening, thinking, speaking, calling with a red ring, done, music, asleep" width="100%">

**Where it stands:** the face is written and tested on a computer (`native/charm/face.hpp`, `tests/test_charm.py`). There is no
hardware yet: the wiring below is a plan that has not been tried, and there is no firmware and no file for the 3D printer to
download.

## What to buy

Prices from Indian online shops in December 2026, without shipping. Those with a ~ are guesses.

| Part | Ask for | About |
|---|---|---|
| Brain, Wi-Fi, ears, charging | Seeed Studio **XIAO ESP32S3 Sense**, 21 × 17.8 mm. Take the **Sense**: only that one has the microphone | ₹1,250 to 1,450 |
| Face | 1.28 inch **round** TFT, **GC9A01**, 240 × 240, without touch | ₹425 |
| Voice | **MAX98357A**, I2S amplifier | ₹270 |
| Speaker | 8 ohm, 1 to 2 watt, about 20 mm wide | ~₹100 |
| Battery, last | 3.7 V LiPo **with protection**, about 500 mAh, at most 35 × 30 × 6 mm | ~₹250 |
| The rest | Breadboard and jumper wires for the test, a small dotted board, thin wire, a USB-C cable that carries data | ~₹300 |

The camera that comes with the brain stays off: the charm does not look at you.

## Wiring (planned)

Unplug the board from USB before you change a wire. The microphone is on the board already (GPIO 41 and 42).

| Part | Its pin | On the XIAO |
|---|---|---|
| Screen | VCC, GND | 3V3, GND |
| | SCL, SDA | D8 (GPIO 7), D10 (GPIO 9) |
| | CS, DC, RST | D3 (GPIO 4), D4 (GPIO 5), D5 (GPIO 6) |
| | BL, if it has one | D9 (GPIO 8) |
| Amplifier | VIN, GND | 3V3, GND. Not 5V: that pin is dead on battery |
| | DIN, BCLK, LRC | D6 (GPIO 43), D7 (GPIO 44), D2 (GPIO 3) |
| Speaker | its two wires | the amplifier's + and −, never to GND |
| Petting | a wire to the metal spot on the helmet | D0 (GPIO 1) |

The slot for a memory card stays empty: it shares three of these pins. The pins are from
[Seeed's own page](https://wiki.seeedstudio.com/xiao_esp32s3_getting_started/). For the sound the firmware can build on
[XiaoZhi](https://github.com/78/xiaozhi-esp32), an open-source voice assistant for boards of this family (MIT License).

## The circuit board

1. **For the test: a breadboard.** Nothing is soldered but the pins, and every wire can be moved.
2. **For the first charm: a small dotted board** ("perfboard"). The amplifier and the wires are soldered on, and it goes into the belly.
   The brain is a finished circuit board already, so one charm needs no board of its own.
3. **For more of them, or a cleaner one: an own board,** which the parts plug into. It is drawn only after step 2 works, so
   that no mistake is made five times.

## The body

Made to be printed on an ordinary home printer (PLA, 0.4 mm nozzle), in pieces:

- **Each colour is a piece of its own,** so nothing has to be painted: white suit, grey chest, black gloves and soles, red rings.
- **Each piece has a flat side to lie on,** the helmet on its window, so it should need little or no support.
- **The arms hang down at both sides** and are pushed in with a peg. Nothing thin sticks out: the antenna is a piece of wire
  with a red bead.
- **The screen and the battery sit in the helmet,** the amplifier and the speaker behind the chest, the brain in the backpack. The
  backpack is the lid, with a hole for USB-C.
- **Walls of 1.6 mm,** and 0.3 mm of air around what has to fit.

The round screens differ by a few millimetres from shop to shop, so the file is made after the parts are measured. The helmet's
window ring is printed first, in a few minutes, to see whether the screen fits.

## How it connects

- **Any Wi-Fi with a name and a password,** also your phone's hotspot. It keeps several and takes the one that is there. It hears
  2.4 GHz only, so a hotspot must be set to that. A network with a login page does not work: use the hotspot there.
- **To your own server only,** through an encrypted tunnel with a key of its own. The server is closed to everybody else, and that
  has to stay so: the tunnel is tried first, and a door is opened on the server only with the owner's yes. If it does not work
  well on this board, XENIO Mobile on the phone carries the sound instead.
- **A lost charm** is switched off by taking away its key. It holds no mail and no password but those of its Wi-Fi networks.
- **It may talk, not decide:** sending, paying and deleting need a yes on the phone.

## The steps

1. **The face** on the screen, awake, asleep and petted.
2. **Talking:** a touch, your question, XENIO's answer from the speaker.
3. **"Hey XENIO"** without a touch.
4. **Calls and reminders** on the charm, with the red ring.
5. **The body** from a 3D printer, the dotted board, and the battery.
