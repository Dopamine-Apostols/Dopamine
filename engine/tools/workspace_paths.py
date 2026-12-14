from __future__ import annotations

import os
from pathlib import Path

SAVES_VERSION = "11.00"


def source_root() -> Path:
    raw = os.environ.get("BH_PORT_SOURCE_ROOT")
    return Path(raw).resolve() if raw else Path(__file__).resolve().parents[1]


def work_root() -> Path:
    raw = os.environ.get("BH_PORT_ROOT")
    return Path(raw).resolve() if raw else source_root()


def tools_dir() -> Path:
    return source_root() / "tools"


def stage_dir() -> Path | None:
    raw = os.environ.get("BH_PORT_STAGE_DIR")
    return Path(raw).resolve() if raw else None


def port_dir() -> Path:
    staged = stage_dir()
    if staged is not None:
        return staged / "port"
    return source_root() / "port"


def data_runtime_dir() -> Path:
    staged = stage_dir()
    if staged is not None:
        return staged / "data" / "runtime"
    return work_root() / "data" / "runtime"


def default_version() -> str:
    return os.environ.get("BH_PORT_VERSION") or "10.11"


def out_dir(version: str | None = None) -> Path:
    if version is None:
        raw = os.environ.get("BH_PORT_OUT_DIR")
        if raw:
            return Path(raw).resolve()
    return work_root() / "build" / "version-out" / (version or default_version())


def heaps_build_dir(version: str | None = None) -> Path:
    ver = version or default_version()
    return work_root() / "build" / ("port-heaps" if ver == "10.11" else f"port-heaps-{ver}")


def game_test_dir(version: str | None = None) -> Path:
    ver = version or default_version()
    return work_root() / "build" / "game-test" / ("port" if ver == "10.11" else f"port-{ver}")


def bifrost_build_dir(version: str | None = None) -> Path:
    ver = version or default_version()
    return work_root() / "build" / ("bifrost" if ver == "10.11" else f"bifrost-{ver}")


def storage_version(version: str | None = None) -> str:
    ver = version or default_version()
    return SAVES_VERSION if ver.startswith("11.") else ".".join(ver.split(".")[:2])


def storage_folder_name(version: str | None = None) -> str:
    ver = version or default_version()
    return "BhPort" if ver == "10.11" else f"BhPort-{storage_version(ver)}"


def storage_prefix(version: str | None = None) -> str:
    ver = version or default_version()
    return "bhport_" if ver == "10.11" else f"bhport{storage_version(ver).replace('.', '')}_"


def smoke_dir_name(version: str | None = None) -> str:
    ver = version or default_version()
    return "bh-port-smoke" if ver == "10.11" else f"bh-port-smoke-{storage_version(ver)}"


def default_openfl_engine(version: str | None = None) -> Path:
    return out_dir(version) / "bh-port-engine-openfl"


def default_raw_game_src(version: str | None = None) -> Path:
    return out_dir(version) / "bh-raw-game" / "src"


def checked_output(path: Path, allowed: Path) -> Path:
    path, allowed = path.absolute(), allowed.absolute()
    if not path.is_relative_to(allowed) or not path.resolve().is_relative_to(allowed):
        raise ValueError(f"Output must remain under {allowed}: {path}")
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ValueError(f"Output path contains a link: {component}")
    return path
