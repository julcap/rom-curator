"""Programs of others that verify and convert use: chdman, the Dolphin tool and 7-Zip."""
import os
import re
import select
import shutil
import subprocess
import time

# The names a program can have, and how to get it.
TOOLS = {
    "chdman": (("chdman",), "Mac: brew install rom-tools. Debian and Ubuntu: apt install mame-tools"),
    "dolphin-tool": (("dolphin-tool", "DolphinTool"), "It comes with the Dolphin emulator. Or: npm install -g dolphin-tool"),
    "7z": (("7zz", "7z", "7za"), "Mac: brew install sevenzip. Debian and Ubuntu: apt install 7zip"),
}
PATIENCE = 180  # seconds without any sign of life. chdman can hang forever on a damaged file


class Missing(Exception):
    """The program is not installed."""

    def __init__(self, tool):
        super().__init__(f"needs {tool}, which is not installed. {TOOLS[tool][1]}")
        self.tool = tool


def find(tool):
    path = next(filter(None, map(shutil.which, TOOLS[tool][0])), None)
    if not path:
        raise Missing(tool)
    return path


def available(tool):
    try:
        return bool(find(tool))
    except Missing:
        return False


def run(tool, *args):
    """Run a program and return what it prints. It is stopped if it hangs."""
    with subprocess.Popen([find(tool), *map(str, args)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as p:
        out, seen = b"", time.monotonic()
        try:
            while True:
                if select.select([p.stdout], [], [], 1)[0]:
                    block = os.read(p.stdout.fileno(), 65536)
                    if not block:
                        break
                    out, seen = (out + block)[-1 << 20:], time.monotonic()
                elif time.monotonic() - seen > PATIENCE:
                    raise OSError(f"{tool} hangs on it, so it is probably damaged")
        except BaseException:  # also after Ctrl+C
            p.kill()
            raise
        code = p.wait()
    text = out.decode("utf-8", "replace")
    if code:
        lines = [x.strip() for x in re.split(r"[\r\n]+", text) if x.strip()]
        bad = [x for x in lines if re.search("error|fail|invalid|unable|corrupt", x, re.I)] or lines or ["no message"]
        raise OSError(f"{tool}: {bad[-1][:200]}")
    return text
