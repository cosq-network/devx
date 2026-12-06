from __future__ import annotations

import shutil
import subprocess
import sys


def notify_os(title: str, message: str) -> bool:
    """Send a platform-native OS notification to the developer's local desktop.

    Returns True if an OS notification mechanism succeeded, False otherwise.
    Never raises an exception.
    """
    plat = sys.platform.lower()

    # 1. Windows: Use PowerShell Toast Notification or Balloon Tip
    if plat.startswith("win"):
        try:
            # Single quotes are the only safe literal delimiter here; embedded
            # quotes must be doubled for PowerShell string literals.
            safe_title = title.replace("'", "''")
            safe_msg = message.replace("'", "''")
            ps_script = (
                f"[reflection.assembly]::loadwithpartialname('System.Windows.Forms') | Out-Null;"
                f"$notify = New-Object System.Windows.Forms.NotifyIcon;"
                f"$notify.Icon = [System.Drawing.SystemIcons]::Information;"
                f"$notify.BalloonTipTitle = '{safe_title}';"
                f"$notify.BalloonTipText = '{safe_msg}';"
                f"$notify.Visible = $True;"
                f"$notify.ShowBalloonTip(5000);"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_script],
                capture_output=True,
                check=False,
                timeout=5,
            )
            if res.returncode == 0:
                return True
        except Exception:
            pass

    # 2. macOS: Use osascript notification
    elif plat == "darwin":
        if shutil.which("osascript"):
            try:
                safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
                safe_msg = message.replace("\\", "\\\\").replace('"', '\\"')
                apple_script = f'display notification "{safe_msg}" with title "{safe_title}" sound name "default"'
                res = subprocess.run(
                    ["osascript", "-e", apple_script],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
                if res.returncode == 0:
                    return True
            except Exception:
                pass

    # 3. Linux: Use notify-send
    elif plat.startswith("linux"):
        if shutil.which("notify-send"):
            try:
                res = subprocess.run(
                    ["notify-send", "-a", "DevX", title, message],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
                if res.returncode == 0:
                    return True
            except Exception:
                pass

    # 4. Terminal Bell fallback
    try:
        sys.stdout.write("\a")
        sys.stdout.flush()
    except Exception:
        pass
    return False
