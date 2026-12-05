"""坑槽标记领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class PotholeService(BaseModuleService):
    MODULE = "pothole"
    ENTITY = "坑槽"
    OPERATION_TERM = "坑槽确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "坑槽编号", "坑槽面积", "坑槽深度", "修补状态", "临时封闭",
        "所需袋数", "作业轮次", "已派袋数", "派工批次", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["坑槽编号", "坑槽面积", "坑槽深度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"坑槽确认": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
