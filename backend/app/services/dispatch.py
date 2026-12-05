"""按班次的批量坑槽派工：校验封闭、材料与作业轮次，产出逐坑回执并回写养护方案。

设计要点：
- 一次派工在一个写事务里同时读坑槽、派工台账和养护方案，``BEGIN IMMEDIATE``
  让并发提交串行化，同一坑槽在同一作业轮次只会有一份有效派工。
- 先校验临时封闭，再判断是否已被其他班组领取，最后才占用本车材料；
  未取得封闭或已被领走的坑槽不会消耗任何袋数。
- 批次号用于幂等：网络恢复后重投原批次直接返回首次结果，不重复计算材料。
- 派工结果写回养护方案的派工清单、实领用量、尚余用料和未派出坑槽。
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha1
import re
from typing import Any

from app.store import store

DISPATCH_MODULE = "_dispatch"
DEFAULT_CAPACITY = 6  # 示例数据中本班次车载冷补料的默认存量（袋）
DEFAULT_ROUND = "当前作业轮次"

_ITEM_LIST_KEYS = (
    "坑槽", "items", "entries", "potholes", "selected", "selected_potholes", "明细",
)
_ITEM_ID_KEYS = ("坑槽编号", "编号", "code", "坑槽ID", "pothole_id", "id", "pothole")
_ITEM_BAG_KEYS = (
    "袋数", "用料袋数", "需求袋数", "所需袋数", "bags", "quantity", "数量", "用量",
)
_OPEN_WORDS = ("已封闭", "已取得", "已批准", "封闭完成", "已围挡", "已办结", "取得", "同意")


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    match = re.search(r"-?\d+", _text(value))
    return int(match.group()) if match else default


def _truthy_closed(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = _text(value)
    if not text:
        return False
    lowered = text.casefold()
    if lowered in ("true", "1", "yes", "y"):
        return True
    if lowered in ("false", "0", "no", "n", "none", "null"):
        return False
    if any(word in text for word in ("未", "否", "无", "拒", "申请", "审批", "待", "驳回")):
        return False
    return any(word in text for word in _OPEN_WORDS) or "是" in text


def _first(values: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in values and values[key] not in (None, ""):
            return values[key]
    return default


def _resolve_pothole(token: Any) -> dict[str, Any] | None:
    text = _text(token)
    if not text:
        return None
    rows = store.rows("pothole")
    for row in rows:
        if text == _text(row.get("坑槽编号")):
            return row
    lowered = text.casefold()
    for row in rows:
        if lowered == _text(row.get("坑槽编号")).casefold():
            return row
    if text.isdigit() and _int(text) > 0:
        for row in rows:
            if int(row.get("id", 0)) == int(text):
                return row
    # 允许使用 P1 / POTH-1 这类简称，落到同序号的标准坑槽编号。
    match = re.fullmatch(r"(?:poth|p)?-?(\d+)", lowered)
    if match:
        wanted = int(match.group(1))
        for row in rows:
            code = _text(row.get("坑槽编号"))
            code_match = re.fullmatch(r"(?:poth|p)?-?(\d+)", code.casefold())
            if code_match and int(code_match.group(1)) == wanted:
                return row
    return None


def _collect_items(values: dict[str, Any]) -> list[tuple[dict[str, Any], int, int]]:
    """把各种常见请求形状归一为 [(坑槽行, 指定袋数, 请求序号)]。"""
    raw = _first(values, *_ITEM_LIST_KEYS, "ids", "id_list", "pothole_ids", "记录ID")
    bags_value = _first(values, "袋数", "bags", "quantities", "用量", "用料")
    bag_list = bags_value if isinstance(bags_value, list) else None
    bag_map = bags_value if isinstance(bags_value, dict) else {}

    items: list[Any]
    if raw is None:
        single = _first(values, "坑槽编号", "pothole_id", "坑槽ID")
        items = [single] if single not in (None, "") else []
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        items = [raw]

    collected: list[tuple[dict[str, Any], int, int]] = []
    for index, item in enumerate(items):
        token: Any = item
        explicit_bags: int | None = None
        if isinstance(item, dict):
            token = _first(item, *_ITEM_ID_KEYS)
            explicit_bags = _int(_first(item, *_ITEM_BAG_KEYS, "袋数"), -1)
            if explicit_bags < 0:
                explicit_bags = None
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            token, explicit_bags = item[0], _int(item[1], 0)
        pothole = _resolve_pothole(token)
        if pothole is None:
            # 保留一条占位明细，让回执说明能指出哪个坑槽没有找到。
            placeholder = {"id": None, "坑槽编号": _text(token), "_missing": True}
            requested = explicit_bags
            if requested is None and bag_list and index < len(bag_list):
                requested = _int(bag_list[index], 0)
            collected.append((placeholder, requested or 0, index))
            continue
        requested = explicit_bags
        if requested is None and bag_list and index < len(bag_list):
            requested = _int(bag_list[index], 0)
        if requested is None and bag_map:
            for key in (_text(pothole.get("坑槽编号")), str(pothole.get("id")), _text(token)):
                if key in bag_map:
                    requested = _int(bag_map[key], 0)
                    break
        if requested is None:
            requested = _int(pothole.get("所需袋数"), 1)
        collected.append((pothole, requested or 0, index))
    return collected


def _closure_overrides(values: dict[str, Any]) -> dict[str, str]:
    """读取批次级的封闭申报：{"POTH-0003": "已取得"} 或 {"P3": "已取得"}。"""
    raw = _first(values, "封闭", "closures", "临时封闭", default={})
    if not isinstance(raw, dict):
        return {}
    return {_text(key): _text(value) for key, value in raw.items()}


def _closure_value_for(closure_map: dict[str, str], code: str, pothole_id: Any) -> str | None:
    """按标准编号、记录 id 或 P1 这类简称匹配本批次的封闭申报。"""
    if not closure_map:
        return None
    for key in (code, _text(pothole_id)):
        if key and key in closure_map:
            return closure_map[key]
    for key, value in closure_map.items():
        resolved = _resolve_pothole(key)
        if resolved is not None and _text(resolved.get("坑槽编号")) == code:
            return value
    return None


def _round_of(values: dict[str, Any], pothole: dict[str, Any]) -> str:
    return (
        _text(_first(values, "作业轮次", "轮次", "round", "work_round"))
        or _text(pothole.get("作业轮次"))
        or DEFAULT_ROUND
    )


def _plan_for(values: dict[str, Any]) -> dict[str, Any] | None:
    plan_id = _first(values, "方案ID", "方案id", "repair_id", "repairId", "养护方案ID")
    plan_code = _first(values, "方案编号", "repair_code", "养护方案")
    repairs = store.rows("repair")
    if plan_id not in (None, ""):
        for row in repairs:
            if int(row.get("id", 0)) == _int(plan_id):
                return row
    if plan_code not in (None, ""):
        text = _text(plan_code)
        for row in repairs:
            if text == _text(row.get("方案编号")):
                return row
        if text.isdigit():
            for row in repairs:
                if int(row.get("id", 0)) == int(text):
                    return row
    return None


def _active_receipt(pothole: dict[str, Any], round_name: str) -> dict[str, Any] | None:
    for record in store.rows(DISPATCH_MODULE):
        if _text(record.get("状态")) not in ("有效", ""):
            continue
        for detail in record.get("回执", []):
            if _text(detail.get("坑槽编号")) == _text(pothole.get("坑槽编号")) \
                    and _text(detail.get("作业轮次")) == round_name:
                return detail
    return None


def _existing_batch(batch_id: str) -> dict[str, Any] | None:
    for record in store.rows(DISPATCH_MODULE):
        if _text(record.get("批次号")) == batch_id:
            return record
    return None


def _batch_id(values: dict[str, Any], shift: str, capacity: int,
               items: list[tuple[dict[str, Any], int, int]], plan: dict[str, Any] | None) -> str:
    explicit = _text(_first(values, "批次号", "批次", "batch", "batch_id", "batchNo"))
    if explicit:
        return explicit
    signature = "|".join([
        shift,
        _text(plan.get("方案编号")) if plan else "",
        str(capacity),
        ",".join(f"{_text(row.get('坑槽编号'))}:{bags}" for row, bags, _ in items),
    ])
    return "BATCH-" + sha1(signature.encode("utf-8")).hexdigest()[:8].upper()


def _repair_totals(plan_code: str) -> dict[str, Any]:
    receipts: list[dict[str, Any]] = []
    for record in store.rows(DISPATCH_MODULE):
        for receipt in record.get("回执", []):
            if _text(receipt.get("方案编号")) == plan_code:
                receipts.append(receipt)
    return {
        "回执": receipts,
        "实领用量": sum(_int(receipt.get("领取袋数")) for receipt in receipts),
    }


def _write_plan(plan: dict[str, Any], record: dict[str, Any]) -> None:
    """把派工结果回写到养护方案；只统计有效回执，未派出的坑槽单列。"""
    plan_code = _text(plan.get("方案编号"))
    totals = _repair_totals(plan_code)
    receipts = totals["回执"]
    line_list = [
        f"{_text(receipt.get('坑槽编号'))} {_int(receipt.get('领取袋数'))}袋"
        f"（回执 {_text(receipt.get('回执号'))}）"
        for receipt in receipts
    ]
    missing: list[str] = []
    seen: set[str] = set()
    for detail in record.get("明细", []):
        if _text(detail.get("结果")) != "已派工":
            code = _text(detail.get("坑槽编号")) or "未识别坑槽"
            if code not in seen:
                seen.add(code)
                missing.append(f"{code}（{_text(detail.get('原因'))}）")
    # 仍未派出的坑槽（含未在本批勾选、封闭未取得或被相邻班组领走的）也列在方案里。
    for pothole in store.rows("pothole"):
        code = _text(pothole.get("坑槽编号"))
        if code and code not in seen and _text(pothole.get("派工状态")) != "已派工":
            seen.add(code)
            reason = _text(pothole.get("未派出原因")) or "尚未派工"
            missing.append(f"{code}（{reason}）")
    plan["派工清单"] = "；".join(line_list)
    plan["派工回执"] = receipts
    plan["派工明细"] = record.get("明细", [])
    plan["实领用量"] = totals["实领用量"]
    plan["尚余用料"] = _int(record.get("尚余用料"))
    plan["未派出坑槽"] = "；".join(missing)
    plan["派工批次"] = record.get("批次号")
    plan["派工班次"] = record.get("班次")
    plan["派工时间"] = record.get("创建时间")
    plan["pending"] = True


def _dispatch_result(record: dict[str, Any], *, ok: bool, message: str,
                     replayed: bool, plan: dict[str, Any] | None) -> dict[str, Any]:
    receipts = record.get("回执", [])
    return {
        "ok": ok,
        "message": message,
        "replayed": replayed,
        "batch": record,
        "dispatch": record,
        "receipts": receipts,
        "回执": receipts,
        "已派出": [receipt.get("坑槽编号") for receipt in receipts],
        "未派出": [
            {"坑槽编号": detail.get("坑槽编号"), "原因": detail.get("原因")}
            for detail in record.get("明细", [])
            if _text(detail.get("结果")) != "已派工"
        ],
        "实领用量": _int(record.get("实领用量")),
        "尚余用料": _int(record.get("尚余用料")),
        "entry": plan,
    }


def dispatch_batch(values: dict[str, Any]) -> dict[str, Any]:
    """执行一次按班次的批量坑槽派工，返回逐坑回执与养护方案回写结果。"""
    values = dict(values or {})
    shift = _text(_first(values, "班次", "shift", "班组", "crew", "team")) or "本班"
    capacity = _int(
        _first(values, "本车袋数", "车载袋数", "可用袋数", "剩余袋数", "车容量",
               "capacity", "材料袋数", "物料总量"),
        DEFAULT_CAPACITY,
    )
    if capacity < 0:
        capacity = 0

    with store.transaction(DISPATCH_MODULE, "pothole", "repair") as snapshot:
        # 坑槽行与养护方案必须在事务内解析，后续改动才会落在本次提交的快照上。
        items = _collect_items(values)
        plan = _plan_for(values)
        batch_id = _batch_id(values, shift, capacity, items, plan)

        existing = _existing_batch(batch_id)
        if existing is not None:
            return _dispatch_result(
                existing,
                ok=bool(existing.get("回执")),
                message="原批次已处理，重投只返回首次结果，不重复占用材料",
                replayed=True,
                plan=plan,
            )

        remaining = capacity
        details: list[dict[str, Any]] = []
        receipts: list[dict[str, Any]] = []
        potholes = snapshot["pothole"]

        for pothole, requested, index in items:
            code = _text(pothole.get("坑槽编号"))
            if pothole.get("_missing"):
                details.append({
                    "坑槽编号": code, "pothole_id": None, "请求袋数": requested,
                    "领取袋数": 0, "结果": "未派出", "原因": "坑槽记录不存在",
                    "回执号": "",
                })
                continue

            # 每个坑槽的作业轮次都记在坑槽上，派工只对该轮次有效。
            round_name = _round_of(values, pothole)
            pothole["作业轮次"] = round_name
            base = {
                "坑槽编号": code, "pothole_id": pothole.get("id"),
                "请求袋数": requested, "作业轮次": round_name,
            }

            # 1) 先校验临时封闭；本批次可显式申报，否则按坑槽最新状态。
            #    未取得封闭不得占用材料，也不生成领料记录。
            closure_map = _closure_overrides(values)
            declared = _closure_value_for(closure_map, code, pothole.get("id"))
            if declared is not None:
                pothole["临时封闭"] = declared
            closed_ok = _truthy_closed(declared) if declared is not None else _truthy_closed(
                _first(pothole, "临时封闭", "封闭状态", "是否封闭", "closure")
            )
            pothole["临时封闭已取得"] = closed_ok
            if not closed_ok:
                reason = "未取得临时封闭"
                pothole["派工状态"] = "未派出"
                pothole["未派出原因"] = reason
                details.append({**base, "领取袋数": 0, "结果": "未派出",
                                "原因": reason, "回执号": ""})
                continue

            # 2) 同一坑槽同一作业轮次只能有一份有效派工（含相邻班组已领）。
            active = _active_receipt(pothole, round_name)
            holder = _text(pothole.get("派工批次"))
            if active is not None or holder:
                reason = "该坑槽已被其他班组领取" if active is not None or holder != batch_id \
                    else "该坑槽已由本批次派出"
                details.append({**base, "领取袋数": 0, "结果": "未派出",
                                "原因": reason, "回执号": ""})
                pothole.setdefault("派工状态", "已派工")
                continue

            # 3) 最后才占用本车材料；袋数不足时不发回执、不扣料。
            if requested <= 0:
                details.append({**base, "领取袋数": 0, "结果": "未派出",
                                "原因": "派工袋数必须大于 0", "回执号": ""})
                continue
            if requested > remaining:
                reason = f"本车材料不足（剩余{remaining}袋，需{requested}袋）"
                details.append({**base, "领取袋数": 0, "结果": "未派出",
                                "原因": reason, "回执号": ""})
                pothole["派工状态"] = "未派出"
                pothole["未派出原因"] = reason
                continue

            receipt_no = f"RCPT-{batch_id}-{code or pothole.get('id')}"
            receipt = {
                "回执号": receipt_no,
                "批次号": batch_id,
                "班次": shift,
                "班组": shift,
                "坑槽编号": code,
                "pothole_id": pothole.get("id"),
                "作业轮次": round_name,
                "领取袋数": requested,
                "方案编号": _text(plan.get("方案编号")) if plan else "",
                "状态": "有效",
                "时间": _now(),
            }
            remaining -= requested
            pothole["已派袋数"] = _int(pothole.get("已派袋数")) + requested
            pothole["派工批次"] = batch_id
            pothole["派工班次"] = shift
            pothole["派工状态"] = "已派工"
            pothole["作业轮次"] = round_name
            pothole.pop("未派出原因", None)
            receipts.append(receipt)
            details.append({**base, "领取袋数": requested, "结果": "已派工",
                            "原因": "", "回执号": receipt_no})

        record = {
            "id": max(
                (_int(row.get("id")) for row in snapshot[DISPATCH_MODULE]), default=0
            ) + 1,
            "批次号": batch_id,
            "班次": shift,
            "班组": shift,
            "方案编号": _text(plan.get("方案编号")) if plan else "",
            "本车袋数": capacity,
            "实领用量": sum(_int(receipt.get("领取袋数")) for receipt in receipts),
            "尚余用料": remaining,
            "明细": details,
            "回执": receipts,
            "状态": "有效" if receipts else "无有效回执",
            "创建时间": _now(),
        }
        snapshot[DISPATCH_MODULE].append(record)

        if plan is not None:
            _write_plan(plan, record)

        if receipts:
            message = (
                f"本批次派出 {len(receipts)} 个坑槽，实领 "
                f"{_int(record.get('实领用量'))} 袋，尚余 {remaining} 袋"
            )
        else:
            message = "本批次没有取得有效回执，未占用班组材料"

        return _dispatch_result(record, ok=bool(receipts), message=message,
                                replayed=False, plan=plan)


def list_dispatches(*, batch: str | None = None, shift: str | None = None,
                    plan_code: str | None = None, pothole: str | None = None,
                    page: int = 1, size: int = 200) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(DISPATCH_MODULE))
    if batch:
        rows = [row for row in rows if _text(row.get("批次号")) == batch]
    if shift:
        rows = [row for row in rows if _text(row.get("班次")) == shift]
    if plan_code:
        rows = [row for row in rows if _text(row.get("方案编号")) == plan_code]
    if pothole:
        rows = [
            row for row in rows
            if any(_text(item.get("坑槽编号")) == pothole for item in row.get("回执", []))
        ]
    rows.sort(key=lambda row: _int(row.get("id")), reverse=True)
    total = len(rows)
    start = (max(page, 1) - 1) * size
    return rows[start:start + size], total


def receipts_for(plan: dict[str, Any]) -> dict[str, Any]:
    plan_code = _text(plan.get("方案编号"))
    totals = _repair_totals(plan_code)
    outstanding = [
        {
            "坑槽编号": pothole.get("坑槽编号"),
            "pothole_id": pothole.get("id"),
            "所需袋数": _int(pothole.get("所需袋数")),
            "未派出原因": _text(pothole.get("未派出原因")) or "尚未派工",
        }
        for pothole in store.rows("pothole")
        if _text(pothole.get("派工状态")) != "已派工"
    ]
    return {
        "方案编号": plan_code,
        "派工清单": plan.get("派工清单", ""),
        "receipts": totals["回执"],
        "实领用量": totals["实领用量"],
        "尚余用料": _int(plan.get("尚余用料")),
        "未派出坑槽": outstanding,
        "派工批次": plan.get("派工批次", ""),
    }


def register_for_plan(values: dict[str, Any]) -> dict[str, Any]:
    """班组按逐坑回执接手养护方案；没有有效回执时不能生成领料清单。"""
    with store.transaction("repair", DISPATCH_MODULE, "pothole"):
        plan = _plan_for(values)
        if plan is None:
            return {"ok": False, "message": "养护方案不存在，无法登记派工回执", "entry": None}
        plan_code = _text(plan.get("方案编号"))
        totals = _repair_totals(plan_code)
        if not totals["回执"]:
            return {"ok": False, "message": "方案尚未取得有效派工回执，不能生成领料记录",
                    "entry": plan}
        plan["派工清单"] = "；".join(
            f"{_text(receipt.get('坑槽编号'))} {_int(receipt.get('领取袋数'))}袋"
            f"（回执 {_text(receipt.get('回执号'))}）"
            for receipt in totals["回执"]
        )
        plan["派工回执"] = totals["回执"]
        plan["实领用量"] = totals["实领用量"]
        plan["pending"] = True
        if _text(plan.get("status")) == "草稿":
            plan["status"] = "待确认"
        return {
            "ok": True,
            "message": f"已按 {len(totals['回执'])} 份逐坑回执登记养护方案",
            "entry": dict(plan),
            "receipts": totals["回执"],
            "实领用量": totals["实领用量"],
        }


def record_round(pothole: dict[str, Any], round_name: str,
                 values: dict[str, Any] | None = None) -> None:
    """设置坑槽的作业轮次与临时封闭状态，避免旧批次沿用已过期的封闭结论。"""
    values = values or {}
    pothole["作业轮次"] = round_name
    closure = _first(values, "临时封闭", "封闭状态", "是否封闭", "closure")
    if closure is not None:
        pothole["临时封闭"] = _text(closure)
        pothole["临时封闭已取得"] = _truthy_closed(closure)
