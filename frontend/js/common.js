window.WR = {
  tokenKey: "walrepro_token",
  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (err) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (err) { /* 会话存储不可用时仍依赖登录接口返回 */ }
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Walrepro-Token"] = token;
    return h;
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (err) { /* 退出失败也回登录页 */ }
        this.setToken("");
        location.href = "/login";
      };
    }
    document.querySelectorAll("aside.wr-drawer a").forEach((a) => {
      const href = a.getAttribute("href") || "";
      if (href && location.pathname.endsWith(href)) a.classList.add("active");
    });
  },
  chipForStatus(st) {
    const s = String(st || "");
    const bad = ["撕裂", "截断", "校验坏", "缺口", "未过", "阻塞", "失败", "回退"];
    const good = ["通过", "已升正", "完好", "已重放", "已钉", "已装载", "在册", "可钉"];
    if (bad.some((x) => s.indexOf(x) >= 0)) return '<span class="chip warn">' + s + "</span>";
    if (good.some((x) => s.indexOf(x) >= 0)) return '<span class="chip ok">' + s + "</span>";
    return '<span class="chip">' + s + "</span>";
  },
  esc(s) {
    return String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  },
  async boot(title) {
    this.wireChrome();
    let me = null;
    try { me = await this.get("/api/me"); } catch (err) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = 0.55;
        el.querySelectorAll("input,button,select,textarea").forEach((node) => { node.disabled = true; });
      });
    }
    this.renderChainHint();
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前没有阻断提示</span>';
        return;
      }
      box.innerHTML = "<p class=\"muted\">共 " + data.count + " 条</p><ul>" +
        data.items.slice(0, 12).map((item) => "<li>" + this.chipForStatus(item.kind) + " " + item.ref + " · " + item.text + "</li>").join("") +
        "</ul>";
    }).catch((err) => { box.textContent = err.message || String(err); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = "<p>" + (readiness.summary_zh || "") + "</p>" + (readiness.checks || []).map((c) =>
      '<div class="chip ' + (c.ok ? "ok" : "warn") + '">' + c.title + "：" + (c.ok ? "可继续" : "阻断") + '</div> <span class="muted">' + c.detail + "</span><br/>"
    ).join("");
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || data.reason || ("HTTP " + r.status));
    return data;
  },
  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set(prefer.concat(Object.keys(rows[0])))] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map((k) => "<th>" + k + "</th>").join("") + "</tr></thead><tbody>" +
      rows.map((row) => "<tr>" + keys.map((k) => {
        if (k === "status") return "<td>" + WR.chipForStatus(row[k]) + "</td>";
        const val = row[k];
        return "<td>" + (val === undefined || val === null ? "" : val) + "</td>";
      }).join("") + "</tr>").join("") + "</tbody></table>";
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    const text = String(msg && msg.message ? msg.message : msg);
    if (!bar) { alert(text); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = text;
  },

  // ========== walrepro-13 回退段锁：三面共用的「一段一灯一徽」渲染 ==========
  // 灯态只认后端 segment_lock 的同一判定：regress / ready / pinned / neutral。
  lampHtml(entry) {
    const kind = (entry && entry.badge_kind) || (entry && entry.regressed ? "regress" : "ready");
    const cls = kind === "regress" ? "lamp-red"
      : kind === "pinned" ? "lamp-pin"
      : kind === "neutral" ? "lamp-neutral" : "lamp-green";
    const text = entry && entry.lamp ? entry.lamp : "";
    return '<span class="lamp-dot ' + cls + '" data-testid="lamp-dot" aria-hidden="true"></span>'
      + '<span class="lamp-text" data-testid="lamp-text">' + this.esc(text) + "</span>";
  },
  badgeHtml(entry) {
    const kind = (entry && entry.badge_kind) || (entry && entry.regressed ? "regress" : "ready");
    const cls = kind === "regress" ? "badge-regress"
      : kind === "pinned" ? "badge-pin"
      : kind === "neutral" ? "badge-neutral" : "badge-ready";
    const text = entry && entry.badge ? entry.badge : "";
    // 同一键只渲染一枚徽记：回退徽与已钉徽在数据层就互斥，这里也只出一个。
    return '<span class="chip seg-badge ' + cls + '" data-testid="seg-badge">' + this.esc(text) + "</span>";
  },
  segRowHtml(it, rowTestId) {
    const pins = (it.current_pins || []).map((p) => this.esc(p.ckpt_no)).join("，");
    const shadows = (it.shadow_pins || []).map((p) => this.esc(p.ckpt_no)).join("，");
    const pinCell = pins
      ? '<span class="chip ok">' + pins + "</span>"
      : '<span class="muted">—</span>';
    const shadowCell = shadows
      ? ' <span class="chip warn" data-testid="shadow-badge">影子:' + shadows + "</span>"
      : "";
    return '<tr data-testid="' + (rowTestId || "seg-row") + '" data-seg-no="' + this.esc(it.seg_no)
      + '" data-inst-code="' + this.esc(it.inst_code) + '" data-regressed="' + (it.regressed ? "1" : "0")
      + '" class="' + (it.regressed ? "row-regress" : "") + '">'
      + "<td class=\"mono\">" + this.esc(it.seg_no) + "</td>"
      + "<td>" + this.esc(it.inst_code) + "</td>"
      + "<td>" + (it.seq === null || it.seq === undefined ? "—" : this.esc(it.seq)) + "</td>"
      + "<td class=\"mono\">" + this.esc(it.prev_seg_no || "—")
      + (it.prev_seq === null || it.prev_seq === undefined ? "" : "（" + this.esc(it.prev_seq) + "）") + "</td>"
      + '<td class="lamp-cell" data-testid="seg-lamp">' + this.lampHtml(it) + "</td>"
      + '<td data-testid="seg-badge-cell">' + this.badgeHtml(it) + "</td>"
      + "<td>" + pinCell + shadowCell + "</td>"
      + '<td class="muted seg-reason">' + this.esc(it.reason || "") + "</td>"
      + "</tr>";
  },
  reconcileHtml(recon) {
    if (!recon) return "";
    if (recon.ok) {
      return '<div class="recon-box ok" data-testid="reconcile-ok">' + this.esc(recon.summary_zh || "账实相符") + "</div>";
    }
    const lines = [this.esc(recon.summary_zh || "账实不符")];
    (recon.illegal_pins || []).forEach((p) => {
      lines.push("<li>回退影子钉点：" + this.esc(p.ckpt_no) + " → " + this.esc(p.seg_no) + "</li>");
    });
    (recon.orphan_pins || []).forEach((p) => {
      lines.push("<li>钉边无段主行：" + this.esc(p.ckpt_no) + " → " + this.esc(p.seg_no) + "</li>");
    });
    return '<div class="recon-box err" data-testid="reconcile-alert"><ul>' + lines.join("") + "</ul></div>";
  },
  renderSegmentLock(el, board) {
    if (!el) return;
    if (!board || !board.items || !board.items.length) {
      el.innerHTML = '<p class="muted">段队列暂无数据（先在本页写入 WAL 段）。</p>';
      return;
    }
    const items = board.items.slice().reverse(); // 装载队列：新段在前
    const head = board.current_head || {};
    let html = '<div class="seg-lock-summary" data-testid="seg-lock-summary">'
      + '<span class="chip ' + (board.regressed_count ? "warn" : "ok") + '" data-testid="regress-count">'
      + "回退段 " + board.regressed_count + " / " + board.total + "</span>"
      + '<span class="chip">现行段头 ' + this.esc(head.seg_no || "—")
      + (head.lamp ? "·" + this.esc(head.lamp) : "") + "</span>"
      + '<span class="muted lock-rule">' + this.esc(board.rule || "") + "</span>"
      + "</div>";
    html += '<div class="table-scroll"><table class="seg-lock-table"><thead><tr>'
      + "<th>段号</th><th>实例</th><th>序号</th><th>上一段</th><th>段号灯</th><th>徽记</th>"
      + "<th>检查点边（现行/影子）</th><th>回退判定 / 放行因</th>"
      + "</tr></thead><tbody>"
      + items.map((it) => this.segRowHtml(it, "seg-row")).join("")
      + "</tbody></table></div>";
    html += this.reconcileHtml(board.reconcile);
    el.innerHTML = html;
  },
  async loadSegmentLock(el) {
    const board = await this.get("/api/segment-lock/board");
    this.renderSegmentLock(el, board);
    return board;
  },
  renderAppendix(el, data) {
    if (!el) return;
    if (!data) { el.innerHTML = '<p class="muted">附页暂无数据。</p>'; return; }
    const groups = data.items || [];
    let html = '<p class="muted appendix-rule" data-testid="appendix-rule">' + this.esc(data.lamp_rule || "") + "</p>";
    if (!groups.length) html += '<p class="muted">库实例册暂无附页段账。</p>';
    groups.forEach((g) => {
      html += '<div class="appendix-group" data-testid="appendix-group" data-inst-code="' + this.esc(g.inst_code) + '">'
        + '<div class="appendix-head">'
        + "<strong>实例 " + this.esc(g.inst_code) + "</strong> "
        + this.badgeHtml(g)
        + ' <span class="muted">段 ' + (g.segment_count || 0)
        + " · 回退 " + (g.regressed_count || 0)
        + " · 现行钉 " + (g.current_pin_count || 0)
        + (g.shadow_pin_count ? " · 影子钉 " + g.shadow_pin_count : "")
        + (g.registered ? "" : " · 册外代号")
        + "</span>"
        + '<span class="muted appendix-group-reason">' + this.esc(g.reason || "") + "</span>"
        + "</div>";
      if (g.segments && g.segments.length) {
        html += '<div class="table-scroll"><table class="seg-lock-table"><thead><tr>'
          + "<th>段号</th><th>序号</th><th>上一段</th><th>段号灯</th><th>徽记</th>"
          + "<th>检查点边（现行/影子）</th><th>判定因</th>"
          + "</tr></thead><tbody>"
          + g.segments.slice().reverse().map((it) => this.segRowHtml(it, "appendix-seg-row")).join("")
          + "</tbody></table></div>";
      } else {
        html += '<p class="muted">该实例尚无 WAL 段。</p>';
      }
      html += "</div>";
    });
    html += this.reconcileHtml(data.reconcile);
    el.innerHTML = html;
  },
  async loadAppendix(el) {
    const data = await this.get("/api/instances/appendix");
    this.renderAppendix(el, data);
    return data;
  },
  renderPinState(el, card) {
    if (!el || !card) return;
    const v = card.target || card;
    let html = '<div class="pin-state-head" data-testid="pin-state-head">'
      + this.lampHtml(v) + this.badgeHtml(v)
      + '<span class="muted">锁键 ' + this.esc(v.lock_key || "") + "</span></div>";
    html += '<p class="pin-reason" data-testid="pin-reason">' + this.esc(v.reason || "") + "</p>";
    if (v.regressed) {
      html += '<div class="pin-reject" data-testid="pin-reject">'
        + "回退段锁拒绝钉点：段号仍比前号小。请先装载段号严格递增的新段，两面才会亮可钉。"
        + "</div>";
    } else {
      html += '<div class="pin-pass" data-testid="pin-pass">回退段锁放行：可把重做起点钉在该段。</div>';
    }
    const edges = card.edges || [];
    if (edges.length) {
      html += '<div class="pin-edges"><span class="muted">该段已有检查点边：</span>'
        + edges.map((e) => this.chipForStatus(e.status) + " " + this.esc(e.ckpt_no)
          + "（重做 " + this.esc(e.redo_lsn) + "）").join(" ") + "</div>";
    }
    el.innerHTML = html;
  },
  renderCkptLedger(el, board) {
    if (!el) return;
    const items = (board && board.items) || [];
    const edges = [];
    items.forEach((it) => {
      (it.current_pins || []).forEach((p) => edges.push({ p, it, kind: "current" }));
      (it.shadow_pins || []).forEach((p) => edges.push({ p, it, kind: "shadow" }));
    });
    if (!edges.length) { el.innerHTML = '<p class="muted">还没有检查点钉边。</p>'; return; }
    el.innerHTML = '<table class="seg-lock-table"><thead><tr><th>检查点</th><th>段号</th><th>状态</th>'
      + "<th>段号灯</th><th>账边分类</th></tr></thead><tbody>"
      + edges.map(({ p, it, kind }) => "<tr class=\"" + (kind === "shadow" ? "row-regress" : "") + "\">"
        + "<td class=\"mono\">" + this.esc(p.ckpt_no) + "</td>"
        + "<td class=\"mono\">" + this.esc(p.seg_no) + "</td>"
        + "<td>" + this.chipForStatus(p.status) + "</td>"
        + '<td>' + this.lampHtml(it) + "</td>"
        + "<td>" + (kind === "shadow"
          ? '<span class="chip warn" data-testid="ledger-shadow">回退影子·不得当现行钉点</span>'
          : '<span class="chip ok" data-testid="ledger-current">现行钉边</span>') + "</td>"
        + "</tr>").join("")
      + "</tbody></table>";
  }
};
WR.wireChrome();
