# -*- coding: utf-8 -*-
"""预写重放台 · 检查点钉。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import validate_status
from services.segment_lock import PIN_STATUS, evaluate_pin, pinned_segment

TABLE = "wal_checkpoint"
TITLE = "检查点钉"
FIELDS = ['ckpt_no', 'seg_no', 'redo_lsn', 'fuzzy_flag']
NUMERIC = ['redo_lsn']


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM " + TABLE + " ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["brief"] = brief_line(item)
        out.append(item)
    return out


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute("SELECT * FROM " + TABLE + " WHERE id=?", (item_id,)).fetchone()
    if not row:
        return None
    item = dict(row)
    item["brief"] = brief_line(item)
    return item


def brief_line(row: dict[str, Any]) -> str:
    data = {k: row.get(k, "") for k in ['ckpt_no', 'seg_no', 'redo_lsn', 'fuzzy_flag', 'status']}
    return "检查点{ckpt_no} 段{seg_no} 重做{redo_lsn} {fuzzy_flag} 状态{status}".format(**data)


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", "草稿")
    data.setdefault("note", "")
    for key in FIELDS:
        if data.get(key) in (None, ""):
            raise ValueError(key + "不能为空")
    for key in NUMERIC:
        try:
            data[key] = float(data[key])
        except (TypeError, ValueError) as exc:
            raise ValueError(key + "必须是数字") from exc
    validate_status(TABLE, str(data.get("status") or ""))
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or "system"
    cols = FIELDS + ["status", "note", "actor", "created_at", "updated_at"]
    if str(data.get("status") or "").strip() == PIN_STATUS:
        return _create_pinned(data, actor)
    values = [data.get(col) for col in cols]
    placeholders = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO " + TABLE + " (" + ", ".join(cols) + ") VALUES (" + placeholders + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit(TABLE, item_id, "create", TITLE + "写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    validate_status(TABLE, status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    if str(status).strip() == PIN_STATUS:
        return _pin_status_update(item_id, old, status, actor)
    with connect() as conn:
        conn.execute(
            "UPDATE " + TABLE + " SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit(TABLE, item_id, "status", str(old.get("status")) + " -> " + status, actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by_status: dict[str, int] = {}
    for row in rows:
        key = str(row.get("status") or "未知")
        by_status[key] = by_status.get(key, 0) + 1
    return {
        "title": TITLE,
        "total": len(rows),
        "by_status": by_status,
        "briefs": [row.get("brief") for row in rows[:5]],
    }


def page_bundle() -> dict[str, Any]:
    return {
        "service": "checkpoints_svc",
        "title": TITLE,
        "table": TABLE,
        "summary": summarize(),
        "note": TITLE + "写口接在预写重放主链上，联读走 wal_gate。",
        "key_field": "ckpt_no",
    }

def ckpt_check_01() -> str:
    """值班核对 1：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(1 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对1|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_02() -> str:
    """值班核对 2：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(2 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对2|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_03() -> str:
    """值班核对 3：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(3 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对3|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_04() -> str:
    """值班核对 4：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(4 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对4|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_05() -> str:
    """值班核对 5：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(5 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对5|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_06() -> str:
    """值班核对 6：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(6 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对6|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_07() -> str:
    """值班核对 7：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(7 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对7|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_08() -> str:
    """值班核对 8：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(8 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对8|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_09() -> str:
    """值班核对 9：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(9 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对9|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_10() -> str:
    """值班核对 10：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(10 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对10|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_11() -> str:
    """值班核对 11：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(11 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对11|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_12() -> str:
    """值班核对 12：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(12 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对12|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_13() -> str:
    """值班核对 13：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(13 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对13|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_14() -> str:
    """值班核对 14：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(14 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对14|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_15() -> str:
    """值班核对 15：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(15 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对15|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_16() -> str:
    """值班核对 16：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(16 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对16|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_17() -> str:
    """值班核对 17：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(17 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对17|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_18() -> str:
    """值班核对 18：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(18 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对18|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_19() -> str:
    """值班核对 19：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(19 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对19|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_20() -> str:
    """值班核对 20：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(20 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对20|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_21() -> str:
    """值班核对 21：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(21 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对21|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_22() -> str:
    """值班核对 22：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(22 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对22|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_23() -> str:
    """值班核对 23：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(23 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对23|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_24() -> str:
    """值班核对 24：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(24 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对24|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_check_25() -> str:
    """值班核对 25：检查点钉与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(25 - 1) % len(keys)] if keys else "无"
    return "检查点钉|核对25|total=" + str(s.get("total")) + "|focus=" + str(focus)

def ckpt_bundle() -> list[str]:
    return [fn() for fn in [ckpt_check_01, ckpt_check_02, ckpt_check_03, ckpt_check_04, ckpt_check_05, ckpt_check_06, ckpt_check_07, ckpt_check_08, ckpt_check_09, ckpt_check_10, ckpt_check_11, ckpt_check_12, ckpt_check_13, ckpt_check_14, ckpt_check_15, ckpt_check_16, ckpt_check_17, ckpt_check_18, ckpt_check_19, ckpt_check_20, ckpt_check_21, ckpt_check_22, ckpt_check_23, ckpt_check_24, ckpt_check_25]]


# ===== walrepro-13 回退段锁：检查点钉面（卡片拒因 / 原子钉点 / 并发防双写） =====

def _create_pinned(data: dict[str, Any], actor: str) -> dict[str, Any]:
    """在回退段锁临界区内插入检查点主行。

    段号回退时 ``pinned_segment`` 会先抛 ``SegmentRegressionError``，
    本函数的 INSERT 不会执行；并发争抢同一回退段号时由键锁与
    ``BEGIN IMMEDIATE`` 串行化，主行不会双写。
    """
    cols = FIELDS + ["status", "note", "actor", "created_at", "updated_at"]
    values = [data.get(col) for col in cols]
    placeholders = ", ".join("?" for _ in cols)
    with pinned_segment(str(data.get("seg_no") or ""), data.get("inst_code") or None) as (conn, verdict):
        cur = conn.execute(
            "INSERT INTO " + TABLE + " (" + ", ".join(cols) + ") VALUES (" + placeholders + ")",
            values,
        )
        item_id = int(cur.lastrowid)
    audit(TABLE, item_id, "create", TITLE + "写入·回退段锁校验通过", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    item["segment_lock"] = verdict
    return item


def _pin_status_update(item_id: int, old: dict[str, Any], status: str, actor: str) -> dict[str, Any]:
    """把已有检查点改判为「已钉」时同样必须过回退段锁。"""
    with pinned_segment(str(old.get("seg_no") or "")) as (conn, verdict):
        conn.execute(
            "UPDATE " + TABLE + " SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
    audit(
        TABLE, item_id, "status",
        str(old.get("status")) + " -> " + status + "·回退段锁校验通过", actor,
    )
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    item["segment_lock"] = verdict
    return item


def pin_card(seg_no: str, inst_code: str | None = None) -> dict[str, Any]:
    """检查点钉卡片读模型：段号灯态、回退拒因、该段已有钉边。"""
    verdict = evaluate_pin(seg_no, inst_code)
    seg_text = str(seg_no or "").strip()
    edges = [it for it in list_items(50) if str(it.get("seg_no")) == seg_text]
    return {
        "title": "检查点钉卡片 · 回退段锁",
        "service": "checkpoints_svc",
        "seg_no": seg_text,
        "target": verdict,
        "edges": edges,
        "rule": "段号不递增时回退段锁拒绝钉检查点；拒因与三面灯态统一读自 services.segment_lock。",
    }


def pin_checkpoint(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    """钉点写口：强制「已钉」态，复用 create_item 的字段校验与回退段锁原子闸。"""
    data = dict(payload or {})
    data["status"] = PIN_STATUS
    item = create_item(data, actor)
    verdict = evaluate_pin(str(item.get("seg_no") or ""))
    return {"item": item, "lock": verdict}

