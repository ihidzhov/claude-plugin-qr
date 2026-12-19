# claude-plugin-qr

Make QR codes in Claude: links, text, Wi-Fi logins, email, phone numbers, SMS, map locations and contact cards (vCard). Output is PNG or SVG, from small web images to print sizes up to 20000 × 20000 pixels, or vector SVG that scales without blur.

## What it contains

- **Skill `qr-code`**: tells Claude when and how to make a QR code.
- **Script `skills/qr-code/scripts/make_qr.py`**: a QR encoder in pure Python 3.8+, with no third-party packages. It supports all QR versions (1–40), all four error correction levels and UTF-8 text.

No MCP server and no network access: everything runs where Claude runs code.

## Requirements

- Claude Code or Cowork, or Claude chat with code execution turned on (Settings > Capabilities; on Team and Enterprise plans an owner turns it on under Organization settings > Plugins & skills).
- Python 3.8 or later.

## Install

In Claude Code:

```
/plugin marketplace add ihidzhov/claude-plugin-qr
/plugin install qr-code@qr-code
```

## Example prompts

- "Make a QR code for https://example.com"
- "QR code for my Wi-Fi: network Home, password secret"
- "Make a 4000 px QR code for print with high error correction"
- "Make an SVG QR code with my contact card"

## Script usage

```bash
python3 skills/qr-code/scripts/make_qr.py url https://example.com --out example.png
python3 skills/qr-code/scripts/make_qr.py url https://example.com --out poster.png --size 4000 --ecc H
python3 skills/qr-code/scripts/make_qr.py wifi --ssid Home --password secret --out wifi.svg
python3 skills/qr-code/scripts/make_qr.py --help
```

## Privacy

The plugin collects no data. QR codes are made locally and nothing is sent anywhere. Content such as a Wi-Fi password is stored in plain text inside the QR code itself.

## License

Copyright 2026 Ivan Hidzhov. Licensed under the [Apache License 2.0](LICENSE).
