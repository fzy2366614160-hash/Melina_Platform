"""Playground 后台线程。"""

from __future__ import annotations

from typing import Any, Dict, List

from PySide2.QtCore import QThread, Signal

from app.common.agent import AgentService
from app.common.llm_client import LlmClient
from app.common.token_counter import normalize_usage


class ModelTestThread(QThread):
    """模型连通性调试：最小对话请求。"""

    success = Signal(str, object)
    error = Signal(str)

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model_name: str,
        prompt: str = "你好",
        temperature: float = 0.7,
    ) -> None:
        super().__init__()
        self._api_key = str(api_key or "")
        self._base_url = str(base_url or "")
        self._model_name = str(model_name or "")
        self._prompt = str(prompt or "你好")
        self._temperature = float(temperature)

    def run(self) -> None:
        try:
            if not self._api_key.strip():
                raise RuntimeError("API 密钥不能为空")
            if not self._base_url.strip():
                raise RuntimeError("接口地址不能为空")
            if not self._model_name.strip():
                raise RuntimeError("模型 ID 不能为空")
            client = LlmClient(
                api_key=self._api_key,
                base_url=self._base_url,
                model=self._model_name,
                temperature=self._temperature,
            )
            resp = client.chat(
                messages=[{"role": "user", "content": self._prompt}],
                max_tokens=128,
            )
            msg = resp.choices[0].message
            content = str(getattr(msg, "content", "") or "")
            usage = normalize_usage(getattr(resp, "usage", None))
            self.success.emit(content, usage)
        except Exception as e:
            self.error.emit(str(e))


class PlaygroundChatThread(QThread):
    success = Signal(str, object, object)
    error = Signal(str)

    def __init__(
        self,
        *,
        model_info: Dict[str, Any],
        role_info: Dict[str, Any],
        config: Dict[str, Any],
        stats: Dict[str, Any],
        history: List[Dict[str, Any]],
        user_input: str,
        project_root: str,
        app_id: str,
        role_id: str,
    ) -> None:
        super().__init__()
        self._model_info = dict(model_info)
        self._role_info = dict(role_info)
        self._config = dict(config)
        self._stats = dict(stats)
        self._history = list(history)
        self._user_input = user_input
        self._project_root = project_root
        self._app_id = app_id
        self._role_id = role_id

    def run(self) -> None:
        try:
            agent = AgentService(
                model_info=self._model_info,
                role_info=self._role_info,
                config=self._config,
                stats=self._stats,
                project_root=self._project_root,
                app_id=self._app_id,
                role_id=self._role_id,
            )
            answer, new_stats, meta = agent.chat(history=self._history, user_input=self._user_input)
            self.success.emit(answer, new_stats, meta)
        except Exception as e:
            self.error.emit(str(e))
