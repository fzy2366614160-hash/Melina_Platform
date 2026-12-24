import json
import os
import queue
import threading
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse

from app.agent import (
    AgentChatRequest,
    AgentChatResponse,
    AgentJobRequest,
    AgentSceneRequest,
    AgentSceneResponse,
    ChatRuntime,
    SceneRuntime,
    SceneScheduler,
)
from app.agent import shared_modules
from app.agent.config.config_loader import AgentConfigLoader, SkillDef, skill_def_to_dict
from app.data_layout import DataLayout, default_data_root
from app.global_observatory_seed import global_observatory_sample
from app.observatory import governance
from app.observatory.agent_routes import bind_repo as bind_observatory_repo
from app.observatory.agent_routes import router as observatory_agent_router
from app.observatory.news_sync_routes import bind_repo as bind_cloud_news_repo
from app.observatory.news_sync_routes import router as cloud_news_router
from app.observatory.role import crawl_enabled
from app.observatory.service import ObservatoryRefreshService
from app.repositories.agent_repo import AgentRepository
from app.repositories.json_repo import JsonRepository
from app.repositories.tasks_repo import TasksRepository
from app.schemas.data_payload import DataPayload
from app.schemas.tasks import TaskCreatePayload, TasksPayload
from app.work_helper import parse_task_from_text, query_periodic_report, query_work_summary
from app.budget import budget_manager_router
from app.code_camp import code_camp_router
from app.digital_human import digital_human_router
from app.english_crawler import english_crawler_router
from app.ppt_studio import ppt_studio_router
from app.web_agent import web_agent_router
from app.smart_crawler import smart_crawler_router
from app.acquisition import acquisition_router
from app.cursor_routes import router as cursor_router
from app.english_progress_routes import router as english_progress_router
from app.resume_router import build_router as build_resume_router


def _default_data_dir() -> str:
    return default_data_root()


DATA_LAYOUT = DataLayout()
DATA_DIR = DATA_LAYOUT.root
repo = TasksRepository(DATA_LAYOUT)
llm_repo = AgentRepository(DATA_LAYOUT)
knowledge_repo = JsonRepository(
    DATA_LAYOUT.app_path("knowledge", "tree.json"),
    default_data={"version": 2, "roots": []},
    legacy_path=os.path.join(DATA_DIR, "knowledge_tree.json"),
)
budget_repo = JsonRepository(
    DATA_LAYOUT.app_path("stock", "budget.json"),
    default_data={"version": 1, "daily": {}, "entries": [], "reports": [], "incomes": [], "recurring_costs": []},
    legacy_path=os.path.join(DATA_DIR, "budget_data.json"),
)
notebook_repo = JsonRepository(
    DATA_LAYOUT.app_path("notebook", "workspace.json"),
    default_data={"version": 1, "current_folder_id": "nb_wengao", "selected_node_id": "", "roots": []},
    legacy_path=os.path.join(DATA_DIR, "notebook_workspace.json"),
)
english_learning_repo = JsonRepository(
    DATA_LAYOUT.app_path("english_learning", "workspace.json"),
    default_data={"version": 1, "words": []},
    legacy_path=os.path.join(DATA_DIR, "english_learning_workspace.json"),
)
memo_tags_repo = JsonRepository(
    DATA_LAYOUT.app_path("memo", "tags.json"),
    default_data={"items": []},
    legacy_path=os.path.join(DATA_DIR, "memo_tags.json"),
)
scratchpad_repo = JsonRepository(
    DATA_LAYOUT.app_path("scratchpad", "scratchpad.json"),
    default_data={
        "version": 1,
        "tabs": [{"id": "scratch_default", "title": "草稿纸", "content": "", "task_id": "", "notebook_file_id": ""}],
        "active_tab": "scratch_default",
    },
    legacy_path=os.path.join(DATA_DIR, "scratchpad.json"),
)
personal_repo = JsonRepository(
    DATA_LAYOUT.app_path("personal", "personal.json"),
    default_data=shared_modules.load("personal_store").default_data(),
)
observatory_repo = JsonRepository(
    DATA_LAYOUT.app_path("news", "observatory.json"),
    default_data=global_observatory_sample(),
    legacy_path=os.path.join(DATA_DIR, "global_observatory.json"),
)

