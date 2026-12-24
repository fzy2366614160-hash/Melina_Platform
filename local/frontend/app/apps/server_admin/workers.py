"""打包发布放在界面线程外面。"""

from __future__ import annotations

import importlib.util
import os

from PySide2.QtCore import QThread, Signal

from app.common.project_paths import repo_root


def load_module(path: str, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PublishThread(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, version: str, notes: str) -> None:
        super().__init__()
        self._version = version
        self._notes = notes

    def run(self) -> None:
        try:
            root = repo_root()
            module = load_module(os.path.join(root, "scripts", "package_client.py"), "package_client")
            zip_path = module.build(self._version)
            module.publish(zip_path, self._version, self._notes)
        except (Exception, SystemExit) as exc:
            self.failed.emit(str(exc) or "打包失败")
            return
        self.succeeded.emit(self._version)
