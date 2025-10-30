import contextlib
import atexit
import json
import logging
import os
import random
import re
import shutil
import socket
import tempfile
import time
from dataclasses import dataclass, asdict
from typing import List, Optional
from selenium import webdriver
from selenium.common.exceptions import (
    NoSuchElementException,
    TimeoutException,
    SessionNotCreatedException,
)
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager


logging.basicConfig(level=logging.ERROR)
logging.getLogger("WDM").setLevel(logging.CRITICAL)  # webdriver_manager
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("ABSL_LOG_LEVEL", "3")
os.environ.setdefault("OPENBLAS_VERBOSE", "0")


def _get_free_port() -> int:
    s = socket.socket()
    s.bind(("", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class ChromeDriver:
    def __init__(
        self,
        headless: bool = False,
        page_load_timeout: int = 30,
        implicit_wait: int = 5,
        start_maximized: bool = True,
    ):
        self.chrome_process_id = None
        self.service = None
        self._tmp_user_data_dir = tempfile.mkdtemp(prefix="selenium_chrome_profile_")
        atexit.register(self._cleanup)

        chrome_options = Options()
        # Quiet flags
        if start_maximized:
            chrome_options.add_argument("--start-maximized")
        chrome_options.add_argument("--disable-logging")
        chrome_options.add_argument("--log-level=3")
        chrome_options.add_argument("--no-default-browser-check")
        chrome_options.add_argument("--no-first-run")
        chrome_options.add_argument("--disable-crash-reporter")
        chrome_options.add_argument("--disable-in-process-stack-traces")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-notifications")
        chrome_options.add_argument("--disable-extensions")
        chrome_options.add_argument(
            "--disable-features=NetworkService,OptimizationHints,OptimizationGuideModelDownloading,"
            "PlatformVoice,TextSafetyClassifier,UseChromeAI"
        )

        # Key fixes to avoid profile lock + port collisions
        chrome_options.add_argument(f"--user-data-dir={self._tmp_user_data_dir}")
        chrome_options.add_argument("--profile-directory=Default")
        chrome_options.add_argument(f"--remote-debugging-port={_get_free_port()}")

        # Reduce logs & "automation" banner
        chrome_options.add_experimental_option(
            "excludeSwitches", ["enable-logging", "enable-automation"]
        )
        chrome_options.add_experimental_option("useAutomationExtension", False)

        if headless:
            chrome_options.add_argument("--headless=new")

        self.service = Service(
            ChromeDriverManager().install(),
            log_path=os.devnull,
        )

        try:
            print("Initializing Chrome browser")
            with contextlib.redirect_stderr(open(os.devnull, "w")):
                self.driver = webdriver.Chrome(
                    service=self.service, options=chrome_options
                )
                # Track the Chrome process ID for targeted cleanup
                self.chrome_process_id = (
                    self.driver.service.process.pid
                    if self.driver.service.process
                    else None
                )
            print(f"Chrome browser initialized (PID: {self.chrome_process_id})")
        except SessionNotCreatedException:
            # retry once with a fresh dir/port
            print("Retrying Chrome initialization with fresh configuration")
            self._cleanup()
            self._tmp_user_data_dir = tempfile.mkdtemp(
                prefix="selenium_chrome_profile_retry_"
            )
            chrome_options.arguments = [
                a
                for a in chrome_options.arguments
                if not a.startswith("--user-data-dir=")
            ]
            chrome_options.add_argument(f"--user-data-dir={self._tmp_user_data_dir}")
            chrome_options.arguments = [
                a
                for a in chrome_options.arguments
                if not a.startswith("--remote-debugging-port=")
            ]
            chrome_options.add_argument(f"--remote-debugging-port={_get_free_port()}")
            with contextlib.redirect_stderr(open(os.devnull, "w")):
                self.driver = webdriver.Chrome(
                    service=self.service, options=chrome_options
                )
                # Track the Chrome process ID for targeted cleanup
                self.chrome_process_id = (
                    self.driver.service.process.pid
                    if self.driver.service.process
                    else None
                )
            print(f"Chrome browser retry successful (PID: {self.chrome_process_id})")

        self.driver.set_page_load_timeout(page_load_timeout)
        self.driver.implicitly_wait(implicit_wait)

    # --- lifecycle
    def _cleanup(self):
        try:
            if hasattr(self, "driver") and self.driver:
                try:
                    # Close all windows first
                    for handle in self.driver.window_handles:
                        self.driver.switch_to.window(handle)
                        self.driver.close()
                except Exception:
                    pass

                try:
                    # Quit the driver
                    self.driver.quit()
                except Exception as e:
                    print(f"Error during driver quit: {e}")
                finally:
                    self.driver = None

            # Clean up the service (chromedriver process)
            if hasattr(self, "service") and self.service:
                try:
                    self.service.stop()
                except Exception:
                    pass

            # Target only our specific Chrome process if we have its PID
            self._kill_specific_chrome_process()

        finally:
            # Clean up temp directory
            if getattr(self, "_tmp_user_data_dir", None) and os.path.isdir(
                self._tmp_user_data_dir
            ):
                try:
                    shutil.rmtree(self._tmp_user_data_dir, ignore_errors=True)
                except Exception as e:
                    print(f"Error cleaning temp directory: {e}")

    def _kill_specific_chrome_process(self):
        """Kill only the specific Chrome process we launched, not all Chrome processes"""
        if not self.chrome_process_id:
            return

        try:
            import subprocess
            import platform
            import psutil

            # Use psutil for more precise process management
            try:
                process = psutil.Process(self.chrome_process_id)
                # Check if it's actually a chrome process
                if "chrome" in process.name().lower():
                    # Kill child processes first
                    for child in process.children(recursive=True):
                        try:
                            child.terminate()
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass

                    # Then kill the main process
                    process.terminate()
                    process.wait(timeout=5)  # Wait up to 5 seconds

                    print(
                        f"Successfully terminated Chrome process {self.chrome_process_id}"
                    )

            except psutil.NoSuchProcess:
                # Process already terminated
                pass
            except psutil.TimeoutExpired:
                # If terminate doesn't work, force kill
                try:
                    process.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            except ImportError:
                # Fallback if psutil is not available
                self._fallback_kill_process()

        except Exception as e:
            print(
                f"Error killing specific Chrome process {self.chrome_process_id}: {e}"
            )
        finally:
            self.chrome_process_id = None

    def _fallback_kill_process(self):
        """Fallback method if psutil is not available"""
        if not self.chrome_process_id:
            return

        try:
            import subprocess
            import platform

            if platform.system() == "Windows":
                subprocess.run(
                    ["taskkill", "/f", "/pid", str(self.chrome_process_id)],
                    capture_output=True,
                    check=False,
                )
            else:
                subprocess.run(
                    ["kill", "-9", str(self.chrome_process_id)],
                    capture_output=True,
                    check=False,
                )
        except Exception:
            pass

    def quit(self):
        self._cleanup()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._cleanup()

    def _safe_text(self, by: By, selector: str) -> Optional[str]:
        try:
            el = self.driver.find_element(by, selector)
            return el.text.strip()
        except NoSuchElementException:
            return None

    def _safe_attr(self, by: By, selector: str, attr: str) -> Optional[str]:
        try:
            el = self.driver.find_element(by, selector)
            return el.get_attribute(attr)
        except NoSuchElementException:
            return None


if __name__ == "__main__":
    pass
