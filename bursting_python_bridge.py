"""Expose isolated pandas execution on a Bursting worker as a local subprocess."""

import argparse
import base64
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


MAX_CSV_BYTES = 64 * 1024 * 1024
MAX_REQUEST_BYTES = 64 * 1024
MAX_OUTPUT_BYTES = 16 * 1024
MAX_PLOT_BYTES = 64 * 1024
RUN_TIMEOUT_SECONDS = 25
MAX_TOOL_ARGUMENT_BYTES = 384 * 1024

WORKER = """
import ctypes
import errno
import json
import sys

import pandas as pd

# The worker's Bubblewrap predates --disable-userns. Lock namespace changes and
# child process creation before reading data or executing any submitted code.
seccomp = ctypes.CDLL("libseccomp.so.2")
seccomp.seccomp_init.argtypes = [ctypes.c_uint32]
seccomp.seccomp_init.restype = ctypes.c_void_p
seccomp.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
seccomp.seccomp_rule_add.argtypes = [
    ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint,
]
seccomp.seccomp_load.argtypes = [ctypes.c_void_p]
seccomp.seccomp_release.argtypes = [ctypes.c_void_p]
seccomp.seccomp_release.restype = None
rules = seccomp.seccomp_init(0x7fff0000)
if not rules:
    raise RuntimeError("Unable to initialize the execution filter")
try:
    for name in ("unshare", "setns", "clone", "clone3", "fork", "vfork", "execve", "execveat"):
        syscall = seccomp.seccomp_syscall_resolve_name(name.encode())
        if syscall < 0 or seccomp.seccomp_rule_add(rules, 0x00050000 | errno.EPERM, syscall, 0):
            raise RuntimeError(f"Unable to add execution filter for {name}")
    if seccomp.seccomp_load(rules):
        raise RuntimeError("Unable to activate the execution filter")
finally:
    seccomp.seccomp_release(rules)

df = pd.read_csv("/input.csv")
if sys.argv[1] == "inspect":
    print(json.dumps({
        "rows": len(df),
        "columns": [
            {"name": name, "dtype": str(df[name].dtype)}
            for name in df.columns
        ],
    }))
else:
    def save_plot(figure):
        figure.savefig("/plot.png", format="png", dpi=100)

    code = sys.stdin.read()
    scope = {"df": df, "pd": pd, "save_plot": save_plot}
    exec(compile(code, "<analysis>", "exec"), scope)
"""

