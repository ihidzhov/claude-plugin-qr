---
name: qr-code
description: This skill should be used when the user asks to make, create, generate or design a QR code, for example for a link or website, plain text, Wi-Fi login, email, phone number, SMS, map location or contact card (vCard), including styled or branded QR codes with dot shapes, rounded or circle corner eyes, gradient colors, a center logo, a frame with a caption such as "Scan me", large print sizes or SVG vector files.
---

# Make a designed QR code

Generate every QR code with the bundled script `scripts/make_qr.py` (in this skill's directory). It is pure Python 3.8+ with no third-party packages. Never install a QR library, and never draw a QR code by hand or with other code: the script's encoder and designs are tested to scan.

## Run the script

```bash
python3 <skill-dir>/scripts/make_qr.py <type> <values> --out <file> [design options]
```

Use `python` instead of `python3` when only that command exists. Put options before the content when the content starts with `-`, and end the options with `--`.

| Content | Command |
| --- | --- |
| Link | `url https://example.com` |
| Plain text | `text "Any text"` |
| Wi-Fi | `wifi --ssid "Name" --password "secret"` (`--security WEP` for old networks, `--hidden` for hidden ones; omit `--password` for open networks) |
| Email | `email name@example.com --subject "Hi" --body "Text"` |
| Phone call | `phone +359888123456` |
| SMS | `sms +359888123456 --message "Text"` |
| Map location | `geo 42.6977 23.3219` |
| Contact card | `vcard --name "Jane Doe" --org "ACME" --title "CEO" --phone +359888123456 --email jane@example.com --url https://example.com --address "1 Main St, Sofia"` (`--phone` and `--email` repeat) |

Always use the type that fits the content, so phones open the right app. Pass values exactly as the user gave them; the script escapes Wi-Fi and vCard special characters itself.

## Design

Make a designed code by default. Make a plain black square code only when the user asks for a plain, classic or standard one.

When the user gives no design wishes, choose a design that suits the content and say which one you chose, for example:

- Website or brand: `--style rounded --eye rounded --theme ocean`
- Restaurant menu or event: `--style dots --eye circle --theme sunset --frame --caption "SCAN FOR MENU"`
- Wi-Fi sign: `--style liquid --eye leaf --theme forest --frame --caption "FREE WI-FI"`
- Business card (vCard): `--style dots --eye circle --theme midnight`
- Elegant or premium: `--style dots --eye circle --theme gold`

Then offer two or three alternatives in one line (another style, theme or a frame with a caption).

| Option | Values |
| --- | --- |
| `--style` | Dot shape: `square`, `rounded`, `dots`, `diamond`, `liquid` (connected blobs), `vbars`, `hbars` |
| `--eye` | Corner eyes: `square`, `rounded`, `circle`, `leaf` |
| `--eye-inner` | Eye centers: `square`, `rounded`, `circle`, `leaf`, `diamond` (default: same as `--eye`) |
| `--theme` | Colors: `classic`, `midnight`, `ocean`, `sunset`, `forest`, `gold`, `berry`, `graphite` |
| `--fg` | Dot color: `#hex`, `linear:#a,#b[,angle]` (angle 0 = left to right, 90 = top to bottom) or `radial:#a,#b` |
| `--bg` | Background `#hex` or `transparent` |
| `--eye-color`, `--eye-inner-color` | Eye colors, same formats as `--fg` |
| `--logo FILE` | Image in the center; error correction is raised to H automatically. PNG output needs a PNG logo; SVG output takes PNG, JPEG, SVG, WebP or GIF |
| `--logo-size` | Logo width as a share of the code, 0.10 to 0.30 (default 0.22) |
| `--frame` | Rounded frame around the code; `--frame-color` sets its color |
| `--caption TEXT` | Text under the code, drawn in a dot font that matches `--style`. Supports A–Z, 0–9, Bulgarian Cyrillic and basic punctuation; letters are shown in upper case |
| `--caption-color` | Caption color (default: background color inside a frame, else the dot color) |

Use the user's brand colors with `--fg`, `--eye-color` and `--frame-color` when they give them. Use a logo only when the user provides the file.

### Keep it scannable

- Keep the dots clearly darker than the background. The script prints a `Note:` about low contrast or light-on-dark colors: tell the user and suggest darker dots.
- Use `--bg transparent` only when the code will sit on a light, plain surface, and say so.
- Keep the default quiet zone (`--border`); never go below 2.

## Size and format

- `--out`: file name ending in `.png` or `.svg`. Name it after the content, such as `qr-example-com.png`.
- `--size N`: exact image width in pixels, up to 20000. Use about 1000 for screens and web, 3000 to 5000 for print, posters or signs. A frame or caption makes the image taller than wide.
- Choose SVG when the user wants a vector file, a file for a print shop or a designer, or an image that must scale to any size without blur. Choose PNG otherwise.
- `--ecc L|M|Q|H`: error correction, default M (H with a logo). Use H for print that may get dirty or damaged; L only to fit very long content.

Large PNGs take a few seconds (around 5 seconds at 4000 px). SVG output is instant at any size.

## Deliver the result

1. Save the file where the user can get it: the environment's outputs folder when it has one, otherwise the current working directory or the folder the user named.
2. Report the file path, the design used and what the script printed: the encoded content, the image size and the error correction level, plus any `Note:` lines.
3. Show the PNG when the environment can display images.
4. Ask the user to test-scan the code with a phone before printing it.

If the script reports the data is too long, suggest a shorter text or link, or `--ecc L` without a logo.

## Privacy

The script runs locally and sends nothing anywhere. Wi-Fi passwords and contact details are stored in plain text in the QR code itself: mention this when the user makes a Wi-Fi code for public display.
