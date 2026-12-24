"""Code Camp 客户端：优先 HTTP API，不可用时回退本地 workspace。"""



from __future__ import annotations



from typing import Any, Dict, List, Optional



from app.apps.code_camp.workspace_store import CodeCampWorkspaceStore

from app.common.backend_http_base import backend_http_base

from app.common.http_client import BackendHttpClient





_API_UNAVAILABLE_HINT = (

    "Code Camp API 不可用（后端可能未重启）。"

    " 已使用本地数据；AI 功能需重启 local：python local/run.py"

)





class CodeCampApiClient:

    def __init__(

        self,

        base_url: Optional[str] = None,

        timeout: float = 30.0,

        *,

        local_store: Optional[CodeCampWorkspaceStore] = None,

    ) -> None:

        self._http = BackendHttpClient(

            (base_url or backend_http_base()).rstrip("/"),

            timeout_sec=max(1.0, float(timeout)),

        )

        self.base_url = self._http.base_url

        self.timeout = self._http.timeout_sec

        self.ai_timeout = max(60.0, self.timeout)

        self._local = local_store

        self._api_ok: Optional[bool] = None



    @property

    def using_local(self) -> bool:

        return self._api_ok is False



    def _probe_api(self) -> bool:

        if self._api_ok is not None:

            return self._api_ok

        self._api_ok = (

            self._http.request_json_safe(

                "GET", "/api/code-camp/languages", timeout_sec=min(5.0, self.timeout),

            )

            is not None

        )

        return bool(self._api_ok)



    def _req(

        self,

        method: str,

        path: str,

        payload: Optional[Dict[str, Any]] = None,

        *,

        timeout: Optional[float] = None,

    ) -> Dict[str, Any]:

        return self._http.request_json_strict(

            method, path, payload, timeout_sec=timeout or self.timeout,

        )



    def _ensure_local(self) -> CodeCampWorkspaceStore:

        if self._local is None:

            raise RuntimeError("本地 workspace 未配置")

        return self._local



    def list_languages(self) -> List[Dict[str, Any]]:

        if self._probe_api():

            data = self._req("GET", "/api/code-camp/languages")

            items = data.get("languages")

            return list(items) if isinstance(items, list) else []

        store = self._ensure_local()

        return store.list_languages()



    def create_language(

        self,

        lang_id: str,

        title: str,

        order: Optional[int] = None,

    ) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {"lang_id": lang_id, "title": title}

            if order is not None:

                payload["order"] = order

            return self._req("POST", "/api/code-camp/language/create", payload)

        ws = self._ensure_local().create_language(lang_id, title, order)

        return {"workspace": ws}



    def knowledge_tree(self, lang: str) -> List[Dict[str, Any]]:

        if self._probe_api():

            data = self._req("GET", f"/api/code-camp/knowledge-tree/{lang}")

            items = data.get("blocks")

            return list(items) if isinstance(items, list) else []

        return self._ensure_local().knowledge_tree(lang)



    def get_doc(self, l1_id: str) -> Dict[str, Any]:

        if self._probe_api():

            return self._req("GET", f"/api/code-camp/doc/{l1_id}")

        return self._ensure_local().get_doc(l1_id)



    def move_l1(

        self,

        block_id: str,

        language: str,

        new_order: int,

        target_language: Optional[str] = None,

    ) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {

                "block_id": block_id,

                "language": language,

                "new_order": new_order,

            }

            if target_language:

                payload["target_language"] = target_language

            return self._req("POST", "/api/code-camp/l1/move", payload)

        ws = self._ensure_local().move_l1(block_id, language, new_order, target_language)

        return {"workspace": ws}



    def create_l1(self, language: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {"language": language, "title": title}

            if order is not None:

                payload["order"] = order

            return self._req("POST", "/api/code-camp/l1/create", payload)

        ws = self._ensure_local().create_l1(language, title, order)

        return {"workspace": ws}



    def create_l2(self, parent_l1: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {"parent_l1": parent_l1, "title": title}

            if order is not None:

                payload["order"] = order

            return self._req("POST", "/api/code-camp/l2/create", payload)

        ws = self._ensure_local().create_l2(parent_l1, title, order)

        return {"workspace": ws}



    def update_l1(self, block_id: str, title: str) -> Dict[str, Any]:

        if self._probe_api():

            return self._req("POST", "/api/code-camp/l1/update", {"block_id": block_id, "title": title})

        ws = self._ensure_local().update_l1(block_id, title)

        return {"workspace": ws}



    def delete_l1(self, block_id: str, language: Optional[str] = None) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {"block_id": block_id}

            if language:

                payload["language"] = language

            return self._req("POST", "/api/code-camp/l1/delete", payload)

        ws = self._ensure_local().delete_l1(block_id, language)

        return {"workspace": ws}



    def update_l2(self, parent_l1: str, sub_block_id: str, title: str) -> Dict[str, Any]:

        if self._probe_api():

            return self._req(

                "POST",

                "/api/code-camp/l2/update",

                {"parent_l1": parent_l1, "sub_block_id": sub_block_id, "title": title},

            )

        ws = self._ensure_local().update_l2(parent_l1, sub_block_id, title)

        return {"workspace": ws}



    def move_l2(self, parent_l1: str, sub_block_id: str, new_order: int) -> Dict[str, Any]:

        if self._probe_api():

            return self._req(

                "POST",

                "/api/code-camp/l2/move",

                {"parent_l1": parent_l1, "sub_block_id": sub_block_id, "new_order": new_order},

            )

        ws = self._ensure_local().move_l2(parent_l1, sub_block_id, new_order)

        return {"workspace": ws}



    def delete_l2(self, parent_l1: str, sub_block_id: str) -> Dict[str, Any]:

        if self._probe_api():

            return self._req(

                "POST",

                "/api/code-camp/l2/delete",

                {"parent_l1": parent_l1, "sub_block_id": sub_block_id},

            )

        ws = self._ensure_local().delete_l2(parent_l1, sub_block_id)

        return {"workspace": ws}



    def update_block(

        self,

        l1_id: str,

        l2_id: str,

        block_index: int,

        block: Dict[str, Any],

    ) -> Dict[str, Any]:

        if self._probe_api():

            return self._req(

                "POST",

                "/api/code-camp/block/update",

                {"l1_id": l1_id, "l2_id": l2_id, "block_index": block_index, "block": block},

            )

        ws = self._ensure_local().update_block(l1_id, l2_id, block_index, block)

        return {"workspace": ws}



    def append_block(

        self,

        l1_id: str,

        l2_id: str,

        block: Dict[str, Any],

        index: Optional[int] = None,

    ) -> Dict[str, Any]:

        if self._probe_api():

            payload: Dict[str, Any] = {"l1_id": l1_id, "l2_id": l2_id, "block": block}

            if index is not None:

                payload["index"] = index

            return self._req("POST", "/api/code-camp/block/append", payload)

        ws = self._ensure_local().append_block(l1_id, l2_id, block, index)

        return {"workspace": ws}



    def delete_block(self, l1_id: str, l2_id: str, block_index: int) -> Dict[str, Any]:

        if self._probe_api():

            return self._req(

                "POST",

                "/api/code-camp/block/delete",

                {"l1_id": l1_id, "l2_id": l2_id, "block_index": block_index},

            )

        ws = self._ensure_local().delete_block(l1_id, l2_id, block_index)

        return {"workspace": ws}



    def _require_api(self) -> None:

        if not self._probe_api():

            raise RuntimeError(_API_UNAVAILABLE_HINT)



    def ai_generate_code(

        self,

        l1_id: str,

        l2_id: str,

        block_index: int,

        hint: str = "",

        language: str = "",

    ) -> Dict[str, Any]:

        self._require_api()

        return self._req(

            "POST",

            "/api/code-camp/ai/generate-code",

            {

                "l1_id": l1_id,

                "l2_id": l2_id,

                "block_index": block_index,

                "hint": hint,

                "language": language,

            },

            timeout=self.ai_timeout,

        )



    def ai_explain_code(

        self,

        l1_id: str,

        l2_id: str,

        block_index: int,

        language: str = "",

        code: str = "",

    ) -> Dict[str, Any]:

        self._require_api()

        return self._req(

            "POST",

            "/api/code-camp/ai/explain-code",

            {

                "l1_id": l1_id,

                "l2_id": l2_id,

                "block_index": block_index,

                "language": language,

                "code": code,

            },

            timeout=self.ai_timeout,

        )



    def ai_ask_code(

        self,

        l1_id: str,

        l2_id: str,

        block_index: int,

        question: str,

        language: str = "",

        code: str = "",

    ) -> Dict[str, Any]:

        self._require_api()

        return self._req(

            "POST",

            "/api/code-camp/ai/ask-code",

            {

                "l1_id": l1_id,

                "l2_id": l2_id,

                "block_index": block_index,

                "question": question,

                "language": language,

                "code": code,

            },

            timeout=self.ai_timeout,

        )



    def ai_generate_quiz(self, l1_id: str, count: int = 3) -> Dict[str, Any]:

        self._require_api()

        return self._req(

            "POST",

            "/api/code-camp/ai/generate-quiz",

            {"l1_id": l1_id, "count": count},

            timeout=self.ai_timeout,

        )

    def language_cursor(self) -> Dict[str, Any]:
        self._require_api()
        return self._req("GET", "/api/code-camp/cursor")

    def practice_modules(self) -> Dict[str, Any]:
        local = _local_modules()
        if local is not None:
            return local
        self._require_api()
        return self._req("GET", "/api/code-camp/practice/modules")

    def practice_problems(self, module: str) -> Dict[str, Any]:
        local = _local_problems(module)
        if local is not None:
            return {"module": module, "problems": local}
        self._require_api()
        from urllib.parse import quote

        return self._req("GET", "/api/code-camp/practice/problems?module=" + quote(module, safe=""))

    def practice_problem(self, path: str) -> Dict[str, Any]:
        local = _local_problem(path)
        if local is not None:
            return local
        self._require_api()
        from urllib.parse import quote

        return self._req("GET", "/api/code-camp/practice/problem?path=" + quote(path, safe=""))

    def practice_save(self, path: str, code: str) -> Dict[str, Any]:
        self._require_api()
        return self._req("POST", "/api/code-camp/practice/save", {"path": path, "code": code})

    def practice_grade(self, path: str) -> Dict[str, Any]:
        self._require_api()
        return self._req("POST", "/api/code-camp/practice/grade", {"path": path}, timeout=self.ai_timeout)

    def practice_variant(self, path: str) -> Dict[str, Any]:
        self._require_api()
        return self._req("POST", "/api/code-camp/practice/variant", {"path": path}, timeout=self.ai_timeout)

    def practice_coach(
        self,
        path: str,
        *,
        mode: str,
        question: str = "",
        code: str = "",
        cursor: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        self._require_api()
        return self._req(
            "POST",
            "/api/code-camp/practice/coach",
            {
                "path": path,
                "mode": mode,
                "question": question,
                "code": code,
                "cursor": cursor or {},
            },
            timeout=self.ai_timeout,
        )

    def backend_online(self) -> bool:
        self._api_ok = None
        return self._probe_api()

    def daily_pick(self, algorithm_count: int, scenario_count: int, exclude: Optional[List[str]] = None) -> Dict[str, Any]:
        if not self.backend_online():
            raise RuntimeError("后端不在线")
        return self._req(
            "POST",
            "/api/code-camp/practice/daily-pick",
            {
                "algorithm_count": algorithm_count,
                "scenario_count": scenario_count,
                "exclude": list(exclude or []),
            },
        )

    def daily_note(self, tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
        self._require_api()
        return self._req(
            "POST",
            "/api/code-camp/practice/daily-note",
            {"tasks": list(tasks)[:8]},
            timeout=self.ai_timeout,
        )

    def home_coach(
        self,
        question: str,
        tasks: List[Dict[str, Any]],
        history: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        self._require_api()
        return self._req(
            "POST",
            "/api/code-camp/practice/home-coach",
            {"question": question, "tasks": list(tasks)[:8], "history": list(history)[-8:]},
            timeout=self.ai_timeout,
        )

    def daily_grade(self, paths: List[str]) -> Dict[str, Any]:
        if not self.backend_online():
            raise RuntimeError("后端不在线")
        return self._req(
            "POST",
            "/api/code-camp/practice/daily-grade",
            {"paths": list(paths)},
            timeout=self.ai_timeout,
        )

    def agent_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        self._require_api()
        return self._req(
            "POST",
            "/api/code-camp/tool",
            {"name": name, "arguments": arguments},
            timeout=self.ai_timeout,
        )


def _local_bank():
    try:
        from app.common import shared_modules

        return shared_modules.load("code_camp_index")
    except Exception:
        return None


def _local_modules():
    bank = _local_bank()
    if bank is None:
        return None
    try:
        return bank.modules_payload()
    except Exception:
        return None


def _local_problems(module: str):
    bank = _local_bank()
    if bank is None:
        return None
    try:
        return bank.list_problems(module)
    except ValueError:
        raise
    except Exception:
        return None


def _local_problem(path: str):
    bank = _local_bank()
    if bank is None:
        return None
    try:
        return bank.read_problem(path)
    except ValueError:
        raise
    except Exception:
        return None

