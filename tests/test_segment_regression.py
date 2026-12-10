# -*- coding: utf-8 -*-
"""walrepro-13 回退段锁验收测。

覆盖任务点名的三类失败现象与在线切流要求：
- 失败测甲：段号往回跳，检查点却已钉上（修复后必须被拒、无现行钉行）；
- 失败测乙：库实例册附页把回退段号误标成可钉齐套（修复后必须同拒）；
- 争用失败测：两名钉点员抢钉同一回退段号（主行不得双写，两行都拒）；
- 在线切流换段：合法递增序列闸口零失败，回跳被拦、改回递增后两面恢复可钉；
- 影子钉点 / 三边账实 / 三面同源 / HTTP 400 拒因 / 状态改判同样过闸。
"""
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    data_dir = tmp_path / "waldata"
    data_dir.mkdir()
    monkeypatch.setenv("WALREPRO_DATA", str(data_dir))
    from db import ensure_db
    ensure_db()
    from services import segments_svc, checkpoints_svc, instances_svc, segment_lock
    return {
        "dir": data_dir,
        "segments": segments_svc,
        "checkpoints": checkpoints_svc,
        "instances": instances_svc,
        "lock": segment_lock,
    }


def add_segment(desk, seg_no, inst="REG-01", start_lsn=1000):
    return desk["segments"].create_item(
        {
            "seg_no": seg_no,
            "inst_code": inst,
            "start_lsn": start_lsn,
            "byte_len": 64,
            "fixture_path": "fixtures/consistent.bin",
            "status": "已装载",
            "note": "walrepro-13",
        },
        "tester",
    )


def pin(desk, ckpt_no, seg_no, actor="pinner", status="已钉", redo=1001):
    return desk["checkpoints"].create_item(
        {
            "ckpt_no": ckpt_no,
            "seg_no": seg_no,
            "redo_lsn": redo,
            "fuzzy_flag": "锐利",
            "status": status,
            "note": "walrepro-13",
        },
        actor,
    )


def pinned_rows(desk, seg_no):
    from db import connect
    with connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM wal_checkpoint WHERE seg_no=? AND status='已钉' ORDER BY id",
                (seg_no,),
            ).fetchall()
        ]


# ---------------------------------------------------------------- 失败测甲

def test_failure_a_regressed_segment_cannot_be_pinned(desk):
    add_segment(desk, "SEG-100", start_lsn=1000)
    add_segment(desk, "SEG-099", start_lsn=990)  # 新段号比上一号小

    board = desk["lock"].board("REG-01")
    reg = [it for it in board["items"] if it["seg_no"] == "SEG-099"][0]
    assert reg["regressed"] is True
    assert reg["lamp"] == "回退灯"
    assert reg["badge"] == "回退"
    assert "段号回退" in reg["reason"] and "SEG-100" in reg["reason"]

    # 钉卡片必须能读出拒因
    card = desk["checkpoints"].pin_card("SEG-099")
    assert card["target"]["regressed"] is True
    assert "段号回退" in card["target"]["reason"]

    # 核心断言：回退段上钉检查点必须抛错，且不得新增已钉主行
    with pytest.raises(desk["lock"].SegmentRegressionError) as exc:
        pin(desk, "CKPT-A", "SEG-099")
    assert "段号回退" in str(exc.value)
    assert exc.value.verdict["regressed"] is True
    assert pinned_rows(desk, "SEG-099") == []

    # 普通草稿行可以留作影子，但不能以已钉现行点落账
    draft = pin(desk, "CKPT-DRAFT", "SEG-099", status="草稿")
    assert draft["status"] == "草稿"
    assert pinned_rows(desk, "SEG-099") == []


# ---------------------------------------------------------------- 失败测乙

def test_failure_b_appendix_does_not_mark_regressed_pinnable(desk):
    add_segment(desk, "SEG-100")
    add_segment(desk, "SEG-099")

    appendix = desk["instances"].appendix("REG-01")
    seg_by_no = {s["seg_no"]: s for s in appendix["segments"]}

    bad = seg_by_no["SEG-099"]
    assert bad["regressed"] is True
    assert bad["pinnable"] is False          # 不得误标可钉
    assert bad["pinned"] is False
    assert bad["lamp"] == "回退灯"
    assert bad["badge"] == "回退"
    assert bad["current_pins"] == []
    # 回退徽与已钉徽禁并写：同一键只有一种徽记
    assert bad["badge"] != "已钉"

    good = seg_by_no["SEG-100"]
    assert good["regressed"] is False
    assert good["pinnable"] is True
    assert good["badge"] == "可钉"

    group = appendix["items"][0]
    assert group["inst_code"] == "REG-01"
    assert group["pin_ready"] is False
    assert group["chain_ok"] is False
    assert group["badge"] == "回退"

    # 附页整体灯态规则文案在场
    assert "回退徽与已钉徽禁并写" in appendix["lamp_rule"]


# ---------------------------------------------------------- 争用失败测