app = FastAPI(title="LLM Backend", version="0.1.0")
from app.sync_archive import router as sync_archive_router
from app.cloud_drive import router as cloud_drive_router

app.include_router(sync_archive_router)
app.include_router(cloud_drive_router)
app.include_router(budget_manager_router)
app.include_router(code_camp_router)
app.include_router(digital_human_router)
app.include_router(english_crawler_router)
app.include_router(ppt_studio_router)
app.include_router(web_agent_router)
app.include_router(smart_crawler_router)
app.include_router(acquisition_router)
app.include_router(cursor_router)
app.include_router(english_progress_router)
app.include_router(observatory_agent_router)
app.include_router(cloud_news_router)
app.include_router(build_resume_router(llm_repo, personal_repo))
observatory_service = ObservatoryRefreshService(observatory_repo=observatory_repo, llm_repo=llm_repo)
bind_observatory_repo(observatory_repo)
bind_cloud_news_repo(observatory_repo)
agent_config_loader = AgentConfigLoader()
chat_runtime = ChatRuntime(
    llm_repo=llm_repo,
    tasks_repo=repo,
    knowledge_repo=knowledge_repo,
    notebook_repo=notebook_repo,
    personal_repo=personal_repo,
)
scene_runtime = SceneRuntime(
    llm_repo=llm_repo,
    tasks_repo=repo,
    knowledge_repo=knowledge_repo,
    observatory_service=observatory_service,
    loader=agent_config_loader,
    personal_repo=personal_repo,
)
scene_scheduler = SceneScheduler(scene_runtime, loader=agent_config_loader)
# 向后兼容别名
scene_runner = scene_runtime

# 前后端严格分离：后端不再托管任何前端静态页（原 /web 已移除）。
from app.users import auth_router, users_router  # noqa: E402
from app.users.routes import bind_store, is_public_api  # noqa: E402
from app.users.store import UserStore  # noqa: E402

user_store = UserStore(DATA_LAYOUT.app_path("users", "users.json"))
user_store.ensure_default_admin()
bind_store(user_store)
app.include_router(auth_router)
app.include_router(users_router)


@app.middleware("http")
async def _llm_auth_middleware(request: Request, call_next):
    """可选全局鉴权：LLM_AUTH_REQUIRED=1 时，/api/** 需 Bearer Token（登录除外）。

    有登录态时，这次请求新写下的文档记在该账号名下。管理员仍记为 owner。
    """
    from app.agent.shared_modules import load

    owner_mod = load("data_owner")
    token = user_store.token_from_request(request.headers.get("Authorization", ""))
    user = user_store.user_for_token(token) if token else None
    header_user = (request.headers.get("x-melina-user") or "").strip()
    header_role = (request.headers.get("x-melina-role") or "").strip()
    via = (request.headers.get("x-llm-tunnel") or "").strip()
    host = request.client.host if request.client else ""
    trusted = bool(header_user) and (bool(via) or host in ("127.0.0.1", "::1"))
    required = os.getenv("LLM_AUTH_REQUIRED", "").strip().lower() in ("1", "true", "yes")
    path = request.url.path
    if required and path.startswith("/api") and not is_public_api(path) and not user and not trusted:
        return JSONResponse({"detail": "未认证或会话已过期"}, status_code=401)
    role = ""
    username = ""
    if isinstance(user, dict):
        roles = {str(item) for item in (user.get("roles") or [])}
        role = "admin" if "admin" in roles else "user"
        username = str(user.get("username") or "")
    elif trusted:
        role = header_role if header_role in ("admin", "tester", "user") else "user"
        username = header_user
    ctx = owner_mod.set_current(owner_mod.owner_for_account(role, username))
    try:
        return await call_next(request)
    finally:
        owner_mod.reset_current(ctx)


_cors_raw = os.getenv("LLM_CORS_ORIGINS", "").strip()
if _cors_raw:
    _cors_list: List[str] = [x.strip() for x in _cors_raw.split(",") if x.strip()]
    if _cors_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=_cors_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-LLM-Backend-Via", "X-LLM-Tunnel"],
        )


