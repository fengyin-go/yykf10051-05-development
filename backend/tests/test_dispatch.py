# 按班次批量坑槽派工：封闭、材料、重复领取与重投幂等
from __future__ import annotations

import os
from pathlib import Path

import pytest


@pytest.fixture()
def isolated_store(tmp_path, monkeypatch):
    """每个用例一套独立库，示例数据保持初始状态。"""
    db = tmp_path / "dispatch.sqlite3"
    monkeypatch.setenv("WORKBENCH_DB", str(db))
    import importlib

    import app.seed
    import app.store

    importlib.reload(app.seed)
    importlib.reload(app.store)
    import app.services.dispatch as dispatch

    importlib.reload(dispatch)
    import app.services.repair as repair

    importlib.reload(repair)
    import app.services.pothole as pothole

    importlib.reload(pothole)
    import app.services as services

    importlib.reload(services)
    return app.store.store, dispatch, repair


def _batch(values):
    return values


SCENARIO = {
    "班次": "甲班",
    "本车袋数": 6,
    "批次号": "B-ORIGINAL",
    "方案编号": "REPA-0004",
    "坑槽": [
        {"坑槽编号": "P1", "袋数": 2},
        {"坑槽编号": "P2", "袋数": 3},
        {"坑槽编号": "P3", "袋数": 4},
        {"坑槽编号": "P4", "袋数": 5},
    ],
}


def test_original_batch_only_gets_one_valid_receipt(isolated_store):
    store, dispatch, _ = isolated_store
    result = dispatch.dispatch_batch(dict(SCENARIO))

    assert result["ok"] is True
    assert [r["坑槽编号"] for r in result["receipts"]] == ["POTH-0001"]
    assert result["实领用量"] == 2
    assert result["尚余用料"] == 4

    reasons = {item["坑槽编号"]: item["原因"] for item in result["未派出"]}
    assert reasons["POTH-0002"] == "该坑槽已被其他班组领取"
    assert reasons["POTH-0003"] == "未取得临时封闭"
    # 6 袋先给了 P1 两袋，剩余 4 袋不够 P4 的五袋；P4 不占料也不发回执。
    assert "不足" in reasons["POTH-0004"]
    assert store.find("pothole", 4)["已派袋数"] == 0
    assert store.find("pothole", 3)["已派袋数"] == 0


def test_unclosed_pothole_never_creates_material_record(isolated_store):
    store, dispatch, _ = isolated_store
    result = dispatch.dispatch_batch({
        "班次": "甲班", "本车袋数": 6, "批次号": "B-CLOSURE",
        "方案编号": "REPA-0004", "坑槽": [{"坑槽编号": "P3", "袋数": 4}],
    })
    assert result["ok"] is False
    assert result["receipts"] == []
    assert result["尚余用料"] == 6
    assert store.find("pothole", 3)["已派袋数"] == 0
    plan = store.find("repair", 4)
    assert plan["实领用量"] == 0
    assert "POTH-0003" in plan["未派出坑槽"]


def test_plan_cannot_register_without_receipt(isolated_store):
    store, _, repair = isolated_store
    service = repair.RepairService()
    entry, message = service.run_action(4, "登记派工回执")
    assert entry is None
    assert "有效派工回执" in message


def test_plan_receipt_writeback(isolated_store):
    store, dispatch, repair = isolated_store
    result = dispatch.dispatch_batch(dict(SCENARIO))
    plan = result["entry"]
    assert plan["方案编号"] == "REPA-0004"
    assert "POTH-0001 2袋" in plan["派工清单"]
    assert plan["实领用量"] == 2
    assert plan["尚余用料"] == 4
    assert "POTH-0003" in plan["未派出坑槽"]

    service = repair.RepairService()
    entry, message = service.run_action(4, "登记派工回执")
    assert entry is not None
    assert entry["派工清单"] == plan["派工清单"]


def test_replay_original_batch_does_not_recharge(isolated_store):
    store, dispatch, _ = isolated_store
    first = dispatch.dispatch_batch(dict(SCENARIO))
    second = dispatch.dispatch_batch(dict(SCENARIO))

    assert second["replayed"] is True
    assert second["实领用量"] == first["实领用量"] == 2
    assert len(second["receipts"]) == 1
    assert store.find("pothole", 1)["已派袋数"] == 2
    assert len(store.rows("_dispatch")) == 1


def test_outstanding_pothole_can_be_dispatched_separately(isolated_store):
    store, dispatch, _ = isolated_store
    dispatch.dispatch_batch(dict(SCENARIO))
    retry = dispatch.dispatch_batch({
        "班次": "甲班", "本车袋数": 6, "批次号": "B-FOLLOWUP",
        "方案编号": "REPA-0004", "坑槽": [{"坑槽编号": "P4", "袋数": 5}],
    })
    assert retry["ok"] is True
    assert [r["坑槽编号"] for r in retry["receipts"]] == ["POTH-0004"]
    assert retry["尚余用料"] == 1
    plan = store.find("repair", 4)
    assert "POTH-0001 2袋" in plan["派工清单"]
    assert "POTH-0004 5袋" in plan["派工清单"]
    assert plan["实领用量"] == 7


def test_other_crew_cannot_reclaim_p2(isolated_store):
    store, dispatch, _ = isolated_store
    other = dispatch.dispatch_batch({
        "班次": "乙班", "本车袋数": 6, "批次号": "B-OTHER-CREW",
        "方案编号": "REPA-0004", "坑槽": [{"坑槽编号": "P2", "袋数": 3}],
    })
    assert other["ok"] is False
    assert other["receipts"] == []
    assert other["尚余用料"] == 6
    assert store.find("pothole", 2)["已派袋数"] == 3


def test_same_round_single_active_receipt(isolated_store):
    store, dispatch, _ = isolated_store
    first = dispatch.dispatch_batch({
        "班次": "甲班", "本车袋数": 6, "批次号": "B-ROUND-1",
        "方案编号": "REPA-0004", "坑槽": [{"坑槽编号": "P1", "袋数": 2}],
    })
    second = dispatch.dispatch_batch({
        "班次": "乙班", "本车袋数": 6, "批次号": "B-ROUND-2",
        "方案编号": "REPA-0004", "坑槽": [{"坑槽编号": "P1", "袋数": 2}],
    })
    assert second["ok"] is False
    receipts = [
        detail for record in store.rows("_dispatch")
        for detail in record["回执"]
        if detail["坑槽编号"] == "POTH-0001" and detail["作业轮次"] == "2026-12-05 早班"
    ]
    assert len(receipts) == 1
