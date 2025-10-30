# website-to-png

Capture full-page screenshots of websites by automatically scrolling and stitching images together.

## Installation

```bash
poetry install
```

## Usage

```bash
# Basic usage - saves to outputs/{url}.png
poetry run python capture.py --url google.com

# Custom output path
poetry run python capture.py --url example.com --output screenshot.png
```

## How it works

1. Opens a Chrome browser at 1920x1080 resolution
2. Loads the webpage and waits 10 seconds for initial content
3. Scrolls down by 80% of viewport height, taking screenshots
4. Waits 1 second between scrolls for lazy-loaded content
5. Stitches all screenshots into a single PNG image

## Requirements

- Python 3.10-3.12
- Chrome browser
