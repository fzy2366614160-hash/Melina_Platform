"""一次性作业调用：模型、网关、用量记录。提示词仍由各功能自己准备。"""

from app.agent.jobs.runner import run_job

__all__ = ["run_job"]