class PythonBridge:
    def __init__(self, data_dir, python_env, host_usr=None, project_csv_dir=None):
        directories = (data_dir,) if project_csv_dir is None else (project_csv_dir, data_dir)
        self.data_dirs = tuple(path.resolve(strict=True) for path in directories)
        self.python_env = python_env.resolve(strict=True)
        if not all(path.is_dir() for path in self.data_dirs):
            raise ValueError("CSV inputs must be directories.")
        self.host_usr = host_usr or Path("/usr")
        bwrap = shutil.which("bwrap", path=str(self.host_usr / "bin"))
        if sys.platform != "linux" or not bwrap:
            raise ValueError("Execution requires Linux and Bubblewrap on the Bursting worker.")
        self.bwrap = [bwrap]
        if host_usr is not None:
            libs = self.host_usr / "lib64"
            self.bwrap[:0] = [str(libs / "ld-linux-x86-64.so.2"), "--library-path", str(libs)]
        if not (self.python_env / "pyvenv.cfg").is_file() or not (
            self.python_env / "bin/python"
        ).is_file():
            raise ValueError("Select a Python virtual environment containing pandas.")
        runtime = (self.python_env / "bin/python").resolve(strict=True)
        self.base_mount = []
        if runtime.is_relative_to("/share/apps/pyenv"):
            prefix = runtime.parent.parent
            self.base_mount = [
                "--ro-bind", str(prefix), str(prefix),
                "--setenv", "LD_LIBRARY_PATH", str(prefix / "lib"),
            ]
        elif not runtime.is_relative_to("/usr"):
            raise ValueError("Use the system Python or a Bursting /share/apps/pyenv runtime.")

    def filenames(self):
        return sorted({
            entry.name for directory in self.data_dirs for entry in directory.iterdir()
            if entry.suffix.lower() == ".csv" and entry.is_file() and not entry.is_symlink()
        })

    def run(self, filename, code=None):
        if (
            not isinstance(filename, str)
            or filename in {".", ".."}
            or Path(filename).name != filename
            or Path(filename).suffix.lower() != ".csv"
        ):
            raise ValueError("Select one CSV filename from list_csvs.")
        if code is not None and (
            not isinstance(code, str) or not code.strip() or len(code.encode()) > MAX_REQUEST_BYTES
        ):
            raise ValueError("Python code must be nonempty and at most 64 KiB.")

        # Snapshot one regular file. Open without following symlinks or blocking on a FIFO.
        with tempfile.TemporaryDirectory(prefix="bursting-python-") as directory:
            csv_copy = Path(directory) / "input.csv"
            candidates = (root / filename for root in self.data_dirs)
            selected = next((path for path in candidates if path.is_file() and not path.is_symlink()), None)
            if selected is None:
                raise ValueError("The selected CSV is unavailable in the input directories.")
            try:
                fd = os.open(selected, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except OSError as error:
                raise ValueError("The selected CSV is unavailable in the data directory.") from error
            with os.fdopen(fd, "rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CSV_BYTES:
                    raise ValueError("Select a regular CSV file no larger than 64 MiB.")
                contents = source.read(MAX_CSV_BYTES + 1)
                if len(contents) > MAX_CSV_BYTES:
                    raise ValueError("The selected CSV exceeds 64 MiB.")
                csv_copy.write_bytes(contents)

            # A basename opens the same read-only snapshot as the preloaded df.
            csv_alias = [] if filename == "input.csv" else ["--symlink", "/input.csv", f"/{filename}"]
            plot_path = Path(directory) / "plot.png"
            plot_mount = []
            if code is not None:
                plot_path.touch(mode=0o600)
                matplotlib_config = Path(directory) / "matplotlib-cache"
                matplotlib_config.mkdir(mode=0o700)
                for cached_font_list in (self.python_env / "matplotlib-cache").glob("fontlist-v*.json"):
                    if cached_font_list.is_file() and not cached_font_list.is_symlink():
                        shutil.copyfile(cached_font_list, matplotlib_config / cached_font_list.name)
                plot_mount = [
                    "--bind", str(plot_path), "/plot.png",
                    "--bind", str(matplotlib_config), "/tmp/matplotlib",
                ]

            command = [
                *self.bwrap, "--unshare-all", "--die-with-parent",
                "--new-session", "--cap-drop", "ALL", "--clearenv",
                "--ro-bind", str(self.host_usr), "/usr",
                "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
                "--symlink", "usr/lib64", "/lib64",
                "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
                *self.base_mount,
                "--ro-bind", str(self.python_env), "/runtime",
                "--ro-bind", str(csv_copy), "/input.csv", *csv_alias, *plot_mount, "--remount-ro", "/",
                "--chdir", "/", "--setenv", "HOME", "/tmp",
                "--setenv", "MPLBACKEND", "Agg", "--setenv", "MPLCONFIGDIR", "/tmp/matplotlib",
                "--setenv", "LANG", "C.UTF-8", "--setenv", "OPENBLAS_NUM_THREADS", "1",
                "--setenv", "OMP_NUM_THREADS", "1",
                "/usr/bin/prlimit", "--as=2147483648:2147483648", "--cpu=20:20",
                "--fsize=65536:65536", "--nproc=64:64", "--core=0:0", "--",
                "/runtime/bin/python", "-I", "-B", "-c", WORKER,
                "inspect" if code is None else "execute",
            ]
            with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
                try:
                    process = subprocess.run(
                        command, input=(code or "").encode(), stdout=stdout, stderr=stderr,
                        timeout=RUN_TIMEOUT_SECONDS, env={}, check=False,
                    )
                except subprocess.TimeoutExpired:
                    return {"ok": False, "error": "Python execution exceeded 25 seconds."}
                stdout.seek(0)
                stderr.seek(0)
                output = stdout.read(MAX_OUTPUT_BYTES + 1)
                errors = stderr.read(MAX_OUTPUT_BYTES + 1)
            result = {
                "ok": process.returncode == 0,
                "stdout": output[:MAX_OUTPUT_BYTES].decode(errors="replace"),
                "stderr": errors[:MAX_OUTPUT_BYTES].decode(errors="replace"),
                "exit_code": process.returncode,
                "truncated": max(len(output), len(errors)) > MAX_OUTPUT_BYTES,
            }
            if code is not None and result["ok"]:
                with plot_path.open("rb") as plot_file:
                    plot = plot_file.read(MAX_PLOT_BYTES + 1)
                if len(plot) <= MAX_PLOT_BYTES and plot.startswith(b"\x89PNG\r\n\x1a\n"):
                    result["plot_png_base64"] = base64.b64encode(plot).decode("ascii")
            return result


def call_tool(bridge, name, arguments):
    expected = {
        "list_csvs": set(),
        "inspect_csv": {"csv"},
        "run_python": {"csv", "code"},
    }[name]
    if not isinstance(arguments, dict) or arguments.keys() != expected:
        raise ValueError(f"Expected arguments for {name}: {', '.join(sorted(expected)) or 'none'}.")
    if name == "list_csvs":
        files = bridge.filenames()
        return {"ok": True, "files": files[:200], "truncated": len(files) > 200}
    if name == "inspect_csv":
        return bridge.run(arguments["csv"])
    if not isinstance(arguments["code"], str):
        raise ValueError("Provide Python source in the code argument.")
    return bridge.run(arguments["csv"], arguments["code"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--project-csv-dir", type=Path, help="project folder to search before staged inputs")
    parser.add_argument("--python-env", type=Path, required=True)
    parser.add_argument("--host-usr", type=Path, help="read-only host /usr mount inside Singularity")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", metavar="CSV")
    mode.add_argument("--run", metavar="CSV", help="execute Python from standard input")
    mode.add_argument("--tool", choices=("list_csvs", "inspect_csv", "run_python"),
                      help="read arguments as JSON from standard input")
    args = parser.parse_args()
    try:
        bridge = PythonBridge(args.data_dir, args.python_env, args.host_usr, args.project_csv_dir)
        if args.tool:
            payload = sys.stdin.buffer.read(MAX_TOOL_ARGUMENT_BYTES + 1)
            if len(payload) > MAX_TOOL_ARGUMENT_BYTES:
                raise ValueError("Tool arguments exceed the input limit.")
            result = call_tool(bridge, args.tool, json.loads(payload))
        else:
            code = None if args.run is None else sys.stdin.read(MAX_REQUEST_BYTES + 1)
            filename = args.inspect if args.inspect is not None else args.run
            result = bridge.run(filename, code)
    except (ValueError, OSError) as error:
        result = {"ok": False, "error": str(error)}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
