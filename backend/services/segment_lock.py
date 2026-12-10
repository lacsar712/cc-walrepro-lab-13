# -*- coding: utf-8 -*-
"""回退段锁 · WAL 段号单调闸（WAL段装载 / 检查点钉 / 库实例册附页三面共用）。

业务铁律（walrepro-13）：同一库实例内，WAL 段号必须严格递增。
新段号的数字序号不大于同实例上一段号时，该段被合上「回退段锁」：

1. WAL 段装载队列：亮回退灯、挂回退徽，逐段给出拒因；
2. 检查点钉卡片：读出段号回退拒因，回退段上的「已钉」写口被原子拒绝，
   两名钉点员并发争抢同一回退段号也不会双写检查点主行；
3. 库实例册附页：回退段不得标成「可钉齐套」，其上已钉检查点一律算
   回退影子检查点，不得当现行钉点。

三面的灯态与账实核对都从本模块的同一份段账得出，锁键为
``inst_code|seg_no``。并发安全由「每键线程锁 + SQLite BEGIN IMMEDIATE
写事务 + 事务内重判」三层保证。
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from db import connect, now_iso

LOCK_TABLE = "segment_regress_lock"

# 灯态（同一键同一时刻只允许一种现行灯）
LAMP_REGRESS = "回退灯"
LAMP_READY = "可钉灯"
LAMP_PINNED = "已钉灯"
LAMP_NEUTRAL = "中性灯"

# 徽记（回退徽与已钉徽禁并写）
BADGE_REGRESS = "回退"
BADGE_READY = "可钉"
BADGE_PINNED = "已钉"
BADGE_NEUTRAL = "未编号"

GATE_REGRESS = "回退"
GATE_INCREASE = "递增"
GATE_UNORDERED = "未编号"

PIN_STATUS = "已钉"

_DIGIT_RUN = re.compile(r"\d+")

# 每把段锁一把进程内线程锁，键为 inst_code|seg_no
_KEY_GUARD = threading.Lock()
_KEY_LOCKS: dict[str, threading.Lock] = {}


class SegmentRegressionError(ValueError):
    """段号回退，回退段锁拒绝钉检查点。``verdict`` 是三面共用的判定账。"""

    def __init__(self, message: str, verdict: dict[str, Any] | None = None):
        super().__init__(message)
        self.verdict = verdict or {}
        self.lock = self.verdict


def seg_seq(seg_no: Any) -> int | None:
    """从 TEXT 段号里取出可比较的数字序号。

    支持 ``"100"``、``"SEG-100"``、``"SEG-01"``、``"WAL-SEG-007"`` 等；
    取最后一段数字作为段序号。纯文本段号（如 ``SEG-TORN``）返回 None，
    表示不参与数字递增闸。
    """
    if seg_no is None:
        return None
    if isinstance(seg_no, bool):
        return int(seg_no)
    if isinstance(seg_no, (int, float)):
        return int(seg_no)
    text = str(seg_no).strip()
    if not text:
        return None
    try:
        return int(float(text))
    except (TypeError, ValueError):
        pass
    runs = _DIGIT_RUN.findall(text)
    if not runs:
        return None
    return int(runs[-1])


def lock_key(inst_code: str | None, seg_no: str | None) -> str:
    return str(inst_code or "").strip() + "|" + str(seg_no or "").strip()


def key_thread_lock(key: str) -> threading.Lock:
    with _KEY_GUARD:
        lock = _KEY_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _KEY_LOCKS[key] = lock
        return lock


def _find_segment(conn, seg_no: str, inst_code: str | None = None):
    seg = str(seg_no or "").strip()
    if not seg:
        return None
    if inst_code:
        return conn.execute(
            "SELECT * FROM wal_segment WHERE seg_no=? AND inst_code=? "
            "ORDER BY id DESC LIMIT 1",
            (seg, str(inst_code)),
        ).fetchone()
    return conn.execute(
        "SELECT * FROM wal_segment WHERE seg_no=? ORDER BY id DESC LIMIT 1",
        (seg,),
    ).fetchone()


def _pinned_by_seg(conn) -> dict[str, list[dict[str, Any]]]:
    rows = conn.execute(
        "SELECT * FROM wal_checkpoint WHERE status=? ORDER BY id ASC", (PIN_STATUS,)
    ).fetchall()
    by_seg: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_seg.setdefault(str(row["seg_no"]), []).append(dict(row))
    return by_seg


def _regress_reason(seg: str, seq: int, prev_seg: str | None, prev_seq: int) -> str:
    prev_text = str(prev_seg or "?")
    return (
        "段号回退：段 " + str(seg) + " 的序号 " + str(seq)
        + " 不大于同实例上一段 " + prev_text + " 的序号 " + str(prev_seq)
        + "，回退段锁已合上，检查点不得钉在该段；"
        "否则重放会从旧段尾再读一遍。请把段号改回严格递增后再钉。"
    )


def build_chain(conn, inst_code: str | None = None) -> dict[str, Any]:
    """按装载顺序（id ASC）重算段链，逐段给出三面共用的灯态与钉边账。"""
    if inst_code is not None:
        rows = conn.execute(
            "SELECT * FROM wal_segment WHERE inst_code=? ORDER BY id ASC", (str(inst_code),)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM wal_segment ORDER BY id ASC").fetchall()
    pinned = _pinned_by_seg(conn)

    items: list[dict[str, Any]] = []
    # 每个实例各自维护「上一个有数字序号的段」与历史高水位
    cursor: dict[str, tuple[int, str]] = {}
    high_water: dict[str, int] = {}

    for row in rows:
        raw = dict(row)
        inst = str(raw.get("inst_code") or "")
        seg = str(raw.get("seg_no") or "")
        seq = seg_seq(raw.get("seg_no"))
        prev = cursor.get(inst)
        prev_seg = prev[1] if prev else None
        prev_seq = prev[0] if prev else None
        hwm = high_water.get(inst)

        regressed = bool(seq is not None and prev_seq is not None and seq <= prev_seq)
        seg_pins = pinned.get(seg, [])

        if seq is not None:
            cursor[inst] = (seq, seg)
            high_water[inst] = max(hwm if hwm is not None else seq, seq)

        if regressed:
            gate = GATE_REGRESS
            lamp = LAMP_REGRESS
            badge = BADGE_REGRESS
            badge_kind = "regress"
            pinnable = False
            is_pinned = False
            current_pins: list[dict[str, Any]] = []
            shadow_pins = seg_pins
            reason = _regress_reason(seg, int(seq), prev_seg, int(prev_seq))
        elif seq is None:
            gate = GATE_UNORDERED
            lamp = LAMP_NEUTRAL
            badge = BADGE_NEUTRAL
            badge_kind = "neutral"
            pinnable = True
            current_pins = seg_pins
            shadow_pins = []
            is_pinned = bool(seg_pins)
            reason = (
                "段 " + seg + " 的段号不含数字序号，不参与递增闸；"
                "钉点仍登记，需人工核对段链顺序。"
            )
        else:
            gate = GATE_INCREASE
            if seg_pins:
                lamp = LAMP_PINNED
                badge = BADGE_PINNED
                badge_kind = "pinned"
            else:
                lamp = LAMP_READY
                badge = BADGE_READY
                badge_kind = "ready"
            pinnable = True
            is_pinned = bool(seg_pins)
            current_pins = seg_pins
            shadow_pins = []
            if prev_seg is None:
                reason = "段 " + seg + "（序号 " + str(seq) + "）是该实例首段，回退段锁放行，可钉检查点。"
            else:
                reason = (
                    "段 " + seg + " 的序号 " + str(seq) + " 严格大于上一段 "
                    + str(prev_seg) + "（序号 " + str(prev_seq) + "），回退段锁放行，可钉检查点。"
                )

        item: dict[str, Any] = dict(raw)
        item.update(
            {
                "seq": seq,
                "prev_seg_no": prev_seg,
                "prev_seq": prev_seq,
                "high_water_seq": high_water.get(inst),
                "regressed": regressed,
                "gate": gate,
                "pinnable": pinnable,
                "pinned": is_pinned,
                "lamp": lamp,
                "badge": badge,
                "badge_kind": badge_kind,
                "reason": reason,
                "current_pins": current_pins,
                "shadow_pins": shadow_pins,
                "lock_key": lock_key(inst, seg),
            }
        )
        items.append(item)

    head = items[-1] if items else None
    return {
        "items": items,
        "head": head,
        "total": len(items),
        "regressed_count": sum(1 for it in items if it["regressed"]),
        "pinnable_count": sum(1 for it in items if it["pinnable"] and not it["pinned"]),
        "pinned_count": sum(1 for it in items if it["pinned"]),
    }


def _upsert_lock(conn, verdict: dict[str, Any], state: str) -> None:
    ts = now_iso()
    key = verdict.get("lock_key") or lock_key(verdict.get("inst_code"), verdict.get("seg_no"))
    current = verdict.get("current_pins") or []
    current_ckpt = current[0].get("ckpt_no") if current else None
    conn.execute(
        "INSERT INTO " + LOCK_TABLE
        + "(lock_key, inst_code, seg_no, seq_no, prev_seg_no, prev_seq, state, verdict, "
        "reason, current_ckpt_no, actor, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(lock_key) DO UPDATE SET "
        "inst_code=excluded.inst_code, seg_no=excluded.seg_no, seq_no=excluded.seq_no, "
        "prev_seg_no=excluded.prev_seg_no, prev_seq=excluded.prev_seq, state=excluded.state, "
        "verdict=excluded.verdict, reason=excluded.reason, current_ckpt_no=excluded.current_ckpt_no, "
        "updated_at=excluded.updated_at",
        (
            key,
            str(verdict.get("inst_code") or ""),
            str(verdict.get("seg_no") or ""),
            verdict.get("seq"),
            verdict.get("prev_seg_no"),
            verdict.get("prev_seq"),
            state,
            "regressed" if state == GATE_REGRESS else ("unordered" if state == GATE_UNORDERED else "ok"),
            verdict.get("reason"),
            current_ckpt,
            "segment-lock",
            ts,
            ts,
        ),
    )


def evaluate_pin(seg_no: str, inst_code: str | None = None, conn=None) -> dict[str, Any]:
    """读取某个段号当前的回退段锁判定（检查点钉卡片直接读它）。"""
    own_conn = conn is None
    conn = conn or connect()
    try:
        seg = str(seg_no or "").strip()
        target = _find_segment(conn, seg, inst_code)
        if target is None:
            verdict = {
                "seg_no": seg,
                "inst_code": str(inst_code or ""),
                "seq": seg_seq(seg),
                "prev_seg_no": None,
                "prev_seq": None,
                "regressed": True,
                "gate": GATE_REGRESS,
                "pinnable": False,
                "pinned": False,
                "lamp": LAMP_REGRESS,
                "badge": BADGE_REGRESS,
                "badge_kind": "regress",
                "current_pins": [],
                "shadow_pins": [],
                "lock_key": lock_key(inst_code, seg),
                "reason": (
                    "段号 " + seg + " 不在 WAL 段装载队列中，回退段锁拒绝钉检查点；"
                    "请先装载该段，并保证段号相对上一段严格递增。"
                ),
            }
            return verdict
        target_d = dict(target)
        inst = str(target_d.get("inst_code") or "")
        chain = build_chain(conn, inst)
        entry = next((it for it in chain["items"] if it["id"] == target_d["id"]), None)
        if entry is None:  # 理论不可达
            return {"seg_no": seg, "regressed": True, "pinnable": False,
                    "lamp": LAMP_REGRESS, "reason": "段链重算失败，回退段锁保守拒绝。"}
        return entry
    finally:
        if own_conn:
            conn.close()


def reconcile(inst_code: str | None = None) -> dict[str, Any]:
    """段主行 / 检查点边 / 实例附页三边账实核对。"""
    with connect() as conn:
        chain = build_chain(conn, inst_code)
        items = chain["items"]
        # 孤儿钉边：检查点引用了队列里不存在的段
        orphan_rows = conn.execute(
            "SELECT c.* FROM wal_checkpoint c LEFT JOIN wal_segment s ON c.seg_no = s.seg_no "
            "WHERE c.status=? AND s.id IS NULL ORDER BY c.id ASC",
            (PIN_STATUS,),
        ).fetchall()
    regressed = [
        {
            "id": it["id"], "seg_no": it["seg_no"], "inst_code": it["inst_code"],
            "seq": it["seq"], "prev_seg_no": it["prev_seg_no"], "prev_seq": it["prev_seq"],
            "reason": it["reason"],
        }
        for it in items if it["regressed"]
    ]
    illegal_pins: list[dict[str, Any]] = []
    shadow_checkpoints: list[dict[str, Any]] = []
    double_current: list[dict[str, Any]] = []
    current_counts: dict[str, list[str]] = {}
    for it in items:
        for pin in it.get("shadow_pins", []):
            illegal_pins.append(
                {
                    "ckpt_no": pin.get("ckpt_no"),
                    "seg_no": it["seg_no"],
                    "inst_code": it["inst_code"],
                    "reason": "检查点 " + str(pin.get("ckpt_no"))
                    + " 钉在回退段 " + it["seg_no"] + " 上，只能作回退影子检查点，不得当现行钉点。",
                }
            )
            shadow_checkpoints.append(
                {"ckpt_no": pin.get("ckpt_no"), "seg_no": it["seg_no"], "status": pin.get("status")}
            )
        for pin in it.get("current_pins", []):
            current_counts.setdefault(str(it["seg_no"]), []).append(str(pin.get("ckpt_no")))
    for seg, ckpt_nos in current_counts.items():
        if len(ckpt_nos) > 1:
            double_current.append({"seg_no": seg, "ckpt_nos": ckpt_nos})
    orphans = [dict(r) for r in orphan_rows]
    ok = not illegal_pins and not orphans
    return {
        "ok": ok,
        "regressed_segments": regressed,
        "illegal_pins": illegal_pins,
        "shadow_checkpoints": shadow_checkpoints,
        "double_current_pins": double_current,
        "orphan_pins": [
            {"ckpt_no": r.get("ckpt_no"), "seg_no": r.get("seg_no"),
             "reason": "现行检查点 " + str(r.get("ckpt_no")) + " 引用的段 " + str(r.get("seg_no"))
             + " 不在段装载队列，检查点边没有段主行。"}
            for r in orphans
        ],
        "counts": {
            "segments": len(items),
            "regressed": len(regressed),
            "illegal_pins": len(illegal_pins),
            "shadow_checkpoints": len(shadow_checkpoints),
            "double_current": len(double_current),
            "orphan_pins": len(orphans),
        },
        "summary_zh": (
            "账实相符：段主行、检查点现行边、实例附页三方一致，无回退影子现行钉点。"
            if ok
            else "账实不符：发现 " + str(len(regressed)) + " 个回退段、"
            + str(len(illegal_pins)) + " 个回退段上的已钉检查点（影子）、"
            + str(len(orphans)) + " 条无段主行的钉边。"
        ),
    }


def board(inst_code: str | None = None) -> dict[str, Any]:
    """WAL段装载队列面的回退段锁看板（段装载页与联读共用）。"""
    with connect() as conn:
        chain = build_chain(conn, inst_code)
        for item in chain["items"]:
            state = GATE_REGRESS if item["regressed"] else item["gate"]
            _upsert_lock(conn, item, state)
    recon = reconcile(inst_code)
    head = chain["head"]
    return {
        "title": "回退段锁 · WAL段装载队列",
        "module": "services.segment_lock",
        "lock_table": LOCK_TABLE,
        "rule": "同一库实例内段号严格递增；新段号数字序号不大于上一段即合上回退段锁，三面同挂这把锁。",
        "inst_code": str(inst_code) if inst_code else "ALL",
        "total": chain["total"],
        "regressed_count": chain["regressed_count"],
        "pinnable_count": chain["pinnable_count"],
        "pinned_count": chain["pinned_count"],
        "current_head": (
            {
                "id": head["id"],
                "seg_no": head["seg_no"],
                "inst_code": head["inst_code"],
                "seq": head["seq"],
                "lamp": head["lamp"],
                "badge": head["badge"],
                "regressed": head["regressed"],
            }
            if head else None
        ),
        "items": chain["items"],
        "reconcile": recon,
    }


def triage_items() -> list[dict[str, str]]:
    """供全台阻断队列联读：把回退段与影子钉点翻译成 triage 条目。"""
    out: list[dict[str, str]] = []
    data = board()
    for item in data["items"]:
        if item["regressed"]:
            out.append(
                {
                    "kind": "回退段锁",
                    "ref": "WAL段装载/" + str(item["seg_no"]),
                    "text": item["reason"],
                }
            )
    for bad in data["reconcile"]["illegal_pins"]:
        out.append(
            {
                "kind": "回退影子钉点",
                "ref": "检查点钉/" + str(bad["ckpt_no"]),
                "text": bad["reason"],
            }
        )
    for orphan in data["reconcile"]["orphan_pins"]:
        out.append({"kind": "钉边无段主行", "ref": "检查点钉/" + str(orphan["ckpt_no"]),
                    "text": orphan["reason"]})
    return out


@contextmanager
def pinned_segment(seg_no: str, inst_code: str | None = None) -> Iterator[tuple[Any, dict[str, Any]]]:
    """钉检查点专用的回退段锁临界区。

    进入时按锁键取进程内线程锁，再开 ``BEGIN IMMEDIATE`` SQLite 写事务并
    在事务内重判段链：回退则落锁记录、提交后抛 ``SegmentRegressionError``，
    调用方不会执行任何检查点写入；放行则把连接与判定交给调用方，由调用方
    在同一事务内插入检查点主行，退出时统一提交。两名钉点员争抢同一回退段号
    时，线程锁与 SQLite 写锁双重串行，检查点主行不可能双写。
    """
    seg = str(seg_no or "").strip()
    if not seg:
        verdict = {
            "seg_no": "", "inst_code": str(inst_code or ""), "regressed": True,
            "pinnable": False, "lamp": LAMP_REGRESS, "badge": BADGE_REGRESS,
            "reason": "段号为空，回退段锁拒绝钉检查点。",
            "lock_key": lock_key(inst_code, ""),
        }
        raise SegmentRegressionError(verdict["reason"], verdict)

    with connect() as pre:
        target = _find_segment(pre, seg, inst_code)
    if target is None:
        verdict = {
            "seg_no": seg,
            "inst_code": str(inst_code or ""),
            "seq": seg_seq(seg),
            "regressed": True,
            "gate": GATE_REGRESS,
            "pinnable": False,
            "pinned": False,
            "lamp": LAMP_REGRESS,
            "badge": BADGE_REGRESS,
            "badge_kind": "regress",
            "current_pins": [],
            "shadow_pins": [],
            "lock_key": lock_key(inst_code, seg),
            "reason": (
                "段号 " + seg + " 不在 WAL 段装载队列中，回退段锁拒绝钉检查点；"
                "请先装载该段，并保证段号相对上一段严格递增。"
            ),
        }
        raise SegmentRegressionError(verdict["reason"], verdict)

    inst = str(dict(target).get("inst_code") or inst_code or "")
    key = lock_key(inst, seg)
    thread_lock = key_thread_lock(key)
    thread_lock.acquire()
    conn = connect()
    conn.isolation_level = None  # 显式事务，便于 BEGIN IMMEDIATE 原子闸
    try:
        conn.execute("BEGIN IMMEDIATE")
        verdict = evaluate_pin(seg, inst, conn=conn)
        if verdict.get("regressed"):
            _upsert_lock(conn, verdict, GATE_REGRESS)
            conn.execute("COMMIT")  # 把回退锁账落盘，再拒绝
            raise SegmentRegressionError(str(verdict.get("reason") or "段号回退，回退段锁拒绝钉检查点"), verdict)
        _upsert_lock(conn, verdict, GATE_INCREASE if verdict.get("gate") == GATE_INCREASE else GATE_UNORDERED)
        yield conn, verdict
        conn.execute("COMMIT")
    except SegmentRegressionError:
        raise
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass
        thread_lock.release()


def assert_can_pin(seg_no: str, inst_code: str | None = None) -> dict[str, Any]:
    """非临界区的只读钉点校验：回退即抛 ``SegmentRegressionError``。"""
    verdict = evaluate_pin(seg_no, inst_code)
    if verdict.get("regressed"):
        raise SegmentRegressionError(str(verdict.get("reason") or "段号回退，禁止钉检查点"), verdict)
    return verdict


def check_segment_chain(inst_code: str | None = None) -> dict[str, Any]:
    """段链递增核对（``build_chain`` 的对外别名，返回带灯态的链账）。"""
    with connect() as conn:
        return build_chain(conn, inst_code)


# 对外命名别名，便于三面与值班脚本按直觉调用
segment_board = board
segment_appendix_board = board
guard_pin = assert_can_pin
