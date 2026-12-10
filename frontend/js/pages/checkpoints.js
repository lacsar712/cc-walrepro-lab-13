/* 预写重放台 · 检查点钉 */
(function () {
  const api = "/api/checkpoints";
  const title = "检查点钉";

  async function refreshLedger() {
    const box = document.getElementById("ckpt-ledger-box");
    if (!box) return;
    try {
      const board = await WR.get("/api/segment-lock/board");
      WR.renderCkptLedger(box, board);
    } catch (ex) {
      box.innerHTML = '<p class="muted">钉点账读取失败：' + WR.esc(ex.message || String(ex)) + "</p>";
    }
  }

  async function refresh() {
    const rows = await WR.get(api);
    WR.renderTable(document.getElementById("data-table"), rows.items || [], ['id', 'status', 'ckpt_no', 'seg_no', 'brief']);
    const sum = await WR.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await refreshLedger();
  }

  async function readCardState() {
    const segInput = document.getElementById("pin-card-seg");
    const stateBox = document.getElementById("pin-card-state");
    const seg = (segInput.value || "").trim();
    if (!seg) {
      stateBox.innerHTML = '<div class="pin-reject" data-testid="pin-card-empty">请先填写段号。</div>';
      return null;
    }
    // 读卡上的段号同步给钉点表单，避免两张皮
    const formSeg = document.querySelector("#pin-card-form [name=seg_no]");
    if (formSeg && !formSeg.value) formSeg.value = seg;
    const card = await WR.get(api + "/pin-card?seg_no=" + encodeURIComponent(seg));
    WR.renderPinState(stateBox, card);
    return card;
  }

  function showPinResult(kind, html) {
    const box = document.getElementById("pin-card-result");
    if (!box) return;
    box.className = "pin-result " + (kind === "ok" ? "ok" : "err");
    box.setAttribute("data-testid", kind === "ok" ? "pin-result-ok" : "pin-reject-reason");
    box.innerHTML = html;
  }

  function bind() {
    WR.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => WR.flash(e, true));
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await WR.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        WR.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { WR.flash(ex, true); }
    };

    const bp = document.getElementById("btn-probe");
    if (bp) bp.onclick = async () => {
      try {
        const body = { hex: document.getElementById("probe-hex").value.trim() };
        const out = await WR.post("/api/wal/checkpoint", body);
        document.getElementById("probe-out").textContent = JSON.stringify(out, null, 2);
      } catch (ex) { WR.flash(ex, true); }
    };

    // 回退段锁钉卡片：读拒因
    const stateBtn = document.getElementById("btn-pin-state");
    if (stateBtn) stateBtn.onclick = () => readCardState().catch((ex) => {
      const box = document.getElementById("pin-card-state");
      if (box) box.innerHTML = '<div class="pin-reject" data-testid="pin-reject">读取段号灯态失败：'
        + WR.esc(ex.message || String(ex)) + "</div>";
      WR.flash(ex, true);
    });
    const segInput = document.getElementById("pin-card-seg");
    if (segInput) segInput.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); readCardState().catch(() => {}); }
    });

    // 回退段锁钉卡片：钉为现行检查点（status 固定 已钉，后端原子闸）
    const pinForm = document.getElementById("pin-card-form");
    if (pinForm) pinForm.onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(pinForm);
      const body = {};
      fd.forEach((v, k) => { body[k] = v; });
      body.status = "已钉";
      const seg = String(body.seg_no || "").trim();
      if (seg) document.getElementById("pin-card-seg").value = seg;
      try {
        const out = await WR.post(api, body);
        const item = out.item || {};
        showPinResult("ok", "钉点成功：检查点 <strong>" + WR.esc(item.ckpt_no)
          + "</strong> 已钉在段 <strong>" + WR.esc(item.seg_no) + "</strong>（重做起点 "
          + WR.esc(item.redo_lsn) + "），回退段锁校验通过。");
        WR.flash("检查点 " + (item.ckpt_no || "") + " 已钉", false);
        pinForm.reset();
        const formSeg = pinForm.querySelector("[name=seg_no]");
        if (formSeg) formSeg.value = seg;
        await refresh();
        await readCardState().catch(() => {});
      } catch (ex) {
        // 卡片必须把段号回退拒因读出来、留在这里，而不是只闪一下
        showPinResult("err", "<strong>钉点被回退段锁拒绝：</strong>" + WR.esc(ex.message || String(ex)));
        WR.flash(ex, true);
        await readCardState().catch(() => {});
      }
    };

    // 通用写口同样享受回退段锁（status=已钉 时后端必闸）
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await WR.post(api, body);
        WR.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { WR.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await WR.boot(title); await refresh(); }
      catch (e) { WR.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
