"""Custom Hatch build hook for platform-specific wheel tags.

CycleTLS ships a Go shared library (.dylib/.so/.dll) via ctypes FFI.
The wheel must be tagged with the correct platform tag so pip installs
the right binary for each OS/arch combination.
"""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


def _get_platform_tag() -> str:
    """Return the PEP 425 platform tag for the current build machine."""
    system = platform.system()
    machine = platform.machine().lower()

    if system == "Darwin":
        if machine in ("arm64", "aarch64"):
            return "macosx_11_0_arm64"
        else:
            return "macosx_10_15_x86_64"
    elif system == "Linux":
        if machine in ("x86_64", "amd64"):
            return "manylinux2014_x86_64"
        elif machine in ("aarch64", "arm64"):
            return "manylinux2014_aarch64"
        else:
            return f"linux_{machine}"
    elif system == "Windows":
        if machine in ("amd64", "x86_64"):
            return "win_amd64"
        elif machine in ("arm64", "aarch64"):
            return "win_arm64"
        else:
            return "win32"
    else:
        return "any"


def _get_platform_binary() -> str | None:
    """Return the qualified Go shared-library filename for the current platform.

    Returns None for unsupported operating systems; does not check the filesystem.
    """
    system = platform.system()
    machine = platform.machine().lower()

    if machine in ("x86_64", "amd64"):
        arch = "x64"
    elif machine in ("aarch64", "arm64"):
        arch = "arm64"
    else:
        arch = machine

    if system == "Darwin":
        return f"libcycletls-darwin-{arch}.dylib"
    elif system == "Linux":
        return f"libcycletls-linux-{arch}.so"
    elif system == "Windows":
        return f"cycletls-win-{arch}.dll"
    return None


class CycleTLSBuildHook(BuildHookInterface):
    """Hatch build hook that sets platform-specific wheel tags and includes
    only the relevant Go shared library binary.
    """

    PLUGIN_NAME = "cycletls-platform"

    def _ensure_platform_binary(self, binary_name: str, dist_dir: Path) -> Path:
        """Ensure the platform shared library exists, building it if needed."""
        binary_path = dist_dir / binary_name
        if binary_path.is_file():
            return binary_path

        # Fall back to generic (non-arch-tagged) library name
        system = platform.system()
        if system == "Windows":
            generic_name = "cycletls.dll"
        elif system == "Darwin":
            generic_name = "libcycletls.dylib"
        elif system == "Linux":
            generic_name = "libcycletls.so"
        else:
            generic_name = None

        if generic_name:
            generic_path = dist_dir / generic_name
            if generic_path.is_file():
                return generic_path

        build_script = Path(self.root) / "scripts" / "build_shared_lib.sh"
        if not build_script.exists():
            expected = f"'{binary_name}' or '{generic_name}'" if generic_name else f"'{binary_name}'"
            raise RuntimeError(
                f"Cannot build a CycleTLS wheel without a native library in {dist_dir}. "
                f"Expected one of: {expected}. Build script was not found at "
                f"'{build_script}'."
            )

        try:
            subprocess.run(
                ["bash", str(build_script)],
                cwd=self.root,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                "Failed to build CycleTLS Go shared library during wheel build. "
                "Ensure Go is installed and CGO can compile on this platform."
            ) from exc

        if not binary_path.is_file():
            raise RuntimeError(
                f"Go build completed but expected shared library '{binary_name}' was not generated "
                f"in '{dist_dir}'."
            )

        return binary_path

    def initialize(self, version: str, build_data: dict) -> None:
        """Configure the wheel tag and shared artifacts for this platform."""
        # --- Set platform wheel tag ---
        plat_tag = _get_platform_tag()
        if plat_tag != "any":
            build_data["tag"] = f"py3-none-{plat_tag}"

        # Release builds use generic names; local builds can use qualified names.
        qualified_name = _get_platform_binary()
        generic_name = {
            "Darwin": "libcycletls.dylib",
            "Linux": "libcycletls.so",
            "Windows": "cycletls.dll",
        }.get(platform.system())
        if qualified_name is None or generic_name is None:
            raise RuntimeError(
                f"Unsupported platform for a CycleTLS native wheel: {platform.system()}"
            )

        dist_dir = Path(self.root) / "cycletls" / "dist"
        binary_path = self._ensure_platform_binary(qualified_name, dist_dir)
        binary_name = binary_path.name

        # Force-include just this platform binary (and its header, if present)
        build_data["force_include"] = {
            str(binary_path): f"cycletls/dist/{binary_name}",
        }

        # Also include the header file if it exists
        header_name = binary_name.rsplit(".", 1)[0] + ".h"
        header_path = dist_dir / header_name
        if header_path.is_file():
            build_data["force_include"][str(header_path)] = f"cycletls/dist/{header_name}"
