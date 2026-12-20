(function () {
  "use strict";
  var seq = Number(document.body.dataset.seq || 0);
  var $ = function (id) { return document.getElementById(id); };

  var transcript = $("transcript");
  if (transcript) transcript.scrollTop = transcript.scrollHeight;

  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function dim(text) { return el("span", text, "dim"); }

  function online(list) {
    var ul = $("online");
    if (!ul) return;
    ul.replaceChildren();
    list.forEach(function (p) {
      var li = el("li"), a = el("a", p.name || String(p.id));
      a.href = "/player/" + encodeURIComponent(p.id);
      var where = ["(" + p.id + ")"];
      if (p.room) where.push(p.room);
      if (p.lobby === false) where.push("no lobby");
      li.append(a, " ", dim(where.join(" | ")));
      ul.append(li);
    });
    if (!list.length) ul.append(el("li", "nobody", "dim"));
    $("online-count").textContent = "(" + list.length + ")";
  }

  function rooms(list) {
    var ul = $("rooms");
    if (!ul) return;
    var open = {};
    ul.querySelectorAll("details[open] summary").forEach(function (s) { open[s.dataset.room] = true; });
    ul.replaceChildren();
    list.forEach(function (r) {
      var li = el("li"), d = el("details"), s = el("summary", r.mode + " | " + (r.map ? "Map " + r.map : r.name) + " ");
      s.dataset.room = r.name;
      s.append(dim("(" + r.players.length + (r.bots ? "+" + r.bots + " bots" : "") + ")"));
      var inner = el("ul");
      r.players.forEach(function (n, i) {
        var li2 = el("li");
        if (r.player_ids[i]) { var a = el("a", n); a.href = "/player/" + r.player_ids[i]; li2.append(a); }
        else li2.textContent = n;
        inner.append(li2);
      });
      if (!r.players.length) inner.append(el("li", "bots only", "dim"));
      d.open = !!open[r.name];
      d.append(s, inner);
      li.append(d);
      ul.append(li);
    });
    if (!list.length) ul.append(el("li", "no rooms", "dim"));
    $("rooms-count").textContent = "(" + list.length + ")";
  }

  function logUser(e) {
    var td = el("td");
    if (e.avatar_id) {
      var a = el("a", String(e.avatar_id));
      a.href = "/player/" + encodeURIComponent(e.avatar_id);
      td.append(a);
    }
    if (e.account_id && e.account_id !== e.avatar_id) {
      var account = el("a", String(e.account_id));
      account.href = "/player/" + encodeURIComponent(e.account_id);
      td.append(e.avatar_id ? " (account " : "", account, e.avatar_id ? ")" : "");
    }
    if (!e.avatar_id && !e.account_id) td.textContent = "-";
    return td;
  }

  function logLines(entries) {
    var box = $("logtable");
    var table = box && box.querySelector("table");
    if (!table) return;
    var min = Number(box.dataset.level || 0);
    var logger = (box.dataset.logger || "").toLowerCase();
    var text = (box.dataset.q || "").toLowerCase();
    var account = box.dataset.account || "", avatar = box.dataset.avatar || "";
    var user = box.dataset.user || "";
    var users = box.dataset.users === "1";
    entries.forEach(function (e) {
      if (e.levelno < min) return;
      if (logger && String(e.name || "").toLowerCase().indexOf(logger) < 0) return;
      if (text && String(e.message || "").toLowerCase().indexOf(text) < 0) return;
      if ((account || avatar) && !((avatar && String(e.avatar_id || "") === avatar) ||
          (account && String(e.account_id || "") === account))) return;
      if (user && String(e.avatar_id || "") !== user && String(e.account_id || "") !== user) return;
      var tr = el("tr", "", "lvl-" + e.level);
      [e.time, e.level, e.name].forEach(function (t) { tr.append(el("td", t)); });
      if (users) tr.append(logUser(e));
      tr.append(el("td", e.ip || "-"), el("td", e.message));
      table.rows[0].after(tr);
    });
  }

  function tick() {
    fetch("/api/status?since=" + seq, { credentials: "same-origin", cache: "no-store" })
      .then(function (r) {
        if (r.status === 401) { location.href = "/login"; throw new Error("signed out"); }
        return r.json();
      })
      .then(function (d) {
        $("status").textContent = d.line;
        online(d.online);
        rooms(d.rooms);
        logLines(d.log);
        seq = d.seq;
      })
      .catch(function () { $("status").textContent = "server unreachable"; });
  }

  if ($("status") && $("online")) setInterval(tick, 3000);

  document.addEventListener("click", function (ev) {
    var c = ev.target.closest("[data-cmd]");
    if (!c) return;
    ev.preventDefault();
    var line = $("line");
    line.value = c.dataset.cmd + " ";
    line.focus();
  });

  var TOKEN = /\[(?:([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?|-|\/?(?:b|i|u|s|sub|sup))\]/g;
  function bbcode(target, text) {
    target.replaceChildren();
    var stack = [target], pos = 0, m;
    function top() { return stack[stack.length - 1]; }
    function add(str) {
      str.split("\n").forEach(function (part, i) {
        if (i) top().append(el("br"));
        if (part) top().append(part);
      });
    }
    TOKEN.lastIndex = 0;
    while ((m = TOKEN.exec(text))) {
      add(text.slice(pos, m.index));
      pos = TOKEN.lastIndex;
      var tok = m[0].slice(1, -1).toLowerCase();
      if (m[1]) {
        var span = el("span"); span.className = "bbc-" + m[1].toLowerCase(); span.dataset.tag = "span";
        previewColors.add(m[1].toLowerCase());
        top().append(span); stack.push(span);
      } else if (tok === "-" || tok.charAt(0) === "/") {
        var want = tok === "-" ? "span" : tok.slice(1);
        if (stack.some(function (n) { return n.dataset && n.dataset.tag === want; })) {
          while (stack.length > 1) { if (stack.pop().dataset.tag === want) break; }
        }
      } else {
        var node = el(tok); node.dataset.tag = tok; top().append(node); stack.push(node);
      }
    }
    add(text.slice(pos));
  }

  var text = $("mailtext"), title = $("mailtitle"), header = $("mailheader");
  var previewColors = new Set();
  function preview() {
    if (!text) return;
    previewColors = new Set();
    bbcode($("pv-head"), (header.value || title.value));
    bbcode($("pv-text"), text.value);
    var styleEl = $("bbc-colors");
    if (styleEl) {
      var rules = Array.from(previewColors).map(function (c) {
        return ".bbc-" + c + "{color:#" + c + "}";
      }).join("\n");
      styleEl.textContent = rules;
    }
  }
  [text, title, header].forEach(function (f) { if (f) f.addEventListener("input", preview); });

  function wrap(open, close) {
    var a = text.selectionStart, b = text.selectionEnd, v = text.value;
    text.value = v.slice(0, a) + open + v.slice(a, b) + close + v.slice(b);
    text.focus();
    text.setSelectionRange(a + open.length, b + open.length);
    preview();
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest(".toolbar button");
    if (!b || !text) return;
    ev.preventDefault();
    if (b.dataset.wrap) wrap("[" + b.dataset.wrap + "]", "[/" + b.dataset.wrap + "]");
    else if (b.dataset.color) wrap("[" + b.dataset.color + "]", "[-]");
    else if (b.hasAttribute("data-color-pick")) {
      var c = document.querySelector("[data-custom-color]").value.replace("#", "").toUpperCase();
      wrap("[" + c + "]", "[-]");
    }
  });

  document.addEventListener("change", function (ev) {
    var sel = ev.target;
    var m = /^att_kind_(\d+)$/.exec(sel.name || "");
    if (!m) return;
    var list = $("items-" + m[1]), opt = sel.options[sel.selectedIndex];
    var item = document.querySelector('[name="att_item_' + m[1] + '"]'), count = document.querySelector('[name="att_count_' + m[1] + '"]');
    list.replaceChildren();
    item.hidden = !(opt && opt.dataset.id === "1");
    count.hidden = !(opt && opt.value && opt.dataset.stack === "1");
    if (!sel.value || item.hidden) return;
    fetch("/api/items?kind=" + encodeURIComponent(sel.value), { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (rows) {
        rows.forEach(function (r) {
          var o = el("option", r.name); o.value = String(r.id); list.append(o);
        });
      })
      .catch(function () {});
  });

  var prizeOptions = $("prize-options");
  if (prizeOptions) {
    var groups = Array.from(prizeOptions.content.querySelectorAll("optgroup"));
    function setupPrize(row) {
      var item = row.querySelector("select"), amount = row.querySelector("input");
      var kind = el("select"), value = item.dataset.value;
      kind.setAttribute("aria-label", "Prize type");
      row.prepend(kind);
      Array.from(prizeOptions.content.children).forEach(function (option) {
        if (option.tagName === "OPTION") kind.append(option.cloneNode(true));
      });
      kind.value = value;
      groups.forEach(function (group, index) {
        var option = el("option", group.label);
        option.value = "group-" + index;
        kind.append(option);
        if (Array.from(group.children).some(function (o) { return o.value === value; })) {
          kind.value = option.value;
        }
      });
      function updatePrize() {
        var group = groups[kind.value.slice(6)];
        item.replaceChildren();
        if (group) {
          item.append(group.cloneNode(true));
          if (value) item.value = value;
        } else {
          item.append(new Option("", kind.value));
        }
        item.hidden = !group;
        amount.parentElement.hidden = !!group || !kind.value;
        amount.disabled = amount.parentElement.hidden;
        if (kind.value) amount.max = kind.value === "35:0" ? 20000 : 2147483647;
      }
      if (value && !kind.value) {
        kind.append(new Option("Unavailable item " + value, value, true, true));
      }
      kind.addEventListener("change", function () { value = ""; amount.value = 1; updatePrize(); });
      updatePrize();
    }
    document.querySelectorAll("[data-offer] .prize").forEach(setupPrize);
    document.querySelectorAll("[data-tier]").forEach(function (box) {
      var rows = box.querySelectorAll(".prize"), blank = rows[0].cloneNode(true), n = rows.length;
      function removable(row) {
        var button = row.querySelector(".remove-prize");
        if (button) button.addEventListener("click", function () { row.remove(); });
      }
      rows.forEach(function (row) { removable(row); setupPrize(row); });
      box.querySelector(".add-prize").addEventListener("click", function () {
        var row = blank.cloneNode(true), item = row.querySelector("select"), amount = row.querySelector("input");
        item.name = "item_" + box.dataset.tier + "_" + n;
        amount.name = "amount_" + box.dataset.tier + "_" + n++;
        item.dataset.value = "";
        amount.value = 1;
        removable(row);
        setupPrize(row);
        this.before(row);
        row.firstElementChild.focus();
      });
    });
  }

  document.addEventListener("error", function (ev) {
    if (ev.target.matches && ev.target.matches("img.creation")) ev.target.replaceWith(dim("No preview"));
  }, true);

  document.addEventListener("submit", function (ev) {
    var msg = ev.target.dataset.confirm;
    if (msg && !window.confirm(msg)) ev.preventDefault();
  });
})();
