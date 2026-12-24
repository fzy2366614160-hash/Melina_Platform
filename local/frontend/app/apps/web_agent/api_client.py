"""网页 Agent 后端 API 客户端。"""



from __future__ import annotations



import os

from typing import Any, Dict, List, Optional



from app.common.http_client import BackendHttpClient





def web_agent_http_base() -> str:

    """

    网页 Agent 固定直连本机 backend。



    Playwright 浏览器在运行 backend 的本机弹出，不能走 melina 公网隧道。

    """

    return os.getenv("LLM_BACKEND_URL", "http://127.0.0.1:8765").rstrip("/")





class WebAgentApiClient:

    def __init__(self, base_url: Optional[str] = None, timeout: float = 30.0) -> None:

        self._http = BackendHttpClient(

            (base_url or web_agent_http_base()).rstrip("/"),

            timeout_sec=max(1.0, float(timeout)),

        )

        self.base_url = self._http.base_url

        self.timeout = self._http.timeout_sec

        self.chat_timeout = 330.0



    def _req(

        self,

        method: str,

        path: str,

        payload: Optional[Dict[str, Any]] = None,

        *,

        timeout: Optional[float] = None,

    ) -> Dict[str, Any]:

        not_found = (

            f"本机 backend 未找到 {path}（404）。"

            f"请先在 backend 目录运行 python run.py 并重启后端。"

        )

        return self._http.request_json_strict(

            method,

            path,

            payload,

            timeout_sec=timeout or self.timeout,

            not_found_detail=not_found,

        )



    def list_assistants(self) -> List[Dict[str, Any]]:

        data = self._req("GET", "/api/web-agent/assistants")

        items = data.get("assistants")

        return list(items) if isinstance(items, list) else []



    def create_assistant(self, name: str, url: str) -> Dict[str, Any]:

        data = self._req("POST", "/api/web-agent/assistants", {"name": name, "url": url})

        item = data.get("assistant")

        return dict(item) if isinstance(item, dict) else {}



    def update_assistant(self, assistant_id: str, *, name: Optional[str] = None, url: Optional[str] = None) -> Dict[str, Any]:

        payload: Dict[str, Any] = {}

        if name is not None:

            payload["name"] = name

        if url is not None:

            payload["url"] = url

        data = self._req("PUT", f"/api/web-agent/assistants/{assistant_id}", payload)

        item = data.get("assistant")

        return dict(item) if isinstance(item, dict) else {}



    def delete_assistant(self, assistant_id: str) -> None:

        self._req("DELETE", f"/api/web-agent/assistants/{assistant_id}")



    def start_session(self, assistant_id: str, *, show_browser: bool = True) -> Dict[str, Any]:

        return self._req(

            "POST",

            f"/api/web-agent/assistants/{assistant_id}/session/start",

            {"show_browser": show_browser},

            timeout=60.0,

        )



    def session_status(self, assistant_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/web-agent/assistants/{assistant_id}/session/status")



    def stop_session(self, assistant_id: str) -> Dict[str, Any]:

        return self._req("POST", f"/api/web-agent/assistants/{assistant_id}/session/stop")



    def list_conversations(self, assistant_id: str) -> List[Dict[str, Any]]:

        data = self._req("GET", f"/api/web-agent/assistants/{assistant_id}/conversations")

        items = data.get("conversations")

        return list(items) if isinstance(items, list) else []



    def get_conversation(self, assistant_id: str, conv_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/web-agent/assistants/{assistant_id}/conversations/{conv_id}")



    def create_conversation(self, assistant_id: str, title: str = "新对话") -> Dict[str, Any]:

        return self._req("POST", f"/api/web-agent/assistants/{assistant_id}/conversations", {"title": title})



    def activate_conversation(self, assistant_id: str, conv_id: str) -> Dict[str, Any]:

        return self._req("POST", f"/api/web-agent/assistants/{assistant_id}/conversations/{conv_id}/activate")



    def cursor_connection(self) -> Dict[str, Any]:

        return self._req("GET", "/api/cursor/connection")



    def cursor_save_key(self, api_key: str) -> Dict[str, Any]:

        return self._req("POST", "/api/cursor/config", {"api_key": api_key})



    def cursor_projects(self) -> List[Dict[str, Any]]:

        data = self._req("GET", "/api/cursor/projects")

        items = data.get("items")

        return list(items) if isinstance(items, list) else []



    def cursor_project(self, project_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/cursor/projects/{project_id}")



    def cursor_project_conversations(self, project_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/cursor/projects/{project_id}/conversations")



    def cursor_agents(self) -> List[Dict[str, Any]]:

        data = self._req("GET", "/api/cursor/agents")

        items = data.get("items")

        return list(items) if isinstance(items, list) else []



    def cursor_agent(self, agent_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/cursor/agents/{agent_id}")



    def cursor_agent_messages(self, agent_id: str) -> Dict[str, Any]:

        return self._req("GET", f"/api/cursor/agents/{agent_id}/messages", timeout=60.0)



    def cursor_send_project(self, project_id: str, text: str, *, steer: bool = False) -> Dict[str, Any]:

        return self._req(

            "POST",

            f"/api/cursor/projects/{project_id}/messages",

            {"text": text, "steer": steer},

            timeout=60.0,

        )



    def cursor_send_agent(self, agent_id: str, text: str, *, steer: bool = False) -> Dict[str, Any]:

        return self._req(

            "POST",

            f"/api/cursor/agents/{agent_id}/messages",

            {"text": text, "steer": steer},

            timeout=60.0,

        )



    def cursor_cancel(self, agent_id: str, run_id: str) -> Dict[str, Any]:

        return self._req("POST", f"/api/cursor/agents/{agent_id}/runs/{run_id}/cancel", {})



    def chat(self, assistant_id: str, message: str, conversation_id: Optional[str] = None) -> Dict[str, Any]:

        payload: Dict[str, Any] = {"message": message}

        if conversation_id:

            payload["conversation_id"] = conversation_id

        return self._req(

            "POST",

            f"/api/web-agent/assistants/{assistant_id}/chat",

            payload,

            timeout=self.chat_timeout,

        )