@app.middleware("http")
async def _llm_tunnel_request_marker(request: Request, call_next):
    """识别经 WS 隧道转发的请求（由 ws_tunnel_agent 注入 X-LLM-Tunnel）。"""
    via = request.headers.get("X-LLM-Tunnel") or request.headers.get("x-llm-tunnel")
    if via and os.getenv("LLM_TUNNEL_LOG", "").strip() in ("1", "true", "yes"):
        print(f"[LLM backend] 经 WS 隧道: {request.method} {request.url.path}", flush=True)
    response = await call_next(request)
    if via:
        response.headers["X-LLM-Backend-Via"] = "ws-tunnel"
    return response


@app.on_event("startup")
def _startup_observatory_refresh() -> None:
    from app.budget.db import init_db
    from app.budget.seed import seed_default_budgets_if_empty

    init_db()
    seed_default_budgets_if_empty()
    # 定时 Scene：优先 OBS_REFRESH_INTERVAL_SEC；否则取订阅启用源最小间隔
    env_iv = str(os.getenv("OBS_REFRESH_INTERVAL_SEC", "") or "").strip()
    if env_iv:
        interval_sec = int(env_iv)
    else:
        try:
            from app.observatory.sources import recommended_refresh_interval_sec

            interval_sec = recommended_refresh_interval_sec()
        except Exception:
            interval_sec = 1800
    if crawl_enabled():
        if interval_sec > 0:
            scene_scheduler.start(
                "observatory_refresh",
                interval_sec,
                {"max_new_items": 20, "llm_limit": 8},
            )
        try:
            from app.observatory.news_sync import publish_snapshot

            threading.Thread(
                target=publish_snapshot,
                args=(observatory_repo,),
                name="news-snapshot-push",
                daemon=True,
            ).start()
        except Exception:
            pass
    else:
        from app.observatory.news_sync import start_local_sync

        start_local_sync(observatory_repo)
    scene_scheduler.start("resume_weekly", 86400, {})


@app.on_event("shutdown")
def _shutdown_observatory_refresh() -> None:
    scene_scheduler.stop_all()


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_task_id() -> str:
    return f"task_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"


def _week_key() -> str:
    y, w, _ = datetime.now().date().isocalendar()
    return f"{y}-W{w:02d}"


def _daily_weekly_done(t: Dict) -> bool:
    tgt = max(1, int(t.get("weekly_target", 1) or 1))
    return int(t.get("weekly_done", 0) or 0) >= tgt


def _normalize_work_task_dates(start_raw: str, end_raw: str) -> Tuple[str, str]:
    """与桌面端 MCP 一致：单侧缺省对齐、反了交换；截止为今天且跨度过大则压平为单日。"""
    sd = _parse_date_str(str(start_raw or "").strip()) if str(start_raw or "").strip() else None
    ed = _parse_date_str(str(end_raw or "").strip()) if str(end_raw or "").strip() else None
    if sd is None and ed is not None:
        sd = ed
    if ed is None and sd is not None:
        ed = sd
    if sd is not None and ed is not None and sd > ed:
        sd, ed = ed, sd
    today = datetime.now().date()
    if sd is not None and ed is not None and ed == today and (ed - sd).days > 180:
        sd = ed
    return (sd.isoformat() if sd else "", ed.isoformat() if ed else "")


def _parse_date_str(raw: str) -> Optional[date]:
    s = str(raw or "").strip().lower()
    if not s:
        return None
    today = datetime.now().date()
    if s == "today":
        return today
    if s == "tomorrow":
        return today + timedelta(days=1)
    if s == "yesterday":
        return today - timedelta(days=1)
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _task_date_range(task: Dict) -> Tuple[Optional[date], Optional[date]]:
    sd = _parse_date_str(str(task.get("start_date", "")))
    ed = _parse_date_str(str(task.get("end_date", "")))
    if sd is None and ed is None:
        due = _parse_date_str(str(task.get("due_date", "")))
        return due, due
    if sd is None:
        return ed, ed
    if ed is None:
        return sd, sd
    if ed < sd:
        return ed, sd
    return sd, ed


