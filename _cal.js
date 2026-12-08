  /* ---------------- 📅 日历清单（cal: 前缀复用 /notes，零后端改动） ---------------- */
  var CAL_PROJ = {
    "收集箱": "#94a3b8",
    "VPS与网络": "#38bdf8",
    "账号与证件": "#a855f7",
    "手机与设备": "#f97316",
    "生活与杂项": "#10b981"
  };
  var CAL_PALETTE = ["#f472b6", "#facc15", "#2dd4bf", "#818cf8", "#fb7185", "#4ade80", "#c084fc", "#f59e0b"];
  var CAL_PRIO = { high: { label: "高" }, normal: { label: "普通" }, low: { label: "低" } };
  var CAL = { y: 0, m: 0, sel: "", editing: null, formDate: "", view: "month", q: "", proj: "all" };
  var CAL_FORM_PRIO = "normal";

  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function mkKey(y, m, d) { return y + "-" + pad2(m) + "-" + pad2(d); }
  function shToday() {
    return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  }
  function nowHM() {
    return new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date());
  }
  function keyParts(k) {
    var p = String(k || "").split("-");
    return { y: Number(p[0]) || 1970, m: Number(p[1]) || 1, d: Number(p[2]) || 1 };
  }
  function isDayKey(k) { return /^\d{4}-\d{2}-\d{2}$/.test(String(k || "")); }
  function addDays(k, n) {
    var p = keyParts(k || shToday());
    var d = new Date(p.y, p.m - 1, p.d + n);
    return mkKey(d.getFullYear(), d.getMonth() + 1, d.getDate());
  }
  function projColor(p) {
    if (!p) return "#94a3b8";
    if (CAL_PROJ[p]) return CAL_PROJ[p];
    var h = 0;
    for (var i = 0; i < p.length; i++) h = (h * 31 + p.charCodeAt(i)) % 9973;
    return CAL_PALETTE[h % CAL_PALETTE.length];
  }

  /* 一条 cal: 备注 => 任务对象；text 不是 JSON 也不丢，原文当标题 */
  function calParse(id) {
    var n = NOTES[id] || {};
    var raw = String(n.text == null ? "" : n.text);
    var o = null;
    try { o = JSON.parse(raw); } catch (e) { o = null; }
    var ok = !!o && typeof o === "object" && !Array.isArray(o);
    return {
      id: id,
      ok: ok,
      title: (ok && String(o.title || "").trim()) || (raw ? raw.slice(0, 80) : "（未命名任务）"),
      date: ok && isDayKey(o.date) ? String(o.date) : "",
      time: ok ? String(o.time || "").slice(0, 5) : "",
      project: ok ? String(o.project || o.tag || "") : "",
      priority: ok && (o.priority === "high" || o.priority === "low") ? o.priority : "normal",
      remind: ok ? o.remind !== false : true,
      dropped: ok ? o.dropped === true : false,
      note: ok ? String(o.note || "") : "",
      status: n.status === "done" ? "done" : "todo",
      actionChoice: String(n.actionChoice || ""),
      updatedAt: n.updatedAt || ""
    };
  }

  function calItems() {
    var out = [];
    Object.keys(NOTES).forEach(function (id) { if (id.indexOf("cal:") === 0) out.push(calParse(id)); });
    return out;
  }
  function calPending() {
    return calItems().filter(function (t) { return t.status !== "done" && !t.dropped; });
  }
  function calHistory() {
    return calItems().filter(function (t) { return t.status === "done" || t.dropped; })
      .sort(function (a, b) { return (toTime(b.updatedAt) || 0) - (toTime(a.updatedAt) || 0); });
  }
  function cmpTask(a, b) {
    var ta = a.time || "99:99", tb = b.time || "99:99";
    if (ta !== tb) return ta < tb ? -1 : 1;
    return a.title < b.title ? -1 : (a.title > b.title ? 1 : 0);
  }

  function updateCalBadge() {
    var loading = NOTES_STATE === "loading";
    var p = loading ? "–" : String(calPending().length);
    var h = loading ? "–" : String(calHistory().length);
    [["cCal", p], ["cCalList", p], ["cCalHist", h]].forEach(function (pair) {
      var el = document.getElementById(pair[0]);
      if (el) el.textContent = pair[1];
    });
  }

  /* data.json 里的固定档期 / 大促窗口（只读淡色标签） */
  function fixedMap() {
    var map = {};
    function add(from, to, label) {
      if (!isDayKey(from)) return;
      var a = keyParts(from), b = keyParts(to || from);
      var s = new Date(a.y, a.m - 1, a.d), e = new Date(b.y, b.m - 1, b.d);
      if (isNaN(s.getTime()) || isNaN(e.getTime()) || e < s) return;
      for (var i = 0; i < 400; i++) {
        var d = new Date(s.getFullYear(), s.getMonth(), s.getDate() + i);
        if (d > e) break;
        var k = mkKey(d.getFullYear(), d.getMonth() + 1, d.getDate());
        if (!map[k]) map[k] = [];
        if (map[k].indexOf(label) < 0) map[k].push(label);
      }
    }
    ((DATA && DATA.calendar_promo) || []).forEach(function (p) { add(p.from, p.to, p.label || "档期"); });
    ((DATA && DATA.concerts) || []).forEach(function (c) {
      (c.dates || []).forEach(function (d) {
        if (d.status === "done") return;
        var who = c.id === "alan" ? "谭咏麟" : String(c.title || "").split(" ")[0];
        add(d.date, d.end, who + (d.city ? " · " + d.city : ""));
      });
    });
    return map;
  }

  function setCalView(v) {
    CAL.view = (v === "list" || v === "history") ? v : "month";
    var map = { month: "calPaneMonth", list: "calPaneList", history: "calPaneHistory" };
    Object.keys(map).forEach(function (k) {
      var el = document.getElementById(map[k]);
      if (el) el.hidden = (k !== CAL.view);
    });
    Array.prototype.forEach.call(document.querySelectorAll("[data-cal-view]"), function (b) {
      b.classList.toggle("on", b.getAttribute("data-cal-view") === CAL.view);
    });
    try { localStorage.setItem("mr7-cal-view", CAL.view); } catch (e) {}
  }

  function renderCalGrid() {
    var grid = document.getElementById("calGrid");
    if (!grid) return;
    var fm = fixedMap();
    var first = new Date(CAL.y, CAL.m - 1, 1);
    var off = (first.getDay() + 6) % 7;                 /* 周一为一周起始 */
    var days = new Date(CAL.y, CAL.m, 0).getDate();
    var total = Math.ceil((off + days) / 7) * 7;
    var byDay = {};
    calItems().forEach(function (t) { if (t.date) (byDay[t.date] = byDay[t.date] || []).push(t); });
    var today = shToday();
    var maxShow = (window.innerWidth || 1200) < 720 ? 2 : 3;
    var html = "", monthPending = 0, monthDone = 0;

    for (var i = 0; i < total; i++) {
      var cd = new Date(CAL.y, CAL.m - 1, 1 - off + i);
      var k = mkKey(cd.getFullYear(), cd.getMonth() + 1, cd.getDate());
      var out = cd.getMonth() !== (CAL.m - 1);
      var list = (byDay[k] || []).slice().sort(cmpTask);
      var openCnt = 0;
      if (!out) list.forEach(function (t) { if (t.status === "done" || t.dropped) monthDone++; else { monthPending++; openCnt++; } });
      else list.forEach(function (t) { if (t.status !== "done" && !t.dropped) openCnt++; });
      var cls = "cal-cell" + (out ? " out" : "") + (k === today ? " today" : "") + (k === CAL.sel ? " sel" : "");
      html += '<div class="' + cls + '" data-cal-day="' + k + '" role="button" tabindex="0" aria-label="' + k + (list.length ? "，" + list.length + " 项" : "") + '">' +
        '<div class="cal-d"><span>' + cd.getDate() + (openCnt ? '<i class="cal-reddot"></i>' : "") + "</span>" +
        (list.length ? '<span class="cnt">' + list.length + (list.every(function (t) { return t.status === "done" || t.dropped; }) ? " ✓" : "") + "</span>" : "") + "</div>";
      (fm[k] || []).slice(0, 2).forEach(function (lbl) {
        html += '<div class="cal-fixed" title="' + esc(lbl) + '">' + esc(lbl) + "</div>";
      });
      list.slice(0, maxShow).forEach(function (t) {
        var col = projColor(t.project);
        var c = "cal-t" + (t.actionChoice === "A" ? " a" : "") + (t.status === "done" || t.dropped ? " done" : "");
        html += '<div class="' + c + '" style="border-left-color:' + col + ";background:" + col + '26" title="' +
          esc((t.time ? t.time + " " : "") + t.title + (t.project ? " · " + t.project : "")) + '">' +
          (t.time ? '<span class="tm">' + esc(t.time) + "</span>" : "") +
          (t.priority === "high" ? '<i class="cal-pdot" style="background:#ef4444"></i>' : "") +
          (t.actionChoice === "A" ? "⚡" : "") + esc(t.title) + "</div>";
      });
      if (list.length > maxShow) html += '<div class="cal-more">+' + (list.length - maxShow) + " 项</div>";
      html += "</div>";
    }
    grid.innerHTML = html;
    document.getElementById("calMonthLabel").textContent = CAL.y + " 年 " + CAL.m + " 月";
    document.getElementById("calMonthMeta").textContent = "未完成 " + monthPending + " · 已完成 " + monthDone;
  }

  function calRowHtml(t, mode) {
    var col = projColor(t.project);
    var isDone = t.status === "done";
    var meta = [];
    if (mode !== "day" && t.date) meta.push('<span class="cal-tm">📆 ' + esc(t.date) + " " + weekday(t.date + "T12:00:00+08:00") + "</span>");
    if (t.time) meta.push('<span class="cal-tm">🕒 ' + esc(t.time) + "</span>");
    if (t.project) meta.push('<span class="cal-proj"><i class="cal-dot" style="background:' + col + '"></i>' + esc(t.project) + "</span>");
    if (t.priority === "high") meta.push('<span class="cal-pri high">高优先</span>');
    else if (t.priority === "low") meta.push('<span class="cal-pri low">低优先</span>');
    if (t.actionChoice === "A") meta.push('<span class="cal-own a">⚡ P7 跟进</span>');
    else if (t.actionChoice === "B") meta.push('<span class="cal-own b">🙋 我自己</span>');
    if (t.remind) meta.push('<span class="cal-bell" title="已开提醒">🔔</span>');
    if (!t.ok) meta.push('<span class="cal-own warn">格式异常</span>');
    if (mode === "history") meta.push(t.dropped ? '<span class="cal-own warn">已放弃</span>' : '<span class="cal-own ok">已完成</span>');

    var circle = (mode === "history")
      ? '<span class="cal-ck static' + (isDone ? " on" : "") + '" aria-hidden="true">' + (t.dropped ? "×" : "✓") + "</span>"
      : '<button class="cal-ck' + (isDone ? " on" : "") + '" data-cal-toggle="' + esc(t.id) + '" aria-label="' + (isDone ? "标为未完成" : "标为已完成") + '" title="点一下打勾完成">✓</button>';

    var ops = (mode === "history")
      ? '<button class="nz-btn" data-cal-restart="' + esc(t.id) + '">↺ 重新启动</button>' +
        '<button class="nz-btn danger" data-cal-del="' + esc(t.id) + '">删除</button>'
      : '<button class="nz-btn" data-cal-edit="' + esc(t.id) + '">编辑</button>';

    return '<div class="cal-item' + (isDone ? " done" : "") + '" data-cal-item="' + esc(t.id) + '">' +
      circle +
      '<div class="cal-body" role="button" tabindex="0" data-cal-edit="' + esc(t.id) + '">' +
        '<div class="cal-ttl">' + esc(t.title) + "</div>" +
        (meta.length ? '<div class="cal-meta2">' + meta.join("") + "</div>" : "") +
        (t.note ? '<div class="cal-note">' + esc(t.note) + "</div>" : "") +
      "</div>" +
      '<div class="cal-ops">' + ops + "</div></div>";
  }

  function renderCalDay() {
    var k = CAL.sel || shToday();
    document.getElementById("calDayTitle").textContent = k + " " + weekday(k + "T12:00:00+08:00");
    var items = calItems().filter(function (t) { return t.date === k; }).sort(cmpTask);
    var done = items.filter(function (t) { return t.status === "done" || t.dropped; }).length;
    document.getElementById("calDaySub").textContent = items.length
      ? "共 " + items.length + " 项 · 未完成 " + (items.length - done) + " · 已完成 " + done
      : "这一天还没安排，点右上角「+ 新建任务」。";
    document.getElementById("calDayList").innerHTML = items.length
      ? items.map(function (t) { return calRowHtml(t, "day"); }).join("")
      : '<div class="cal-empty">空档日 · 加个提醒或留白都行</div>';
  }

  function renderCalUpcoming() {
    var today = shToday();
    var pend = calPending().sort(function (a, b) {
      var da = a.date || "9999-99-99", db = b.date || "9999-99-99";
      if (da !== db) return da < db ? -1 : 1;
      return cmpTask(a, b);
    });
    var box = document.getElementById("calUpcoming");
    document.getElementById("calUpHint").textContent = "共 " + pend.length + " 项未完成";
    if (!pend.length) { box.innerHTML = '<div class="cal-empty" style="padding:18px 10px">全部完成，没有待办。</div>'; return; }
    var html = "", last = "";
    pend.slice(0, 40).forEach(function (t) {
      var dk = t.date || "nodate";
      if (dk !== last) {
        last = dk;
        var lbl = !t.date ? "未排期" : (t.date + " " + weekday(t.date + "T12:00:00+08:00") +
          (t.date < today ? " · 已逾期" : (t.date === today ? " · 今天" : "")));
        html += '<div class="cal-upday">' + esc(lbl) + "</div>";
      }
      html += '<div class="cal-uprow" data-cal-day="' + esc(t.date) + '" title="' + esc(t.title) + '">' +
        '<span class="cal-updot' + (t.actionChoice === "A" ? " a" : "") + '" style="background:' + projColor(t.project) + '"></span>' +
        (t.time ? '<span class="tm">' + esc(t.time) + "</span>" : "") +
        '<span class="t">' + esc(t.title) + "</span></div>";
    });
    box.innerHTML = html;
  }

  function renderProjChips() {
    var el = document.getElementById("calProjChips");
    if (!el) return;
    var all = calPending();
    var counts = {};
    all.forEach(function (t) { var p = t.project || "未分类"; counts[p] = (counts[p] || 0) + 1; });
    var keys = Object.keys(counts).sort();
    el.innerHTML = '<button class="chip' + (CAL.proj === "all" ? " on" : "") + '" data-cal-proj="all">全部 <span class="c">' + all.length + "</span></button>" +
      keys.map(function (p) {
        return '<button class="chip' + (CAL.proj === p ? " on" : "") + '" data-cal-proj="' + esc(p) + '">' +
          '<i class="cal-dot" style="background:' + projColor(p) + '"></i>' + esc(p) + ' <span class="c">' + counts[p] + "</span></button>";
      }).join("");
  }

  function renderCalList() {
    var box = document.getElementById("calListBox");
    if (!box) return;
    var today = shToday();
    var q = String(CAL.q || "").trim().toLowerCase();
    var all = calPending().filter(function (t) {
      if (CAL.proj !== "all" && (t.project || "未分类") !== CAL.proj) return false;
      if (!q) return true;
      return (t.title + " " + t.note + " " + t.project).toLowerCase().indexOf(q) >= 0;
    });
    renderProjChips();
    var overdue = [], todayL = [], soon = [], nodate = [];
    all.forEach(function (t) {
      if (!t.date) nodate.push(t);
      else if (t.date < today) overdue.push(t);
      else if (t.date === today) todayL.push(t);
      else soon.push(t);
    });
    overdue.sort(cmpTask); todayL.sort(cmpTask); nodate.sort(cmpTask);
    soon.sort(function (a, b) { return a.date < b.date ? -1 : (a.date > b.date ? 1 : cmpTask(a, b)); });

    function group(title, arr, cls) {
      if (!arr.length) return "";
      return '<div class="cal-grp"><div class="cal-grp-h ' + (cls || "") + '"><span>' + title + " · " + arr.length + '</span><span class="ln"></span></div>' +
        arr.map(function (t) { return calRowHtml(t, "list"); }).join("") + "</div>";
    }
    box.innerHTML = all.length
      ? (group("已逾期", overdue, "late") + group("今天", todayL, "now") + group("即将到来", soon) + group("未排期", nodate))
      : '<div class="cal-empty">' + (q || CAL.proj !== "all"
        ? "没有匹配的未完成任务，换个关键词或点「全部」。"
        : "没有未完成任务。点右上角「+ 新建任务」加一条。") + "</div>";
  }

  function renderCalHistory() {
    var box = document.getElementById("calHistoryBox");
    if (!box) return;
    var list = calHistory();
    box.innerHTML = list.length
      ? list.map(function (t) { return calRowHtml(t, "history"); }).join("")
      : '<div class="cal-empty">还没有已完成或已放弃的任务。</div>';
  }

  function calSyncLabel() {
    var el = document.getElementById("calSync");
    if (!el) return;
    if (NOTES_STATE === "loading") { el.className = "cal-sync"; el.textContent = "同步中…"; return; }
    if (NOTES_STATE === "error") { el.className = "cal-sync err"; el.textContent = "同步失败：" + (NOTES_ERR || "网络错误"); return; }
    el.className = "cal-sync";
    el.textContent = "已同步 Cloudflare KV · " + nowHM();
  }

  function renderCalendar() {
    if (!document.getElementById("calGrid")) return;
    if (!isDayKey(CAL.sel)) CAL.sel = shToday();
    if (!CAL.y) { var p = keyParts(CAL.sel); CAL.y = p.y; CAL.m = p.m; }
    setCalView(CAL.view);
    renderCalGrid(); renderCalDay(); renderCalUpcoming();
    renderCalList(); renderCalHistory();
    updateCalBadge(); calSyncLabel();
  }

  function selectDay(k) {
    if (!isDayKey(k)) { k = shToday(); }
    CAL.sel = k;
    var p = keyParts(k); CAL.y = p.y; CAL.m = p.m;
    setCalView("month");
    renderCalendar();
  }

  function calNav(dir) {
    if (dir === "0") { selectDay(shToday()); return; }
    var d = Number(dir) || 0;
    var y = CAL.y, m = CAL.m + d;
    while (m < 1) { m += 12; y--; }
    while (m > 12) { m -= 12; y++; }
    CAL.y = y; CAL.m = m;
    var sp = keyParts(CAL.sel);
    if (sp.y !== y || sp.m !== m) CAL.sel = mkKey(y, m, 1);
    renderCalendar();
  }

  /* ---------- 编辑器 ---------- */
  function calFormEls() {
    return {
      box: document.getElementById("calEditor"),
      eTitle: document.getElementById("calEditorTitle"),
      title: document.getElementById("calTitle"),
      date: document.getElementById("calDate"),
      time: document.getElementById("calTime"),
      project: document.getElementById("calProject"),
      owner: document.getElementById("calOwner"),
      remind: document.getElementById("calRemind"),
      note: document.getElementById("calNote"),
      msg: document.getElementById("calMsg"),
      desc: document.getElementById("calFormDesc"),
      save: document.getElementById("calSaveBtn"),
      extra: document.getElementById("calExtraOps"),
      prioBox: document.getElementById("calPrio")
    };
  }

  function fillProjectOptions() {
    var sel = document.getElementById("calProject");
    if (!sel) return;
    sel.innerHTML = Object.keys(CAL_PROJ).map(function (p) {
      return '<option value="' + esc(p) + '">' + esc(p) + "</option>";
    }).join("") + '<option value="__custom">＋ 自定义项目…</option>';
  }
  function ensureProjectOption(name) {
    var sel = document.getElementById("calProject");
    if (!sel || !name) return;
    var found = Array.prototype.some.call(sel.options, function (o) { return o.value === name; });
    if (found) return;
    var o = document.createElement("option");
    o.value = name; o.textContent = name;
    sel.insertBefore(o, sel.querySelector('option[value="__custom"]'));
  }

  function setFormPrio(p) {
    CAL_FORM_PRIO = (p === "high" || p === "low") ? p : "normal";
    Array.prototype.forEach.call(document.querySelectorAll("#calPrio [data-cal-prio]"), function (b) {
      b.classList.toggle("on", b.getAttribute("data-cal-prio") === CAL_FORM_PRIO);
    });
  }

  function calOpenNew(k) {
    var els = calFormEls();
    if (!els.box) return;
    CAL.editing = null;
    CAL.formDate = isDayKey(k) ? k : (CAL.sel || shToday());
    els.title.value = "";
    els.date.value = CAL.formDate;
    els.time.value = "";
    ensureProjectOption("收集箱");
    els.project.value = "收集箱";
    els.owner.value = "B";
    els.remind.checked = true;
    els.note.value = "";
    setFormPrio("normal");
    els.msg.className = "nz-msg"; els.msg.textContent = "";
    els.eTitle.textContent = "新建任务";
    els.desc.textContent = CAL.formDate + " " + weekday(CAL.formDate + "T12:00:00+08:00") + " · 日期/时间可改，也可用快捷按钮";
    els.save.textContent = "保存任务";
    els.extra.hidden = true;
    els.box.hidden = false;
    try { els.box.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {}
    setTimeout(function () { els.title.focus(); }, 40);
  }

  function calOpenEdit(id) {
    var t = calParse(id), els = calFormEls();
    if (!els.box) return;
    CAL.editing = id;
    CAL.formDate = t.date || CAL.sel || shToday();
    ensureProjectOption(t.project);
    els.title.value = t.title;
    els.date.value = t.date || "";
    els.time.value = t.time || "";
    els.project.value = t.project && t.project !== "__custom" ? t.project : "收集箱";
    els.owner.value = t.actionChoice === "A" ? "A" : (t.actionChoice === "B" ? "B" : "");
    els.remind.checked = !!t.remind;
    els.note.value = t.note;
    setFormPrio(t.priority || "normal");
    els.msg.className = "nz-msg"; els.msg.textContent = "";
    els.eTitle.textContent = "编辑任务";
    els.desc.textContent = (t.date ? t.date + " " + weekday(t.date + "T12:00:00+08:00") : "未排期") + " · 更新于 " + (t.updatedAt ? stamp(t.updatedAt) : "—");
    els.save.textContent = "保存修改";
    els.extra.hidden = false;
    els.box.hidden = false;
    try { els.box.scrollIntoView({ block: "nearest", behavior: "smooth" }); } catch (e) {}
    setTimeout(function () { els.title.focus(); try { els.title.select(); } catch (x) {} }, 40);
  }

  function calCloseEditor() {
    var box = document.getElementById("calEditor");
    if (box) box.hidden = true;
    CAL.editing = null;
  }

  function apiCalPatch(id, fields) {
    return enqueueWrite(function () {
      var n = NOTES[id] || {};
      var body = {
        itemId: id,
        text: fields.text != null ? fields.text : (n.text || ""),
        status: fields.status != null ? fields.status : (n.status || "todo"),
        actionChoice: fields.actionChoice != null ? fields.actionChoice : (n.actionChoice || "")
      };
      return fetch(NOTES_API + "/notes", { method: "POST", headers: noteHeaders(), body: JSON.stringify(body) })
        .then(function (r) { return r.json().then(function (o) { return { s: r.status, o: o }; }); })
        .then(function (res) {
          if (!res.o || !res.o.ok) throw new Error((res.o && res.o.error) || ("HTTP " + res.s));
          if (res.o.note) NOTES[id] = res.o.note; else delete NOTES[id];
          return res.o;
        });
    });
  }

  function calPayload(t) {
    var o = {
      title: String(t.title || "").slice(0, 80),
      date: isDayKey(t.date) ? t.date : "",
      time: t.time ? String(t.time).slice(0, 5) : "",
      project: t.project || "",
      priority: (t.priority === "high" || t.priority === "low") ? t.priority : "normal",
      remind: t.remind !== false,
      note: String(t.note || "").slice(0, 500)
    };
    if (t.dropped) o.dropped = true;
    return o;
  }

  function calSubmit() {
    var els = calFormEls();
    var title = els.title.value.trim();
    if (!title) { els.msg.className = "nz-msg err"; els.msg.textContent = "先写个标题"; els.title.focus(); return; }
    var payload = calPayload({
      title: title,
      date: isDayKey(els.date.value) ? els.date.value : "",
      time: els.time.value,
      project: els.project.value === "__custom" ? "" : els.project.value,
      priority: CAL_FORM_PRIO,
      remind: !!els.remind.checked,
      note: els.note.value.trim(),
      dropped: false
    });
    if (!payload.project) { payload.project = "收集箱"; }
    var owner = (els.owner.value === "A" || els.owner.value === "B") ? els.owner.value : "";
    var isNew = !CAL.editing;
    var id = CAL.editing || ("cal:" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6));
    var cur = NOTES[id] || {};
    els.save.disabled = true; els.msg.className = "nz-msg"; els.msg.textContent = "保存中…";
    apiCalPatch(id, { text: JSON.stringify(payload), status: isNew ? "todo" : (cur.status === "done" ? "done" : "todo"), actionChoice: owner })
      .then(function () {
        els.save.disabled = false;
        if (payload.date) { CAL.sel = payload.date; var p = keyParts(payload.date); CAL.y = p.y; CAL.m = p.m; }
        calCloseEditor();
        refreshNotesUI();
        renderCalendar();
      })
      .catch(function (err) {
        els.save.disabled = false; els.msg.className = "nz-msg err"; els.msg.textContent = "保存失败：" + err.message;
      });
  }

  function calToggle(id) {
    var n = NOTES[id];
    if (!n) return Promise.resolve();
    return apiCalPatch(id, { status: n.status === "done" ? "todo" : "done" });
  }

  function calSnooze(id, n) {
    var t = calParse(id);
    var o = calPayload(t);
    o.date = Number(n) === 0 ? "" : addDays(t.date || shToday(), Number(n));
    o.dropped = false;
    return apiCalPatch(id, { text: JSON.stringify(o), status: "todo" });
  }

  function calDrop(id) {
    var t = calParse(id);
    var o = calPayload(t);
    o.dropped = true;
    return apiCalPatch(id, { text: JSON.stringify(o), status: "done" });
  }

  function calRestart(id) {
    var t = calParse(id);
    var o = calPayload(t);
    o.dropped = false;
    if (!o.date) o.date = shToday();
    return apiCalPatch(id, { text: JSON.stringify(o), status: "todo" });
  }

  function wireCalendar() {
    var view = document.getElementById("view-calendar");
    if (!view) return;

    view.addEventListener("click", function (e) {
      var t = e.target;
      var vb = t.closest ? t.closest("[data-cal-view]") : null;
      if (vb) { setCalView(vb.getAttribute("data-cal-view")); renderCalendar(); return; }

      var nav = t.closest ? t.closest("[data-cal-nav]") : null;
      if (nav) { calNav(nav.getAttribute("data-cal-nav")); return; }

      var pj = t.closest ? t.closest("[data-cal-proj]") : null;
      if (pj) { CAL.proj = pj.getAttribute("data-cal-proj"); renderCalList(); return; }

      var qk = t.closest ? t.closest("[data-cal-quick]") : null;
      if (qk) {
        var kind = qk.getAttribute("data-cal-quick");
        var base = shToday();
        var d = kind === "tomorrow" ? addDays(base, 1) : (kind === "nextweek" ? addDays(base, 7) : base);
        var de = document.getElementById("calDate");
        if (de) de.value = d;
        return;
      }

      var pr = t.closest ? t.closest("[data-cal-prio]") : null;
      if (pr) { setFormPrio(pr.getAttribute("data-cal-prio")); return; }

      var sn = t.closest ? t.closest("[data-cal-snooze]") : null;
      if (sn && CAL.editing) {
        var sid = CAL.editing;
        sn.disabled = true;
        calSnooze(sid, sn.getAttribute("data-cal-snooze")).then(function () {
          sn.disabled = false; calCloseEditor(); refreshNotesUI(); renderCalendar();
        }).catch(function (err) { sn.disabled = false; alert("操作失败：" + err.message); });
        return;
      }

      var rs = t.closest ? t.closest("[data-cal-restart]") : null;
      if (rs) {
        rs.disabled = true;
        calRestart(rs.getAttribute("data-cal-restart")).then(function () {
          refreshNotesUI(); renderCalendar();
        }).catch(function (err) { rs.disabled = false; alert("重新启动失败：" + err.message); });
        return;
      }

      var tg = t.closest ? t.closest("[data-cal-toggle]") : null;
      if (tg) {
        var tid = tg.getAttribute("data-cal-toggle");
        if (!NOTES[tid]) return;
        tg.disabled = true;
        calToggle(tid).then(function () { refreshNotesUI(); renderCalendar(); })
          .catch(function (err) { tg.disabled = false; alert("更新失败：" + err.message); });
        return;
      }

      var ed = t.closest ? t.closest("[data-cal-edit]") : null;
      if (ed) { calOpenEdit(ed.getAttribute("data-cal-edit")); return; }

      var del = t.closest ? t.closest("[data-cal-del]") : null;
      if (del) {
        var did = del.getAttribute("data-cal-del");
        if (!confirm("彻底删除这条任务？（不可恢复，历史里也会消失）")) return;
        del.disabled = true;
        apiDelete(did).then(function () {
          if (CAL.editing === did) calCloseEditor();
          refreshNotesUI(); renderCalendar();
        }).catch(function (err) { del.disabled = false; alert("删除失败：" + err.message); });
        return;
      }

      var day = t.closest ? t.closest("[data-cal-day]") : null;
      if (day) { selectDay(day.getAttribute("data-cal-day")); }
    });

    view.addEventListener("keydown", function (e) {
      if (e.key !== "Enter" && e.key !== " ") return;
      if (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT") return;
      var c = e.target.closest ? e.target.closest("[data-cal-day],[data-cal-edit]") : null;
      if (!c) return;
      e.preventDefault();
      if (c.hasAttribute("data-cal-day")) selectDay(c.getAttribute("data-cal-day"));
      else calOpenEdit(c.getAttribute("data-cal-edit"));
    });

    fillProjectOptions();

    var els = calFormEls();
    if (els.save) els.save.addEventListener("click", calSubmit);
    var cancel = document.getElementById("calCancelBtn");
    if (cancel) cancel.addEventListener("click", calCloseEditor);
    var close = document.getElementById("calEditorClose");
    if (close) close.addEventListener("click", calCloseEditor);

    var nb = document.getElementById("calNewBtn");
    if (nb) nb.addEventListener("click", function () { calOpenNew(CAL.sel); });
    var nb2 = document.getElementById("calNewBtn2");
    if (nb2) nb2.addEventListener("click", function () { calOpenNew(CAL.sel); });

    var drop = document.getElementById("calDropBtn");
    if (drop) drop.addEventListener("click", function () {
      if (!CAL.editing) return;
      if (!confirm("放弃这个任务？会移进历史（可随时重新启动）。")) return;
      var id = CAL.editing;
      drop.disabled = true;
      calDrop(id).then(function () {
        drop.disabled = false; calCloseEditor(); refreshNotesUI(); renderCalendar();
      }).catch(function (err) { drop.disabled = false; alert("操作失败：" + err.message); });
    });

    var del2 = document.getElementById("calDelBtn");
    if (del2) del2.addEventListener("click", function () {
      if (!CAL.editing) return;
      if (!confirm("彻底删除这条任务？（不可恢复）")) return;
      var id = CAL.editing;
      del2.disabled = true;
      apiDelete(id).then(function () {
        del2.disabled = false; calCloseEditor(); refreshNotesUI(); renderCalendar();
      }).catch(function (err) { del2.disabled = false; alert("删除失败：" + err.message); });
    });

    var search = document.getElementById("calSearch");
    if (search) search.addEventListener("input", function () { CAL.q = search.value; renderCalList(); });

    var projSel = document.getElementById("calProject");
    if (projSel) projSel.addEventListener("change", function () {
      if (projSel.value !== "__custom") return;
      var name = (window.prompt("给这个项目起个名字（例如：装修、税务）", "") || "").trim();
      if (!name) { projSel.value = "收集箱"; return; }
      ensureProjectOption(name);
      projSel.value = name;
    });

    document.addEventListener("keydown", function (e) {
      if (e.key !== "Escape") return;
      var box = document.getElementById("calEditor");
      if (box && !box.hidden && state.tab === "calendar") calCloseEditor();
    });
  }

