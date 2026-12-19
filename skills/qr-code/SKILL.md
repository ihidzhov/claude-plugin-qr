---
name: qr-code
description: This skill should be used when the user asks to make, create or generate a QR code, for example for a link or website, plain text, Wi-Fi login, email, phone number, SMS, map location or contact card (vCard), including large print-size images or SVG vector files. It makes PNG or SVG QR codes locally with a bundled script that needs no extra packages.
---

# Make a QR code

Generate every QR code with the bundled script `scripts/make_qr.py` (in this skill's directory). It is pure Python 3.8+ with no third-party packages, so never install a QR library and never draw a QR code by hand or with other code.

## Run the script

```bash
python3 <skill-dir>/scripts/make_qr.py <type> <values> --out <file> [options]
```

Use `python` instead of `python3` when only that command exists.

| Content | Command |
| --- | --- |
| Link | `url https://example.com` |
| Plain text | `text "Any text"` |
| Wi-Fi | `wifi --ssid "Name" --password "secret"` (add `--security WEP` for old WEP networks, `--hidden` for hidden ones; omit `--password` for open networks) |
| Email | `email name@example.com --subject "Hi" --body "Text"` |
| Phone call | `phone +359888123456` |
| SMS | `sms +359888123456 --message "Text"` |
| Map location | `geo 42.6977 23.3219` |
| Contact card | `vcard --name "Jane Doe" --org "ACME" --title "CEO" --phone +359888123456 --email jane@example.com --url https://example.com --address "1 Main St, Sofia"` (`--phone` and `--email` repeat) |

Always use the type that fits the content, so phones open the right app. The script escapes Wi-Fi and vCard special characters itself: pass values exactly as the user gave them.

## Options

- `--out`: file name ending in `.png` or `.svg`. Name it after the content, such as `qr-example-com.png`.
- `--format png|svg`: default from the `--out` extension.
- `--size N`: exact width and height in pixels, up to 20000. Use it whenever the user asks for a size or a large image: about 1000 for screens and web, 3000 to 5000 for print, posters or signs.
- `--scale N`: pixels per module when `--size` is not given (default 10).
- `--ecc L|M|Q|H`: error correction. Default M. Use H for print that may get dirty or damaged, or when a logo will be placed over the center later. Use L only to fit very long content.
- `--border N`: quiet zone in modules. Keep the default 4; never go below 2.
- `--fg` and `--bg`: hex colors. Keep the dark color clearly darker than the background; light-on-dark codes fail in many scanner apps, so warn the user if they ask for one.

Choose SVG when the user wants a vector file, a logo-ready or print-shop file, or an image that must scale to any size without blur. Choose PNG otherwise.

## Deliver the result

1. Save the file where the user can get it: the environment's outputs folder when it has one, otherwise the current working directory or the folder the user named.
2. Report the file path and what the script printed: the encoded content, the image size and the error correction level.
3. Show the PNG when the environment can display images.
4. Ask the user to test-scan the code with a phone before printing it.

If the script reports the data is too long, suggest a shorter text or link, or `--ecc L`.

## Privacy

The script runs locally and sends nothing anywhere. Wi-Fi passwords and contact details are stored in plain text in the QR code itself: mention this when the user makes a Wi-Fi code for public display.