def _task_overlaps_day(task: Dict, day: date) -> bool:
    sd, ed = _task_date_range(task)
    if sd is None and ed is None:
        return False
    start = sd or ed
    end = ed or sd
    if start is None or end is None:
        return False
    return start <= day <= end


def _task_overlaps_range(task: Dict, start: date, end: date) -> bool:
    sd, ed = _task_date_range(task)
    if sd is None and ed is None:
        return False
    task_start = sd or ed
    task_end = ed or sd
    if task_start is None or task_end is None:
        return False
    return task_start <= end and task_end >= start


@app.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/tasks")
def get_tasks() -> Dict:
    return repo.load()


@app.put("/api/tasks")
def put_tasks(payload: TasksPayload) -> Dict:
    return repo.save(payload.model_dump())


@app.post("/api/tasks/add")
def add_task(payload: TaskCreatePayload) -> Dict:
    title = str(payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required")
    kind = str(payload.kind or "normal").strip()
    if kind not in ("daily", "company", "normal"):
        kind = "normal"
    now = _now_iso()
    if kind == "daily":
        task = {
            "id": _new_task_id(),
            "kind": "daily",
            "title": title,
            "content": str(payload.content or "")[:100],
            "weekly_target": max(1, int(payload.weekly_target or 3)),
            "weekly_done": 0,
            "week_key": _week_key(),
            "created_at": now,
            "updated_at": now,
        }
    else:
        ns, ne = _normalize_work_task_dates(str(payload.start_date or ""), str(payload.end_date or ""))
        task = {
            "id": _new_task_id(),
            "kind": kind,
            "title": title,
            "content": str(payload.content or ""),
            "project_name": str(payload.project_name or ""),
            "category": str(payload.category or ""),
            "urgency": str(payload.urgency or "一般"),
            "start_date": ns,
            "end_date": ne,
            "progress": max(0, min(100, int(payload.progress or 0))),
            "is_completed": False,
            "created_at": now,
            "updated_at": now,
            "completed_at": None,
            "progress_history": [],
        }
    data = repo.load()
    tasks = data.get("tasks")
    if not isinstance(tasks, list):
        tasks = []
    tasks.append(task)
    data["tasks"] = tasks
    saved = repo.save(data)
    return {"ok": True, "task": task, "total": len(saved.get("tasks", []))}


@app.get("/api/tasks/by-day")
def tasks_by_day(day: str = Query("today"), include_completed: bool = Query(False)) -> Dict:
    target = _parse_date_str(day)
    if target is None:
        raise HTTPException(status_code=400, detail="invalid day, use today/tomorrow/yesterday/YYYY-MM-DD")
    data = repo.load()
    items = data.get("tasks")
    if not isinstance(items, list):
        items = []
    out = []
    for t in items:
        if not isinstance(t, dict):
            continue
        if str(t.get("kind")) == "daily":
            if not include_completed and _daily_weekly_done(t):
                continue
            out.append(t)
            continue
        if not include_completed and bool(t.get("is_completed")):
            continue
        if _task_overlaps_day(t, target):
            out.append(t)
    return {"day": target.isoformat(), "count": len(out), "tasks": out}


@app.get("/api/tasks/by-range")
def tasks_by_range(start: str = Query(...), end: str = Query(...), include_completed: bool = Query(False)) -> Dict:
    sd = _parse_date_str(start)
    ed = _parse_date_str(end)
    if sd is None or ed is None:
        raise HTTPException(status_code=400, detail="invalid start/end, use today/tomorrow/yesterday/YYYY-MM-DD")
    if ed < sd:
        sd, ed = ed, sd
    data = repo.load()
    items = data.get("tasks")
    if not isinstance(items, list):
        items = []
    out = []
    for t in items:
        if not isinstance(t, dict):
            continue
        if str(t.get("kind")) == "daily":
            if not include_completed and _daily_weekly_done(t):
                continue
            out.append(t)
            continue
        if not include_completed and bool(t.get("is_completed")):
            continue
        if _task_overlaps_range(t, sd, ed):
            out.append(t)
    return {"start": sd.isoformat(), "end": ed.isoformat(), "count": len(out), "tasks": out}


class WorkParseRequest(BaseModel):
    text: str = ""
    project_hint: str = ""


class WorkSummaryRequest(BaseModel):
    question: str = ""
    range_days: int = 90


class WorkPeriodicReportRequest(BaseModel):
    period: str = "weekly"
    user_hint: str = ""
    range_days: int = 0


@app.post("/api/work/parse-task")
def work_parse_task(body: WorkParseRequest) -> Dict:
    text = str(body.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    data = repo.load()
    projects = [str(x).strip() for x in (data.get("work_projects") or []) if str(x).strip()]
    for g in data.get("project_groups") or []:
        if isinstance(g, dict):
            for c in g.get("children") or []:
                c = str(c).strip()
                if c and c not in projects:
                    projects.append(c)
    try:
        result = parse_task_from_text(
            llm_repo,
            text=text,
            project_hint=str(body.project_hint or ""),
            projects=projects,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/work/work-summary")
def work_summary(body: WorkSummaryRequest) -> Dict:
    question = str(body.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    data = repo.load()
    try:
        answer = query_work_summary(llm_repo, data, question=question, range_days=int(body.range_days or 90))
        return {"answer": answer}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/work/periodic-report")
def work_periodic_report(body: WorkPeriodicReportRequest) -> Dict:
    data = repo.load()
    try:
        rd = int(body.range_days or 0) or None
        answer = query_periodic_report(
            llm_repo,
            data,
            period=str(body.period or "weekly"),
            user_hint=str(body.user_hint or ""),
            range_days=rd,
        )
        return {"answer": answer}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/work/yunxiao-fill")
def work_yunxiao_fill() -> Dict:
    """登录公司云效网站填写工时（需配置 local/data/task_mgmt/yunxiao_local.json）。"""
    cfg_path = os.path.join(DATA_DIR, "task_mgmt", "yunxiao_local.json")
    if not os.path.isfile(cfg_path):
        return {
            "ok": False,
            "message": "请先配置 local/data/task_mgmt/yunxiao_local.json（username/password）",
        }
    try:
        import sys

        _project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        local_tasks = os.path.join(_project_root, "local", "frontend", "app", "apps", "tasks")
        if local_tasks not in sys.path:
            sys.path.insert(0, local_tasks)
        from yunxiao_automation import run_yunxiao_fill_sync  # type: ignore

        run_yunxiao_fill_sync(headless=False)
        return {"ok": True, "message": "已启动浏览器填写工时（可视化模式，请确认后提交）"}
    except ImportError:
        return {"ok": False, "message": "需要安装 playwright：pip install playwright && playwright install chromium"}
    except Exception as e:
        return {"ok": False, "message": str(e)}


@app.get("/api/knowledge-tree")
def get_knowledge_tree() -> Dict:
    return knowledge_repo.load()


@app.put("/api/knowledge-tree")
def put_knowledge_tree(payload: DataPayload) -> Dict:
    return knowledge_repo.save(payload.data)


@app.get("/api/budget")
def get_budget() -> Dict:
    return budget_repo.load()


@app.put("/api/budget")
def put_budget(payload: DataPayload) -> Dict:
    return budget_repo.save(payload.data)


@app.get("/api/llm")
def get_llm() -> Dict:
    return llm_repo.load()


@app.put("/api/llm")
def put_llm(payload: DataPayload) -> Dict:
    return llm_repo.save(payload.data)


@app.get("/api/agent/system-roles")
def get_system_roles() -> Dict:
    return {"roles": llm_repo.load_system_roles_list()}


@app.put("/api/agent/system-roles")
def put_system_roles(payload: DataPayload) -> Dict:
    roles = payload.data.get("roles")
    if not isinstance(roles, list):
        raise HTTPException(status_code=400, detail="data.roles must be an array")
    saved = llm_repo.save_system_roles_list([x for x in roles if isinstance(x, dict)])
    return {"roles": saved}


@app.get("/api/notebook-workspace")
def get_notebook_workspace() -> Dict:
    return notebook_repo.load()


@app.put("/api/notebook-workspace")
def put_notebook_workspace(payload: DataPayload) -> Dict:
    return notebook_repo.save(payload.data)


@app.get("/api/english-learning-workspace")
def get_english_learning_workspace() -> Dict:
    from app.english_workspace_store import load_active

    return load_active()


@app.put("/api/english-learning-workspace")
def put_english_learning_workspace(payload: DataPayload) -> Dict:
    from app.english_workspace_store import save_active

    incoming = payload.data if isinstance(payload.data, dict) else {}
    return save_active(incoming)


@app.get("/api/home-chat")
def get_home_chat() -> Dict:
    return llm_repo.load_home_chat()


@app.put("/api/home-chat")
def put_home_chat(payload: DataPayload) -> Dict:
    return llm_repo.save_home_chat(payload.data)


@app.get("/api/home-chat-config")
def get_home_chat_config() -> Dict:
    return llm_repo.load_home_chat_config()


@app.put("/api/home-chat-config")
def put_home_chat_config(payload: DataPayload) -> Dict:
    return llm_repo.save_home_chat_config(payload.data)


@app.get("/api/system-role-chats")
def get_system_role_chats() -> Dict:
    return {"chats": llm_repo.load_system_role_chats()}


@app.put("/api/system-role-chats")
def put_system_role_chats(payload: DataPayload) -> Dict:
    chats = payload.data.get("chats")
    if not isinstance(chats, dict):
        raise HTTPException(status_code=400, detail="data.chats must be an object")
    saved = llm_repo.save_system_role_chats(chats)
    return {"chats": saved}


@app.get("/api/agent/app-context/{app_id}")
def get_agent_app_context(app_id: str) -> Dict:
    layers = agent_config_loader.app_layers()
    apps = layers.get("apps") if isinstance(layers, dict) else {}
    app_cfg = apps.get(app_id) if isinstance(apps, dict) else None
    if not isinstance(app_cfg, dict):
        app_cfg = {}
    role_id = str(app_cfg.get("system_role_id") or "")
    bundle = llm_repo.load()
    roles = bundle.get("system_roles") or []
    role: Optional[Dict] = None
    for r in roles:
        if isinstance(r, dict) and str(r.get("id") or "") == role_id:
            role = r
            break
    model_summary: Optional[Dict] = None
    if role:
        mid = str(role.get("model_id") or (bundle.get("config") or {}).get("current_model_id") or "")
        for m in bundle.get("models") or []:
            if isinstance(m, dict) and str(m.get("id") or "") == mid:
                model_summary = {
                    "id": m.get("id"),
                    "display_name": m.get("display_name"),
                    "model_name": m.get("model_name"),
                }
                break
    return {
        "app_id": app_id,
        "app_config": app_cfg,
        "role": role,
        "model": model_summary,
    }


@app.get("/api/memo-tags")
def get_memo_tags() -> Dict:
    return memo_tags_repo.load()


@app.put("/api/memo-tags")
def put_memo_tags(payload: DataPayload) -> Dict:
    return memo_tags_repo.save(payload.data)


@app.get("/api/scratchpad")
def get_scratchpad() -> Dict:
    return scratchpad_repo.load()


@app.put("/api/scratchpad")
def put_scratchpad(payload: DataPayload) -> Dict:
    return scratchpad_repo.save(payload.data)


@app.get("/api/personal")
def get_personal() -> Dict:
    return shared_modules.load("personal_store").normalize(personal_repo.load())


@app.put("/api/personal")
def put_personal(payload: DataPayload) -> Dict:
    return personal_repo.save(shared_modules.load("personal_store").normalize(payload.data))


@app.get("/api/global-observatory")
def get_global_observatory() -> Dict:
    data = observatory_repo.load()
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        for item in data["items"]:
            if isinstance(item, dict):
                governance.ensure_item_fields(item)
    return data


@app.post("/api/global-observatory/refresh")
def refresh_global_observatory() -> Dict:
    if not crawl_enabled():
        from app.observatory.news_sync import sync_once

        status = sync_once(observatory_repo)
        return {"ok": bool(status.get("ok")), "synced": True, "detail": status.get("detail") or "", "status": status}
    result = observatory_service.refresh_once(max_new_items=5000, llm_limit=5000)
    try:
        from app.observatory.news_sync import publish_snapshot

        publish_snapshot(observatory_repo)
    except Exception:
        pass
    return result


@app.get("/api/global-observatory/status")
def get_global_observatory_status() -> Dict:
    return observatory_service.status()


@app.put("/api/global-observatory")
def put_global_observatory(payload: DataPayload) -> Dict:
    return observatory_repo.save(payload.data)


@app.get("/api/agent/scenes")
def list_agent_scenes() -> Dict:
    return {"scenes": scene_runtime.list_scenes()}


@app.get("/api/agent/config/app-layers")
def get_agent_app_layers() -> Dict:
    return {"version": 1, "apps": agent_config_loader.app_layers()}


@app.get("/api/agent/config/skills")
def list_agent_skills() -> Dict:
    skills = agent_config_loader.list_skills()
    return {"skills": [skill_def_to_dict(s) for s in skills]}


@app.get("/api/agent/config/skills/{skill_id}")
def get_agent_skill(skill_id: str) -> Dict:
    s = agent_config_loader.get_skill(skill_id)
    if not s:
        raise HTTPException(status_code=404, detail="skill not found")
    return {"skill": skill_def_to_dict(s, include_body=True)}


@app.put("/api/agent/config/skills/{skill_id}")
def put_agent_skill(skill_id: str, payload: DataPayload) -> Dict:
    data = payload.data if isinstance(payload.data, dict) else {}
    sid = str(skill_id or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="skill_id required")
    existing = agent_config_loader.get_skill(sid)
    skill = SkillDef(
        id=sid,
        name=str(data.get("name") or (existing.name if existing else sid)),
        description=str(data.get("description") or (existing.description if existing else "")),
        apps=[str(x) for x in (data.get("apps") or (existing.apps if existing else [])) if str(x).strip()],
        required_tools=[
            str(x) for x in (data.get("required_tools") or (existing.required_tools if existing else [])) if str(x).strip()
        ],
        capabilities=[
            str(x) for x in (data.get("capabilities") or (existing.capabilities if existing else [])) if str(x).strip()
        ],
        trigger_rules=[
            str(x) for x in (data.get("trigger_rules") or (existing.trigger_rules if existing else [])) if str(x).strip()
        ],
        memory_policy=str(data.get("memory_policy") or (existing.memory_policy if existing else "session")),
        token_policy=str(data.get("token_policy") or (existing.token_policy if existing else "default")),
        body=str(data.get("body") if "body" in data else (existing.body if existing else "")),
    )
    agent_config_loader.save_skill(skill)
    return {"ok": True, "skill": skill_def_to_dict(skill, include_body=True)}


@app.post("/api/agent/config/skills")
def post_agent_skill(payload: DataPayload) -> Dict:
    data = payload.data if isinstance(payload.data, dict) else {}
    sid = str(data.get("id") or "").strip()
    if not sid:
        raise HTTPException(status_code=400, detail="id required")
    if agent_config_loader.get_skill(sid):
        raise HTTPException(status_code=409, detail="skill already exists")
    skill = SkillDef(
        id=sid,
        name=str(data.get("name") or sid),
        description=str(data.get("description") or ""),
        apps=[str(x) for x in (data.get("apps") or []) if str(x).strip()],
        required_tools=[str(x) for x in (data.get("required_tools") or []) if str(x).strip()],
        capabilities=[str(x) for x in (data.get("capabilities") or []) if str(x).strip()],
        trigger_rules=[str(x) for x in (data.get("trigger_rules") or []) if str(x).strip()],
        memory_policy=str(data.get("memory_policy") or "session"),
        token_policy=str(data.get("token_policy") or "default"),
        body=str(data.get("body") or ""),
    )
    agent_config_loader.save_skill(skill)
    return {"ok": True, "skill": skill_def_to_dict(skill, include_body=True)}


@app.delete("/api/agent/config/skills/{skill_id}")
def delete_agent_skill(skill_id: str) -> Dict:
    if not agent_config_loader.delete_skill(skill_id):
        raise HTTPException(status_code=404, detail="skill not found")
    return {"ok": True}


@app.get("/api/agent/catalog")
def agent_catalog() -> Dict:
    from app.agent.tools.tool_registry import ToolRegistry

    registry = ToolRegistry(agent_config_loader)
    raw = agent_config_loader.load_tool_registry()
    schema_map: Dict[str, Dict] = {}
    for group in ("demo", "tasks", "knowledge", "notebook", "ppt", "personal", "scene", "runtime"):
        for item in registry.build_tools_for_groups([group], include_load_skill=True):
            fn = item.get("function") if isinstance(item, dict) else None
            if isinstance(fn, dict):
                name = str(fn.get("name", "") or "")
                if name:
                    schema_map[name] = item

    tools_out: List[Dict] = []
    for item in raw.get("tools") or []:
        if not isinstance(item, dict):
            continue
        tid = str(item.get("id", "") or "")
        perms = [str(x) for x in (item.get("permissions") or []) if str(x).strip()]
        tools_out.append(
            {
                "id": tid,
                "group": str(item.get("group", "") or ""),
                "description": str(item.get("description", "") or ""),
                "permissions": perms,
                "refresh_apps": [str(x) for x in (item.get("refresh_apps") or []) if str(x).strip()],
                "scene_only": bool(perms) and "chat" not in perms,
                "risk": registry.risk_of(tid),
                "schema": schema_map.get(tid),
                "handler_status": "ok" if registry.get(tid) else "missing",
            }
        )

    skills = agent_config_loader.list_skills()
    scenes = scene_runtime.list_scenes()
    return {
        "version": 1,
        "tools": tools_out,
        "tool_groups": sorted({str(t.get("group", "") or "") for t in tools_out if t.get("group")}),
        "skills": [skill_def_to_dict(s) for s in skills],
        "scenes": scenes if isinstance(scenes, list) else [],
        "app_templates": agent_config_loader.app_layers(),
    }


@app.post("/api/agent/chat/stream")
def agent_chat_stream(body: AgentChatRequest) -> StreamingResponse:
    events: queue.Queue = queue.Queue()

    def on_event(event: Dict) -> None:
        events.put(event)

    def run() -> None:
        try:
            hist = [{"role": m.role, "content": m.content} for m in body.history]
            content, stats, meta = chat_runtime.chat(
                app_id=body.app_id,
                role_id=body.role_id,
                message=body.message,
                history=hist,
                triggers=body.triggers,
                skill_ids=body.skill_ids,
                config=body.config,
                on_event=on_event,
            )
            events.put({"phase": "done", "content": content, "stats": stats, "meta": meta})
        except Exception as exc:
            events.put({"phase": "error", "line": str(exc)})
        events.put(None)

    threading.Thread(target=run, daemon=True).start()

    def generate():
        while True:
            item = events.get()
            if item is None:
                break
            yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.post("/api/agent/job")
def agent_job(body: AgentJobRequest) -> Dict:
    """写作批改、单词讲解、以及其它一次性调用的统一入口。"""
    from app.agent.jobs import run_job

    return run_job(
        llm_repo,
        messages=[{"role": m.role, "content": m.content} for m in body.messages],
        scene=body.scene,
        role_id=body.role_id,
        temperature=body.temperature,
        max_tokens=body.max_tokens,
        word_links=bool(body.word_links),
    )


@app.post("/api/agent/chat", response_model=AgentChatResponse)
def agent_chat(body: AgentChatRequest) -> AgentChatResponse:
    try:
        hist = [{"role": m.role, "content": m.content} for m in body.history]
        content, stats, meta = chat_runtime.chat(
            app_id=body.app_id,
            role_id=body.role_id,
            message=body.message,
            history=hist,
            triggers=body.triggers,
            skill_ids=body.skill_ids,
            config=body.config,
        )
        return AgentChatResponse(content=content, stats=stats, meta=meta)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.post("/api/agent/scene/{scene_id}", response_model=AgentSceneResponse)
def agent_scene(scene_id: str, body: AgentSceneRequest) -> AgentSceneResponse:
    try:
        result = scene_runtime.run(scene_id, body.params)
        return AgentSceneResponse(
            ok=bool(result.get("ok")),
            scene_id=str(result.get("scene_id", scene_id)),
            content=str(result.get("content", "") or ""),
            error=str(result.get("error", "") or ""),
            refresh_apps=list(result.get("refresh_apps") or []),
            extra={k: v for k, v in result.items() if k not in ("ok", "scene_id", "content", "error", "refresh_apps")},
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
