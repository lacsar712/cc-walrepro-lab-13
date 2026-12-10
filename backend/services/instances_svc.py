# -*- coding: utf-8 -*-
"""预写重放台 · 库实例册。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services.policy import validate_status

TABLE = "db_instance"
TITLE = "库实例册"
FIELDS = ['inst_code', 'engine_name', 'page_bytes', 'wal_dir']
NUMERIC = ['page_bytes']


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
    data = {k: row.get(k, "") for k in ['inst_code', 'engine_name', 'page_bytes', 'wal_dir', 'status']}
    return "实例{inst_code} 引擎{engine_name} 页宽{page_bytes} 状态{status}".format(**data)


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
        "service": "instances_svc",
        "title": TITLE,
        "table": TABLE,
        "summary": summarize(),
        "note": TITLE + "写口接在预写重放主链上，联读走 wal_gate。",
        "key_field": "inst_code",
    }

def inst_check_01() -> str:
    """值班核对 1：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(1 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对1|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_02() -> str:
    """值班核对 2：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(2 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对2|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_03() -> str:
    """值班核对 3：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(3 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对3|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_04() -> str:
    """值班核对 4：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(4 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对4|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_05() -> str:
    """值班核对 5：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(5 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对5|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_06() -> str:
    """值班核对 6：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(6 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对6|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_07() -> str:
    """值班核对 7：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(7 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对7|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_08() -> str:
    """值班核对 8：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(8 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对8|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_09() -> str:
    """值班核对 9：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(9 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对9|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_10() -> str:
    """值班核对 10：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(10 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对10|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_11() -> str:
    """值班核对 11：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(11 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对11|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_12() -> str:
    """值班核对 12：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(12 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对12|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_13() -> str:
    """值班核对 13：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(13 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对13|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_14() -> str:
    """值班核对 14：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(14 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对14|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_15() -> str:
    """值班核对 15：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(15 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对15|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_16() -> str:
    """值班核对 16：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(16 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对16|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_17() -> str:
    """值班核对 17：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(17 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对17|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_18() -> str:
    """值班核对 18：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(18 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对18|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_19() -> str:
    """值班核对 19：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(19 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对19|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_20() -> str:
    """值班核对 20：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(20 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对20|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_21() -> str:
    """值班核对 21：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(21 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对21|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_22() -> str:
    """值班核对 22：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(22 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对22|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_23() -> str:
    """值班核对 23：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(23 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对23|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_24() -> str:
    """值班核对 24：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(24 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对24|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_check_25() -> str:
    """值班核对 25：库实例册与预写重放链对照。"""
    s = summarize()
    keys = sorted((s.get("by_status") or {}).keys())
    focus = keys[(25 - 1) % len(keys)] if keys else "无"
    return "库实例册|核对25|total=" + str(s.get("total")) + "|focus=" + str(focus)

def inst_bundle() -> list[str]:
    return [fn() for fn in [inst_check_01, inst_check_02, inst_check_03, inst_check_04, inst_check_05, inst_check_06, inst_check_07, inst_check_08, inst_check_09, inst_check_10, inst_check_11, inst_check_12, inst_check_13, inst_check_14, inst_check_15, inst_check_16, inst_check_17, inst_check_18, inst_check_19, inst_check_20, inst_check_21, inst_check_22, inst_check_23, inst_check_24, inst_check_25]]


# ===== walrepro-13 库实例册附页 · 段钉账（与段装载队列、检查点钉同挂回退段锁） =====

def appendix(inst_code: str | None = None) -> dict[str, Any]:
    """库实例册附页：按实例汇总段链灯态与检查点钉边账。

    回退段在附页上只能亮回退灯、挂回退徽，``pinnable=False``，
    其上的已钉检查点只计入 ``shadow_pins``（回退影子），绝不写成已钉齐套。
    判定全部来自 ``services.segment_lock.board``，与另外两面同源。
    """
    from services import segment_lock

    board_data = segment_lock.board(inst_code)
    instances = list_items(500)
    inst_map = {str(row.get("inst_code")): row for row in instances}

    seg_items = board_data.get("items") or []
    codes: list[str] = []
    for item in seg_items:
        code = str(item.get("inst_code") or "")
        if code not in codes:
            codes.append(code)
    # 册上已登记但还没有段的实例也要出现在附页里
    for inst in instances:
        code = str(inst.get("inst_code") or "")
        if code and code not in codes and (not inst_code or code == str(inst_code)):
            codes.append(code)

    groups: list[dict[str, Any]] = []
    for code in codes:
        if inst_code and code != str(inst_code):
            continue
        segs = [it for it in seg_items if str(it.get("inst_code") or "") == code]
        inst_row = inst_map.get(code)
        regressed = [s for s in segs if s.get("regressed")]
        pinned = [s for s in segs if s.get("pinned")]
        shadow_count = sum(len(s.get("shadow_pins") or []) for s in segs)
        if regressed:
            lamp, badge, badge_kind = "回退灯", "回退", "regress"
        elif pinned:
            lamp, badge, badge_kind = "已钉灯", "已钉", "pinned"
        elif segs:
            lamp, badge, badge_kind = "可钉灯", "可钉", "ready"
        else:
            lamp, badge, badge_kind = "中性灯", "无段", "neutral"
        groups.append(
            {
                "inst_code": code,
                "registered": inst_row is not None,
                "engine_name": (inst_row or {}).get("engine_name"),
                "inst_status": (inst_row or {}).get("status"),
                "segment_count": len(segs),
                "regressed_count": len(regressed),
                "current_pin_count": len(pinned),
                "shadow_pin_count": shadow_count,
                "chain_ok": not regressed,
                "pin_ready": not regressed and bool(segs),
                "lamp": lamp,
                "badge": badge,
                "badge_kind": badge_kind,
                "reason": (
                    "该实例段链存在回退段，附页拒绝把回退段标成可钉齐套。"
                    if regressed
                    else ("该实例尚无 WAL 段。" if not segs else "段号递增，附页灯态与检查点钉卡一致。")
                ),
                "segments": segs,
            }
        )

    return {
        "title": "库实例册附页 · 段钉账",
        "service": "instances_svc",
        "shared_lock": "services.segment_lock",
        "lamp_rule": (
            "同一键只留一种现行灯：段号仍回退时，检查点卡片与实例附页同拒回退段；"
            "段号改回严格递增后两面才亮可钉；回退徽与已钉徽禁并写。"
        ),
        "items": groups,
        "segments": seg_items,
        "summary": {
            "instance_count": len(groups),
            "segment_total": board_data.get("total", len(seg_items)),
            "regressed_count": board_data.get("regressed_count", 0),
            "pinned_count": board_data.get("pinned_count", 0),
        },
        "reconcile": board_data.get("reconcile"),
    }


# 语义别名：附页读模型也允许 inst_appendix 之名调用
inst_appendix = appendix