def test_contention_two_pinners_race_regressed_seg_no(desk):
    add_segment(desk, "SEG-100")
    add_segment(desk, "SEG-099")

    barrier = threading.Barrier(2)
    outcomes = []

    def pinner(index):
        barrier.wait()  # 让两名钉点员尽可能同时冲进同一把回退段锁
        try:
            pin(desk, f"CKPT-RACE-{index}", "SEG-099", actor=f"pinner-{index}")
            outcomes.append(("ok", index))
        except Exception as exc:  # noqa: BLE001 - 争用下两名都必须被拒
            outcomes.append((type(exc).__name__, index, str(exc)))

    threads = [threading.Thread(target=pinner, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert all(not t.is_alive() for t in threads)

    # 两名钉点员都拿到回退拒因，没有任何一个钉成
    assert len(outcomes) == 2
    assert all(o[0] == "SegmentRegressionError" for o in outcomes), outcomes
    assert all("段号回退" in o[2] for o in outcomes)
    # 检查点主行不得双写：回退段上零条已钉行、零条任何 CKPT-RACE 行
    assert pinned_rows(desk, "SEG-099") == []
    from db import connect
    with connect() as conn:
        race_count = conn.execute(
            "SELECT COUNT(*) AS c FROM wal_checkpoint WHERE ckpt_no LIKE 'CKPT-RACE-%'"
        ).fetchone()["c"]
        lock_state = conn.execute(
            "SELECT state FROM segment_regress_lock WHERE lock_key=?", ("REG-01|SEG-099",)
        ).fetchone()["state"]
    assert race_count == 0
    assert lock_state == "回退"


# --------------------------------------------- 在线切流换段：闸口零失败

def test_online_cutover_rotation_zero_gate_failures_and_recovery(desk):
    inst = "CUT-OVER"
    successes = []
    # 在线切流换段：20 个严格递增段，每段都钉一个现行检查点，闸口必须零失败
    for i in range(20):
        seg_no = f"SEG-{400 + i}"
        add_segment(desk, seg_no, inst=inst, start_lsn=4000 + i)
        item = pin(desk, f"CKPT-ROT-{i:02d}", seg_no, actor="cutover", redo=4100 + i)
        assert item["status"] == "已钉"
        successes.append(seg_no)

    board = desk["lock"].board(inst)
    assert board["regressed_count"] == 0
    assert all(it["badge"] == "已钉" for it in board["items"])

    # 切流中混入一个往回跳的段号 SEG-399：闸必须拦住钉点
    add_segment(desk, "SEG-399", inst=inst, start_lsn=3990)
    with pytest.raises(desk["lock"].SegmentRegressionError):
        pin(desk, "CKPT-DIP", "SEG-399", actor="cutover")
    assert pinned_rows(desk, "SEG-399") == []

    # 段号改回严格递增（SEG-420 高于上一段 SEG-399 与历史高水位 419）：
    # 两面恢复亮可钉，新段钉点成功
    add_segment(desk, "SEG-420", inst=inst, start_lsn=4200)
    recovered = pin(desk, "CKPT-RECOVER", "SEG-420", actor="cutover", redo=4201)
    assert recovered["status"] == "已钉"

    final = desk["lock"].board(inst)
    regressed_segs = [it["seg_no"] for it in final["items"] if it["regressed"]]
    assert regressed_segs == ["SEG-399"]  # 只有回跳那号被锁
    head = final["items"][-1]
    assert head["seg_no"] == "SEG-420" and head["regressed"] is False
    assert head["badge"] == "已钉"  # 钉成功后亮已钉灯

    appendix = desk["instances"].appendix(inst)
    by_no = {s["seg_no"]: s for s in appendix["segments"]}
    assert by_no["SEG-399"]["badge"] == "回退"
    assert by_no["SEG-420"]["badge"] == "已钉"
    assert by_no["SEG-420"]["pinned"] is True
    # 合法切流的 21 个钉点（20 轮换 + 1 恢复）全部落账，闸口零误杀
    assert len(pinned_rows(desk, "SEG-420")) == 1
    total_pins = sum(
        len(it["current_pins"]) for it in final["items"]
    )
    assert total_pins == 21


# ------------------------------------------------- 影子钉点与三边账实

def test_legacy_shadow_pin_is_not_current_and_reconcile_flags_it(desk):
    from db import connect, now_iso
    add_segment(desk, "SEG-100")
    add_segment(desk, "SEG-099")
    ts = now_iso()
    # 模拟修复前双写/历史遗留：回退段上已有一条「已钉」主行
    with connect() as conn:
        conn.execute(
            "INSERT INTO wal_checkpoint(ckpt_no,seg_no,redo_lsn,fuzzy_flag,status,note,actor,"
            "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ["CKPT-SHADOW", "SEG-099", 99.0, "锐利", "已钉", "legacy", "old-pinner", ts, ts],
        )
        conn.commit()

    recon = desk["lock"].reconcile("REG-01")
    assert recon["ok"] is False
    assert recon["counts"]["illegal_pins"] == 1
    assert recon["illegal_pins"][0]["ckpt_no"] == "CKPT-SHADOW"

    # 附页不得把影子当现行：SEG-099 仍是回退徽，pinned=False，影子单列
    appendix = desk["instances"].appendix("REG-01")
    row = [s for s in appendix["segments"] if s["seg_no"] == "SEG-099"][0]
    assert row["badge"] == "回退"
    assert row["pinned"] is False
    assert [p["ckpt_no"] for p in row["shadow_pins"]] == ["CKPT-SHADOW"]
    assert row["current_pins"] == []

    # 段主行 / 检查点边 / 实例边账实齐：正常段 SEG-100 无钉时可钉
    ok_row = [s for s in appendix["segments"] if s["seg_no"] == "SEG-100"][0]
    assert ok_row["badge"] == "可钉"


# ------------------------------------------------- 三面同源同一判定

def test_three_surfaces_share_one_lock_verdict(desk):
    add_segment(desk, "SEG-777")
    add_segment(desk, "SEG-776")

    board = desk["lock"].board()
    board_row = [it for it in board["items"] if it["seg_no"] == "SEG-776"][0]
    card = desk["checkpoints"].pin_card("SEG-776")["target"]
    appendix = desk["instances"].appendix()
    app_row = [s for s in appendix["segments"] if s["seg_no"] == "SEG-776"][0]

    assert board_row["regressed"] == card["regressed"] == app_row["regressed"] is True
    assert board_row["lamp"] == card["lamp"] == app_row["lamp"] == "回退灯"
    assert board_row["badge"] == card["badge"] == app_row["badge"] == "回退"
    assert board_row["lock_key"] == card["lock_key"] == app_row["lock_key"] == "REG-01|SEG-776"


# ------------------------------------------------- 状态改判也过闸

def test_status_transition_to_pinned_also_gated(desk):
    add_segment(desk, "SEG-100")
    add_segment(desk, "SEG-099")
    draft = pin(desk, "CKPT-D", "SEG-099", status="草稿")
    with pytest.raises(desk["lock"].SegmentRegressionError):
        desk["checkpoints"].update_status(draft["id"], "已钉", "pinner")
    from db import connect
    with connect() as conn:
        status = conn.execute(
            "SELECT status FROM wal_checkpoint WHERE id=?", (draft["id"],)
        ).fetchone()["status"]
    assert status == "草稿"


# ------------------------------------------------- HTTP 多目标验收

def test_http_surfaces_return_reject_reason_and_appendix(desk):
    from http_core import handle
    from auth import ensure_users, login

    ensure_users()
    token = login("admin", "admin123")
    assert token
    cookies = {"walrepro_session": token}

    def call(method, path, body=None):
        status, payload, _ctype, _sc, _dc, _redir = handle(
            method, path, body or {}, cookies, {}
        )
        return status, json.loads(payload.decode("utf-8"))

    # 经 HTTP 装载一对回退段
    for seg_no, lsn in (("HTTP-100", 1000), ("HTTP-099", 990)):
        status, data = call("POST", "/api/segments", {
            "seg_no": seg_no, "inst_code": "HTTP-ORD", "start_lsn": lsn,
            "byte_len": 64, "fixture_path": "x.bin", "status": "已装载",
        })
        assert status == 200, data

    # 失败测甲的 HTTP 面：通用写口返回 400 + 可读拒因 + 锁判定
    status, data = call("POST", "/api/checkpoints", {
        "ckpt_no": "CKPT-HTTP-A", "seg_no": "HTTP-099", "redo_lsn": 991,
        "fuzzy_flag": "锐利", "status": "已钉",
    })
    assert status == 400
    assert "段号回退" in data["error"]
    assert data["lock"]["regressed"] is True

    # 专用钉点口同样拒绝
    status, data = call("POST", "/api/checkpoints/pin", {
        "ckpt_no": "CKPT-HTTP-P", "seg_no": "HTTP-099", "redo_lsn": 991,
        "fuzzy_flag": "锐利",
    })
    assert status == 400 and "段号回退" in data["reason"]

    # 钉卡片读模型
    status, data = call("GET", "/api/checkpoints/pin-card?seg_no=HTTP-099")
    assert status == 200
    assert data["target"]["regressed"] is True
    assert "段号回退" in data["target"]["reason"]

    # 失败测乙的 HTTP 面：附页不得虚报可钉齐套
    status, data = call("GET", "/api/instances/appendix?inst_code=HTTP-ORD")
    assert status == 200
    row = [s for s in data["segments"] if s["seg_no"] == "HTTP-099"][0]
    assert row["pinnable"] is False and row["badge"] == "回退"
    assert data["reconcile"]["counts"]["illegal_pins"] == 0

    # 锁看板与对账口
    status, board = call("GET", "/api/segment-lock/board?inst_code=HTTP-ORD")
    assert status == 200 and board["regressed_count"] == 1
    status, recon = call("GET", "/api/segment-lock/reconcile")
    assert status == 200 and "summary_zh" in recon

    # 只读账号不可写钉点
    obs_token = login("observer", "admin123")
    obs_cookies = {"walrepro_session": obs_token}
    status, payload, *_ = handle(
        "POST", "/api/checkpoints/pin",
        {"ckpt_no": "X", "seg_no": "HTTP-100", "redo_lsn": 1, "fuzzy_flag": "锐利"},
        obs_cookies, {},
    )
    assert status == 403
