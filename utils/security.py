# utils/security.py - Security helpers for safe subprocess execution and path handling

import os
import re
import shutil
import tempfile
import subprocess
from config import SUBPROCESS_TIMEOUT


def safe_temp_file(content: str, suffix: str) -> str:
    """Write content to a temp file and return its path. Caller must delete it."""
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return path


def safe_temp_dir(filename: str, content: str) -> tuple[str, str]:
    """
    Create a private temp directory holding one source file.
    Returns (directory, file path). Caller must call remove_temp_dir().
    """
    directory = tempfile.mkdtemp(prefix="bugdetector_")
    path = os.path.join(directory, os.path.basename(filename))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return directory, path


def remove_temp_dir(directory: str) -> None:
    shutil.rmtree(directory, ignore_errors=True)


def run_subprocess(cmd: list[str], timeout: int = SUBPROCESS_TIMEOUT) -> tuple[str, str, int]:
    """
    Run a subprocess safely with timeout.
    Returns (stdout, stderr, returncode).
    Never executes user-supplied strings as shell commands.
    """
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",     # tools may emit non-UTF-8 bytes on Windows
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=timeout,
            shell=False,          # Never shell=True with user input
        )
        return result.stdout, result.stderr, result.returncode
    except subprocess.TimeoutExpired:
        return "", f"Process timed out after {timeout}s.", -1
    except FileNotFoundError:
        return "", f"Executable not found: {cmd[0]}", -2
    except Exception as e:
        return "", str(e), -3


def prevent_path_traversal(filename: str) -> str:
    """Strip any path components from a filename."""
    return os.path.basename(filename)


def is_safe_filename(filename: str) -> bool:
    """Allow only alphanumeric, dash, underscore, dot characters in filenames."""
    return bool(re.match(r'^[\w\-. ]+$', filename))
