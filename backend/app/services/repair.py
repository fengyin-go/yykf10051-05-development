"""养护方案领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

养护方案除了自身登记、确认和撤回，还承接坑槽派工回执：班组拿到逐坑派工
结果后，把实际派出的坑槽、领取袋数、尚余用料和未派出坑槽写回方案。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.dispatch import register_for_plan
from app.store import store

RECEIPT_ACTION = "登记派工回执"


class RepairService(BaseModuleService):
    MODULE = "repair"
    ENTITY = "养护方案"
    OPERATION_TERM = "方案确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "方案编号", "病害类型", "处置措施", "预估造价", "派工清单",
        "实领用量", "尚余用料", "未派出坑槽", "负责人", "附注",
    ]
    REQUIRED_FIELDS = ["方案编号", "病害类型", "处置措施"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "方案确认": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        RECEIPT_ACTION: "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        # 派工回写字段与普通登记字段不同，登记时显式补空，保证列表和回写形状一致。
        for field in ("派工清单", "未派出坑槽", "派工批次", "派工班次", "派工时间"):
            entry[field] = entry.get(field) or ""
        for field in ("实领用量", "尚余用料"):
            entry[field] = entry.get(field) or 0
        for field in ("派工回执", "派工明细"):
            entry[field] = entry.get(field) or []
        return entry, missing

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == RECEIPT_ACTION:
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            result = register_for_plan({"方案编号": entry.get("方案编号")})
            if not result.get("ok"):
                return None, str(result.get("message"))
            return entry, str(result.get("message"))
        return super()._run_action(entry_id, action)

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        # 登记回执要在同一个事务里读派工台账再写养护方案，不能套在外层
        # store.edit 里，否则同一连接之外再开写事务会等锁超时。
        if action == RECEIPT_ACTION:
            return self._run_action(entry_id, action)
        return super().run_action(entry_id, action)

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        snapshot["dispatched"] = sum(
            1 for row in store.rows(self.MODULE) if row.get("派工清单")
        )
        return snapshot
