from typing import Any, Dict, List

from pydantic import BaseModel, Field


class TasksPayload(BaseModel):
    model_config = {"extra": "allow"}
    version: int = 1
    tasks: List[Dict[str, Any]] = Field(default_factory=list)
    progress_logs: List[Dict[str, Any]] = Field(default_factory=list)
    daily_reports: List[Dict[str, Any]] = Field(default_factory=list)
    report_generation_logs: List[Dict[str, Any]] = Field(default_factory=list)
    periodic_tasks: List[Dict[str, Any]] = Field(default_factory=list)
    work_projects: List[str] = Field(default_factory=list)
    project_groups: List[Dict[str, Any]] = Field(default_factory=list)


class TaskCreatePayload(BaseModel):
    title: str = ""
    content: str = ""
    kind: str = "normal"
    project_name: str = ""
    category: str = ""
    urgency: str = "一般"
    start_date: str = ""
    end_date: str = ""
    progress: int = 0
    weekly_target: int = 3


class TaskDateQuery(BaseModel):
    day: str = "today"
    include_completed: bool = False


class TaskRangeQuery(BaseModel):
    start: str = ""
    end: str = ""
    include_completed: bool = False
