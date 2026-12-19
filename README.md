# claude-plugin-qr

Designed QR codes in Claude: links, text, Wi-Fi logins, email, phone numbers, SMS, map locations and contact cards (vCard), in PNG or SVG, from web images to print sizes up to 20000 pixels wide.

## Design options

- **Dot shapes:** square, rounded, dots, diamond, liquid (connected), vertical bars, horizontal bars
- **Corner eyes:** square, rounded, circle, leaf, with separate shapes and colors for the eye centers
- **Colors:** solid, linear or radial gradients, eight themes (classic, midnight, ocean, sunset, forest, gold, berry, graphite), transparent background
- **Logo** in the center, with error correction raised automatically
- **Frame and caption** such as "SCAN ME" or "СКАНИРАЙ МЕ", written in a dot font that matches the code's style

Every combination of dot style and eye style is tested to decode with ZXing, the decoder behind most phone scanner apps. Claude makes a designed code by default and offers alternatives; ask for a plain one if you need it.

## What it contains

- **Skill `qr-code`**: tells Claude when to make a QR code and how to choose its content type, design, size and format.
- **Script `skills/qr-code/scripts/make_qr.py`**: a QR encoder and renderer in pure Python 3.8+, with no third-party packages. It supports all QR versions (1–40), all four error correction levels and UTF-8 text.

No MCP server and no network access: everything runs where Claude runs code.

## Requirements

- Claude Code or Cowork, or Claude chat with code execution turned on (Settings > Capabilities > "Create and edit files"; on Team and Enterprise plans an owner turns it on under Organization settings > Plugins & skills).
- Python 3.8 or later.

## Install

In Claude (web, desktop or mobile): Customize > Plugins > Add > Add marketplace > Add from a repository, enter `ihidzhov/claude-plugin-qr`, then add the **qr-code** plugin.

In Claude Code:

```
/plugin marketplace add ihidzhov/claude-plugin-qr
/plugin install qr-code@qr-code
```

## Example prompts

- "Make a QR code for https://example.com"
- "QR code for my Wi-Fi: network Home, password secret, with a frame that says FREE WI-FI"
- "Make a 4000 px QR code for our menu with round dots, gold colors and our logo" (attach the logo)
- "Make an SVG QR code with my contact card in our brand colors #0f4c81 and #1a8fa6"

## Script usage

```bash
python3 skills/qr-code/scripts/make_qr.py url https://example.com --out example.png --style dots --eye circle --theme ocean
python3 skills/qr-code/scripts/make_qr.py url https://example.com --out poster.png --size 4000 --frame --caption "SCAN ME" --theme sunset
python3 skills/qr-code/scripts/make_qr.py wifi --ssid Home --password secret --out wifi.svg --style liquid --eye leaf
python3 skills/qr-code/scripts/make_qr.py url https://example.com --out logo.png --logo logo.png --fg "linear:#0f4c81,#1a8fa6,45"
python3 skills/qr-code/scripts/make_qr.py --help
```

## Privacy

The plugin collects no data. QR codes are made locally and nothing is sent anywhere. Content such as a Wi-Fi password is stored in plain text inside the QR code itself.

## License

Copyright 2026 Ivan Hidzhov. Licensed under the [Apache License 2.0](LICENSE).
