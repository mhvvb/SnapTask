"""One-click bootstrap. Does not install autorun or change global Python packages."""
import os
from pathlib import Path
import subprocess
import sys
import venv

def main():
    if sys.version_info < (3, 11):
        print("Please install Python 3.11 or newer, then try again.")
        return 1
    folder = Path(__file__).resolve().parent
    runtime = folder / ".venv"
    python = runtime / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    try:
        if not python.exists():
            print("[1/3] Creating an isolated Python environment...")
            venv.create(runtime, with_pip=True)
        probe = subprocess.run([str(python), "-c", "import PySide6.QtWidgets"], capture_output=True)
        if probe.returncode:
            print("[2/3] Installing desktop components. First launch requires internet.")
            subprocess.run([str(python), "-m", "pip", "install", "-r", str(folder / "requirements.txt")], check=True)
        print("[3/3] Starting SnapTask...")
        if sys.platform == "win32":
            pythonw = python.with_name("pythonw.exe")
            log_dir = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SnapTask"
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "startup.log").open("w", encoding="utf-8") as log:
                subprocess.Popen([str(pythonw), str(folder / "app.py")], cwd=str(folder),
                                 stdout=log, stderr=log, creationflags=0x08000000)
        else:
            subprocess.Popen([str(python), str(folder / "app.py")], cwd=str(folder))
        return 0
    except (OSError, subprocess.CalledProcessError) as exc:
        print("SnapTask could not start. Check Python and your network, then retry.")
        print(type(exc).__name__)
        return 1

if __name__ == "__main__":
    sys.exit(main())
