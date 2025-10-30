#!/usr/bin/env python3
"""
Website to PNG Screenshot Tool
Captures full-page screenshots of websites by scrolling and stitching images.
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image
from chrome_driver import ChromeDriver


def slugify_url(url: str) -> str:
    """Convert URL to a safe filename."""
    # Remove protocol
    parsed = urlparse(url if url.startswith('http') else f'http://{url}')
    # Use netloc (domain) + path
    slug = parsed.netloc + parsed.path
    # Replace special characters with hyphens
    slug = re.sub(r'[^\w\s-]', '-', slug)
    slug = re.sub(r'[-\s]+', '-', slug)
    # Remove leading/trailing hyphens
    slug = slug.strip('-')
    return slug or 'screenshot'


def ensure_url_protocol(url: str) -> str:
    """Ensure URL has a protocol (http/https)."""
    if not url.startswith(('http://', 'https://')):
        return f'https://{url}'
    return url


def capture_full_page(url: str, output_path: str, scroll_percentage: float = 0.80, initial_wait: int = 10, scroll_wait: int = 1):
    """
    Capture a full-page screenshot of a website.

    Args:
        url: The website URL to capture
        output_path: Path where the PNG will be saved
        scroll_percentage: Percentage of viewport height to scroll (0.0-1.0)
        initial_wait: Seconds to wait for initial page load
        scroll_wait: Seconds to wait between scrolls for content to load
    """
    # Ensure URL has protocol
    url = ensure_url_protocol(url)

    print(f"Capturing full page screenshot of: {url}")
    print(f"Output will be saved to: {output_path}")

    # Initialize browser
    with ChromeDriver(headless=False) as chrome:
        driver = chrome.driver

        # Set viewport size to 1920x1080
        driver.set_window_size(1920, 1080)

        # Navigate to URL
        print(f"Loading page...")
        driver.get(url)

        # Wait for initial page load
        print(f"Waiting {initial_wait} seconds for page to load...")
        time.sleep(initial_wait)

        # Try to dismiss common overlays by setting opacity to 0
        # This helps see content underneath popups/modals
        try:
            driver.execute_script("""
                // Find common overlay/modal selectors and make them transparent
                const overlaySelectors = [
                    '[class*="modal"]', '[class*="popup"]', '[class*="overlay"]',
                    '[class*="cookie"]', '[class*="banner"]', '[id*="modal"]',
                    '[id*="popup"]', '[id*="overlay"]'
                ];
                overlaySelectors.forEach(selector => {
                    document.querySelectorAll(selector).forEach(el => {
                        if (el.style) {
                            el.style.opacity = '0';
                            el.style.pointerEvents = 'none';
                        }
                    });
                });
            """)
        except Exception as e:
            print(f"Note: Could not hide overlays: {e}")

        # Get page dimensions
        total_height = driver.execute_script("return document.body.scrollHeight")
        viewport_height = driver.execute_script("return window.innerHeight")

        print(f"Page height: {total_height}px, Viewport: {viewport_height}px")

        # Calculate scroll step
        scroll_step = int(viewport_height * scroll_percentage)

        # Collect screenshots
        screenshots = []
        current_scroll = 0
        screenshot_num = 1

        while current_scroll < total_height:
            print(f"Capturing screenshot {screenshot_num} at scroll position {current_scroll}px...")

            # Take screenshot
            screenshot = driver.get_screenshot_as_png()
            screenshots.append((current_scroll, screenshot))

            # Scroll down
            current_scroll += scroll_step
            driver.execute_script(f"window.scrollTo(0, {current_scroll});")

            # Wait for content to load
            if current_scroll < total_height:
                print(f"Waiting {scroll_wait} second(s) for content to load...")
                time.sleep(scroll_wait)

            screenshot_num += 1

            # Check if we've reached the bottom
            new_height = driver.execute_script("return document.body.scrollHeight")
            if new_height > total_height:
                total_height = new_height
                print(f"Page height increased to: {total_height}px")

        print(f"Captured {len(screenshots)} screenshots")

        # Stitch images together
        print("Stitching images together...")
        stitch_screenshots(screenshots, output_path, viewport_height, scroll_step)

        print(f"Full page screenshot saved to: {output_path}")


def stitch_screenshots(screenshots: list, output_path: str, viewport_height: int, scroll_step: int):
    """
    Stitch multiple screenshots into a single image.

    Args:
        screenshots: List of tuples (scroll_position, png_bytes)
        output_path: Where to save the final image
        viewport_height: Height of the viewport
        scroll_step: Pixels scrolled between screenshots
    """
    if not screenshots:
        raise ValueError("No screenshots to stitch")

    from io import BytesIO

    # Load first image to get width
    first_img = Image.open(BytesIO(screenshots[0][1]))
    img_width = first_img.width

    # Calculate total height needed
    if len(screenshots) == 1:
        total_height = first_img.height
    else:
        # Last screenshot position + viewport height
        total_height = screenshots[-1][0] + viewport_height

    # Create blank canvas
    stitched = Image.new('RGB', (img_width, total_height))

    # Paste each screenshot at its position
    for scroll_pos, png_bytes in screenshots:
        img = Image.open(BytesIO(png_bytes))
        stitched.paste(img, (0, scroll_pos))

    # Ensure output directory exists
    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    # Save final image
    stitched.save(output_path, 'PNG')


def main():
    """Main entry point for CLI."""
    parser = argparse.ArgumentParser(
        description='Capture full-page screenshots of websites',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python capture.py --url google.com
  python capture.py --url https://example.com --output my_screenshot.png
  python capture.py --url github.com --output ~/Desktop/github.png
        """
    )

    parser.add_argument(
        '--url',
        required=True,
        help='Website URL to capture (e.g., google.com or https://google.com)'
    )

    parser.add_argument(
        '--output',
        help='Output PNG file path (default: outputs/{url-slug}.png)'
    )

    args = parser.parse_args()

    # Determine output path
    if args.output:
        output_path = args.output
    else:
        # Create default output path
        slug = slugify_url(args.url)
        output_dir = Path(__file__).parent / 'outputs'
        output_path = str(output_dir / f'{slug}.png')

    try:
        capture_full_page(args.url, output_path)
        print("\nSuccess!")
        return 0
    except KeyboardInterrupt:
        print("\n\nCapture cancelled by user")
        return 1
    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1


if __name__ == '__main__':
    sys.exit(main())
