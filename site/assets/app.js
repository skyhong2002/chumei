/* 竹梅前端：主題切換、活動河道篩選、日曆檢視。無相依套件。 */
(function () {
  "use strict";

  function keepDialogFocus(dialog, event) {
    if (event.key !== "Tab") return;
    var controls = Array.from(dialog.querySelectorAll('a[href], button, input, select, textarea, [tabindex]'))
      .filter(function (el) { return !el.disabled && el.tabIndex >= 0 && el.getClientRects().length; });
    if (!controls.length) return;
    var first = controls[0], last = controls[controls.length - 1];
    if (!dialog.contains(document.activeElement) ||
        (event.shiftKey && document.activeElement === first) ||
        (!event.shiftKey && document.activeElement === last)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  }

  // ---- SEO：Canonical 固定為無 query 的正式網址；篩選 query 仍有自己的標題、H1 與預覽文案 ----
  var pageSEO = (function () {
    var title = document.querySelector("title");
    var h1 = document.querySelector("h1");
    var description = document.querySelector('meta[name="description"]');
    var canonical = document.querySelector('link[rel="canonical"]');
    var base = {
      title: title ? title.textContent.trim() : "竹梅活動觀測站",
      h1: h1 ? h1.textContent.trim() : "竹梅活動觀測站",
      description: description ? description.getAttribute("content") || "" : ""
    };
    var baseH1Html = h1 ? h1.innerHTML : "";
    var canonicalHref = (canonical && canonical.getAttribute("href")) ||
      ("https://chumei.observe.tw" + location.pathname);
    canonicalHref = canonicalHref.split("?", 1)[0].split("#", 1)[0];
    if (!canonical) {
      canonical = document.createElement("link");
      canonical.setAttribute("rel", "canonical");
      document.head.appendChild(canonical);
    }
    canonical.setAttribute("href", canonicalHref);

    var KEY_LABEL = {
      q: "搜尋", kind: "內容", follow: "單位", going: "我的活動", school: "學校", campus: "校區",
      platform: "平台", cat: "類型", tag: "標籤", org: "主辦", status: "收錄狀態",
      time: "時間", sort: "排序", dir: "方向", reg: "報名", fee: "費用"
    };
    var VALUE_LABEL = {
      "kind:events": "僅活動貼文", "kind:club": "社團", "kind:gov": "自治組織",
      "kind:dept": "系所", "kind:unit": "校方單位", "kind:bulletin": "公告系統",
      "kind:ext": "校外單位", "follow:on": "已追蹤單位", "going:on": "我會去的活動", "school:nthu": "清大",
      "school:nycu": "陽明交大", "school:nycu-guangfu": "交大校區",
      "school:nycu-yangming": "陽明校區", "school:both": "兩校聯合",
      "campus:nthu-main": "清大校本部", "campus:nthu-nanda": "清大南大校區",
      "campus:nycu-guangfu": "交大光復校區", "campus:nycu-boai": "交大博愛校區",
      "campus:nycu-yangming": "陽明校區", "campus:online": "線上",
      "platform:instagram": "Instagram", "platform:facebook": "Facebook",
      "platform:threads": "Threads", "platform:x": "X", "platform:bulletin": "校園公告",
      "status:covered": "已收錄", "status:uncovered": "尚未收錄",
      "time:24h": "24 小時內", "time:3d": "3 天內", "time:7d": "7 天內",
      "time:30d": "30 天內", "time:upcoming": "未來全部", "time:all": "全部日期",
      "sort:going": "熱門優先", "sort:time": "時間優先", "sort:follow": "追蹤數優先",
      "sort:events": "活動數優先", "sort:updated": "最近更新", "sort:name": "名稱",
      "sort:id": "名錄編號", "dir:asc": "正序", "dir:desc": "倒序",
      "org:official": "校方", "org:department": "系所", "org:club": "社團",
      "org:external": "校外單位", "reg:required": "需報名", "reg:free": "自由入場",
      "fee:free": "免費", "fee:paid": "付費"
    };

    function setMeta(selector, attr, value) {
      var el = document.querySelector(selector);
      if (!el) {
        el = document.createElement("meta");
        var pair = selector.match(/^meta\[(name|property)="([^"]+)"\]$/);
        if (!pair) return;
        el.setAttribute(pair[1], pair[2]);
        document.head.appendChild(el);
      }
      el.setAttribute(attr, value);
    }
    function contextParts() {
      var params = new URLSearchParams(location.search);
      var rows = [];
      params.forEach(function (value, key) {
        if (!KEY_LABEL[key] || !value || value === "all") return;
        var shown = VALUE_LABEL[key + ":" + value] || value;
        rows.push([key, value, key === "q" ? "搜尋「" + shown + "」" : KEY_LABEL[key] + "：" + shown]);
      });
      rows.sort(function (a, b) { return a[0].localeCompare(b[0]) || a[1].localeCompare(b[1]); });
      return rows;
    }
    function refresh(resultSummary) {
      var rows = contextParts();
      var context = rows.map(function (row) { return row[2]; }).join("、");
      // 標題下方的小字只列搜尋與篩選；排序已經顯示在篩選列，不佔標題層級
      var shown = rows.filter(function (row) { return row[0] !== "sort" && row[0] !== "dir"; })
        .map(function (row) { return row[2]; }).join("、");
      var nextTitle = context ? context + "｜" + base.title : base.title;
      var nextH1Html = shown
        ? baseH1Html + '<span class="h1-sub"><span class="sr-only">｜</span>' + esc(shown) + "</span>"
        : baseH1Html;
      var nextDescription = context
        ? base.description + "目前條件：" + context + "。" + (resultSummary || "")
        : base.description;
      document.title = nextTitle;
      if (h1 && h1.innerHTML !== nextH1Html) h1.innerHTML = nextH1Html;
      setMeta('meta[name="description"]', "content", nextDescription);
      setMeta('meta[property="og:title"]', "content", nextTitle);
      setMeta('meta[property="og:description"]', "content", nextDescription);
      setMeta('meta[property="og:url"]', "content", canonicalHref);
      setMeta('meta[name="twitter:title"]', "content", nextTitle);
      setMeta('meta[name="twitter:description"]', "content", nextDescription);
    }
    window.addEventListener("popstate", function () { refresh(); });
    return { refresh: refresh, canonical: canonicalHref, contextParts: contextParts };
  })();
  window.chumeiSEO = pageSEO;
  pageSEO.refresh();

  // ---- 外觀（Appearance，Threads 式子面板）：主題＋字標順序 ----
  (function () {
    function applyTheme(v) {
      var root = document.documentElement;
      try {
        if (v === "auto") { localStorage.removeItem("theme"); }
        else { localStorage.setItem("theme", v); }
      } catch (e) {}
      root.dataset.theme = v === "auto"
        ? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light")
        : v;
      window.dispatchEvent(new CustomEvent("chumei-theme"));
    }
    function applyOrder(o) {
      try {
        if (o === "meichu") localStorage.setItem("brand-order", o);
        else localStorage.removeItem("brand-order");
      } catch (e) {}
      document.querySelectorAll(".brand").forEach(function (b) {
        var chu = b.querySelector(".brand-chu"), mei = b.querySelector(".brand-mei");
        if (!chu || !mei) return;
        if (o === "meichu") b.insertBefore(mei, chu); else b.insertBefore(chu, mei);
      });
    }
    function stored(k, dflt) { try { return localStorage.getItem(k) || dflt; } catch (e) { return dflt; } }
    applyOrder(stored("brand-order", "chumei"));
    // 自動模式下跟隨系統深淺色即時切換
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change", function (e) {
      if (stored("theme", "") === "") {
        document.documentElement.dataset.theme = e.matches ? "dark" : "light";
        window.dispatchEvent(new CustomEvent("chumei-theme"));
      }
    });

    var toggle = document.getElementById("theme-toggle");
    if (!toggle) return;
    var menu = toggle.closest(".nav-more-menu");
    if (!menu) return;
    var CHEV = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6l-6 6"/></svg>';
    var BACK = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l14 0"/><path d="M5 12l6 6"/><path d="M5 12l6 -6"/></svg>';

    var main = document.createElement("div");
    while (menu.firstChild) main.appendChild(menu.firstChild);
    var open = document.createElement("button");
    open.className = "appear-open";
    open.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" class="mi" aria-hidden="true"><path d="M12 21a9 9 0 0 1 0 -18c4.97 0 9 3.582 9 8c0 1.06 -.474 2.078 -1.318 2.828c-.844 .75 -1.989 1.172 -3.182 1.172h-2.5a2 2 0 0 0 -1 3.75a1.3 1.3 0 0 1 -1 2.25"/><circle cx="7.5" cy="10.5" r="1"/><circle cx="12" cy="7.5" r="1"/><circle cx="16.5" cy="10.5" r="1"/></svg><span>外觀</span>' + CHEV;
    main.replaceChild(open, main.querySelector("#theme-toggle"));

    function seg(key, opts, cur) {
      return '<div class="appear-seg" data-key="' + key + '">' + opts.map(function (o) {
        return '<button data-v="' + o[0] + '" aria-pressed="' + (o[0] === cur) + '">' + o[1] + "</button>";
      }).join("") + "</div>";
    }
    var appear = document.createElement("div");
    appear.hidden = true;
    appear.innerHTML =
      '<div class="appear-head"><button class="appear-back" aria-label="返回">' + BACK + "</button><strong>外觀</strong></div>" +
      '<div class="appear-label">主題</div>' +
      seg("theme", [["light", "淺色"], ["dark", "深色"], ["auto", "自動"]], stored("theme", "auto")) +
      '<div class="appear-label">字標順序</div>' +
      seg("order", [["chumei", "竹梅"], ["meichu", "梅竹"]], stored("brand-order", "chumei"));
    menu.appendChild(main); menu.appendChild(appear);

    menu.addEventListener("click", function (ev) {
      if (ev.target.closest(".appear-open")) { main.hidden = true; appear.hidden = false; return; }
      if (ev.target.closest(".appear-back")) { appear.hidden = true; main.hidden = false; return; }
      var b = ev.target.closest(".appear-seg button");
      if (!b) return;
      var host = b.closest(".appear-seg");
      host.querySelectorAll("button").forEach(function (x) {
        x.setAttribute("aria-pressed", String(x === b));
      });
      if (host.dataset.key === "theme") applyTheme(b.dataset.v);
      else applyOrder(b.dataset.v);
    });
    // 收合更多選單時回到主選單視圖
    var more = menu.closest("details.nav-more");
    if (more) more.addEventListener("toggle", function () {
      if (!more.open) { appear.hidden = true; main.hidden = false; }
    });
  })();

  // ---- 導覽：一份有序清單同時決定桌機側欄的額外項目與「更多」選單（含 icon） ----
  (function () {
    var nav = document.querySelector(".site-nav");
    var more = nav && nav.querySelector(".nav-more");
    var menu = more && more.querySelector(".nav-more-menu");
    if (!nav || !more || !menu) return;
    var SVG_OPEN = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">';
    var ICON = {
      user: '<path d="M8 7a4 4 0 1 0 8 0a4 4 0 0 0 -8 0"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
      settings: '<path d="M10.325 4.317c.426 -1.756 2.924 -1.756 3.35 0a1.724 1.724 0 0 0 2.573 1.066c1.543 -.94 3.31 .826 2.37 2.37a1.724 1.724 0 0 0 1.065 2.572c1.756 .426 1.756 2.924 0 3.35a1.724 1.724 0 0 0 -1.066 2.573c.94 1.543 -.826 3.31 -2.37 2.37a1.724 1.724 0 0 0 -2.572 1.065c-.426 1.756 -2.924 1.756 -3.35 0a1.724 1.724 0 0 0 -2.573 -1.066c-1.543 .94 -3.31 -.826 -2.37 -2.37a1.724 1.724 0 0 0 -1.065 -2.572c-1.756 -.426 -1.756 -2.924 0 -3.35a1.724 1.724 0 0 0 1.066 -2.573c-.94 -1.543 .826 -3.31 2.37 -2.37c1 .608 2.296 .07 2.572 -1.065z"/><path d="M9 12a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"/>',
      bell: '<path d="M10 5a2 2 0 0 1 4 0a7 7 0 0 1 4 6v3l2 2H4l2-2v-3a7 7 0 0 1 4-6"/><path d="M9 19a3 3 0 0 0 6 0"/>',
      flag: '<path d="M5 5a5 5 0 0 1 7 0a5 5 0 0 0 7 0v9a5 5 0 0 1 -7 0a5 5 0 0 0 -7 0v-9z"/><path d="M5 21v-7"/>',
      db: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v6c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 11v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6"/>',
      rss: '<path d="M5 19m-1 0a1 1 0 1 0 2 0a1 1 0 1 0 -2 0"/><path d="M4 4a16 16 0 0 1 16 16"/><path d="M4 11a9 9 0 0 1 9 9"/>',
      status: '<path d="M3 12h4l2.5-6l5 12l2.5-6h4"/>',
      info: '<path d="M3 12a9 9 0 1 0 18 0a9 9 0 0 0 -18 0"/><path d="M12 9h.01"/><path d="M11 12h1v4h1"/>',
      gift: '<rect x="3" y="8" width="18" height="4" rx="1"/><path d="M12 8v13"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/><path d="M7.5 8a2.5 2.5 0 1 1 4.5-2v2"/><path d="M16.5 8a2.5 2.5 0 1 0-4.5-2v2"/>',
      logout: '<path d="M14 8v-2a2 2 0 0 0 -2 -2h-7a2 2 0 0 0 -2 2v12a2 2 0 0 0 2 2h7a2 2 0 0 0 2 -2v-2"/><path d="M9 12h12"/><path d="M18 9l3 3l-3 3"/>'
    };
    function svg(name, cls) {
      return SVG_OPEN.replace('aria-hidden="true">', 'class="' + (cls || "") + '" aria-hidden="true">') + ICON[name] + "</svg>";
    }
    // 順序＝顯示順序。desktop:true 的會拉到桌機側欄（選單裡改為手機專屬）
    var ITEMS = [
      { href: "/notify/", label: "App 通知", icon: "bell", desktop: true, desktopOrder: 1 },
      { href: "/submit/", label: "回報活動", icon: "flag", desktop: true, desktopOrder: 3 },
      { href: "/source/", label: "資料來源", icon: "db", desktop: true, desktopOrder: 4 },
      { href: "/subscribe/", label: "訂閱管道", icon: "rss", desktop: true, desktopOrder: 2 },
      { href: "/status/", label: "系統狀態", icon: "status" },
      { href: "/about/", label: "關於竹梅", icon: "info" },
      { href: "/contribute/", label: "貢獻", icon: "gift" },
      { href: "/account/", label: "登入／帳號", icon: "user", desktop: true, desktopOrder: 5, account: true }
    ];
    // 桌機側欄：依序插在「更多」前面
    // 首頁殼層已靜態放了同一組項目（避免載入時側欄跳動）：先清掉再照清單重建，內容相同不會跳
    nav.querySelectorAll(".nav-desktop-extra").forEach(function (a) { a.remove(); });
    ITEMS.filter(function (it) { return it.desktop; }).sort(function (a, b) {
      return a.desktopOrder - b.desktopOrder;
    }).forEach(function (it) {
      var a = document.createElement("a");
      a.className = "nav-item nav-desktop-extra" + (it.href === "/account/" ? " nav-account-entry" : "");
      a.href = it.href;
      if (it.account) a.setAttribute("data-account-link", "");
      a.innerHTML = svg(it.icon) + '<span class="nav-label">' + it.label + "</span>";
      nav.insertBefore(a, more);
    });
    // 「更多」選單：清掉靜態項目，照清單重建（外觀按鈕保留在最後）
    var container = menu.querySelector(":scope > div") || menu;
    container.querySelectorAll("a").forEach(function (a) { a.remove(); });
    var tail = container.querySelector(".appear-open, #theme-toggle");
    function menuItem(it) {
      var a = document.createElement("a");
      a.href = it.href;
      a.className = it.desktop ? "nav-mobile-extra" : "";
      if (it.account) a.setAttribute("data-account-link", "");
      a.innerHTML = svg(it.icon, "mi") + "<span>" + it.label + "</span>";
      return a;
    }
    function logoutItem() {
      var form = document.createElement("form");
      form.method = "post";
      form.action = "/auth/logout";
      form.className = "nav-logout";
      var button = document.createElement("button");
      button.type = "submit";
      button.innerHTML = svg("logout", "mi") + "<span>登出</span>";
      form.appendChild(button);
      return form;
    }
    ITEMS.forEach(function (it) { container.insertBefore(menuItem(it), tail); });
    fetch("/auth/me", { credentials: "same-origin" }).then(function (r) {
      return r.ok ? r.json() : null;
    }).then(function (data) {
      if (!data || !data.authenticated) return;
      var user = data.user || {};
      var profileUrl = user.profileUrl;
      var handle = String(user.handle || "").replace(/^@/, "");
      var displayName = String(user.displayName || handle || "竹梅使用者");
      var initial = Array.from(displayName.trim())[0] || "竹";
      var avatarUrl = String(user.avatarUrl || "");
      // 手機頂欄：登入後在搜尋旁邊放頭像，首屏就看得出已登入
      var header = document.querySelector(".site-header");
      if (header && !header.querySelector(".topbar-account")) {
        var top = document.createElement("a");
        top.className = "topbar-account";
        top.href = "/account/";
        top.setAttribute("aria-label", (handle ? "@" + handle : displayName) + " 的帳號設定");
        top.innerHTML = '<span class="nav-account-avatar" aria-hidden="true"></span>';
        var topAvatar = top.firstChild;
        topAvatar.textContent = initial;
        if (avatarUrl) {
          var topImg = document.createElement("img");
          topImg.alt = "";
          topImg.referrerPolicy = "no-referrer";
          topImg.src = avatarUrl;
          topImg.addEventListener("error", function () { topImg.remove(); }, { once: true });
          topAvatar.appendChild(topImg);
        }
        header.appendChild(top);
      }
      document.querySelectorAll('[data-account-link], .site-nav a[href="/account/"], .nav-more-menu a[href="/account/"]').forEach(function (a) {
        var label = a.querySelector("[data-account-label]") || a.querySelector(".nav-label") || a.querySelector("span");
        if (label) label.textContent = handle ? "@" + handle : "帳號";
        var oldIcon = a.querySelector("svg");
        if (oldIcon) {
          var avatar = document.createElement("span");
          avatar.className = "nav-account-avatar" + (oldIcon.classList.contains("mi") ? " mi" : "");
          avatar.setAttribute("aria-hidden", "true");
          avatar.textContent = initial;
          if (avatarUrl) {
            var img = document.createElement("img");
            img.alt = "";
            img.referrerPolicy = "no-referrer";
            img.src = avatarUrl;
            img.addEventListener("error", function () { img.remove(); }, { once: true });
            avatar.appendChild(img);
          }
          oldIcon.replaceWith(avatar);
        }
        if (handle) a.setAttribute("aria-label", "@" + handle + " 的帳號");
        if (profileUrl) a.href = profileUrl;
      });
      if (profileUrl) {
        var after = container.querySelector('a[href="' + profileUrl + '"]');
        var settings = menuItem({ href: "/account/", label: "帳號設定", icon: "settings" });
        if (after && after.parentNode) after.parentNode.insertBefore(settings, after.nextSibling);
        else container.insertBefore(settings, tail);
      }
      container.insertBefore(logoutItem(), tail);
    }).catch(function () {});
  })();

  // ---- 貼文全文：長文預設摺疊 6 行，按「顯示全文」展開 ----
  document.addEventListener("click", function (ev) {
    var t = ev.target.closest(".feed-text-toggle");
    if (!t) return;
    var text = t.previousElementSibling;
    if (!text || !text.classList.contains("feed-text")) return;
    var open = text.classList.toggle("expanded");
    t.textContent = open ? "收合" : "顯示全文";
  });

  // ---- 分享：一律直接複製網址（不開系統分享面板、不跳選單），複製完用提示條說一聲 ----
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? resolve() : reject(new Error("copy")); } catch (e) { reject(e); }
      ta.remove();
    });
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest(".btn-share, .profile-share");
    if (!b) return;
    ev.preventDefault();
    var url = b.dataset.url || location.href;
    copyText(url).then(function () {
      b.classList.add("copied");
      setTimeout(function () { b.classList.remove("copied"); }, 1500);
      if (window.chumeiToast) window.chumeiToast("已複製連結");
    }).catch(function () {
      if (window.chumeiToast) window.chumeiToast("無法複製，網址：" + url);
    });
  });

  // ---- 導覽：當前頁高亮；details 彈出選單點外自動收合 ----
  (function () {
    var path = location.pathname;
    document.querySelectorAll(".site-nav a.nav-item").forEach(function (a) {
      var h = a.getAttribute("href");
      if (h === "/" ? path === "/" : path.indexOf(h) === 0) a.setAttribute("aria-current", "page");
    });
    document.addEventListener("click", function (e) {
      document.querySelectorAll("details.feed-filters[open], details.nav-more[open], details.col-picker[open], details.addcol[open]").forEach(function (d) {
        // 手機上 .filters 內的篩選是行內展開（非 popover），不做點外收合
        if (window.innerWidth <= 700 && d.classList.contains("feed-filters") && d.closest(".filters")) return;
        if (!d.contains(e.target)) d.open = false;
      });
    });
    // 欄位篩選面板：欄是捲動容器（overflow-x:clip / overflow-y:auto），
    // 絕對定位的面板會被裁掉 → 改用 fixed 並依 summary 位置擺放、夾回視窗內。
    (function () {
      var openMenu = null, openSummary = null;
      function place() {
        if (!openMenu || !openSummary) return;
        var r = openSummary.getBoundingClientRect();
        var w = openMenu.offsetWidth;
        var left = Math.min(Math.max(12, r.left), Math.max(12, window.innerWidth - w - 12));
        openMenu.style.position = "fixed";
        openMenu.style.left = left + "px";
        openMenu.style.top = Math.round(r.bottom + 6) + "px";
        openMenu.style.maxHeight = Math.max(200, window.innerHeight - r.bottom - 24) + "px";
        openMenu.style.overflowY = "auto";
      }
      function clear(menu) {
        if (!menu) return;
        menu.style.position = menu.style.left = menu.style.top = "";
        menu.style.maxHeight = menu.style.overflowY = "";
      }
      document.addEventListener("toggle", function (e) {
        var d = e.target;
        if (!d || !d.classList || !d.classList.contains("col-picker")) return;
        if (!d.open) {
          if (d.querySelector(".col-picker-menu") === openMenu) { clear(openMenu); openMenu = openSummary = null; }
          return;
        }
        clear(openMenu);
        openMenu = d.querySelector(".col-picker-menu");
        openSummary = d.querySelector("summary");
        place();
      }, true);
      window.addEventListener("resize", place);
      // 欄內捲動時跟著移動（面板錨在欄頭上）
      document.addEventListener("scroll", place, true);
    })();

    // 篩選 popover 打開時夾回可視範圍：錨點靠左時右對齊的面板會伸進固定左欄／視窗外
    document.addEventListener("toggle", function (e) {
      var d = e.target;
      if (!d || !d.classList || !d.classList.contains("feed-filters") || !d.open) return;
      var panel = d.querySelector(".feed-filters-panel");
      if (!panel || getComputedStyle(panel).position !== "absolute") return;
      panel.style.transform = "";
      var r = panel.getBoundingClientRect();
      var minLeft = 14, maxRight = window.innerWidth - 14;
      var header = document.querySelector(".site-header");
      if (window.innerWidth > 699 && header) minLeft = header.getBoundingClientRect().right + 14;
      var shift = 0;
      if (r.left < minLeft) shift = minLeft - r.left;
      else if (r.right > maxRight) shift = maxRight - r.right;
      if (shift) panel.style.transform = "translateX(" + shift + "px)";
    }, true);
  })();

  // 桌機欄板：右邊還有欄位時，右緣淡出提示可以橫向捲動
  (function () {
    function check(deck) {
      deck.classList.toggle("more-right", deck.scrollLeft + deck.clientWidth < deck.scrollWidth - 4);
    }
    function checkAll() { document.querySelectorAll(".feed-cols").forEach(check); }
    document.addEventListener("scroll", function (ev) {
      if (ev.target.classList && ev.target.classList.contains("feed-cols")) check(ev.target);
    }, true);
    window.addEventListener("resize", checkAll);
    window.addEventListener("load", checkAll);
    if (window.MutationObserver) {
      var feed = document.getElementById("post-feed");
      if (feed) new MutationObserver(checkAll).observe(feed, { childList: true, subtree: false });
    }
  })();

  // Shared compact index; history is fetched only when a view needs it.
  var eventIndexPromise;
  // 讀 /data/*.json：非 2xx、逾時、斷線、格式錯誤都轉成帶 kind 的錯誤，畫面才說得出原因
  function fetchDataJSON(url) {
    var ctrl = typeof AbortController === "function" ? new AbortController() : null;
    var timer = ctrl && setTimeout(function () { ctrl.abort(); }, 20000);
    function fail(kind, status) {
      var err = new Error(url + " " + kind); err.kind = kind; err.status = status; return err;
    }
    return fetch(url, ctrl ? { signal: ctrl.signal } : undefined).then(function (r) {
      if (!r.ok) throw fail("http", r.status);
      return r.json().catch(function () { throw fail("parse"); });
    }, function (e) {
      throw fail(e && e.name === "AbortError" ? "timeout" : "network");
    }).finally(function () { if (timer) clearTimeout(timer); });
  }
  var fetchEventJSON = fetchDataJSON;

  // 社群網址的帳號名稱：facebook.com/NCTUBG → NCTUBG
  function linkHandle(url) {
    try {
      var u = new URL(url);
      var part = u.pathname.split("/").filter(Boolean)[0] || "";
      if (part === "profile.php") part = u.searchParams.get("id") || "";
      var handle = decodeURIComponent(part).replace(/^@/, "").replace(/-\d{6,}$/, "");
      return handle.length > 20 ? handle.slice(0, 19) + "…" : handle;
    } catch (e) { return ""; }
  }
  // 空狀態：說明原因並給一個下一步
  // 線條排序圖示（↕ 在 Apple 裝置會被畫成 emoji）
  function sortIcon(dir) {
    var d = dir === "asc" ? "M6 10V2.5M3 5.5l3-3 3 3" : dir === "desc" ? "M6 2v7.5M3 6.5l3 3 3-3" : "M3.5 4.5 6 2l2.5 2.5M3.5 7.5 6 10l2.5-2.5";
    return '<svg class="sort-ico" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="' + d +
      '" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  }
  function emptyState(title, body, href, action) {
    return '<div class="empty-state"><p class="empty-state-title">' + esc(title) + "</p>" +
      '<p class="empty-state-body">' + esc(body) + "</p>" +
      (href ? '<a class="btn" href="' + esc(href) + '">' + esc(action) + "</a>" : "") + "</div>";
  }
  // 手機版：第一列以外的篩選收進「更多篩選」，按鈕上顯示已套用幾個條件
  function collapsibleFilters(el, activeCount) {
    if (!el) return null;
    var rows = el.querySelectorAll(":scope > .filter-row");
    if (rows.length < 2) return null;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fchip filters-toggle";
    btn.setAttribute("aria-expanded", "false");
    rows[0].after(btn);
    el.classList.add("filters-collapsible", "is-collapsed");
    function update() {
      var n = activeCount();
      btn.textContent = (el.classList.contains("is-collapsed") ? "更多篩選" : "收合篩選") + (n ? "（" + n + "）" : "");
    }
    btn.addEventListener("click", function () {
      el.classList.toggle("is-collapsed");
      btn.setAttribute("aria-expanded", String(!el.classList.contains("is-collapsed")));
      update();
    });
    update();
    return { update: update };
  }

  // ---- 資料載入狀態：慢的時候顯示「載入中」，失敗時說明原因並提供重試 ----
  function loadErrorReason(err) {
    var kind = err && err.kind;
    if (kind === "http") return "伺服器暫時沒有回應";
    if (kind === "timeout") return "連線逾時";
    if (kind === "network") return "網路連線中斷";
    if (kind === "parse") return "收到的資料不完整";
    return "發生未預期的錯誤";
  }
  function dataStatus(anchor, what, opts) {
    opts = opts || {};
    var box = null, settled = false;
    function place(html, cls, role) {
      if (!anchor || !anchor.parentNode) return;
      if (!box) { box = document.createElement("div"); anchor.parentNode.insertBefore(box, anchor); }
      box.className = "data-status " + cls;
      box.setAttribute("role", role);
      box.innerHTML = html;
    }
    document.body.classList.add("data-pending");
    var timer = setTimeout(function () {
      if (settled) return;
      place('<span class="data-spinner" aria-hidden="true"></span><span>正在載入最新' + what + "…</span>", "is-loading", "status");
    }, 250);
    return {
      done: function () {
        settled = true; clearTimeout(timer);
        document.body.classList.remove("data-pending");
        if (box) { box.remove(); box = null; }
      },
      fail: function (err) {
        settled = true; clearTimeout(timer);
        document.body.classList.remove("data-pending");
        document.body.classList.add("data-failed");
        place('<div class="data-status-text"><strong>' + what + "暫時載入不了</strong>" +
          "<span>" + loadErrorReason(err) + "。" + (opts.fallback || "") +
          "</span>" + (err && err.status ? '<details class="data-status-more"><summary>詳細資訊</summary>伺服器回應代碼 ' + err.status + "</details>" : "") + "</div>" +
          '<button type="button" class="btn data-retry">重新載入</button>', "is-error", "alert");
        box.querySelector(".data-retry").addEventListener("click", function () { location.reload(); });
      }
    };
  }
  function loadEventIndex() {
    if (!eventIndexPromise) eventIndexPromise = fetchEventJSON("/data/events-index.json").catch(function (err) {
      eventIndexPromise = null;
      throw err;
    });
    return eventIndexPromise;
  }
  function loadEventArchive(bundle) {
    if (!bundle.archive_url) return Promise.resolve(bundle);
    if (!bundle.archivePromise) bundle.archivePromise = fetchEventJSON(bundle.archive_url).then(function (data) {
      var seen = {};
      bundle.events.forEach(function (e) { seen[e.id] = true; });
      data.events.forEach(function (e) { if (!seen[e.id]) { bundle.events.push(e); seen[e.id] = true; } });
      bundle.events.sort(function (a, b) { return a.start_at.localeCompare(b.start_at); });
      bundle.archive_url = null;
      return bundle;
    }).catch(function (err) { bundle.archivePromise = null; throw err; });
    return bundle.archivePromise;
  }
  function archiveStatus(host, retry, failed) {
    var status = host.previousElementSibling;
    if (!status || !status.classList.contains("archive-status")) {
      status = document.createElement("p");
      status.className = "archive-status";
      status.setAttribute("role", "status");
      host.parentNode.insertBefore(status, host);
    }
    status.textContent = failed ? "歷史活動載入失敗。" : "正在載入歷史活動…";
    if (failed) {
      var button = document.createElement("button");
      button.textContent = "重試";
      button.addEventListener("click", retry);
      status.appendChild(button);
    }
    return status;
  }

  // ---- 手機全域搜尋（Threads 式）：頂欄右上 🔍 → 全螢幕搜尋層（單位＋活動） ----
  (function () {
    var header = document.querySelector(".site-header");
    if (!header) return;
    var SVGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">';
    // 殼層裡已有靜態按鈕（首頁）就直接接手，沒有才建
    var btn = header.querySelector(".topbar-search");
    if (!btn) {
      btn = document.createElement("button");
      btn.className = "topbar-search";
      btn.setAttribute("aria-label", "搜尋");
      btn.innerHTML = SVGO + '<path d="M10 10m-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"/><path d="M21 21l-6 -6"/></svg>';
      header.appendChild(btn);
    }
    // 桌機/平板：側欄導覽也要有搜尋入口（手機用右上角的 🔍）
    var navSearch = null;
    var nav = header.querySelector(".site-nav");
    if (nav) navSearch = nav.querySelector(".nav-search");
    if (nav && !navSearch) {
      navSearch = document.createElement("button");
      navSearch.className = "nav-item nav-search";
      navSearch.setAttribute("aria-label", "搜尋");
      navSearch.innerHTML = SVGO + '<path d="M10 10m-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0"/><path d="M21 21l-6 -6"/></svg>' +
        '<span class="nav-label">搜尋</span>';
      var anchor = nav.querySelector(".nav-desktop-extra") || nav.querySelector(".nav-more");
      if (anchor) nav.insertBefore(navSearch, anchor);
      else nav.appendChild(navSearch);
    }

    var sdata = null, ov = null, sT, searchOpener = null;
    function loadData() {
      if (sdata) return Promise.resolve(sdata);
      return Promise.all([
        loadEventIndex().then(loadEventArchive),
        fetch("/data/sources.json").then(function (r) { return r.json(); }).catch(function () { return null; })
      ]).then(function (rs) {
        sdata = { events: rs[0].events, orgs: ((rs[1] || {}).entries) || [] };
        return sdata;
      });
    }
    function evSchool(e) {
      return /nthu/.test(e.campus || "") ? "nthu" : /nycu|yangming/.test(e.campus || "") ? "nycu" : "";
    }
    function results(q) {
      var body = ov.querySelector(".search-ov-body");
      q = q.trim().toLowerCase();
      ov.classList.toggle("has-query", !!q);
      if (!q) { body.innerHTML = ""; return; }
      if (!sdata) { body.innerHTML = '<p class="empty">載入中…</p>'; return; }
      var orgs = sdata.orgs.filter(function (o) { return o.name.toLowerCase().indexOf(q) !== -1; }).slice(0, 6);
      var now = Date.now();
      var evs = sdata.events.filter(function (e) { return e.title.toLowerCase().indexOf(q) !== -1; });
      evs.sort(function (a, b) {
        var ta = new Date(a.start_at).getTime(), tb = new Date(b.start_at).getTime();
        var fa = ta >= now, fb = tb >= now;
        if (fa !== fb) return fa ? -1 : 1;   // 未來的排前
        return fa ? ta - tb : tb - ta;       // 未來近→遠；過去新→舊
      });
      evs = evs.slice(0, 10);
      var html = "";
      if (orgs.length) {
        html += '<p class="sr-sec">社團與單位</p>' + orgs.map(function (o) {
          var av = o.avatar
            ? '<img class="sr-avatar" src="' + esc(o.avatar) + '" alt="">'
            : '<span class="sr-avatar src-avatar-fallback av-' + esc(o.school) + '">' + esc(o.name.charAt(0)) + "</span>";
          return '<a class="sr-org" href="/org/' + o.id + '/">' + av +
            '<span class="sr-org-main"><strong>' + esc(o.name) + "</strong>" +
            '<span class="sub">' + (o.events ? o.events + " 場活動" : "尚無收錄活動") + "</span></span></a>";
        }).join("");
      }
      if (evs.length) {
        html += '<p class="sr-sec">活動</p><div class="col-agd">' + evs.map(function (e) {
          var d = new Date(e.start_at);
          var sc = evSchool(e);
          return '<a class="agd-ev' + (sc ? " ev-" + sc : "") + '" href="/event/' + e.id + '/">' +
            '<span class="agd-when">' + (d.getMonth() + 1) + "/" + d.getDate() + "</span>" +
            '<span class="agd-main"><span class="agd-title">' + esc(e.title) + "</span>" +
            '<span class="agd-meta">' + schoolTag(sc) + esc(e.venue || "") + "</span></span></a>";
        }).join("") + "</div>";
      }
      html += '<a class="sr-more" href="/events/?q=' + encodeURIComponent(q) + '">在活動總覽搜尋「' + esc(q) + '」→</a>';
      if (!orgs.length && !evs.length) {
        html = '<div class="empty-state"><p class="empty-state-title">找不到「' + esc(q) + '」</p>' +
          '<p class="empty-state-body">換個說法試試，例如社團簡稱、活動類型或地點；活動總覽也會一起比對說明文字。</p>' +
          '<div class="empty-state-actions"><a class="btn btn-primary" href="/events/?time=all&q=' + encodeURIComponent(q) + '">在活動總覽裡找</a>' +
          '<a class="btn" href="/submit/">回報漏掉的活動</a></div></div>';
      }
      body.innerHTML = html;
    }
    function close() {
      if (!ov) return;
      ov.remove(); ov = null;
      document.body.style.overflow = "";
      if (searchOpener && searchOpener.isConnected) searchOpener.focus();
    }
    function openSearch() {
      if (ov) return;
      searchOpener = document.activeElement;
      ov = document.createElement("div");
      ov.className = "search-ov";
      ov.setAttribute("role", "dialog");
      ov.setAttribute("aria-modal", "true");
      ov.setAttribute("aria-label", "全站搜尋");
      ov.innerHTML = '<div class="search-ov-bar">' +
        '<input type="search" placeholder="搜尋社團、單位、活動…" aria-label="全站搜尋">' +
        '<button class="search-ov-cancel">取消</button></div>' +
        '<div class="search-ov-body"></div>';
      document.body.appendChild(ov);
      document.body.style.overflow = "hidden";
      var input = ov.querySelector("input");
      input.focus();
      loadData().then(function () { if (ov && input.value) results(input.value); }).catch(function () {
        if (ov) ov.querySelector(".search-ov-body").innerHTML = '<p class="empty">搜尋資料載入失敗，請關閉後重試。</p>';
      });
      input.addEventListener("input", function () {
        clearTimeout(sT);
        ov.classList.toggle("has-query", !!input.value.trim());
        if (!input.value.trim()) { results(""); return; }
        sT = setTimeout(function () { if (ov) results(input.value); }, 120);
      });
      ov.querySelector(".search-ov-cancel").addEventListener("click", close);
      ov.addEventListener("keydown", function (e) {
        if (e.key === "Escape") { e.preventDefault(); close(); }
        else keepDialogFocus(ov, e);
      });
    }
    btn.addEventListener("click", openSearch);
    if (navSearch) navSearch.addEventListener("click", openSearch);
    // 桌機常用快捷：⌘K / Ctrl+K
    document.addEventListener("keydown", function (e) {
      if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        openSearch();
      }
    });
  })();

  // 更多篩選：舊式行內摺疊才在桌機自動展開；.feed-filters popover 一律預設收合
  (function () {
    var mf = document.getElementById("more-filters");
    if (!mf || mf.classList.contains("feed-filters")) return;
    if (window.innerWidth > 700) mf.open = true;
    window.addEventListener("resize", function () {
      if (window.innerWidth > 700) mf.open = true;
    });
  })();

  // 限動資料/燈箱的共享介面：首頁「限時動態」欄也要用（須在提前 return 前賦值）
  var storyShare = { data: null, failed: false, open: null, hooks: [] };

  var listEl = document.getElementById("event-list");
  var calEl = document.getElementById("cal-months");
  window.chumeiEventActive = function (e) { return eventHasNotEnded(e); };
  initKeptForms();
  initDetailTiming();
  initSoon();
  var mealEmpty = document.getElementById("meal-empty");
  if (mealEmpty) {
    document.querySelectorAll(".meal-row").forEach(function (row) {
      if (Date.parse(row.dataset.expires) <= Date.now()) row.remove();
    });
    mealEmpty.hidden = !!document.querySelector(".meal-row");
  }
  initStories();
  initSources();
  initFeed();
  if (!listEl && !calEl) return;

  var eventStatus = dataStatus(document.querySelector("main .filters") || listEl || calEl, "活動資料", {
    fallback: "下方是稍早整理的版本，篩選與搜尋要等資料載入後才能使用。"
  });
  // 桌機月曆：伺服器先畫的是議程列表；載入中改放同尺寸的月曆骨架，失敗時才露出議程
  var calSkeleton = null;
  if (calEl && window.innerWidth > 700) {
    calSkeleton = document.createElement("div");
    calSkeleton.className = "cal-skeleton";
    calSkeleton.setAttribute("aria-hidden", "true");
    calSkeleton.innerHTML = new Array(36).join("<span></span>");
    calEl.parentNode.insertBefore(calSkeleton, calEl);
    calEl.hidden = true;
  }
  function endSkeleton() { if (calSkeleton) { calSkeleton.remove(); calEl.hidden = false; calSkeleton = null; } }
  loadEventIndex()
    .then(function (bundle) {
      endSkeleton();
      eventStatus.done();
      if (listEl) initList(bundle);
      if (calEl) initCalendar(bundle);
    })
    .catch(function (err) {
      console.error("chumei init failed:", err);
      endSkeleton();
      eventStatus.fail(err);
      var el = listEl || calEl;
      // SSR 已預渲染預設檢視；抓不到 events.json 就留著靜態內容
      if (!el.firstElementChild) el.innerHTML = '<p class="empty">目前沒有可顯示的活動。</p>';
    });

  // ---- 首頁貼文河道 ----
  function initFeed() {
    var feed = document.getElementById("post-feed");
    if (!feed) return;
    // 貼文右上角的平台標誌（Simple Icons）；公告頁與官方 API 用訂閱源符號
    var PLAT_ICON = {
      instagram: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"/></svg>',
      facebook: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9.101 23.691v-7.98H6.627v-3.667h2.474v-1.58c0-4.085 1.848-5.978 5.858-5.978.401 0 .955.042 1.468.103a8.68 8.68 0 0 1 1.141.195v3.325a8.623 8.623 0 0 0-.653-.036 26.805 26.805 0 0 0-.733-.009c-.707 0-1.259.096-1.675.309a1.686 1.686 0 0 0-.679.622c-.258.42-.374.995-.374 1.752v1.297h3.919l-.386 2.103-.287 1.564h-3.246v8.245C19.396 23.238 24 18.179 24 12.044c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.628 3.874 10.35 9.101 11.647Z"/></svg>',
      threads: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.263 11.097c-.03-3.486-1.92-5.586-5.111-5.586-2.13 0-3.922.963-4.863 2.499l2.062 1.438c.535-.843 1.272-1.543 2.628-1.543 1.528 0 2.318.85 2.544 2.431a15 15 0 0 0-2.236-.173c-4.125 0-6.068 1.867-6.068 4.336s1.943 3.99 4.804 3.99c3.139 0 5.013-2.115 5.781-4.735.798.361 1.348 1.204 1.348 2.47 0 3.387-3.907 5.232-7.22 5.232-4.885 0-8.077-3.207-8.077-8.424 0-6.392 4.223-10.487 9.9-10.487 3.808 0 5.69 1.671 6.97 3.914l2.108-1.475C21.44 2.078 18.331 0 13.663 0 6.227 0 1.168 5.277 1.168 12.934c0 7 4.953 11.066 10.856 11.066 4.878 0 9.809-2.846 9.809-7.716 0-2.545-1.46-4.231-3.569-5.187m-6.33 4.855c-1.077 0-2.026-.512-2.026-1.453 0-1.483 1.822-1.934 3.606-1.934.678 0 1.34.045 1.927.173-.422 1.927-1.671 3.215-3.508 3.214Z"/></svg>',
      x: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z"/></svg>',
      bulletin: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19.199 24C19.199 13.467 10.533 4.8 0 4.8V0c13.165 0 24 10.835 24 24h-4.801zM3.291 17.415c1.814 0 3.293 1.479 3.293 3.295 0 1.813-1.485 3.29-3.301 3.29C1.47 24 0 22.526 0 20.71s1.475-3.294 3.291-3.295zM15.909 24h-4.665c0-6.169-5.075-11.245-11.244-11.245V8.09c8.727 0 15.909 7.184 15.909 15.91z"/></svg>'
    };
    PLAT_ICON.api = PLAT_ICON.bulletin;
    // 拉丁字前留一個空格：「陽明游泳社的 Instagram 主頁」
    var PLAT_PAGE = { instagram: " Instagram 主頁", facebook: " Facebook 粉專", threads: " Threads 主頁", x: " X 主頁", bulletin: "公告頁", api: "官方網站" };

    var feedStatus = dataStatus(feed, "貼文", { fallback: "下方是稍早整理的貼文，篩選要等資料載入後才能使用。" });
    fetchDataJSON("/data/posts.json").then(function (data) {
      feedStatus.done();
      var posts = data.posts;
      // 手機單欄的全域篩選＋檢視切換；桌機欄位各自帶篩選（見 cols）
      var state = { kind: "all", follow: "all", school: "all", platform: "all", cat: "all", org: "all", q: "" };
      function followedOrg(id) {
        return !!(id && window.chumeiFollow && window.chumeiFollow.isFollowed(id));
      }
      var FOLLOW_OPTS = [["all", "所有單位"], ["on", "已追蹤單位"]];
      var KIND_OPTS = [["all", "全部貼文"], ["events", "僅活動貼文"]];
      var params = new URLSearchParams(location.search);
      var seededFromUrl = false;
      Object.keys(state).forEach(function (k) { if (params.get(k)) { state[k] = params.get(k); seededFromUrl = true; } });
      var activeCol = 0;
      function pagerMode() { return window.innerWidth < 700; }

      var groups = {};
      function chips(id, options, key, cls) {
        var host = document.getElementById(id);
        if (!host) return;
        groups[key] = { options: options, buttons: {} };
        options.forEach(function (opt) {
          var b = document.createElement("button");
          b.className = cls || "fchip";
          b.dataset.value = opt[0];
          b.innerHTML = '<span class="fchip-label">' + esc(opt[1]) + "</span>" +
            (cls ? "" : '<span class="fchip-count" aria-hidden="true"></span>');
          b.setAttribute("aria-pressed", String(state[key] === opt[0]));
          groups[key].buttons[opt[0]] = b;
          b.addEventListener("click", function () {
            state[key] = opt[0];
            host.querySelectorAll("[data-value]").forEach(function (x) {
              x.setAttribute("aria-pressed", String(x.dataset.value === opt[0]));
            });
            applyFilterToCol(key, opt[0]);
          });
          host.appendChild(b);
        });
      }
      var SCHOOL_OPTS = [["all", "全部"], ["nycu-guangfu", "交大"], ["nthu", "清大"], ["nycu-yangming", "陽明"]];
      // 舊網址仍可開啟；「陽明交大」預設落在交大欄，「兩校聯合」回到全部。
      if (state.school === "nycu") state.school = "nycu-guangfu";
      if (state.school === "both") state.school = "all";
      var PLAT_OPTS = [["all", "全部"], ["instagram", "IG"], ["facebook", "FB"], ["threads", "Threads"], ["bulletin", "公告"]];
      var ORG_OPTS = [["all", "全部主辦"], ["official", "校方"], ["department", "系所"], ["club", "社團"], ["external", "校外"]];
      var feedCats = {};
      posts.forEach(function (p) { p.events.forEach(function (e) { feedCats[e.category || "其他"] = 1; }); });
      var CAT_OPTS = [["all", "全部類型"]].concat(Object.keys(feedCats).sort().map(function (k) { return [k, k]; }));

      filterSheet(document.querySelector(".feed-tabs-row .feed-filters")).done("看貼文");
      chips("pf-kind", KIND_OPTS, "kind");
      chips("pf-follow", FOLLOW_OPTS, "follow");
      chips("pf-school", SCHOOL_OPTS, "school");
      chips("pf-platform", PLAT_OPTS, "platform");
      chips("pf-cat", CAT_OPTS, "cat");
      chips("pf-org", ORG_OPTS, "org");

      var search = document.getElementById("search");
      if (search) {
        search.value = state.q;
        search.addEventListener("input", function () { state.q = search.value.trim(); applyFilterToCol("q", state.q); });
      }

      // 手機分頁模式：頂欄篩選＝「這一欄」的篩選；桌機沿用整體重繪
      function applyFilterToCol(key, value) {
        var view = viewCols[activeCol];
        var c = view && view.col;
        if (pagerMode() && c && c.t === "feed") {
          c[key] = value;
          if (view.source >= 0) saveCols();
          else if (key === "follow") { try { localStorage.setItem("chumei-mobile-follow", value); } catch (e) {} }
          updateBodies(); refreshMeta();
          return;
        }
        render();
      }
      function syncFilterUI() {
        var view = viewCols[activeCol];
        var c = view && view.col;
        if (!c || c.t !== "feed") return;
        ["kind", "follow", "school", "platform", "cat", "org", "q"].forEach(function (k) { state[k] = c[k] || (k === "q" ? "" : "all"); });
        Object.keys(groups).forEach(function (k) {
          Object.keys(groups[k].buttons).forEach(function (v) {
            groups[k].buttons[v].setAttribute("aria-pressed", String(state[k] === v));
          });
        });
        if (search && document.activeElement !== search) search.value = state.q;
      }

      function postSchool(p) {
        if (p.school !== "nycu") return p.school;
        if (p.campus === "yangming" || p.campus === "guangfu") return "nycu-" + p.campus;
        var seenYangming = false, seenGuangfu = false;
        (p.events || []).forEach(function (e) {
          if (e.campus === "nycu-yangming") seenYangming = true;
          if (e.campus === "nycu-guangfu" || e.campus === "nycu-boai") seenGuangfu = true;
        });
        if (seenYangming && !seenGuangfu) return "nycu-yangming";
        if (seenGuangfu && !seenYangming) return "nycu-guangfu";
        // 無明確校區的資料，以單位名稱判斷；仍無法判定就兩個校區的河道都放，不硬塞給交大。
        if (/^陽明(?!交大)/.test(p.source_name || "")) return "nycu-yangming";
        if (/^交大|^NCTU/i.test(p.source_name || "")) return "nycu-guangfu";
        return "nycu";
      }
      function matches(p, f) {
        if (f.kind === "events" && !p.events.length) return false;
        if (f.follow === "on" && !followedOrg(p.org_id)) return false;
        if (f.school && f.school !== "all" && p.school !== "both") {
          var ps = postSchool(p);
          if (ps !== f.school && !(ps === "nycu" && f.school.indexOf("nycu-") === 0)) return false;
        }
        if (f.platform && f.platform !== "all" && p.platform !== f.platform) return false;
        if (f.cat && f.cat !== "all" && !p.events.some(function (e) { return (e.category || "其他") === f.cat; })) return false;
        if (f.org && f.org !== "all" && p.org_type !== f.org) return false;
        if (f.q) {
          var hay = ((p.source_name || "") + " " + (p.text || "") + " " +
            p.events.map(function (e) { return e.title; }).join(" ")).toLowerCase();
          if (hay.indexOf(f.q.toLowerCase()) === -1) return false;
        }
        return true;
      }

      // 分鐘 → 小時 → 天 → 週；超過一個月直接寫日期（跨年補上年份）
      function ago(iso) {
        var d = new Date(iso);
        var h = Math.max(0, Date.now() - d.getTime()) / 36e5;
        if (h < 1) return Math.max(1, Math.round(h * 60)) + " 分鐘前";
        if (h < 24) return Math.round(h) + " 小時前";
        var days = Math.floor(h / 24);
        if (days < 7) return days + " 天前";
        if (days < 30) return Math.floor(days / 7) + " 週前";
        var now = new Date();
        return (d.getFullYear() !== now.getFullYear() ? d.getFullYear() + "/" : "") +
          (d.getMonth() + 1) + "/" + d.getDate();
      }

      var SVG_OPEN = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">';
      var I = {
        cal: SVG_OPEN + '<path d="M4 5m0 2a2 2 0 0 1 2 -2h12a2 2 0 0 1 2 2v12a2 2 0 0 1 -2 2h-12a2 2 0 0 1 -2 -2z"/><path d="M16 3l0 4"/><path d="M8 3l0 4"/><path d="M4 11l16 0"/><path d="M8 15h2v2h-2z"/></svg>',
        send: SVG_OPEN + '<path d="M10 14l11 -11"/><path d="M21 3l-6.5 18a.55 .55 0 0 1 -1 0l-3.5 -7l-7 -3.5a.55 .55 0 0 1 0 -1l18 -6.5"/></svg>',
        ext: SVG_OPEN + '<path d="M12 6h-6a2 2 0 0 0 -2 2v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2 -2v-6"/><path d="M11 13l9 -9"/><path d="M15 4h5v5"/></svg>',
        heart: SVG_OPEN + '<path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/></svg>',
        ticket: SVG_OPEN + '<path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg>'
      };

      function evChip(e) {
        var d = new Date(e.start_at);
        var when = (d.getMonth() + 1) + "/" + d.getDate() + "（" + "日一二三四五六".charAt(d.getDay()) + "）" +
          (e.all_day ? "" : " " + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"));
        return '<div class="feed-ev-row"><a class="feed-ev" data-id="' + esc(e.id) + '" href="/event/' + e.id + '/">' +
          '<span class="feed-ev-date"><span class="feed-ev-kicker">活動</span>' + esc(when) + '</span><span class="feed-ev-title">' + esc(e.title) + "</span>" +
          (e.venue ? '<span class="feed-ev-where">' + esc(e.venue) + "</span>" : "") + "</a>" +
          '<button class="going-btn feed-ev-going" data-event-id="' + esc(e.id) + '" data-event-title="' + esc(e.title) +
          '" aria-pressed="false" aria-label="我會去：' + esc(e.title) + '" title="我會去：' + esc(e.title) + '">' + I.ticket +
          '<span class="sr-only going-state-label">我會去</span><span class="going-count" hidden></span></button></div>';
      }

      // 右上角的平台標誌：看出來源是哪個平台，點了到來源帳號主頁（原文連結在下方動作列）
      function platBadge(p) {
        var icon = PLAT_ICON[p.platform];
        if (!icon) return "";
        var page = PLAT_PAGE[p.platform] || p.platform;
        if (!p.profile_url) return '<span class="feed-plat" title="' + esc(page.trim()) + '">' + icon + "</span>";
        var label = esc((p.source_name || "") + "的" + page);
        return '<a class="feed-plat" href="' + esc(p.profile_url) + '" target="_blank" rel="noopener" title="' + label + '" aria-label="' + label + '">' + icon + "</a>";
      }

      // 貼文第一行夠短時當標題；和活動卡同名時不重複（build_site.py feed_text_html 同構）
      function feedTextHtml(p) {
        var text = p.text || "", cut = text.indexOf("\n");
        var lead = (cut < 0 ? text : text.slice(0, cut)).trim(), rest = cut < 0 ? "" : text.slice(cut + 1).trim();
        if (!rest || lead.length <= 2 || lead.length > 44) return esc(text);
        if (p.events[0] && lead === (p.events[0].title || "").trim()) return esc(rest);
        return '<strong class="feed-lead">' + esc(lead) + "</strong>" + esc(rest);
      }

      function row(p) {
        var avatar = p.avatar
          ? '<img class="feed-avatar" src="' + esc(p.avatar) + '" alt="">'
          : '<span class="feed-avatar src-avatar-fallback av-' + esc(p.school) + '">' +
            esc((p.source_name || "？").replace(/^(清大|交大|陽明|國立)/, "").charAt(0)) + "</span>";
        var orgHref = p.org_id ? '/org/' + p.org_id + '/' : null;
        var avatarEl = orgHref
          ? '<a class="feed-org-link" href="' + orgHref + '" aria-label="' + esc(p.source_name || "") + ' 的單位頁">' + avatar + "</a>"
          : avatar;
        var schoolLabel = p.school === "nycu" && p.campus === "guangfu" ? "交大"
          : p.school === "nycu" && p.campus === "yangming" ? "陽明"
          : (data.labels.school || {})[p.school] || "";
        var menu = platBadge(p);
        var head = '<div class="feed-head">' +
          '<strong class="feed-name">' + (orgHref ? '<a class="feed-org-link" href="' + orgHref + '">' + esc(p.source_name || "") + "</a>" : esc(p.source_name || "")) + "</strong>" +
          (schoolLabel ? '<span class="feed-topic"><span class="sep">›</span>' + esc(schoolLabel) + "</span>" : "") +
          '<span class="feed-time">' + esc(ago(p.posted_at)) + (p.late ? '<span class="feed-late">・新收錄</span>' : "") + "</span>" + menu + "</div>";
        var longText = (p.text || "").length > 220;
        var media = Array.isArray(p.media) ? p.media : [];
        var mediaHtml = media.map(function (item) {
          var url = esc(item.url);
          if (item.type === "video") {
            return '<video class="post-attachment" src="' + url + '" controls playsinline preload="none" ' +
              'aria-label="貼文影片"><a href="' + url + '">開啟影片</a></video>';
          }
          var size = item.width && item.height ? ' width="' + Number(item.width) + '" height="' + Number(item.height) + '"' : "";
          return '<img class="post-attachment" src="' + url + '" alt="貼文圖片"' + size + ' loading="lazy" decoding="async">';
        }).join("");
        var body = (p.text ? '<p class="feed-text' + (longText ? " is-long" : "") + '">' + feedTextHtml(p) + "</p>" : "") +
          (longText ? '<button class="feed-text-toggle" type="button">顯示全文</button>' : "") +
          (mediaHtml ? '<div class="post-media">' + mediaHtml + '</div>' :
            (p.image ? '<img class="feed-img" src="' + esc(p.image) + '" alt=""' +
              (p.image_w && p.image_h ? ' width="' + p.image_w + '" height="' + p.image_h + '"' : "") + ' loading="lazy">' : ""));
        var evs = p.events.length ? '<div class="feed-evs">' + p.events.map(evChip).join("") + "</div>" : "";
        var ev0 = p.events[0];
        var shareUrl = ev0 ? location.origin + "/event/" + ev0.id + "/" : (p.url || location.origin);
        var shareTitle = ev0 ? ev0.title : (p.source_name || "竹梅活動觀測站");
        var actions = '<div class="feed-actions">' +
          (p.org_id ? '<button class="feed-action heart-btn" data-org-id="' + p.org_id + '" data-org-name="' + esc(p.source_name || "") + '" aria-pressed="false" title="追蹤 ' + esc(p.source_name || "") + '">' + I.heart + "</button>" : "") +
          '<button class="feed-action btn-share" data-url="' + esc(shareUrl) + '" data-title="' + esc(shareTitle) + '" title="分享">' + I.send + "</button>" +
          (p.url ? '<a class="feed-action" href="' + esc(p.url) + '" target="_blank" rel="noopener" title="開啟原文">' + I.ext + "</a>" : "") +
          "</div>";
        return '<article class="feed-post">' + avatarEl + '<div class="feed-content">' + head + evs + body + actions + "</div></article>";
      }

      // Keep pagination with the column, so loading one river never expands its
      // neighbours and switching layouts does not discard already loaded posts.
      var columnWindows = new WeakMap();
      function columnSignature(c) {
        return JSON.stringify([c.t, c.kind, c.follow, c.school, c.platform, c.cat, c.org, c.q]);
      }
      function columnBatch() { return window.innerWidth >= 700 ? 12 : 30; }
      function columnWindow(c) {
        var signature = columnSignature(c);
        var value = columnWindows.get(c);
        if (!value || value.signature !== signature) {
          value = { signature: signature, shown: columnBatch(), scrollTop: 0 };
          columnWindows.set(c, value);
        }
        return value;
      }
      // 欄位模型：欄就是「貼文」（篩選自帶：學校/平台/類型/主辦/搜尋）或「即將活動」
      var SCHOOL_L = { all: "全部", "nycu-guangfu": "交大", nthu: "清大", "nycu-yangming": "陽明" };
      function feedCol(school) { return { t: "feed", kind: "all", follow: "all", school: school || "all", platform: "all", cat: "all", org: "all", q: "" }; }
      function followCol() { var c = feedCol("all"); c.follow = "on"; return c; }
      function defaultCols() { return [feedCol("nycu-guangfu"), feedCol("nthu"), feedCol("nycu-yangming")]; }
      function isLegacyDefaultFeed(c, school) {
        return c && c.t === "feed" && c.school === school && (c.follow || "all") === "all" && (c.kind || "all") === "all" &&
          (c.platform || "all") === "all" && (c.cat || "all") === "all" &&
          (c.org || "all") === "all" && !(c.q || "");
      }
      function loadCols() {
        try {
          var s = JSON.parse(localStorage.getItem("chumei-cols") || "null");
          if (Array.isArray(s) && s.length) {
            var legacyDefault = s.length === 3 &&
              ((s[0] === "nthu" && s[1] === "nycu" && s[2] === "events") ||
               (isLegacyDefaultFeed(s[0], "nthu") && isLegacyDefaultFeed(s[1], "nycu") &&
                s[2] && s[2].t === "events"));
            if (legacyDefault) return defaultCols();
            var out = s.map(function (c) {
              if (typeof c === "string") {
                if (c === "events") return { t: "events" };
                if (c === "nycu") return feedCol("nycu-guangfu");
                if (c === "both") return feedCol("all");
                return SCHOOL_L[c] ? feedCol(c) : null;
              }
              if (c && (c.t === "events" || c.t === "stories")) return { t: c.t };
              if (c && c.t === "feed") return {
                t: "feed", kind: c.kind === "events" ? "events" : "all", follow: c.follow === "on" ? "on" : "all",
                school: c.school === "nycu" ? "nycu-guangfu" : c.school === "both" ? "all" : (SCHOOL_L[c.school] ? c.school : "all"),
                platform: c.platform || "all", cat: c.cat || "all",
                org: c.org || "all", q: typeof c.q === "string" ? c.q : ""
              };
              return null;
            }).filter(Boolean).slice(0, 6);
            if (out.length) return out;
          }
        } catch (e) {}
        return defaultCols();
      }
      var cols = loadCols();
      var mobileOverview = feedCol("all");
      mobileOverview.overview = true;
      try { if (localStorage.getItem("chumei-mobile-follow") === "on") mobileOverview.follow = "on"; } catch (e) {}
      function hasSavedCols() { try { return !!localStorage.getItem("chumei-cols"); } catch (e) { return true; } }
      // 登入且有追蹤單位的人，第一次進來就把「追蹤」河道放在最前面（之後由使用者自行增減）
      var followDefaultApplied = false;
      function applyFollowDefault() {
        if (followDefaultApplied || hasSavedCols() || seededFromUrl) return;
        var fw = window.chumeiFollow;
        if (!fw || !fw.authenticated() || !fw.following().length) return;
        followDefaultApplied = true;
        try { if (localStorage.getItem("chumei-follow-default") === "done") return; localStorage.setItem("chumei-follow-default", "done"); } catch (e) { return; }
        cols.unshift(followCol());
        mobileOverview.follow = "on";
        try { localStorage.setItem("chumei-mobile-follow", "on"); } catch (e) {}
        saveCols();
        activeCol = 0;
        render();
      }
      var viewCols = [];
      var deckNavCleanup = null;
      var desktopDeckLeft = 0;
      function saveCols() { try { localStorage.setItem("chumei-cols", JSON.stringify(cols)); } catch (e) {} }
      function buildViewCols(wide) {
        var saved = cols.map(function (c, i) { return { col: c, source: i }; });
        return wide ? saved : [{ col: mobileOverview, source: -1 }];
      }
      function activeView() { return viewCols[activeCol] || null; }

      var CARET = SVG_OPEN + '<path d="M6 9l6 6l6 -6"/></svg>';
      var ADD_RIVER_ICON = SVG_OPEN +
        '<path d="M4 5a2 2 0 0 1 2 -2h9a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-9a2 2 0 0 1 -2 -2z"/>' +
        '<path d="M9 3v18"/><path d="M14 12h6"/><path d="M17 9v6"/></svg>';
      function addColMenu() {
        return '<div class="addcol-menu"><div class="addcol-title">新增河道</div>' +
          '<button data-add="feed"><span class="feed-col-dot dot-all"></span>貼文</button>' +
          '<button data-add="events"><span class="feed-col-dot dot-events"></span>即將活動</button>' +
          '<button data-add="stories"><span class="feed-col-dot dot-stories"></span>限時動態</button></div>';
      }
      function deckAddHtml() {
        return '<details class="deck-add"><summary title="新增一欄河道">' + ADD_RIVER_ICON +
          '<span class="deck-add-label">新增一欄</span></summary>' + addColMenu() + '</details>';
      }
      function upcomingEvents() {
        var seen = {}, evs = [];
        posts.forEach(function (p) {
          p.events.forEach(function (e) { if (!seen[e.id]) { seen[e.id] = 1; evs.push(e); } });
        });
        var now = new Date();
        return evs.filter(function (e) { return eventHasNotEnded(e, now); }).sort(function (a, b) { return new Date(a.start_at) - new Date(b.start_at); });
      }
      function colTitle(c) {
        if (c.t === "events") return { label: "即將活動", dot: "events" };
        if (c.t === "stories") return { label: "限時動態", dot: "stories" };
        if (c.follow === "on" || c.kind === "events") return {
          label: (c.follow === "on" ? "追蹤" : "活動貼文") + (c.school === "all" ? "" : "・" + SCHOOL_L[c.school]),
          dot: c.school === "all" ? "all" : c.school.indexOf("nycu-") === 0 ? "nycu" : c.school
        };
        return {
          label: c.overview ? (c.school === "all" ? "全部學校" : SCHOOL_L[c.school]) : (c.school === "all" ? "貼文" : SCHOOL_L[c.school]),
          dot: c.school === "all" ? "all" : c.school.indexOf("nycu-") === 0 ? "nycu" : c.school
        };
      }
      function colFilterActive(c) {
        return c.t === "feed" && (c.kind === "events" || c.follow === "on" || c.platform !== "all" || c.cat !== "all" || c.org !== "all" || !!c.q);
      }
      function menuRow(label, key, opts, cur) {
        return '<div class="filter-row"><span class="label">' + label + '</span><span class="fgroup">' +
          opts.map(function (o) {
            return '<button class="fchip" data-ck="' + key + '" data-cv="' + o[0] + '" aria-pressed="' + (o[0] === cur) + '">' +
              '<span class="fchip-label">' + esc(o[1]) + "</span></button>";
          }).join("") + "</span></div>";
      }
      function colMenu(c, sourceIdx) {
        var inner = c.t !== "feed" ? "" :
          '<input class="cf-q" type="search" placeholder="搜尋貼文、社團…" aria-label="搜尋這一欄" value="' + esc(c.q) + '">' +
          menuRow("貼文", "kind", KIND_OPTS, c.kind || "all") +
          menuRow("單位", "follow", FOLLOW_OPTS, c.follow || "all") +
          (sourceIdx < 0 ? "" : menuRow("學校", "school", SCHOOL_OPTS, c.school)) +
          menuRow("平台", "platform", PLAT_OPTS, c.platform) +
          menuRow("類型", "cat", CAT_OPTS, c.cat) +
          menuRow("主辦", "org", ORG_OPTS, c.org);
        return '<div class="col-picker-menu col-menu-filters">' + inner +
          (sourceIdx >= 0 && cols.length > 1 ? '<button class="col-remove">移除這一欄</button>' : "") + "</div>";
      }
      function computeBuckets(views) {
        // 跨校貼文在校別欄只出現一次（輪流分配）；其餘貼文依交大／清大／陽明分流。
        var activeCols = views.map(function (view) { return view.col; });
        var buckets = activeCols.map(function () { return []; });
        var evs = null, schoolIdx = [];
        activeCols.forEach(function (c, i) {
          if (c.t === "feed" && (c.school === "nthu" || c.school === "nycu-guangfu" || c.school === "nycu-yangming")) schoolIdx.push(i);
          if (c.t === "events" && !evs) evs = upcomingEvents();
        });
        var rr = 0;
        posts.forEach(function (p) {
          activeCols.forEach(function (c, i) {
            if (c.t !== "feed") return;
            if (c.school === "nthu" || c.school === "nycu-guangfu" || c.school === "nycu-yangming") {
              if (p.school !== "both" && matches(p, c)) buckets[i].push(p);
            } else if (matches(p, c)) buckets[i].push(p);
          });
          if (p.school === "both" && schoolIdx.length) {
            for (var t = 0; t < schoolIdx.length; t++) {
              var i2 = schoolIdx[(rr + t) % schoolIdx.length];
              if (matches(p, Object.assign({}, activeCols[i2], { school: "all" }))) {
                buckets[i2].push(p); rr++; break;
              }
            }
          }
        });
        activeCols.forEach(function (c, i) {
          if (c.t === "events") buckets[i] = evs || [];
          if (c.t === "stories") buckets[i] = storyShare.data ? storyShare.data.flat : [];
        });
        return buckets;
      }
      function moreBtn(list, shown) {
        return list.length > shown ? '<button class="fchip feed-more">載入更多</button>' : "";
      }
      // 即將活動：日期分組的議程卡（時間｜標題｜校區・地點・類型），重用日曆頁樣式
      function evAgenda(list, shown) {
        var labels = data.labels || {};
        var today = new Date(); today.setHours(0, 0, 0, 0);
        var out = "", lastDay = "";
        list.slice(0, shown).forEach(function (e) {
          var d = new Date(e.start_at);
          var day = (d.getMonth() + 1) + "/" + d.getDate();
          if (day !== lastDay) {
            lastDay = day;
            var d0 = new Date(d); d0.setHours(0, 0, 0, 0);
            var diff = Math.round((d0 - today) / 864e5);
            var tag = diff === 0 ? " ・ 今天" : diff === 1 ? " ・ 明天" : "";
            out += '<span class="agd-date">' + day + "（" + "日一二三四五六"[d.getDay()] + "）" + tag + "</span>";
          }
          var school = /nthu/.test(e.campus || "") ? "nthu" : /nycu|yangming/.test(e.campus || "") ? "nycu" : "";
          var when = clockLabel(e);
          var meta = [(labels.campus || {})[e.campus] || "", e.venue || "", e.category || ""].filter(Boolean).join(" ・ ");
          out += '<a class="agd-ev' + (school ? " ev-" + school : "") + '" data-id="' + esc(e.id) + '" href="/event/' + e.id + '/">' +
            '<span class="agd-when">' + esc(when) + '</span><span class="agd-main">' +
            '<span class="agd-title">' + esc(e.title) + "</span>" +
            (meta ? '<span class="agd-meta">' + esc(meta) + "</span>" : "") + "</span></a>";
        });
        return '<div class="col-agd">' + out + "</div>";
      }
      function storyCards(list, shown) {
        if (storyShare.failed) return '<p class="empty">限時動態載入失敗，請重新整理再試。</p>';
        if (!storyShare.data) return '<p class="empty">限時動態載入中…</p>';
        if (!list.length) return '<p class="empty">目前沒有可顯示的限時動態。</p>';
        var ago = storyShare.data.ago;
        return '<div class="story-wall col-stories">' + list.slice(0, shown).map(function (s) {
          var i = storyShare.data.flat.indexOf(s);
          return '<button class="story-card" data-story="' + i + '">' +
            '<img src="' + esc(s.media) + '" alt="' + esc(s.name) + ' 的限時動態" loading="lazy">' +
            (s.is_video ? '<span class="sc-video">▶</span>' : "") +
            '<span class="sc-meta">' +
            (s.avatar ? '<img class="sc-avatar" src="' + esc(s.avatar) + '" alt="">' : "") +
            '<span class="sc-who"><strong>' + esc(storyDisplayName(s.name)) + "</strong>" + ago(s.taken_at) + "</span></span></button>";
        }).join("") + "</div>";
      }
      function colBody(c, list) {
        var shown = columnWindow(c).shown;
        if (c.t === "events") {
          return (list.length ? evAgenda(list, shown) : '<p class="empty">近期沒有活動。</p>') + moreBtn(list, shown);
        }
        if (c.t === "stories") return storyCards(list, shown) + moreBtn(list, shown);
        var emptyMsg = c.follow === "on"
          ? (window.chumeiFollow && window.chumeiFollow.following().length
              ? emptyState("追蹤的單位最近沒有貼文", "它們發了新貼文就會出現在這一欄。", "/source/", "追蹤更多單位")
              : emptyState("還沒有追蹤任何單位", "在貼文或名錄按鈴鐺追蹤單位，它們的新貼文就會集中在這一欄。", "/source/", "到名錄挑選單位"))
          : posts.length
            ? emptyState("沒有符合條件的貼文", "換個關鍵字或減少篩選條件再試一次。", "/", "清除篩選")
            : emptyState("目前還沒有貼文", "竹梅會定期整理兩校單位的公開貼文，新的貼文會出現在這裡。先看看接下來的活動吧。", "/events/", "瀏覽活動");
        return (list.slice(0, shown).map(row).join("") || emptyMsg) + moreBtn(list, shown);
      }
      function colHtml(i, c, list, sourceIdx) {
        var tt = colTitle(c);
        var picker = '<details class="col-picker' + (colFilterActive(c) ? " fon" : "") + '"><summary aria-label="這一欄的內容與篩選">' +
          '<span class="feed-col-dot dot-' + tt.dot + '"></span><h2>' + tt.label + '</h2><span class="caret">' + CARET + "</span></summary>" +
          colMenu(c, sourceIdx) + "</details>";
        return '<section class="feed-col" data-idx="' + i + '" data-source-idx="' + sourceIdx + '"><header class="feed-col-head">' + picker +
          "</header>" +
          '<div class="col-body">' + colBody(c, list) + "</div></section>";
      }
      // 調整欄內篩選時只更新內容，不重建選單（維持選單開啟）
      function updateBodies(onlyIndex) {
        var buckets = computeBuckets(viewCols);
        viewCols.forEach(function (view, i) {
          if (typeof onlyIndex === "number" && i !== onlyIndex) return;
          var c = view.col;
          var el = feed.querySelector('.feed-col[data-idx="' + i + '"]');
          if (!el) return;
          var previous = columnWindows.get(c);
          if (previous && previous.signature === columnSignature(c)) previous.scrollTop = el.scrollTop;
          el.querySelector(".col-body").innerHTML = colBody(c, buckets[i]);
          el.scrollTop = columnWindow(c).scrollTop;
          var tt = colTitle(c);
          var sm = el.querySelector(".col-picker > summary");
          sm.querySelector(".feed-col-dot").className = "feed-col-dot dot-" + tt.dot;
          sm.querySelector("h2").textContent = tt.label;
          el.querySelector(".col-picker").classList.toggle("fon", colFilterActive(c));
        });
      }
      // 分頁指示列保留給多欄版面；手機固定只有單一「全部學校」河道。
      var pagerBar = null;
      function ensurePagerBar() {
        if (pagerBar) return pagerBar;
        pagerBar = document.createElement("div");
        pagerBar.className = "feed-pager-bar";
        feed.parentNode.insertBefore(pagerBar, feed);
        pagerBar.addEventListener("click", function (ev) {
          var dot = ev.target.closest("[data-goto]");
          if (dot) { goToCol(+dot.dataset.goto, true); return; }
        });
        return pagerBar;
      }
      function renderPagerBar(wide) {
        var bar = ensurePagerBar();
        bar.hidden = wide || viewCols.length < 2;
        if (bar.hidden) return;
        var dots = viewCols.map(function (view, i) {
          var c = view.col;
          var tt = colTitle(c);
          return '<button class="pdot' + (i === activeCol ? " on" : "") + '" data-goto="' + i +
            '" aria-label="' + esc(tt.label) + '" aria-current="' + (i === activeCol) + '">' +
            '<span class="feed-col-dot dot-' + tt.dot + '"></span></button>';
        }).join("");
        bar.innerHTML = '<div class="pager-dots">' + dots + "</div>";
      }
      function updatePagerActive() {
        if (!pagerBar || pagerBar.hidden) return;
        pagerBar.querySelectorAll(".pdot").forEach(function (d, i) {
          d.classList.toggle("on", i === activeCol);
          d.setAttribute("aria-current", String(i === activeCol));
        });
      }
      function goToCol(i, smooth) {
        var deck = feed.querySelector(".feed-cols");
        if (!deck) return;
        deck.scrollTo({ left: i * deck.clientWidth, behavior: smooth ? "smooth" : "auto" });
      }
      var pagerT;
      function bindStripAutoHide(deck) {
        var strip = document.getElementById("story-strip");
        if (!strip) return;
        deck.querySelectorAll(".feed-col").forEach(function (colEl) {
          colEl.addEventListener("scroll", function () {
            document.body.classList.toggle("strip-away", colEl.scrollTop > 40);
          }, { passive: true });
        });
      }
      // 觸控換頁：欄位是垂直捲動容器，橫向手勢不會自動鏈到外層捲動容器
      // （Chrome 不鏈、iOS Safari 會把 pointer 事件在判定捲動時取消），所以用
      // touch 事件自己接：判定為橫向時 preventDefault 搶下手勢再驅動 deck。
      function bindSwipe(deck) {
        var drag = null, snapT;
        // 診斷開關：?swipedebug=1 會在畫面上顯示手勢接收狀況（回報用，平時零成本）
        var dbg = null;
        if (/[?&]swipedebug=1/.test(location.search)) {
          dbg = document.createElement("div");
          dbg.style.cssText = "position:fixed;left:8px;right:8px;bottom:70px;z-index:99;padding:8px 10px;" +
            "background:#000d;color:#0f0;font:12px/1.5 monospace;border:1px solid #0f0;border-radius:8px;white-space:pre-wrap";
          document.body.appendChild(dbg);
          dbg.textContent = "swipe debug: 等待手勢…\ncols=" + viewCols.length +
            " deckW=" + deck.clientWidth + " scrollW=" + deck.scrollWidth +
            "\ntouch-action=" + getComputedStyle(deck.querySelector(".feed-col")).touchAction;
        }
        function log(s) { if (dbg) dbg.textContent = s; }
        function snapBack(delay) {
          clearTimeout(snapT);
          snapT = setTimeout(function () { deck.style.scrollSnapType = ""; }, delay);
        }
        deck.addEventListener("touchstart", function (e) {
          if (e.touches.length !== 1 || viewCols.length < 2) { drag = null; return; }
          var t0 = e.touches[0];
          drag = { x: t0.clientX, y: t0.clientY, left: deck.scrollLeft, t: Date.now(), on: false, dec: false };
          if (dbg) log("touchstart @" + Math.round(t0.clientX) + "," + Math.round(t0.clientY));
        }, { passive: true });
        deck.addEventListener("touchmove", function (e) {
          if (!drag || e.touches.length !== 1) return;
          var t0 = e.touches[0];
          var dx = t0.clientX - drag.x, dy = t0.clientY - drag.y;
          if (!drag.dec) {
            if (Math.abs(dx) < 5 && Math.abs(dy) < 5) return;   // 還看不出方向（門檻要低，趕在瀏覽器決定捲動前接手）
            drag.dec = true;
            drag.on = Math.abs(dx) > Math.abs(dy);              // 橫向優勢才接手
            if (drag.on) { clearTimeout(snapT); deck.style.scrollSnapType = "none"; }
          }
          if (dbg) log("move dx=" + Math.round(dx) + " dy=" + Math.round(dy) +
            " horiz=" + drag.on + " cancelable=" + e.cancelable +
            "\nscrollLeft=" + Math.round(deck.scrollLeft) + " / " + deck.scrollWidth);
          if (!drag.on) return;
          if (e.cancelable) e.preventDefault();                 // 不讓瀏覽器當成垂直捲動
          deck.scrollLeft = drag.left - dx;
          drag.dx = dx;
        }, { passive: false });
        function end() {
          if (!drag) return;
          var d = drag; drag = null;
          if (!d.on) return;
          var w = Math.max(1, deck.clientWidth);
          var dx = d.dx || 0;
          var from = Math.round(d.left / w);
          var v = Math.abs(dx) / Math.max(1, Date.now() - d.t);   // px/ms
          var target = (Math.abs(dx) > w * 0.25 || v > 0.35)
            ? from + (dx < 0 ? 1 : -1)
            : Math.round(deck.scrollLeft / w);
          target = Math.max(0, Math.min(cols.length - 1, target));
          if (deck.scrollTo) deck.scrollTo({ left: target * w, behavior: "smooth" });
          else deck.scrollLeft = target * w;
          snapBack(420);
        }
        deck.addEventListener("touchend", end, { passive: true });
        deck.addEventListener("touchcancel", function () {
          if (drag && drag.on) snapBack(0);
          drag = null;
        }, { passive: true });
      }
      // 桌機多欄：欄位是垂直捲動容器，shift+滾輪會被它吃掉、macOS 捲軸又是隱藏式的，
      // 一般滑鼠等於無法左右移動 → 補上左右箭頭與 shift/橫向滾輪。
      function bindDeckNav(deck) {
        if (deckNavCleanup) deckNavCleanup();
        var wrap = deck.parentNode;
        var dbg = null;
        if (/[?&]swipedebug=1/.test(location.search)) {
          dbg = document.getElementById("chumei-swipedebug");
          if (!dbg) {
            dbg = document.createElement("div");
            dbg.id = "chumei-swipedebug";
            dbg.style.cssText = "position:fixed;left:280px;bottom:12px;z-index:99;max-width:620px;padding:8px 10px;" +
              "background:#000d;color:#0f0;font:12px/1.5 monospace;border:1px solid #0f0;border-radius:8px;white-space:pre-wrap";
            document.body.appendChild(dbg);
          }
        }
        function dbgInit() {
          if (!dbg) return;
          dbg.textContent = "桌機 deck debug：在河道上用觸控板左右滑\ncols=" + cols.length +
            " deckW=" + deck.clientWidth + " scrollW=" + deck.scrollWidth +
            " 可捲=" + (deck.scrollWidth - deck.clientWidth) +
            "\n欄 overscroll-x=" + getComputedStyle(deck.querySelector(".feed-col")).overscrollBehaviorX +
            " 箭頭=" + (wrap.querySelector(".deck-next") ? "有" : "無");
        }
        var prev = wrap.querySelector(".deck-prev"), next = wrap.querySelector(".deck-next");
        if (!prev) {
          prev = document.createElement("button");
          next = document.createElement("button");
          prev.className = "deck-nav deck-prev"; next.className = "deck-nav deck-next";
          prev.setAttribute("aria-label", "看左邊的河道");
          next.setAttribute("aria-label", "看右邊的河道");
          prev.innerHTML = SVG_OPEN + '<path d="M15 6l-6 6l6 6"/></svg>';
          next.innerHTML = SVG_OPEN + '<path d="M9 6l6 6l-6 6"/></svg>';
          wrap.appendChild(prev); wrap.appendChild(next);
        }
        // The controls survive a deck rebuild; point them at the current deck.
        [[prev, -1], [next, 1]].forEach(function (pair) {
          pair[0].onclick = function () {
            var col = deck.querySelector(".feed-col");
            var step = col ? col.getBoundingClientRect().width + 12 : deck.clientWidth * 0.8;
            deck.scrollBy({ left: pair[1] * step, behavior: "smooth" });
          };
        });
        function sync() {
          if (window.innerWidth >= 700) desktopDeckLeft = deck.scrollLeft;
          var max = deck.scrollWidth - deck.clientWidth;
          var overflow = max > 8;
          prev.hidden = !overflow; next.hidden = !overflow;
          prev.disabled = deck.scrollLeft <= 2;
          next.disabled = deck.scrollLeft >= max - 2;
        }
        deck.addEventListener("scroll", sync, { passive: true });
        window.addEventListener("resize", sync);
        deckNavCleanup = function () { window.removeEventListener("resize", sync); };
        sync(); dbgInit();
        // 觸控板左右滑：真實手勢前幾個事件常帶垂直雜訊，Chrome 會先把整個手勢
        // 軸鎖定到欄位的垂直捲動 → 這裡自己累積判定方向，橫向勝出就鎖定接手。
        var gx = 0, gy = 0, gt = 0, lock = null;
        deck.addEventListener("wheel", function (e) {
          var now = Date.now();
          if (now - gt > 180) { gx = 0; gy = 0; lock = null; }   // 間隔夠久＝新手勢
          gt = now;
          if (e.shiftKey && !e.deltaX) {                          // shift+滾輪＝左右移動
            lock = "x";
          } else {
            gx += Math.abs(e.deltaX); gy += Math.abs(e.deltaY);
            if (!lock && (gx > 6 || gy > 6)) lock = gx > gy ? "x" : "y";
          }
          if (dbg) {
            dbg.textContent = "wheel dX=" + Math.round(e.deltaX) + " dY=" + Math.round(e.deltaY) +
              " 累積x=" + Math.round(gx) + " 累積y=" + Math.round(gy) + " 鎖定=" + lock +
              " cancelable=" + e.cancelable +
              "\nscrollLeft=" + Math.round(deck.scrollLeft) + " / 可捲=" + (deck.scrollWidth - deck.clientWidth);
          }
          if (lock !== "x") return;
          var dx = e.deltaX || (e.shiftKey ? e.deltaY : 0);
          if (!dx) return;
          var max = deck.scrollWidth - deck.clientWidth;
          if (max <= 0) return;
          if ((dx < 0 && deck.scrollLeft <= 0) || (dx > 0 && deck.scrollLeft >= max)) return;
          e.preventDefault();
          deck.scrollLeft += dx;
        }, { passive: false });
      }
      function bindPager() {
        var deck = feed.querySelector(".feed-cols");
        if (!deck) return;
        bindStripAutoHide(deck);
        bindSwipe(deck);
        deck.scrollLeft = activeCol * deck.clientWidth;
        deck.addEventListener("scroll", function () {
          clearTimeout(pagerT);
          pagerT = setTimeout(function () {
            var i = Math.round(deck.scrollLeft / Math.max(1, deck.clientWidth));
            if (i === activeCol || i < 0 || i >= viewCols.length) return;
            activeCol = i;
            var colEl = deck.querySelectorAll(".feed-col")[i];
            document.body.classList.toggle("strip-away", !!colEl && colEl.scrollTop > 40);
            syncFilterUI(); updatePagerActive(); refreshMeta();
          }, 80);
        }, { passive: true });
      }
      // 篩選鈕狀態、各選項計數、網址參數
      function refreshMeta() {
        var wide = !pagerMode();
        var current = activeView();
        var cur = current && current.col;
        var ff = document.querySelector(".feed-filters");
        if (ff) {
          // 桌機：篩選在各欄選單；手機：只有貼文欄能篩
          ff.hidden = wide || !cur || cur.t !== "feed";
          ff.classList.toggle("fon",
            state.kind === "events" || state.follow === "on" || state.school !== "all" || state.platform !== "all" || state.cat !== "all" || state.org !== "all" || !!state.q);
        }
        Object.keys(groups).forEach(function (key) {
          groups[key].options.forEach(function (opt) {
            var b = groups[key].buttons[opt[0]];
            var c = b && b.querySelector(".fchip-count");
            if (!c) return;
            var f = Object.assign({}, state); f[key] = opt[0];
            c.textContent = String(posts.filter(function (p) { return matches(p, f); }).length);
          });
        });
        var qs = new URLSearchParams();
        Object.keys(state).forEach(function (k) {
          if (state[k] && state[k] !== "all") qs.set(k, state[k]);
        });
        if (/[?&]swipedebug=1/.test(location.search)) qs.set("swipedebug", "1");  // 診斷旗標別被洗掉
        history.replaceState(null, "", qs.toString() ? "?" + qs.toString() : location.pathname);
        pageSEO.refresh();
      }
      function render() {
        var oldDeck = feed.querySelector(".feed-cols");
        if (oldDeck && feed.classList.contains("feed-wide") && window.innerWidth >= 700) desktopDeckLeft = oldDeck.scrollLeft;
        viewCols.forEach(function (view, i) {
          var el = feed.querySelector('.feed-col[data-idx="' + i + '"]');
          var value = columnWindows.get(view.col);
          if (el && value && value.signature === columnSignature(view.col)) value.scrollTop = el.scrollTop;
        });
        if (deckNavCleanup) { deckNavCleanup(); deckNavCleanup = null; }
        var fc = document.getElementById("feed-count");
        var wide = window.innerWidth >= 700;
        viewCols = buildViewCols(wide);
        if (activeCol >= viewCols.length) activeCol = Math.max(0, viewCols.length - 1);
        // 網址帶篩選參數時，套用到第一個貼文欄（深連結）
        if (seededFromUrl) {
          seededFromUrl = false;
          var ci = wide ? viewCols.findIndex(function (view) { return view.col.t === "feed"; }) : 0;
          if (ci >= 0) {
            ["kind", "follow", "school", "platform", "cat", "org", "q"].forEach(function (k) { viewCols[ci].col[k] = state[k]; });
            activeCol = ci;
            if (viewCols[ci].source >= 0) saveCols();
          }
        }
        var buckets = computeBuckets(viewCols);
        if (fc) fc.textContent = "";
        feed.classList.toggle("feed-wide", wide);
        feed.classList.toggle("feed-pager", !wide);
        feed.classList.toggle("single-col", viewCols.length < 2);
        var feedMain = feed.closest(".feed-main");
        if (feedMain) feedMain.dataset.feedCols = String(wide ? viewCols.length : 1);
        // 欄位模式：鎖住外層捲動，只捲欄內（Threads 式）；手機為左右分頁的河道
        document.body.classList.add("feed-locked");
        // Threads deck：第 4 欄起欄寬降一階（實測 Threads 為 420px）
        var canAdd = wide && cols.length < 6;
        feed.innerHTML = '<div class="feed-cols' + (wide && viewCols.length > 3 ? " cols-many" : "") +
          (canAdd ? " has-deck-add" : "") +
          '" style="--ncols:' + viewCols.length + '">' +
          viewCols.map(function (view, i) { return colHtml(i, view.col, buckets[i], view.source); }).join("") +
          (canAdd ? deckAddHtml() : "") + "</div>";
        viewCols.forEach(function (view, i) {
          feed.querySelector('.feed-col[data-idx="' + i + '"]').scrollTop = columnWindow(view.col).scrollTop;
        });
        feed.querySelector(".feed-cols").scrollLeft = wide ? desktopDeckLeft : 0;
        if (!wide) { bindPager(); syncFilterUI(); }
        else { bindDeckNav(feed.querySelector(".feed-cols")); }
        renderPagerBar(wide);
        refreshMeta();
      }
      window.addEventListener("chumei-follow-change", function (ev) {
        if (ev.detail && ev.detail.synced) applyFollowDefault();
        if (viewCols.some(function (v) { return v.col.follow === "on"; })) { updateBodies(); refreshMeta(); }
      });
      feed.addEventListener("click", function (ev) {
        var add = ev.target.closest(".deck-add button[data-add]");
        if (add && cols.length < 6) {
          cols.push(add.dataset.add === "feed" ? feedCol("all") : { t: add.dataset.add });
          activeCol = cols.length - 1;
          saveCols(); render(true);
          var newDeck = feed.querySelector(".feed-cols");
          if (newDeck) newDeck.scrollTo({ left: newDeck.scrollWidth, behavior: "smooth" });
          return;
        }
        if (ev.target.classList.contains("feed-more")) {
          var colEl = ev.target.closest(".feed-col");
          var moreIndex = colEl ? +colEl.dataset.idx : -1;
          if (!viewCols[moreIndex]) return;
          columnWindow(viewCols[moreIndex].col).shown += columnBatch();
          updateBodies(moreIndex);
          return;
        }
        var sc = ev.target.closest(".story-card[data-story]");
        if (sc && storyShare.open) { storyShare.open(parseInt(sc.dataset.story, 10)); return; }
        var chip = ev.target.closest(".col-picker-menu .fchip[data-ck]");
        if (chip) {
          var idx = +chip.closest(".feed-col").dataset.idx;
          var view = viewCols[idx];
          if (!view) return;
          view.col[chip.dataset.ck] = chip.dataset.cv;
          chip.closest(".fgroup").querySelectorAll(".fchip").forEach(function (x) {
            x.setAttribute("aria-pressed", String(x === chip));
          });
          if (view.source >= 0) saveCols();
          updateBodies();
          return;
        }
        var rm = ev.target.closest(".col-picker-menu .col-remove");
        if (rm) {
          var sourceIdx = +rm.closest(".feed-col").dataset.sourceIdx;
          if (sourceIdx < 0) return;
          cols.splice(sourceIdx, 1);
          saveCols(); render(true);
        }
      });
      // 欄內搜尋：即時過濾該欄，不重建選單
      var cfT;
      feed.addEventListener("input", function (ev) {
        var q = ev.target.closest(".cf-q");
        if (!q) return;
        var idx = +q.closest(".feed-col").dataset.idx;
        var view = viewCols[idx];
        if (!view) return;
        view.col.q = q.value.trim();
        clearTimeout(cfT);
        cfT = setTimeout(function () {
          if (view.source >= 0) saveCols();
          updateBodies();
        }, 200);
      });
      var resizeT;
      var wasWide = window.innerWidth >= 700;
      window.addEventListener("resize", function () {
        clearTimeout(resizeT);
        resizeT = setTimeout(function () {
          var wide = window.innerWidth >= 700;
          if (wide !== wasWide) {
            wasWide = wide;
            activeCol = 0;
            render(true);
          }
        }, 200);
      });
      var feedEvById = {};
      posts.forEach(function (p) { p.events.forEach(function (e) { feedEvById[e.id] = e; }); });
      bindEventHover(feed, ".feed-ev", function (a) { return feedEvById[a.dataset.id]; }, data.labels || {});
      bindEventHover(feed, ".agd-ev", function (a) { return feedEvById[a.dataset.id]; }, data.labels || {});
      // 限動資料晚到時補繪限時動態欄
      if (!storyShare.data && !storyShare.failed) storyShare.hooks.push(function () { updateBodies(); });
      render();
    }).catch(function (err) {
      console.error("chumei feed init failed:", err);
      feedStatus.fail(err);
      // SSR 已預先渲染第一頁；抓不到 posts.json 就留著靜態內容
      if (!feed.firstElementChild) feed.innerHTML = '<p class="empty">貼文載入失敗。</p>';
    });
  }

  // ---- /source/ 機構名錄（表格＋篩選） ----
  function initSources() {
    var table = document.getElementById("source-table");
    if (!table) return;
    var KIND = { club: "社團", gov: "自治組織", dept: "系所", unit: "校方單位", bulletin: "公告系統", ext: "校外" };
    var PLAT = { instagram: "IG", facebook: "FB", threads: "Threads", x: "X", bulletin: "公告", website: "官網" };

    var sourceStatus = dataStatus(document.querySelector("main .filters") || table, "名錄", {
      fallback: "下方是稍早整理的完整名錄，篩選、排序與搜尋要等資料載入後才能使用。"
    });
    fetchDataJSON("/data/sources.json").then(function (data) {
      sourceStatus.done();
      var entries = data.entries;
      var state = { follow: "all", school: "all", status: "all", kind: "all", tag: "all", platform: "all", sort: "follow", dir: "desc", q: "" };
      var params = new URLSearchParams(location.search);
      Object.keys(state).forEach(function (k) { if (params.get(k)) state[k] = params.get(k); });
      function followed(id) {
        return !!(window.chumeiFollow && window.chumeiFollow.isFollowed(id));
      }
      function followCount(id) {
        return window.chumeiFollow ? window.chumeiFollow.count(id) : 0;
      }

      var groups = {};
      function chips(id, options, key) {
        var host = document.getElementById(id);
        if (!host) return;
        groups[key] = { options: options, buttons: {} };
        options.forEach(function (opt) {
          var b = document.createElement("button");
          b.className = "fchip";
          b.dataset.value = opt[0];
          b.innerHTML = '<span class="fchip-label">' + esc(opt[1]) + '</span><span class="fchip-count" aria-hidden="true"></span>';
          b.setAttribute("aria-pressed", String(state[key] === opt[0]));
          groups[key].buttons[opt[0]] = b;
          b.addEventListener("click", function () {
            state[key] = opt[0];
            host.querySelectorAll(".fchip").forEach(function (x) {
              x.setAttribute("aria-pressed", String(x.dataset.value === opt[0]));
            });
            render();
          });
          host.appendChild(b);
        });
      }
      function expandableChips(id, key, limit) {
        var host = document.getElementById(id);
        if (!host) return;
        var buttons = Array.prototype.slice.call(host.querySelectorAll(".fchip"));
        if (buttons.length <= limit) return;
        var activeIndex = buttons.findIndex(function (b) { return b.dataset.value === state[key]; });
        var expanded = activeIndex >= limit;
        var toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = "filter-expand";
        toggle.setAttribute("aria-controls", id);
        function draw() {
          buttons.forEach(function (b, i) { b.hidden = !expanded && i >= limit; });
          toggle.setAttribute("aria-expanded", String(expanded));
          toggle.textContent = expanded ? "收合" : "展開全部（還有 " + (buttons.length - limit) + " 個）";
        }
        toggle.addEventListener("click", function () { expanded = !expanded; draw(); });
        host.appendChild(toggle);
        draw();
      }
      // 只在 /notify/ 出現（/source/ 沒有這個容器，chips 會直接略過）
      chips("sf-follow", [["all", "全部單位"], ["on", "只看已追蹤"]], "follow");
      chips("sf-school", [["all", "全部"], ["nthu", "清大"], ["nycu", "陽明交大"], ["nycu-guangfu", "交大校區"], ["nycu-yangming", "陽明校區"]], "school");
      chips("sf-status", [["all", "全部"], ["covered", "已收錄"], ["uncovered", "尚未收錄"]], "status");
      chips("sf-kind", [["all", "全部"]].concat(Object.keys(KIND).map(function (k) { return [k, KIND[k]]; })), "kind");
      var tagTotals = {};
      entries.forEach(function (e) { if (e.category) tagTotals[e.category] = (tagTotals[e.category] || 0) + 1; });
      var tagOptions = [["all", "全部"]].concat(Object.keys(tagTotals).sort(function (a, b) {
        return (tagTotals[b] - tagTotals[a]) || a.localeCompare(b, "zh-Hant");
      }).map(function (tag) { return [tag, tag]; }));
      chips("sf-tag", tagOptions, "tag");
      expandableChips("sf-tag", "tag", 8);
      chips("sf-platform", [["all", "全部"], ["instagram", "IG"], ["facebook", "FB"], ["threads", "Threads"], ["x", "X"]], "platform");

      var search = document.getElementById("search");
      if (search) {
        search.value = state.q;
        search.addEventListener("input", function () { state.q = search.value.trim(); render(); });
      }
      // 追蹤數會影響「只看已追蹤」的計數與清單內容
      window.addEventListener("chumei-follow-change", function () {
        if (groups.follow || state.sort === "follow") render();
      });

      function matches(e, ok, ov) {
        function v(k) { return ok === k ? ov : state[k]; }
        if (v("follow") === "on" && !followed(e.id)) return false;
        var sch = v("school");
        if (sch === "nycu-guangfu") { if (e.school !== "nycu" || e.campus === "yangming") return false; }
        else if (sch === "nycu-yangming") { if (e.school !== "nycu" || e.campus !== "yangming") return false; }
        else if (sch !== "all" && e.school !== sch) return false;
        if (v("status") === "covered" && !e.links.length) return false;
        if (v("status") === "uncovered" && e.links.length) return false;
        if (v("kind") !== "all" && e.kind !== v("kind")) return false;
        if (v("tag") !== "all" && e.category !== v("tag")) return false;
        if (v("platform") !== "all" && !e.links.some(function (l) { return l.platform === v("platform"); })) return false;
        if (state.q) {
          var hay = (e.name + " " + (e.category || "") + " " + e.links.map(function (l) { return l.label; }).join(" ")).toLowerCase();
          if (hay.indexOf(state.q.toLowerCase()) === -1) return false;
        }
        return true;
      }

      function fmtUpdated(iso) {
        if (!iso) return "—";
        var d = new Date(iso);
        if (isNaN(d.getTime())) return "—";
        var days = (Date.now() - d.getTime()) / 864e5;
        if (days < 1) return "今天";
        if (days < 30) return Math.round(days) + " 天前";
        // 今年只寫月/日，往年寫完整年/月/日（手機欄寬放得下）
        return d.getFullYear() === new Date().getFullYear()
          ? (d.getMonth() + 1) + "/" + d.getDate()
          : d.getFullYear() + "/" + (d.getMonth() + 1) + "/" + d.getDate();
      }

      function row(e) {
        var perPlatform = {}, seenPlatform = {};
        e.links.forEach(function (l) { perPlatform[l.platform] = (perPlatform[l.platform] || 0) + 1; });
        var PLAT_FULL = { instagram: "Instagram", facebook: "Facebook", threads: "Threads", x: "X", bulletin: "公告頁", website: "官網" };
        // 只列平台短名、一行排開；同平台多帳號加序號，完整帳號放 tooltip 與 aria-label
        var links = e.links.map(function (l) {
          var n = seenPlatform[l.platform] = (seenPlatform[l.platform] || 0) + 1;
          var label = l.label && l.label !== "Facebook" && l.label !== "公告頁" && l.label !== PLAT[l.platform] ? l.label : linkHandle(l.url);
          var full = (PLAT_FULL[l.platform] || l.platform) + (label ? " " + label : "");
          return '<a class="src-link" href="' + esc(l.url) + '" rel="noopener" target="_blank" title="' + esc(full) + '" aria-label="' + esc(full) + '">' +
            esc(PLAT[l.platform] || l.platform) + (perPlatform[l.platform] > 1 && n > 1 ? '<span class="src-link-n">（' + n + "）</span>" : "") + "</a>";
        }).join("");
        var avatar = e.avatar
          ? '<img class="src-avatar src-c-ava" src="' + esc(e.avatar) + '" alt="" loading="lazy">'
          : '<span class="src-avatar src-c-ava src-avatar-fallback av-' + esc(e.school) + '">' + esc(e.name.replace(/^(清大|交大|陽明|國立)/, "").charAt(0) || "？") + "</span>";
        // 手機版：chips 行整個收掉，only 一顆迷你校別章（有校區時校區優先）
        var mLabel = e.school === "nthu" ? "清大"
          : e.school === "nycu" ? (e.campus === "yangming" ? "陽明" : e.campus === "guangfu" ? "交大" : "陽明交大")
          : "其他";
        return '<div class="src-row' + (e.links.length ? "" : " src-uncovered") + '">' +
          '<span class="src-id src-c-id" aria-label="名錄 ID ' + e.id + '">#' + e.id + "</span>" +
          '<span class="src-c-name">' + avatar +
          '<a class="src-name" href="/org/' + e.id + '/">' + esc(e.name) + "</a>" +
          '<span class="chip chip-m chip-' + esc(e.school) + '">' + mLabel + "</span></span>" +
          '<span class="chips src-c-chips">' +
          '<span class="chip chip-school chip-' + esc(e.school) + '">' + esc(e.school === "nthu" ? "清大" : e.school === "nycu" ? "陽明交大" : "其他") + "</span>" +
          (e.campus ? '<span class="chip chip-campus">' + (e.campus === "yangming" ? "陽明" : "交大") + "</span>" : "") +
          '<span class="chip chip-extra">' + esc(KIND[e.kind] || "") + "</span>" +
          (e.category ? '<span class="chip chip-extra">' + esc(e.category) + "</span>" : "") +
          "</span>" +
          '<div class="src-links">' + (links || '<span class="src-none">尚未找到公開帳號</span>') + "</div>" +
          '<div class="src-upd" title="' + esc(e.updated || "") + '">' + fmtUpdated(e.updated) + "</div>" +
          '<div class="src-ev">' + (e.events ? e.events + " 場" : "—") + "</div>" +
          '<button class="heart-btn heart-btn-label src-c-follow" data-org-id="' + e.id + '" data-org-name="' + esc(e.name) +
          '" aria-pressed="' + followed(e.id) + '" aria-label="追蹤 ' + esc(e.name) + '" title="追蹤 ' + esc(e.name) + '">' +
          '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/></svg>' +
          '<span class="hb-follow">追蹤</span><span class="hb-following">追蹤中</span></button>' +
          "</div>";
      }

      var SORTS = {
        events: function (a, b) { return (b.events - a.events) || (b.links.length - a.links.length) || a.name.localeCompare(b.name, "zh-Hant"); },
        updated: function (a, b) { return ((b.updated || "").localeCompare(a.updated || "")) || (b.events - a.events); },
        follow: function (a, b) { return (followCount(b.id) - followCount(a.id)) || (b.events - a.events) || a.name.localeCompare(b.name, "zh-Hant"); },
        name: function (a, b) { return a.name.localeCompare(b.name, "zh-Hant"); },
        id: function (a, b) { return a.id - b.id; }
      };
      var SORT_DEFAULT_DIR = { events: "desc", updated: "desc", follow: "desc", name: "asc", id: "asc" };
      var SORT_BASE_DESC = { events: true, updated: true, follow: true, name: false, id: false }; // SORTS 天然方向

      function headHtml() {
        function th(key, label, extraCls) {
          var arrow = sortIcon(state.sort === key ? state.dir : "both");
          return '<button class="src-th' + (extraCls ? " " + extraCls : "") +
            (state.sort === key ? " src-th-on" : "") + '" data-sort="' + key + '">' + label + arrow + "</button>";
        }
        return '<div class="src-head">' +
          th("id", "ID") + th("name", "名稱", "src-th-left") +
          '<span class="src-th-plain">標籤</span><span class="src-th-plain src-th-links">連結</span>' +
          th("updated", "更新") + th("events", "收錄") +
          th("follow", "追蹤人數", "src-th-follow") + "</div>";
      }

      var filterToggle = collapsibleFilters(document.querySelector("main .filters"), function () {
        return ["status", "kind", "tag", "platform"].filter(function (k) { return state[k] !== "all"; }).length;
      });
      var sourceLimit = 60;
      var moreSources = document.createElement("button");
      moreSources.className = "fchip";
      moreSources.textContent = "顯示更多單位";
      table.after(moreSources);
      moreSources.addEventListener("click", function () { sourceLimit += 60; render(true); });
      function render(keepLimit) {
        if (keepLimit !== true) sourceLimit = 60;
        Object.keys(groups).forEach(function (key) {
          groups[key].options.forEach(function (opt) {
            var b = groups[key].buttons[opt[0]];
            if (b) b.querySelector(".fchip-count").textContent = String(entries.filter(function (e) { return matches(e, key, opt[0]); }).length);
          });
        });
        var list = entries.filter(function (e) { return matches(e); }).sort(SORTS[state.sort] || SORTS.follow);
        var natural = SORT_BASE_DESC[state.sort] ? "desc" : "asc";
        if (state.dir !== natural) list.reverse();
        document.getElementById("src-count").textContent = "符合 " + list.length + " 個單位，已顯示 " + Math.min(sourceLimit, list.length) + " 個。";
        moreSources.hidden = sourceLimit >= list.length;
        var emptyHtml = state.follow === "on" && !(window.chumeiFollow && window.chumeiFollow.following().length)
          ? emptyState("你還沒有追蹤任何單位", "在名錄或活動頁按「追蹤」，之後就能在這裡只看你追蹤的單位，也能讓推播和訂閱只通知它們。", "/source/", "瀏覽全部單位")
          : emptyState("沒有符合條件的單位", "換個關鍵字，或減少篩選條件再試一次。若你知道某個單位的公開帳號，也可以回報給竹梅。", "/source/", "清除篩選");
        document.querySelector("main > .filters").classList.toggle("no-match", !list.length);
        table.innerHTML = list.length ? headHtml() + list.slice(0, sourceLimit).map(row).join("") : emptyHtml;
        if (filterToggle) filterToggle.update();
        var qs = new URLSearchParams();
        Object.keys(state).forEach(function (k) {
          if (!state[k] || state[k] === "all") return;
          if (k === "sort" && state.sort === "follow") return;
          if (k === "dir" && state.dir === (SORT_DEFAULT_DIR[state.sort] || "desc")) return;
          qs.set(k, state[k]);
        });
        history.replaceState(null, "", qs.toString() ? "?" + qs.toString() : location.pathname);
        pageSEO.refresh(list.length + " 個單位符合條件。");
      }
      table.addEventListener("click", function (ev) {
        var th = ev.target.closest(".src-th");
        if (!th) return;
        var key = th.dataset.sort;
        if (state.sort === key) {
          state.dir = state.dir === "asc" ? "desc" : "asc";
        } else {
          state.sort = key;
          state.dir = SORT_DEFAULT_DIR[key];
        }
        render();
      });
      render();
    }).catch(function (err) {
      sourceStatus.fail(err);
      // If enhancement fails, expose the full SSR directory kept for no-JS clients.
      var fallback = table.querySelector("noscript");
      if (fallback) { fallback.insertAdjacentHTML("beforebegin", fallback.textContent); fallback.remove(); }
      if (!table.firstElementChild) table.innerHTML = '<p class="empty">名錄載入失敗。</p>';
    });
  }

  // 篩選面板：手機是底部面板、桌機是浮層；都有「看 N 場」收尾，改了條件立刻知道剩多少
  function filterSheet(details, onClear) {
    var panel = details && details.querySelector(".feed-filters-panel");
    if (!panel) return { done: function () {} };
    var summary = details.querySelector("summary");
    var head = document.createElement("div"), foot = document.createElement("div"), backdrop = document.createElement("div");
    head.className = "sheet-head";
    head.innerHTML = '<strong>篩選</strong><button type="button" class="sheet-close" aria-label="關閉篩選"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>';
    foot.className = "sheet-foot";
    foot.innerHTML = (onClear ? '<button type="button" class="btn sheet-clear">清除條件</button>' : "") + '<button type="button" class="btn btn-primary sheet-done">看結果</button>';
    backdrop.className = "sheet-backdrop";
    panel.insertBefore(head, panel.firstChild); panel.appendChild(foot);
    details.insertBefore(backdrop, panel);
    function close() { details.open = false; summary.focus({ preventScroll: true }); }
    head.querySelector("button").addEventListener("click", close);
    foot.querySelector(".sheet-done").addEventListener("click", close);
    backdrop.addEventListener("click", close);
    if (onClear) foot.querySelector(".sheet-clear").addEventListener("click", onClear);
    // 手機上面板蓋住整頁：焦點留在面板內。Escape 不論焦點在哪都能關，關閉後回到「更多篩選」
    var modal = window.matchMedia("(max-width: 700px)");
    document.addEventListener("keydown", function (event) {
      if (!details.open || document.querySelector(".search-ov")) return;
      if (event.key === "Escape") { event.preventDefault(); close(); }
      else if (modal.matches) keepDialogFocus(panel, event);
    });
    details.addEventListener("toggle", function () {
      document.body.classList.toggle("sheet-open", details.open);
      if (!details.open || !modal.matches) { panel.removeAttribute("role"); panel.removeAttribute("aria-modal"); return; }
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-modal", "true");
      panel.setAttribute("aria-label", "篩選");
      if (!panel.contains(document.activeElement)) head.querySelector("button").focus({ preventScroll: true });
    });
    return { done: function (text) { foot.querySelector(".sheet-done").textContent = text; } };
  }

  // 表單送出後若被退回，把剛才輸入的內容放回去（只存在這個分頁）；游標移到出錯的欄位
  function initKeptForms() { document.querySelectorAll("form[data-keep]").forEach(function (form) {
    var key = "chumei-form-" + form.dataset.keep, bad = form.querySelector('[aria-invalid="true"]');
    try {
      var kept = JSON.parse(sessionStorage.getItem(key) || "null");
      sessionStorage.removeItem(key);
      if (bad && kept) Object.keys(kept).forEach(function (name) {
        var field = form.elements[name];
        if (!field) return;
        if (field.type === "checkbox") field.checked = !!kept[name];  // 公開設定要跟著保留，不然會悄悄變回原值
        else field.value = kept[name];
      });
    } catch (e) {}
    // 網址帶著 #submit 時瀏覽器會在載入後重設焦點，等它做完再移
    if (bad) window.addEventListener("load", function () { setTimeout(function () { bad.focus(); }, 0); });
    form.addEventListener("submit", function () {
      var values = {};
      form.querySelectorAll('input[type="text"], input[type="url"], input:not([type]), input[type="checkbox"]').forEach(function (input) { values[input.name] = input.type === "checkbox" ? input.checked : input.value; });
      try { sessionStorage.setItem(key, JSON.stringify(values)); } catch (e) {}
    });
  }); }

  // ---- 首頁「接下來的活動」：伺服器先畫好，這裡拿掉已結束的、把日期換成今天／明天 ----
  function initSoon() {
    var soon = document.getElementById("home-soon");
    if (!soon) return;
    var shown = 0;
    soon.querySelectorAll(".soon-card").forEach(function (card) {
      var e = { start_at: card.dataset.start, end_at: card.dataset.end, all_day: card.dataset.allDay === "1" };
      if (!eventHasNotEnded(e) || shown >= 8) { card.remove(); return; }
      shown++;
      var d = new Date(e.start_at), n = daysFromToday(d), day = card.querySelector(".soon-day");
      if (day) day.textContent = d <= new Date() && ongoingLabel(e) ? "進行中" : n === 0 ? "今天" : n === 1 ? "明天" : monthDay(d);
    });
    if (!shown) soon.hidden = true;
  }

  // ---- 活動頁：距離現在多久；結束後說明狀態，報名不再是主要按鈕 ----
  function initDetailTiming() {
    document.querySelectorAll(".detail-more [data-start]").forEach(function (link) {
      if (!eventHasNotEnded({ start_at: link.dataset.start, end_at: link.dataset.end, all_day: link.dataset.allDay === "1" })) link.querySelector(".org-ev-date").insertAdjacentHTML("beforeend", ' <span class="ended-tag">已結束</span>');
    });
    var detail = document.querySelector(".detail[data-start]");
    var when = detail && detail.querySelector(".meta-row dd");
    if (!when) return;
    var e = { start_at: detail.dataset.start, end_at: detail.dataset.end, all_day: detail.dataset.allDay === "1" };
    var start = new Date(e.start_at);
    if (isNaN(start.getTime())) return;
    var days = daysFromToday(start), ended = !eventHasNotEnded(e), label;
    if (ended) label = "已結束";
    else if (start <= new Date() && ongoingLabel(e)) label = "進行中";
    else label = days === 0 ? "今天" : days === 1 ? "明天" : days + " 天後";
    when.insertAdjacentHTML("beforeend", ' <span class="when-badge' + (ended ? " is-ended" : days <= 1 ? " is-near" : "") + '">' + label + "</span>");
    if (!ended) return;
    detail.classList.add("is-ended");
    var register = detail.querySelector(".detail-register");
    if (register) { register.classList.remove("btn-primary"); register.textContent = "查看活動頁"; }
    // 結束後不再邀請加入行程；已標記「我會去」的人仍看得到、也能移除
    var calendarLink = detail.querySelector(".detail-gcal");
    if (calendarLink) calendarLink.remove();
    var actions = detail.querySelector(".actions");
    if (actions) actions.insertAdjacentHTML("beforebegin", '<p class="ended-note">這場活動已經結束。<a href="/events/">看接下來的活動 →</a></p>');
  }

  // ---- IG 限時動態（首頁圓圈列＋動態牆＋燈箱） ----
  function initStories() {
    var strip = document.getElementById("story-strip");
    var wall = document.getElementById("story-wall");
    if (!strip && !wall) return;

    function notifyStoryColumns() {
      var hooks = storyShare.hooks;
      storyShare.hooks = [];
      hooks.forEach(function (f) { f(); });
    }

    if (document.querySelector("[data-stories-disabled]")) {
      storyShare.data = { flat: [] };
      notifyStoryColumns();
      return;
    }
    fetch("/data/stories.json")
      .then(function (r) {
        if (!r.ok) throw new Error("Stories response failed");
        return r.json();
      })
      .then(function (data) {
        var stories = data.stories;
        if (!Array.isArray(stories)) throw new Error("Stories response is invalid");
        if (!stories.length) {
          storyShare.data = { flat: [] };
          if (wall) wall.innerHTML = emptyState("現在沒有限時動態", "限動發布 48 小時後就會下架，晚點再來看看；也可以先逛逛接下來的活動。", "/events/", "瀏覽活動");
          notifyStoryColumns();
          return;
        }
        // 依帳號分組，組序 = 該帳號最新限動時間
        var groups = {}, order = [];
        stories.forEach(function (s) {
          if (!groups[s.username]) { groups[s.username] = []; order.push(s.username); }
          groups[s.username].push(s);
        });
        var flat = [];
        order.forEach(function (u) { groups[u].forEach(function (s) { flat.push(s); }); });

        function ago(iso) {
          var h = Math.max(0, (Date.now() - new Date(iso).getTime()) / 36e5);
          return h < 1 ? Math.round(h * 60) + " 分鐘前" : Math.round(h) + " 小時前";
        }

        if (strip) {
          strip.hidden = false;
          strip.innerHTML = order.map(function (u) {
            var g = groups[u];
            return '<button class="story-item" data-user="' + esc(u) + '" aria-label="' + esc(g[0].name) + ' 的限時動態">' +
              '<span class="story-ring ring-' + esc(g[0].school) + '">' +
              '<img src="' + esc(g[0].media) + '" alt="">' +
              (g.length > 1 ? '<span class="story-count">' + g.length + "</span>" : "") +
              '</span><span class="story-name">' + esc(storyDisplayName(g[0].name)) + "</span></button>";
          }).join("");
          strip.addEventListener("click", function (ev) {
            var b = ev.target.closest(".story-item");
            if (b) openLightbox(flat.indexOf(groups[b.dataset.user][0]));
          });
        }

        // 只看追蹤：限動沒有 org_id，用 sources.json 的 sids（ig_<username>）對回單位
        var followToggle = document.getElementById("story-follow-toggle");
        if (followToggle) {
          var orgByUser = {};
          fetch("/data/sources.json").then(function (r) { return r.json(); }).then(function (sd) {
            (sd.entries || []).forEach(function (en) {
              (en.sids || []).forEach(function (sid) { if (sid.indexOf("ig_") === 0) orgByUser[sid.slice(3)] = en.id; });
            });
            applyStoryFollow();
          }).catch(function () {});
          var storyFollowOn = false;
          try { storyFollowOn = localStorage.getItem("chumei-stories-follow") === "on"; } catch (e) {}
          function applyStoryFollow() {
            var fw = window.chumeiFollow;
            var visible = 0;
            document.querySelectorAll(".story-card[data-user], .story-item[data-user]").forEach(function (el) {
              var hide = storyFollowOn && !(fw && orgByUser[el.dataset.user] && fw.isFollowed(orgByUser[el.dataset.user]));
              el.hidden = hide;
              if (!hide && el.classList.contains("story-card")) visible++;
            });
            followToggle.setAttribute("aria-pressed", String(storyFollowOn));
            var empty = document.getElementById("story-follow-empty");
            if (empty) empty.hidden = !(storyFollowOn && !visible);
          }
          followToggle.addEventListener("click", function () {
            storyFollowOn = !storyFollowOn;
            try { localStorage.setItem("chumei-stories-follow", storyFollowOn ? "on" : "off"); } catch (e) {}
            applyStoryFollow();
          });
          window.addEventListener("chumei-follow-change", applyStoryFollow);
          setTimeout(applyStoryFollow, 0);
        }

        if (wall) {
          wall.innerHTML = flat.map(function (s, i) {
            return '<button class="story-card" data-i="' + i + '" data-user="' + esc(s.username) + '">' +
              '<img src="' + esc(s.media) + '" alt="' + esc(s.name) + ' 的限時動態" loading="lazy">' +
              (s.is_video ? '<span class="sc-video">▶</span>' : "") +
              '<span class="sc-meta">' +
              (s.avatar ? '<img class="sc-avatar" src="' + esc(s.avatar) + '" alt="">' : "") +
              '<span class="sc-who"><strong>' + esc(storyDisplayName(s.name)) + "</strong>" + ago(s.taken_at) + "</span></span></button>";
          }).join("");
          wall.addEventListener("click", function (ev) {
            var b = ev.target.closest(".story-card");
            if (b) openLightbox(parseInt(b.dataset.i, 10));
          });
        }

        var lb = null, groupCur = 0, storyCur = 0, swipe = null, storyOpener = null;
        var storyDuration = 6500, storyElapsed = 0, storyStarted = 0, storyFrame = 0;
        var storyPaused = false, storyManualPause = false, storyHolding = false;
        var storyWheel = { x: 0, y: 0, last: 0, handled: false };
        var grouped = order.map(function (u) { return groups[u]; });
        function flatPosition(i) {
          var seen = 0;
          for (var g = 0; g < grouped.length; g++) {
            if (i < seen + grouped[g].length) return { group: g, story: i - seen };
            seen += grouped[g].length;
          }
          return { group: 0, story: 0 };
        }
        function openLightbox(i) {
          storyOpener = document.activeElement;
          var pos = flatPosition(Math.max(0, Math.min(flat.length - 1, i)));
          groupCur = pos.group;
          storyCur = pos.story;
          if (!lb) {
            lb = document.createElement("div");
            lb.className = "story-lightbox";
            lb.setAttribute("role", "dialog");
            lb.setAttribute("aria-modal", "true");
            lb.setAttribute("aria-label", "限時動態檢視器");
            lb.innerHTML = '<button class="slb-close" aria-label="關閉限時動態">×</button>' +
              '<div class="slb-deck">' +
              '<button class="slb-peek slb-peek-m2" data-group-shift="-2" aria-label="前兩個帳號"></button>' +
              '<button class="slb-peek slb-peek-m1" data-group-shift="-1" aria-label="上一個帳號"></button>' +
              '<button class="slb-nav slb-prev" data-group-shift="-1" aria-label="上一個帳號">‹</button>' +
              '<div class="slb-viewer"><div class="slb-figure"><div class="slb-progress" aria-label="這個帳號的限動進度"></div>' +
              '<div class="slb-head"></div><div class="slb-media"></div>' +
              '<button class="slb-hit slb-hit-prev" aria-label="上一則限時動態"></button>' +
              '<button class="slb-hit slb-hit-next" aria-label="下一則限時動態"></button></div>' +
              '<a class="slb-ig-link" rel="noopener" target="_blank">在 Instagram 查看 ↗</a></div>' +
              '<button class="slb-nav slb-next" data-group-shift="1" aria-label="下一個帳號">›</button>' +
              '<button class="slb-peek slb-peek-p1" data-group-shift="1" aria-label="下一個帳號"></button>' +
              '<button class="slb-peek slb-peek-p2" data-group-shift="2" aria-label="後兩個帳號"></button>' +
              '</div>';
            document.body.appendChild(lb);
            lb.addEventListener("click", function (ev) {
              if (ev.target === lb || ev.target.classList.contains("slb-close")) close();
              else if (ev.target.closest(".slb-pause")) togglePause();
              else if (ev.target.closest(".slb-hit-prev")) moveStory(-1);
              else if (ev.target.closest(".slb-hit-next")) moveStory(1);
              else {
                var shift = ev.target.closest("[data-group-shift]");
                if (shift) moveAccount(parseInt(shift.dataset.groupShift, 10));
              }
            });
            lb.addEventListener("touchstart", function (ev) {
              if (ev.touches.length !== 1 || ev.target.closest("a, .slb-close, .slb-pause")) { swipe = null; return; }
              var t = ev.touches[0];
              swipe = { x: t.clientX, y: t.clientY, dx: 0, dy: 0, started: Date.now(), decided: false, horizontal: false };
              storyHolding = true;
              pauseProgress();
            }, { passive: true });
            lb.addEventListener("touchmove", function (ev) {
              if (!swipe || ev.touches.length !== 1) return;
              var t = ev.touches[0];
              swipe.dx = t.clientX - swipe.x;
              swipe.dy = t.clientY - swipe.y;
              if (!swipe.decided) {
                if (Math.abs(swipe.dx) < 6 && Math.abs(swipe.dy) < 6) return;
                swipe.decided = true;
                swipe.horizontal = Math.abs(swipe.dx) > Math.abs(swipe.dy) * 1.15;
              }
              if (swipe.horizontal && ev.cancelable) ev.preventDefault();
            }, { passive: false });
            lb.addEventListener("touchend", function (ev) {
              if (!swipe) return;
              if (ev.changedTouches.length) {
                swipe.dx = ev.changedTouches[0].clientX - swipe.x;
                swipe.dy = ev.changedTouches[0].clientY - swipe.y;
              }
              var move = swipe;
              swipe = null;
              storyHolding = false;
              if (move.horizontal && Math.abs(move.dx) >= 48 && Math.abs(move.dx) > Math.abs(move.dy) * 1.15) {
                if (ev.cancelable) ev.preventDefault();
                moveAccount(move.dx < 0 ? 1 : -1);
                return;
              }
              if (move.dy > 100 && Math.abs(move.dy) > Math.abs(move.dx) * 1.25) {
                if (ev.cancelable) ev.preventDefault();
                close();
                return;
              }
              if (Math.abs(move.dx) < 12 && Math.abs(move.dy) < 12 && Date.now() - move.started < 450) {
                if (ev.cancelable) ev.preventDefault();
                moveStory(move.x < window.innerWidth * 0.34 ? -1 : 1);
                return;
              }
              resumeProgress();
            }, { passive: false });
            lb.addEventListener("touchcancel", function () {
              swipe = null;
              storyHolding = false;
              resumeProgress();
            }, { passive: true });
            // Desktop trackpads emit horizontal wheel events instead of touch events.
            // Keep this gesture state local to the lightbox so the Threads-style river
            // underneath cannot consume it; momentum from one gesture changes one story only.
            lb.addEventListener("wheel", function (ev) {
              var now = Date.now();
              if (now - storyWheel.last > 180) storyWheel = { x: 0, y: 0, last: now, handled: false };
              storyWheel.last = now;
              storyWheel.x += ev.deltaX || (ev.shiftKey ? ev.deltaY : 0);
              storyWheel.y += ev.shiftKey ? 0 : ev.deltaY;
              if (storyWheel.handled) {
                ev.preventDefault();
                ev.stopPropagation();
                return;
              }
              if (Math.abs(storyWheel.x) < 45 || Math.abs(storyWheel.x) <= Math.abs(storyWheel.y) * 1.15) return;
              ev.preventDefault();
              ev.stopPropagation();
              storyWheel.handled = true;
              moveStory(storyWheel.x > 0 ? 1 : -1);
            }, { passive: false });
            document.addEventListener("keydown", onKey);
            document.addEventListener("visibilitychange", function () {
              if (document.hidden) pauseProgress();
              else resumeProgress();
            });
          }
          lb.style.display = "flex";
          document.body.classList.add("story-open");
          document.body.style.overflow = "hidden";
          showCurrent();
          lb.querySelector(".slb-close").focus();
        }
        function onKey(ev) {
          if (!lb || lb.style.display === "none") return;
          keepDialogFocus(lb, ev);
          if (ev.key === "Escape") close();
          if (ev.key === "ArrowLeft") moveStory(-1);
          if (ev.key === "ArrowRight") moveStory(1);
          if (ev.key === " " && !ev.target.closest("button, a")) { ev.preventDefault(); togglePause(); }
        }
        function close() {
          lb.style.display = "none";
          document.body.classList.remove("story-open");
          document.body.style.overflow = "";
          cancelAnimationFrame(storyFrame);
          storyFrame = 0;
          storyWheel = { x: 0, y: 0, last: 0, handled: false };
          if (storyOpener && storyOpener.isConnected) storyOpener.focus();
        }
        function moveAccount(delta) {
          var next = groupCur + delta;
          if (next < 0 || next >= grouped.length) return;
          groupCur = next;
          storyCur = 0;
          showCurrent();
        }
        function moveStory(delta, fromAuto) {
          var nextStory = storyCur + delta;
          if (nextStory >= 0 && nextStory < grouped[groupCur].length) {
            storyCur = nextStory;
            showCurrent();
            return;
          }
          var nextGroup = groupCur + (delta > 0 ? 1 : -1);
          if (nextGroup >= 0 && nextGroup < grouped.length) {
            groupCur = nextGroup;
            storyCur = delta > 0 ? 0 : grouped[nextGroup].length - 1;
            showCurrent();
          } else if (fromAuto && delta > 0) close();
          else resumeProgress();
        }
        function peekHtml(groupIndex) {
          if (groupIndex < 0 || groupIndex >= grouped.length) return "";
          var p = grouped[groupIndex][0];
          return '<img src="' + esc(p.media) + '" alt="">' +
            '<span class="slb-peek-shade"></span><span class="slb-peek-meta">' +
            (p.avatar ? '<img src="' + esc(p.avatar) + '" alt="">' : "") +
            '<strong>' + esc(p.name) + '</strong><span>' + ago(p.taken_at) + "</span></span>";
        }
        function renderPeeks() {
          [-2, -1, 1, 2].forEach(function (shift) {
            var el = lb.querySelector('[data-group-shift="' + shift + '"]');
            if (!el || el.classList.contains("slb-nav")) return;
            var target = groupCur + shift;
            el.hidden = target < 0 || target >= grouped.length;
            el.innerHTML = el.hidden ? "" : peekHtml(target);
          });
          lb.querySelector(".slb-prev").hidden = groupCur <= 0;
          lb.querySelector(".slb-next").hidden = groupCur >= grouped.length - 1;
        }
        function updatePauseButton() {
          var b = lb && lb.querySelector(".slb-pause");
          if (!b) return;
          b.textContent = storyPaused ? "▶" : "Ⅱ";
          b.setAttribute("aria-label", storyPaused ? "繼續播放" : "暫停播放");
          b.setAttribute("aria-pressed", storyPaused ? "true" : "false");
        }
        function drawProgress() {
          var bars = lb.querySelectorAll(".slb-progress span");
          bars.forEach(function (bar, i) {
            var pct = i < storyCur ? 100 : (i === storyCur ? Math.min(100, storyElapsed / storyDuration * 100) : 0);
            bar.style.setProperty("--story-progress", pct + "%");
          });
        }
        function progressTick(now) {
          if (storyPaused || !lb || lb.style.display === "none") return;
          storyElapsed = now - storyStarted;
          drawProgress();
          if (storyElapsed >= storyDuration) { moveStory(1, true); return; }
          storyFrame = requestAnimationFrame(progressTick);
        }
        function startProgress() {
          cancelAnimationFrame(storyFrame);
          storyElapsed = 0;
          storyPaused = false;
          storyManualPause = false;
          storyHolding = false;
          storyStarted = performance.now();
          updatePauseButton();
          drawProgress();
          storyFrame = requestAnimationFrame(progressTick);
        }
        function pauseProgress() {
          if (storyPaused) return;
          storyElapsed = Math.min(storyDuration, performance.now() - storyStarted);
          storyPaused = true;
          cancelAnimationFrame(storyFrame);
          updatePauseButton();
          drawProgress();
        }
        function resumeProgress() {
          if (!storyPaused || storyManualPause || storyHolding || document.hidden || !lb || lb.style.display === "none") return;
          storyPaused = false;
          storyStarted = performance.now() - storyElapsed;
          updatePauseButton();
          storyFrame = requestAnimationFrame(progressTick);
        }
        function togglePause() {
          storyManualPause = !storyManualPause;
          if (storyManualPause) pauseProgress();
          else resumeProgress();
        }
        function showCurrent() {
          var s = grouped[groupCur][storyCur];
          lb.querySelector(".slb-progress").innerHTML = grouped[groupCur].map(function (_, i) {
            return '<span aria-label="第 ' + (i + 1) + ' 則，共 ' + grouped[groupCur].length + ' 則"></span>';
          }).join("");
          lb.querySelector(".slb-head").innerHTML =
            (s.avatar ? '<img class="slb-avatar" src="' + esc(s.avatar) + '" alt="">' : "") +
            '<span class="who"><strong>' + esc(storyDisplayName(s.name || s.username)) + '</strong><span class="sub">@' + esc(s.username) + '・' + ago(s.taken_at) + "</span></span>" +
            '<button class="slb-pause" aria-label="暫停播放" aria-pressed="false">Ⅱ</button>';
          lb.querySelector(".slb-media").innerHTML = '<img src="' + esc(s.media) + '" alt="">';
          lb.querySelector(".slb-ig-link").href = s.ig_url;
          renderPeeks();
          startProgress();
        }

        storyShare.data = { flat: flat, ago: ago };
        storyShare.open = openLightbox;
        notifyStoryColumns();
      })
      .catch(function () {
        storyShare.failed = true;
        if (wall) {
          wall.innerHTML = '<div class="data-status is-error" role="alert"><div class="data-status-text"><strong>限時動態暫時載入不了</strong>' +
            '<span>可能是網路不穩或伺服器忙碌，稍等一下再試。</span></div><button type="button" class="btn data-retry">重新載入</button></div>';
          wall.querySelector(".data-retry").addEventListener("click", function () { location.reload(); });
        }
        notifyStoryColumns();
      });
  }

  // ---- 共用活動 hover 預覽卡（日曆格／地圖 popup／河道 chips） ----
  var hoverPop = null;
  function bindEventHover(root, selector, resolve, labels) {
    if (!root || !window.matchMedia("(hover: hover)").matches) return;
    if (!hoverPop) {
      hoverPop = document.createElement("div");
      hoverPop.className = "cal-pop";
      hoverPop.hidden = true;
      document.body.appendChild(hoverPop);
      window.addEventListener("scroll", function () { hoverPop.hidden = true; }, { passive: true });
    }
    function fmtWhen(e) {
      var d = new Date(e.start_at);
      var base = (d.getMonth() + 1) + "/" + d.getDate() + "（" + "日一二三四五六"[d.getDay()] + "）";
      var t = "";
      if (!e.all_day) {
        t = String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
        var en = e.end_at ? new Date(e.end_at) : null;
        if (en && !isNaN(en.getTime()) && en > d && en.toDateString() === d.toDateString())
          t += "–" + String(en.getHours()).padStart(2, "0") + ":" + String(en.getMinutes()).padStart(2, "0");
      }
      var ong = ongoingLabel(e);
      if (ong) return base + (t ? " " + t : "") + "・" + ong;
      return t ? base + " " + t : base;
    }
    root.addEventListener("mouseover", function (ev) {
      var a = ev.target.closest(selector);
      if (!a) return;
      var e = resolve(a);
      if (!e) return;
      var cover = e.cover_image || e.poster_image;
      var where = [e.campus ? (labels.campus || {})[e.campus] : null, e.venue].filter(Boolean).join(" ");
      var goingN = window.chumeiGoing ? window.chumeiGoing.count(e.id) : 0;
      hoverPop.innerHTML =
        (cover ? '<img src="' + esc(cover) + '" alt="">' : "") +
        '<div class="cal-pop-body"><p class="chips">' +
        (e.school ? '<span class="chip chip-' + esc(e.school) + '">' + esc((labels.school || {})[e.school] || "") + "</span>" : "") +
        (e.category ? '<span class="chip">' + esc(e.category) + "</span>" : "") + "</p>" +
        "<strong>" + esc(e.title) + "</strong>" +
        '<span class="cal-pop-meta">' + esc(fmtWhen(e)) + (where ? "｜" + esc(where) : "") + "</span>" +
        (e.organizer ? '<span class="cal-pop-meta">' + esc(e.organizer) + "</span>" : "") +
        (goingN ? '<span class="cal-pop-meta">🎟 ' + goingN + " 人會去</span>" : "") + "</div>";
      hoverPop.hidden = false;
      var r = a.getBoundingClientRect();
      var pw = 280, ph = hoverPop.offsetHeight || 200;
      var x = Math.min(Math.max(8, r.left), window.innerWidth - pw - 12);
      var y = r.bottom + 8;
      if (y + ph > window.innerHeight - 8) y = Math.max(8, r.top - ph - 8);
      hoverPop.style.left = x + "px";
      hoverPop.style.top = y + "px";
    });
    root.addEventListener("mouseout", function (ev) {
      if (ev.target.closest(selector) && !(ev.relatedTarget && ev.relatedTarget.closest(selector))) hoverPop.hidden = true;
    });
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function storyDisplayName(name) {
    var raw = String(name || "").trim();
    if (!raw) return raw;
    var body = raw.replace(/^(?:(?:國立)?(?:陽明交通大學|陽明大學|交通大學|清華大學)|陽明交大|清大|交大|NYCU|NCTU|NTHU)[\s・｜|／/-]*/i, "").trim();
    return body || raw;
  }
  // Keep in sync with scripts/event_time.py: inclusive dates, exclusive timed ends.
  function eventHasNotEnded(e, now) {
    function parse(value) {
      if (!value) return NaN;
      var iso = String(value);
      if (iso.length === 10) iso += "T00:00:00";
      if (!/(Z|[+-]\d{2}:?\d{2})$/.test(iso)) iso += "+08:00";
      return Date.parse(iso);
    }
    var start = parse(e.start_at), end = parse(e.end_at);
    if (isNaN(start)) return false;
    var raw = e.end_at;
    var dateEnd = raw && String(raw).length === 10;
    if (isNaN(end) || end < start) { raw = e.start_at; dateEnd = true; }
    if (e.all_day || dateEnd) {
      var zone = String(raw).match(/(Z|[+-]\d{2}:?\d{2})$/);
      end = parse(String(raw).slice(0, 10) + "T00:00:00" + (zone ? zone[0] : "+08:00")) + 86400000;
    }
    return end > (now || new Date()).getTime();
  }

  function ongoingLabel(e) {
    // 跨日進行中的活動（展覽、申請期間）：顯示「進行中」而非幾個月前的開始日
    if (!e || !e.end_at) return null;
    var s = new Date(e.start_at), en = new Date(e.end_at), now = new Date();
    if (isNaN(s.getTime()) || isNaN(en.getTime()) || s > now || en < now) return null;
    return "進行中・至 " + (en.getMonth() + 1) + "/" + en.getDate() + "（" + "日一二三四五六"[en.getDay()] + "）";
  }

  function isPeriodEvent(e) { return e.schedule_kind === "period"; }
  function periodLabel(e) {
    var s = (e.start_at || "").slice(0, 10).split("-"), en = (e.end_at || "").slice(0, 10).split("-");
    return Number(s[1]) + "/" + Number(s[2]) + "–" + Number(en[1]) + "/" + Number(en[2]);
  }

  // 有場地名稱時不再冠上「其他地點」，場地已含校區名時也不重複（build_site.py place_label 同構）
  function placeLabel(e, labels) {
    var campus = (e.campus && labels.campus[e.campus]) || "", venue = (e.venue || "").trim();
    if (venue && (e.campus === "other" || venue.indexOf(campus) === 0)) return venue;
    return [campus, venue].filter(Boolean).join(" ");
  }
  // 校別一律寫字，色條只是輔助（build_site.py school_tag 同構）
  function schoolTag(school) {
    var name = { nthu: "清大", nycu: "陽明交大", both: "兩校", external: "校外" }[school];
    return name ? '<span class="sch sch-' + esc(school) + '">' + name + "</span>" : "";
  }
  function monthDay(d) { return (d.getMonth() + 1) + "/" + d.getDate() + "（" + "日一二三四五六"[d.getDay()] + "）"; }
  function clock(d) { return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); }
  // 只公告日期的活動（資料是整天或 00:00）寫「未註明時間」，不寫成半夜開始，也不猜是全天
  function clockLabel(e) {
    var d = new Date(e.start_at);
    return e.all_day || (d.getHours() === 0 && d.getMinutes() === 0) ? "未註明時間" : clock(d);
  }
  function daysFromToday(d) {
    var a = new Date(), b = new Date(d);
    a.setHours(0, 0, 0, 0); b.setHours(0, 0, 0, 0);
    return Math.round((b - a) / 864e5);
  }
  // 定時活動依日期分組；已開始且還沒結束的跨日活動歸在「進行中」，排在最前面
  function dayGroups(events) {
    var groups = {}, order = [];
    events.forEach(function (e) {
      var d = new Date(e.start_at), n = daysFromToday(d), key = n < 0 && ongoingLabel(e) ? "ongoing" : String(n);
      if (!groups[key]) {
        var near = n === 0 ? "今天" : n === 1 ? "明天" : "";
        groups[key] = { kind: key === "ongoing" ? "ongoing" : "day", events: [],
          title: key === "ongoing" ? "<strong>進行中</strong>" : near ? "<strong>" + near + "</strong> " + monthDay(d) : "<strong>" + monthDay(d) + "</strong>" };
        order.push(key);
      }
      groups[key].events.push(e);
    });
    order.sort(function (a, b) { return (a === "ongoing" ? -Infinity : Number(a)) < (b === "ongoing" ? -Infinity : Number(b)) ? -1 : 1; });
    return order.map(function (key) { return groups[key]; });
  }

  // 活動列表依「下一個關鍵時間」排序：尚未開始看開始時間，進行中看截止時間。
  function eventSortTime(e, now) {
    var starts = new Date(e.start_at).getTime();
    var ends = e.end_at ? new Date(e.end_at).getTime() : NaN;
    return !isNaN(ends) && starts <= now && now <= ends ? ends : starts;
  }

  function todayStr() {
    var d = new Date();
    return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  }

  // ---- 活動河道 ----
  function initList(bundle) {
    var labels = bundle.labels;
    var state = { sort: "time", time: "7d", going: "all", follow: "all", school: "all", campus: "all", cat: "all", org: "all", reg: "all", fee: "all", q: "", from: "", to: "" };
    function followedOrg(id) { return !!(id && window.chumeiFollow && window.chumeiFollow.isFollowed(id)); }

    var params = new URLSearchParams(location.search);
    // from／to：指定起訖日（Bot 的「下週」「這週末」連結用），優先於時間選項
    ["from", "to"].forEach(function (k) { if (/^\d{4}-\d{2}-\d{2}$/.test(params.get(k) || "")) state[k] = params.get(k); });
    function rangeLabel() {
      function short(day) { var p = day.split("-"); return Number(p[1]) + "/" + Number(p[2]); }
      return !state.from && !state.to ? "" : state.from === state.to ? short(state.from) : (state.from ? short(state.from) : "") + "–" + (state.to ? short(state.to) : "");
    }
    ["time", "going", "follow", "school", "campus", "cat", "org", "reg", "fee", "q"].forEach(function (k) {
      if (params.get(k)) state[k] = params.get(k);
    });
    if (state.time === "week") state.time = "7d";

    var moreFilters = document.getElementById("more-filters");
    function moreActive() {
      return state.going === "on" || state.follow === "on" || state.school !== "all" || state.campus !== "all" || state.cat !== "all" ||
        state.org !== "all" || state.reg !== "all" || state.fee !== "all";
    }
    // 帶著篩選條件進來時不展開整片篩選；改在篩選列下方列出已選條件，可逐一移除
    var activeBar = document.createElement("div");
    activeBar.className = "active-filters";
    activeBar.setAttribute("aria-label", "已選條件");
    var filtersEl = document.querySelector("main .filters");
    if (filtersEl) filtersEl.appendChild(activeBar);
    var MORE_KEYS = ["going", "follow", "school", "campus", "cat", "org", "reg", "fee"];
    function renderActive() {
      var on = MORE_KEYS.filter(function (k) { return state[k] && state[k] !== "all"; });
      if (rangeLabel()) on.unshift("range");
      // 桌機上方捷徑已亮起並可直接取消的條件，不重複列一次；手機的捷徑列會橫向捲出畫面，仍要列出
      var shownAbove = document.body.classList.contains("events-compact") ? [] : hubLinks.map(function (link) { return HUB_FILTER[link.getAttribute("href")]; }).filter(function (rule) { return rule && state[rule[0]] === rule[1]; }).map(function (rule) { return rule[0]; });
      on = on.filter(function (k) { return shownAbove.indexOf(k) < 0; });
      activeBar.hidden = !on.length;
      activeBar.innerHTML = on.length ? '<span class="active-filters-label">已選條件</span>' + on.map(function (k) {
        var group = chipGroups[k], opt = group && group.options.filter(function (o) { return o[0] === state[k]; })[0];
        var text = k === "range" ? rangeLabel() : opt ? opt[1] : state[k];
        return '<button type="button" class="fchip active-filter" data-key="' + esc(k) + '" aria-label="移除條件：' + esc(text) + '">' +
          esc(text) + '<span aria-hidden="true" class="active-filter-x">×</span></button>';
      }).join("") + (on.length > 1 ? '<button type="button" class="filter-expand active-filters-clear">全部清除</button>' : "") : "";
    }
    activeBar.addEventListener("click", function (event) {
      var chip = event.target.closest(".active-filter"), clear = event.target.closest(".active-filters-clear");
      if (!chip && !clear) return;
      clearKeys(clear ? MORE_KEYS.concat("range") : [chip.dataset.key]);
    });
    function clearKeys(keys) {
      keys.forEach(function (k) {
        if (k === "range") state.from = state.to = "";
        else state[k] = "all";
      });
      render();
    }
    var sheet = filterSheet(moreFilters, function () { clearKeys(MORE_KEYS); });
    // 標題下的三個入口：直接套用條件並標出已選；沒有 JS 時仍是各自的分類頁
    var HUB_FILTER = { "/events/nthu/": ["school", "nthu"], "/events/nycu/": ["school", "nycu"], "/events/talks/": ["cat", "演講"] };
    var hubLinks = Array.prototype.slice.call(document.querySelectorAll(".hero .feed-hub"));
    hubLinks.forEach(function (link) {
      var rule = HUB_FILTER[link.getAttribute("href")];
      if (!rule) return;
      link.addEventListener("click", function (event) {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button) return;
        event.preventDefault();
        state[rule[0]] = state[rule[0]] === rule[1] ? "all" : rule[1];
        render();
      });
    });

    var cats = {};
    (bundle.categories || bundle.events.map(function (e) { return e.category || "其他"; })).forEach(function (cat) { cats[cat] = 1; });
    // 網址帶入的類型不在目前資料裡（例如舊連結）：仍列成選項並標成已選，看得出是它讓結果變少，也能移除
    if (state.cat && state.cat !== "all") cats[state.cat] = 1;

    var rangeStart = new Date();

    var chipGroups = {};
    buildChips("f-sort", [["time", "時間"], ["going", "熱門"]], "sort");
    buildChips("f-time", [
      ["24h", "24 小時"], ["3d", "3 天"], ["7d", "7 天"], ["30d", "1 個月"],
      ["upcoming", "未來全部"], ["all", "含已結束"]
    ], "time");
    buildChips("f-going", [["all", "全部活動"], ["on", "我會去"]], "going");
    buildChips("f-follow", [["all", "所有單位"], ["on", "已追蹤單位"]], "follow");
    buildChips("f-school", [["all", "全部"], ["nthu", "清大"], ["nycu", "陽明交大"], ["both", "兩校聯合"]], "school");
    buildChips("f-campus", [["all", "全部校區"]].concat(Object.keys(labels.campus).map(function (k) { return [k, labels.campus[k]]; })), "campus");
    buildChips("f-cat", [["all", "全部類型"]].concat(Object.keys(cats).sort().map(function (k) { return [k, k]; })), "cat");
    buildChips("f-org", [["all", "全部主辦"], ["official", "校方"], ["department", "系所"], ["club", "社團"], ["external", "校外"]], "org");
    buildChips("f-reg", [["all", "全部"], ["required", "需報名"], ["free", "自由入場"]], "reg");
    buildChips("f-fee", [["all", "全部"], ["free", "免費"], ["paid", "付費"]], "fee");
    window.addEventListener("chumei-follow-change", function () { render(); });

    var search = document.getElementById("search");
    if (search) {
      search.value = state.q;
      search.addEventListener("input", function () { state.q = search.value.trim(); render(); });
    }

    function buildChips(id, options, key) {
      var host = document.getElementById(id);
      if (!host) return;
      chipGroups[key] = { host: host, options: options, buttons: {} };
      options.forEach(function (opt) {
        var b = document.createElement("button");
        b.className = "fchip";
        b.dataset.value = opt[0];
        b.dataset.label = opt[1];
        b.innerHTML = '<span class="fchip-label">' + esc(opt[1]) + '</span><span class="fchip-count" aria-hidden="true"></span>';
        chipGroups[key].buttons[opt[0]] = b;
        b.setAttribute("aria-pressed", String(state[key] === opt[0]));
        b.addEventListener("click", function () {
          state[key] = opt[0];
          if (key === "time") state.from = state.to = "";
          host.querySelectorAll(".fchip").forEach(function (x) {
            x.setAttribute("aria-pressed", String(x.dataset.value === opt[0]));
          });
          render();
        });
        host.appendChild(b);
      });
    }

    function matches(e, overrideKey, overrideValue) {
      function value(key) { return overrideKey === key ? overrideValue : state[key]; }
      var timeRange = value("time");
      if ((state.from || state.to) && overrideKey !== "time") {
        var first = (e.start_at || "").slice(0, 10), last = (e.end_at || "").slice(0, 10) || first;
        if ((state.to && first > state.to) || (state.from && last < state.from)) return false;
      } else if (timeRange !== "all") {
        var starts = new Date(e.start_at);
        if (!eventHasNotEnded(e, rangeStart)) return false;
        if (timeRange !== "upcoming") {
          var rangeEnd = new Date(rangeStart);
          if (timeRange === "24h") rangeEnd.setHours(rangeEnd.getHours() + 24);
          if (timeRange === "3d") rangeEnd.setDate(rangeEnd.getDate() + 3);
          if (timeRange === "7d") rangeEnd.setDate(rangeEnd.getDate() + 7);
          if (timeRange === "30d") rangeEnd.setMonth(rangeEnd.getMonth() + 1);
          if (starts > rangeEnd) return false;
        }
      }
      if (value("going") === "on" && !(window.chumeiGoing && window.chumeiGoing.isGoing(e.id))) return false;
      if (value("follow") === "on" && !followedOrg(e.org_id)) return false;
      if (value("school") !== "all" && e.school !== value("school") && !(value("school") !== "both" && e.school === "both")) return false;
      if (value("campus") !== "all" && e.campus !== value("campus")) return false;
      if (value("cat") !== "all" && (e.category || "其他") !== value("cat")) return false;
      if (value("org") !== "all" && e.organizer_type !== value("org")) return false;
      if (value("reg") !== "all" && e.reg !== value("reg")) return false;
      if (value("fee") !== "all" && e.fee !== value("fee")) return false;
      if (state.q) {
        // 和查詢 Bot 同一套規則：以空白分開的每個詞都要出現，說明文字也算
        var hay = [e.title, e.summary, e.description, e.organizer, e.venue].join(" ").toLowerCase();
        if (!state.q.toLowerCase().split(/\s+/).every(function (term) { return hay.indexOf(term) >= 0; })) return false;
      }
      return true;
    }

    function updateChipCounts() {
      Object.keys(chipGroups).forEach(function (key) {
        var group = chipGroups[key];
        group.options.forEach(function (opt) {
          if (key === "time" && opt[0] === "all" && bundle.archive_url) {
            group.buttons[opt[0]].querySelector(".fchip-count").textContent = "";
            group.buttons[opt[0]].setAttribute("aria-label", opt[1] + "，載入歷史活動");
            return;
          }
          var count = bundle.events.filter(function (e) { return matches(e, key, opt[0]); }).length;
          var button = group.buttons[opt[0]];
          if (!button) return;
          button.querySelector(".fchip-count").textContent = String(count);
          button.classList.toggle("is-zero", !count);
          button.setAttribute("aria-label", opt[1] + "，" + count + " 場活動");
        });
      });
    }

    // 手機：時間收成一個下拉、和三個捷徑排同一列；排序與檢視收進一個選單。
    // 同組任務實測：第一場活動由 446px 提前到約 300px，只看清大仍是一下。
    var timeSelect = null, viewSummary = null, quickRow = null, viewMenu = null;
    var narrow = window.matchMedia("(max-width: 700px)");
    var hubHome = document.querySelector(".hero .feed-hubs");
    var viewToggle = document.querySelector(".results-section .section-head .view-toggle");
    var sortToggle = document.querySelector(".results-section .section-head .sort-toggle");
    function buildCompact() {
      timeSelect = document.createElement("select");
      timeSelect.className = "time-select";
      timeSelect.setAttribute("aria-label", "時間範圍");
      timeSelect.addEventListener("change", function () { chipGroups.time.buttons[timeSelect.value].click(); });
      quickRow = document.createElement("div");
      quickRow.className = "quick-row";
      quickRow.appendChild(timeSelect);
      viewMenu = document.createElement("details");
      viewMenu.className = "btn-menu view-menu";
      viewMenu.innerHTML = '<summary class="btn"></summary><div class="btn-menu-list"></div>';
      viewSummary = viewMenu.querySelector("summary");
      viewMenu.addEventListener("click", function (event) { if (event.target.closest(".fchip")) viewMenu.open = false; });
      document.addEventListener("click", function (event) { if (!viewMenu.contains(event.target)) viewMenu.open = false; });
    }
    // 旋轉手機或縮放視窗時，同一組控制項在兩種排法之間搬動，不重建、不遺失狀態
    function applyWidth() {
      if (!chipGroups.time || !viewToggle || !sortToggle) return;
      var head = document.querySelector(".results-section:not(#map-view) .section-head");
      if (narrow.matches) {
        if (!quickRow) buildCompact();
        hubLinks.forEach(function (link) { quickRow.appendChild(link); });
        var timeRow = document.querySelector(".filter-row-time");
        timeRow.parentNode.insertBefore(quickRow, timeRow);
        viewMenu.lastChild.appendChild(sortToggle);
        viewMenu.lastChild.appendChild(viewToggle);
        head.appendChild(viewMenu);
      } else if (quickRow) {
        hubLinks.forEach(function (link) { hubHome.appendChild(link); });
        head.appendChild(sortToggle);
        head.appendChild(viewToggle);
        quickRow.remove();
        viewMenu.remove();
      }
      if (hubHome) hubHome.hidden = narrow.matches;
      document.body.classList.toggle("events-compact", narrow.matches);
    }
    applyWidth();
    narrow.addEventListener("change", function () { applyWidth(); render(); });
    function syncCompact() {
      if (!timeSelect) return;
      timeSelect.innerHTML = (rangeLabel() ? '<option value="" selected>' + rangeLabel() + "</option>" : "") + chipGroups.time.options.map(function (o) {
        var n = chipGroups.time.buttons[o[0]].querySelector(".fchip-count").textContent;
        return '<option value="' + o[0] + '"' + (!rangeLabel() && state.time === o[0] ? " selected" : "") + ">" + (/^\d/.test(o[1]) ? "未來 " : "") + o[1] + (n ? "（" + n + "）" : "") + "</option>";
      }).join("");
      viewSummary.textContent = (state.sort === "going" ? "熱門" : "時間") + "・" + (displayMode === "list" ? "列表" : "卡片");
    }

    // ---- 顯示模式：預設列表，可切換卡片；選擇記在 localStorage ----
    var displayMode = (function () {
      var p = params.get("mode");
      if (p === "list" || p === "cards") return p;
      try {
        var s = localStorage.getItem("chumei-mode");
        if (s === "list" || s === "cards") return s;
      } catch (e) {}
      return "list";  // 與伺服器先畫好的列表相同，載入完成時不跳版
    })();
    var modeBtns = { list: document.getElementById("mode-list"), cards: document.getElementById("mode-cards") };
    function syncModeBtns() {
      Object.keys(modeBtns).forEach(function (k) {
        if (modeBtns[k]) modeBtns[k].setAttribute("aria-pressed", String(displayMode === k));
      });
    }
    Object.keys(modeBtns).forEach(function (k) {
      if (modeBtns[k]) modeBtns[k].addEventListener("click", function () {
        displayMode = k;
        try { localStorage.setItem("chumei-mode", k); } catch (e) {}
        syncModeBtns();
        render();
      });
    });
    syncModeBtns();

    // group：日期已寫在分組標題時（"day"）只留時刻，「進行中」只寫到哪天結束
    function whenLabel(e, group) {
      var d = new Date(e.start_at);
      if (group === "day") return clockLabel(e) + (ongoingLabel(e) ? "・進行中" : "");
      if (group === "ongoing") return "至 " + monthDay(new Date(e.end_at));
      return (isPeriodEvent(e) ? periodLabel(e) : ongoingLabel(e)) || monthDay(d) + (e.all_day ? "" : " " + clock(d));
    }

    function listRow(e, group) {
      var when = whenLabel(e, group);
      var where = placeLabel(e, labels);
      var thumb = e.poster_image
        ? '<img class="evr-thumb" src="' + esc(e.poster_image) + '" alt="" loading="lazy">'
        : '<span class="evr-thumb evr-thumb-txt np-' + esc(e.school === "nthu" ? "nthu" : e.school === "nycu" ? "nycu" : "other") + '">' +
          (e.school === "nthu" ? "梅" : e.school === "nycu" ? "竹" : "梅竹") + "</span>";
      var rowHeart = e.org_id
        ? '<button class="heart-btn ev-row-heart" data-org-id="' + e.org_id + '" data-org-name="' + esc(e.org_name || e.organizer || "") + '" aria-pressed="false" aria-label="追蹤主辦：' + esc(e.org_name || e.organizer || "") + '" title="追蹤主辦：' + esc(e.org_name || e.organizer || "") + '">' +
          '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/></svg></button>'
        : "";
      var rowGoing = '<button class="going-btn ev-row-going" data-event-id="' + esc(e.id) + '" data-event-title="' + esc(e.title) +
        '" aria-pressed="false" aria-label="我會去：' + esc(e.title) + '" title="我會去：' + esc(e.title) + '">' +
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg><span class="sr-only going-state-label">我會去</span><span class="going-count" hidden></span></button>';
      return '<div class="ev-row-wrap">' + rowGoing + rowHeart + '<a class="ev-row ev-row-' + esc(e.school) + '" href="/event/' + e.id + '/">' + thumb +
        '<span class="evr-main"><span class="evr-when"><span class="evr-date">' + esc(when) + "</span>" +
        (e.reg === "required" ? '<span class="chip chip-reg-req">需報名</span>' : e.reg === "free" ? '<span class="chip chip-reg-free">自由入場</span>' : "") +
        (e.fee === "free" ? '<span class="chip chip-fee-free">免費</span>' : e.fee === "paid" ? '<span class="chip chip-fee-paid">付費</span>' : "") +
        (e.extraction && e.extraction.needs_review ? '<span class="chip chip-review">待確認</span>' : "") +
        '</span><span class="evr-title">' + esc(e.title) + "</span>" +
        (where ? '<span class="evr-meta">' + esc(where) + "</span>" : "") +
        '<span class="evr-org">' + schoolTag(e.school) + esc(e.organizer || "") + "</span></span></a></div>";
    }

    var META_ICON = {
      time: '<path d="M12 12m-9 0a9 9 0 1 0 18 0a9 9 0 1 0 -18 0"/><path d="M12 7v5l3 3"/>',
      place: '<path d="M9 11a3 3 0 1 0 6 0a3 3 0 0 0 -6 0"/><path d="M17.657 16.657l-4.243 4.243a2 2 0 0 1 -2.827 0l-4.244 -4.243a8 8 0 1 1 11.314 0z"/>',
      host: '<path d="M9 7m-4 0a4 4 0 1 0 8 0a4 4 0 1 0 -8 0"/><path d="M3 21v-2a4 4 0 0 1 4 -4h4a4 4 0 0 1 4 4v2"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/><path d="M21 21v-2a4 4 0 0 0 -3 -3.85"/>'
    };
    function metaLine(kind, label, text) {
      return text ? '<p class="card-meta card-meta-' + kind + '"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        META_ICON[kind] + '</svg><span class="sr-only">' + label + "：</span><span>" + esc(text) + "</span></p>" : "";
    }
    function card(e, group) {
      var d = new Date(e.start_at);
      var cover = e.cover_image || e.poster_image || "/assets/fallback/event-cover.webp";
      var media = e.image_kind !== "illustration" && e.poster_image
        ? '<img src="' + esc(cover) + '" alt="" loading="lazy">'
        : e.image_kind === "source_screenshot"
          ? '<div class="source-cover source-cover-' + esc(e.school || "other") + '" role="img" aria-label="' + esc(e.title + " 原始公告網頁截圖") + '">' +
            '<div class="source-cover-shot"><img src="' + esc(cover) + '" alt="" loading="lazy"></div>' +
            '<div class="source-cover-caption"><span>原始網頁截圖 · ' + esc(e.category || "活動") + '</span>' +
            '<strong>' + esc(e.title) + '</strong></div></div>'
        : '<div class="event-cover event-cover-' + esc(e.school || "other") + '" role="img" aria-label="' +
          esc((e.category || "活動") + "活動示意封面") + '">' +
          '<img class="event-cover-bg" src="' + esc(cover) + '" alt="" loading="lazy">' +
          '<div class="event-cover-content"><span class="event-cover-kicker">竹梅活動</span>' +
          '<strong>' + esc(e.category || "其他") + '</strong><span class="event-cover-note">示意封面</span></div></div>';
      var ongoing = ongoingLabel(e);
      var when = whenLabel(e, group);
      var bd = ongoing ? new Date(e.end_at) : d;
      // 分組標題已寫日期時，海報上不再疊一張日期牌
      var badge = group ? "" : '<div class="date-badge"><span class="m">' + (ongoing ? "至" : "") + (bd.getMonth() + 1) + '月</span><span class="d">' + bd.getDate() + "</span></div>";
      var where = placeLabel(e, labels);
      var heart = e.org_id
        ? '<button class="heart-btn heart-btn-label card-heart" data-org-id="' + e.org_id + '" data-org-name="' + esc(e.org_name || e.organizer || "") + '" aria-pressed="false" aria-label="追蹤主辦：' + esc(e.org_name || e.organizer || "") + '" title="追蹤主辦：' + esc(e.org_name || e.organizer || "") + '">' +
          '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 5a2 2 0 1 1 4 0a7 7 0 0 1 4 6v3a4 4 0 0 0 2 3h-16a4 4 0 0 0 2 -3v-3a7 7 0 0 1 4 -6"/><path d="M9 17v1a3 3 0 0 0 6 0v-1"/></svg><span class="hb-follow">追蹤主辦</span><span class="hb-following">追蹤中</span></button>'
        : "";
      var going = '<button class="going-btn going-btn-label card-going" data-event-id="' + esc(e.id) + '" data-event-title="' + esc(e.title) +
        '" aria-pressed="false" aria-label="我會去：' + esc(e.title) + '" title="我會去：' + esc(e.title) + '">' +
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg><span class="gb-go">我會去</span><span class="gb-going">已加入</span><span class="going-count" hidden></span></button>';
      return '<div class="card"><a class="card-link" href="/event/' + e.id + '/">' +
        '<div class="card-media">' + media +
        badge +
        "</div>" +
        '<div class="card-body">' +
        // 卡片最多三個標籤：學校、類型，再加一個最需要知道的狀態
        '<p class="chips"><span class="chip chip-' + esc(e.school) + '">' + esc(labels.school[e.school] || e.school) + "</span>" +
        '<span class="chip">' + esc(e.category || "其他") + "</span>" +
        ((e.extraction && e.extraction.needs_review) ? '<span class="chip chip-review">待確認</span>'
          : e.reg === "required" ? '<span class="chip chip-reg-req">需報名</span>'
          : e.fee === "free" ? '<span class="chip chip-fee-free">免費</span>'
          : e.fee === "paid" ? '<span class="chip chip-fee-paid">' + esc(e.price || "付費") + "</span>"
          : e.reg === "free" ? '<span class="chip chip-reg-free">自由入場</span>' : "") +
        "</p>" +
        '<h2 class="card-title">' + esc(e.title) + "</h2>" +
        metaLine("time", "時間", when) + metaLine("place", "地點", where) + metaLine("host", "主辦", e.organizer) +
        "</div></a><div class=\"card-actions\">" + going + heart + "</div></div>";
    }

    // ---- 地圖（預設顯示，卡片接在下方） ----
    var mapState = { map: null, markers: [], ready: false, pending: [] };
    var mapButton = document.getElementById("load-map");
    var mapRequested = false;
    // 「活動」標題列的「地圖」：捲到列表後方的地圖區並直接載入
    var jumpMap = document.getElementById("jump-map");
    if (jumpMap) jumpMap.addEventListener("click", function () {
      if (mapButton && !mapButton.hidden && !mapButton.disabled) mapButton.click();
    });
    if (mapButton) mapButton.addEventListener("click", function () {
      mapButton.disabled = true;
      mapButton.textContent = "地圖載入中…";
      var style = document.createElement("link");
      style.rel = "stylesheet"; style.href = "/assets/vendor/maplibre/maplibre-gl.css";
      document.head.appendChild(style);
      var script = document.createElement("script");
      script.src = "/assets/vendor/maplibre/maplibre-gl.js";
      script.onload = function () {
        mapRequested = true;
        document.getElementById("map").hidden = false;
        mapButton.hidden = true;
        renderMap(mapState.pending);
      };
      script.onerror = function () {
        mapButton.disabled = false;
        mapButton.textContent = "地圖載入失敗，重試";
      };
      document.head.appendChild(script);
    });

    function schoolColor(s) {
      return s === "nthu" ? "#8E24AA" : s === "nycu" ? "#0045F2" : "#0F766E";
    }

    function initMap() {
      if (mapState.map || typeof maplibregl === "undefined" || mapState.failed) return mapState.map;
      var dark = document.documentElement.dataset.theme === "dark";
      var m;
      try {
        m = buildMap(dark);
      } catch (e) {
        // 無 WebGL 等環境地圖起不來；列表與篩選照常
        mapState.failed = true;
        console.error("map init failed:", e);
        return null;
      }
      m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
      m.on("load", function () {
        mapState.ready = true;
        renderMap(mapState.pending);
        try {
          m.addSource("campuses", { type: "geojson", data: "/data/map/campuses.geojson" });
          m.addLayer({
            id: "campus-fill", type: "fill", source: "campuses",
            paint: {
              "fill-color": ["match", ["get", "campus"], "nthu-main", "#8E24AA", "#0045F2"],
              "fill-opacity": 0.1
            }
          });
          m.addLayer({
            id: "campus-line", type: "line", source: "campuses",
            paint: {
              "line-color": ["match", ["get", "campus"], "nthu-main", "#8E24AA", "#0045F2"],
              "line-width": 2.2, "line-opacity": 0.8
            }
          });
          m.addSource("buildings", { type: "geojson", data: "/data/map/buildings.geojson" });
          m.addLayer({
            id: "campus-buildings", type: "fill-extrusion", source: "buildings", minzoom: 14.5,
            paint: {
              "fill-extrusion-color": dark ? "#566171" : "#9AA7B2",
              "fill-extrusion-height": ["coalesce", ["get", "height"], 5],
              "fill-extrusion-base": 0,
              "fill-extrusion-opacity": dark ? 0.48 : 0.34
            }
          });
        } catch (e) {
          // 校界與 3D 建築是輔助圖層；即使失敗，活動標記仍照常顯示。
        }
      });
      window.addEventListener("chumei-theme", function () {
        if (!mapState.ready) return;
        var isDark = document.documentElement.dataset.theme === "dark";
        m.setPaintProperty("base-map", "raster-brightness-max", isDark ? 0.62 : 1);
        m.setPaintProperty("base-map", "raster-saturation", isDark ? -0.35 : 0);
        if (m.getLayer("campus-buildings")) {
          m.setPaintProperty("campus-buildings", "fill-extrusion-color", isDark ? "#566171" : "#9AA7B2");
          m.setPaintProperty("campus-buildings", "fill-extrusion-opacity", isDark ? 0.48 : 0.34);
        }
      });
      mapState.map = m;
      return m;
    }

    function buildMap(dark) {
      return new maplibregl.Map({
        container: "map",
        center: [120.9928, 24.7915],
        zoom: 15.2,
        pitch: 38,
        bearing: -12,
        maxZoom: 19,
        cooperativeGestures: true,
        antialias: true,
        style: {
          version: 8,
          sources: {
            nlsc: {
              type: "raster",
              tiles: ["https://wmts.nlsc.gov.tw/wmts/EMAP/default/GoogleMapsCompatible/{z}/{y}/{x}"],
              tileSize: 256,
              attribution: "&copy; <a href='https://maps.nlsc.gov.tw/'>國土測繪中心</a>"
            }
          },
          layers: [{
            id: "base-map", type: "raster", source: "nlsc",
            paint: { "raster-brightness-max": dark ? 0.62 : 1, "raster-saturation": dark ? -0.35 : 0 }
          }]
        }
      });
    }

    function renderMap(list) {
      mapState.pending = list;
      if (!mapRequested) return;
      var m = initMap();
      if (!m) {
        var unavailable = document.getElementById("map-note");
        if (unavailable) unavailable.textContent = "地圖載入失敗，活動仍可在下方卡片查看。";
        return;
      }
      if (!mapState.ready) return;
      mapState.markers.forEach(function (marker) { marker.remove(); });
      mapState.markers = [];
      var groups = {};
      var located = 0;
      var approximate = 0;
      list.forEach(function (e) {
        if (!e.geo) return;
        located++;
        if (e.geo.approximate) approximate++;
        var key = e.geo.lat.toFixed(5) + "," + e.geo.lng.toFixed(5);
        (groups[key] = groups[key] || { geo: e.geo, events: [] }).events.push(e);
      });
      Object.keys(groups).forEach(function (k) {
        var g = groups[k];
        var schools = {};
        g.events.forEach(function (e) { schools[e.school] = 1; });
        var color = Object.keys(schools).length === 1 ? schoolColor(g.events[0].school) : "#0F766E";
        var pin = document.createElement("button");
        pin.className = "ev-pin";
        pin.type = "button";
        pin.style.background = color;
        pin.textContent = g.events.length > 1 ? g.events.length : "";
        pin.setAttribute("aria-label", g.geo.name + "，" + g.events.length + " 場活動");
        var items = g.events.slice(0, 6).map(function (e) {
          var d = new Date(e.start_at);
          return '<a class="pop-ev" data-id="' + esc(e.id) + '" href="/event/' + e.id + '/">' +
            '<span class="pop-date">' + (d.getMonth() + 1) + "/" + d.getDate() + "</span>" + esc(e.title) + "</a>";
        }).join("");
        if (g.events.length > 6) items += '<p class="pop-more">…還有 ' + (g.events.length - 6) + " 場</p>";
        var html = '<div class="pop"><p class="pop-venue">' + esc(g.geo.name) + "</p>" + items + "</div>";
        var popup = new maplibregl.Popup({ offset: 20, maxWidth: "300px" }).setHTML(html);
        mapState.markers.push(new maplibregl.Marker({ element: pin, anchor: "center" })
          .setLngLat([g.geo.lng, g.geo.lat]).setPopup(popup).addTo(m));
      });
      var visibleGroups = Object.keys(groups).map(function (k) { return groups[k]; });
      if (state.campus === "all") {
        var hsinchu = visibleGroups.filter(function (g) {
          return g.geo.lat > 24.75 && g.geo.lat < 24.85 && g.geo.lng > 120.9 && g.geo.lng < 121.05;
        });
        if (hsinchu.length) visibleGroups = hsinchu;
      }
      if (visibleGroups.length === 1) {
        m.easeTo({ center: [visibleGroups[0].geo.lng, visibleGroups[0].geo.lat], zoom: 15.5, duration: 350 });
      } else if (visibleGroups.length > 1) {
        var bounds = new maplibregl.LngLatBounds();
        visibleGroups.forEach(function (g) { bounds.extend([g.geo.lng, g.geo.lat]); });
        m.fitBounds(bounds, { padding: 64, maxZoom: 15.5, duration: 350 });
      }
      var note = document.getElementById("map-note");
      if (note) {
        var unlocated = list.length - located;
        note.textContent = "地圖顯示 " + located + " 場可定位的活動" +
          (approximate > 0 ? "（其中 " + approximate + " 場為校區約略位置）" : "") +
          (unlocated > 0 ? "；另有 " + unlocated + " 場為線上、地點未定或查無座標的校外店家，請見下方活動卡片。" : "。");
      }
      var mapCount = document.getElementById("map-count");
      if (mapCount) mapCount.textContent = located + " 場可定位";
      setTimeout(function () { m.resize(); }, 60);
    }

    function stateUrl(overrides) {
      var qs = new URLSearchParams(), next = Object.assign({}, state, overrides || {});
      Object.keys(next).forEach(function (k) {
        if (next[k] && (next[k] !== "all" || k === "time") && !(k === "time" && next[k] === "7d")) qs.set(k, next[k]);
      });
      return qs.toString() ? "?" + qs.toString() : location.pathname;
    }
    // 把目前條件帶去自訂訂閱；只帶訂閱支援的欄位
    var CAT_SLUG = { "演講": "talk", "工作坊": "workshop", "表演": "show", "展覽": "expo", "比賽": "contest", "營隊": "camp", "徵才": "recruit", "市集": "market", "運動": "sport", "聚會": "social", "其他": "other" };
    var subscribeLink = document.createElement("a");
    subscribeLink.className = "subscribe-filter";
    subscribeLink.textContent = "訂閱這些條件 →";
    function syncSubscribe() {
      var qs = new URLSearchParams();
      if (state.school === "nthu" || state.school === "nycu") qs.set("school", state.school);
      if (CAT_SLUG[state.cat]) qs.set("categories", CAT_SLUG[state.cat]);
      if (state.campus !== "all") qs.set("campuses", state.campus);
      if (state.org !== "all") qs.set("organizers", state.org);
      var left = [state.q && "搜尋字", state.reg !== "all" && "報名", state.fee !== "all" && "費用", state.follow === "on" && "追蹤", state.going === "on" && "我會去",
        state.school === "both" && "兩校聯合"].filter(Boolean);
      subscribeLink.textContent = left.length ? "訂閱這些條件（不含" + left.join("、") + "）→" : "訂閱這些條件 →";
      subscribeLink.hidden = !qs.toString();
      subscribeLink.href = "/subscribe/?" + qs.toString() + "#custom";
    }
    if (activeBar.parentNode) activeBar.parentNode.appendChild(subscribeLink);
    function syncUrl(resultCount) {
      syncSubscribe();
      history.replaceState(null, "", stateUrl());
      pageSEO.refresh(resultCount + " 場活動符合條件。");
    }
    // 有搜尋字串時，最可能的下一步是換關鍵字或清除搜尋，而不是改時間。
    function noResults() {
      if (!bundle.events.length) {
        return '<div class="empty-state"><p class="empty-state-title">目前沒有收錄到活動</p>' +
          '<p class="empty-state-body">不是你的篩選條件造成的。可能是新的公告還沒整理進來，也可能是資料更新中斷。</p>' +
          '<div class="empty-state-actions"><a class="btn btn-primary" href="/status/">看資料更新狀態</a><a class="btn" href="/submit/">回報活動</a></div></div>';
      }
      var wider = location.pathname + stateUrl({ time: "upcoming", from: "", to: "" });
      if (!state.q && state.going === "on" && window.chumeiGoing && window.chumeiGoing.any()) {
        return emptyState("這段時間沒有你要去的活動", "你有標記「我會去」的活動，但不在目前的時間或條件裡。", wider, "看未來全部");
      }
      if (!state.q && state.follow === "on" && !(window.chumeiFollow && window.chumeiFollow.following().length)) {
        return emptyState("還沒有追蹤任何單位", "在活動或單位頁按「追蹤主辦」，這裡就只列出它們的活動。", "/source/", "找單位追蹤");
      }
      if (!state.q && state.going === "on") {
        return emptyState("還沒有加入「我會去」的活動", "在活動上按「我會去」，它會收在這裡，前一天也能收到提醒。", "/events/", "看接下來的活動");
      }
      if (!state.q && state.follow === "on") {
        return emptyState("追蹤的單位最近沒有活動", "可以把時間放寬，或多追蹤幾個單位。", wider, "看未來全部");
      }
      if (!state.q) {
        return emptyState("沒有符合條件的活動", "試著放寬篩選，或把時間改成「含已結束」，也會列出已經結束的活動。", "/events/?time=all", "看全部時間的活動");
      }
      var clear = stateUrl({ q: "" });
      return '<div class="empty-state"><p class="empty-state-title">找不到符合「' + esc(state.q) + '」的活動</p>' +
        '<p class="empty-state-body">換個關鍵字試試，或清除搜尋、看目前條件下的所有活動。</p>' +
        '<div class="empty-state-actions"><a class="btn btn-primary" href="' + esc(clear.charAt(0) === "?" ? location.pathname + clear : clear) + '">清除搜尋</a>' +
        (state.time !== "all" ? '<a class="btn" href="' + esc(location.pathname + stateUrl({ time: "all", from: "", to: "" })) + '">在已結束的活動裡找</a>' : "") +
        "</div></div>";
    }

    window.addEventListener("chumei-going-change", function () {
      if (state.sort === "going" || state.going === "on") render();
    });
    var archiveLoading = false;
    function render() {
      if ((state.time === "all" || (state.from && bundle.coverage_start && state.from < bundle.coverage_start)) && bundle.archive_url) {
        if (archiveLoading) return;
        archiveLoading = true;
        var status = archiveStatus(listEl, render, false);
        loadEventArchive(bundle).then(function () {
          archiveLoading = false; status.remove(); render();
        }).catch(function () {
          archiveLoading = false; archiveStatus(listEl, render, true);
        });
        return;
      }
      bundle.events.forEach(function (e) { eventsById[e.id] = e; });
      var list = bundle.events.filter(matches);
      if (state.sort === "going") {
        // 熱門＝竹梅使用者標記「我會去」的人數；同分照時間近的優先
        var go = window.chumeiGoing;
        list = list.slice().sort(function (a, b) {
          var ca = go ? go.count(a.id) : 0, cb = go ? go.count(b.id) : 0;
          return cb - ca || new Date(a.start_at) - new Date(b.start_at);
        });
      } else if (state.time === "all") {
        list = list.slice().reverse();
      } else {
        var now = Date.now();
        list = list.slice().sort(function (a, b) {
          return eventSortTime(a, now) - eventSortTime(b, now) ||
            new Date(a.start_at) - new Date(b.start_at) ||
            String(a.title || "").localeCompare(String(b.title || ""), "zh-Hant");
        });
      }
      document.getElementById("count").textContent = "符合條件的活動共 " + list.length + " 場。";
      var listCount = document.getElementById("list-count");
      var periodCount = list.filter(isPeriodEvent).length;
      if (listCount) listCount.innerHTML = list.length + " 場" + (periodCount && periodCount < list.length ? '<a href="#period-events">含 ' + periodCount + " 場期間活動 ↓</a>" : "");
      listEl.className = displayMode === "list" ? "event-rows" : "grid";
      listEl.innerHTML = list.length
        ? [["定時活動", list.filter(function (e) { return !isPeriodEvent(e); })],
           ["期間活動", list.filter(isPeriodEvent)]].map(function (group) {
            if (!group[1].length) return "";
            var item = displayMode === "list" ? listRow : card;
            var byDay = group[0] === "定時活動" && state.sort === "time" && state.time !== "all";
            return '<h2 class="event-section-title"' + (group[0] === "期間活動" ? ' id="period-events"' : "") + ">" + group[0] + ' · ' + group[1].length + " 場</h2>" +
              (byDay ? dayGroups(group[1]).map(function (g) {
                return '<h3 class="event-day">' + g.title + "<span>" + g.events.length + " 場</span></h3>" +
                  g.events.map(function (e) { return item(e, g.kind); }).join("");
              }) : group[1].map(function (e) { return item(e); })).join("");
          }).join("")
        : noResults();
      updateChipCounts();
      syncCompact();
      if (moreFilters) moreFilters.classList.toggle("fon", moreActive());
      Object.keys(chipGroups).forEach(function (key) {
        chipGroups[key].host.querySelectorAll(".fchip").forEach(function (x) {
          x.setAttribute("aria-pressed", String(x.dataset.value === state[key] && !(key === "time" && rangeLabel())));
        });
      });
      hubLinks.forEach(function (link) {
        var rule = HUB_FILTER[link.getAttribute("href")];
        if (rule && state[rule[0]] === rule[1]) link.setAttribute("aria-current", "true"); else link.removeAttribute("aria-current");
      });
      sheet.done(list.length ? "看 " + list.length + " 場活動" : "沒有符合的活動");
      renderActive();
      renderMap(list);
      syncUrl(list.length);
    }

    var eventsById = {};
    bundle.events.forEach(function (e) { eventsById[e.id] = e; });
    bindEventHover(document.getElementById("map"), ".pop-ev",
      function (a) { return eventsById[a.dataset.id]; }, labels);

    render();
  }

  // ---- 日曆 ----
  function initCalendar(bundle) {
    var labels = bundle.labels;
    var selectedDay = todayStr();
    var calendarMain = calEl.closest("main");
    calendarMain.classList.add("calendar-explorer");
    var intro = calendarMain.querySelector(".hero p");
    if (intro && intro.firstChild) intro.firstChild.textContent = "點日期看當天活動；往下捲可看更遠的月份。";
    // 手機：橫向日期列，點一天就捲到那天；捲動清單時標出目前看到哪一天
    var dayStrip = document.createElement("nav");
    dayStrip.className = "cal-strip";
    dayStrip.setAttribute("aria-label", "選擇日期");
    calEl.parentNode.insertBefore(dayStrip, calEl);
    dayStrip.addEventListener("click", function (event) {
      var button = event.target.closest("[data-strip-day]");
      var target = button && document.getElementById("day-" + button.dataset.stripDay);
      if (!target) return;
      markStripDay(button.dataset.stripDay);
      stripLock = Date.now() + 900;
      target.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    });
    var stripLock = 0, stripDay = null;
    function markStripDay(day) {
      stripDay = day;
      dayStrip.querySelectorAll("[data-strip-day]").forEach(function (b) {
        var on = b.dataset.stripDay === day;
        if (on && b.getAttribute("aria-current") !== "date") dayStrip.scrollTo({ left: b.offsetLeft - dayStrip.clientWidth / 2 + b.offsetWidth / 2, behavior: "auto" });
        if (on) b.setAttribute("aria-current", "date"); else b.removeAttribute("aria-current");
      });
    }
    function renderStrip() {
      dayStrip.hidden = window.innerWidth > 700;
      if (dayStrip.hidden) return;
      var first = new Date(), last = monthAt(monthsAfter + 1), html = "", t = todayStr(), firstDay = null;
      for (var d = new Date(first.getFullYear(), first.getMonth(), first.getDate()); d < last; d.setDate(d.getDate() + 1)) {
        var key = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
        var n = openOn(key).length;
        if (n && !firstDay) firstDay = key;
        if (d.getDate() === 1 || !html) html += '<span class="cal-strip-month">' + (d.getMonth() + 1) + "月</span>";
        html += '<button type="button" data-strip-day="' + key + '"' + (n ? "" : " disabled") + ' aria-label="' + monthDay(d) + "，" + n + ' 場活動"><small>' +
          (key === t ? "今天" : "日一二三四五六"[d.getDay()]) + "</small><strong>" + d.getDate() + "</strong><i>" + (n || "") + "</i></button>";
      }
      dayStrip.innerHTML = html;
      var keep = stripDay && openOn(stripDay).length ? stripDay : firstDay;  // 往下捲載入更多月份時不跳回今天
      if (keep) markStripDay(keep);
    }
    window.addEventListener("scroll", function () {
      if (dayStrip.hidden || Date.now() < stripLock) return;
      var line = dayStrip.getBoundingClientRect().bottom + 12, current = null;
      calEl.querySelectorAll(".agd-day[id]").forEach(function (day) { if (day.getBoundingClientRect().top <= line) current = day.id.slice(4); });
      var top = dayStrip.querySelector("[data-strip-day]:not(:disabled)");
      if (current || top) markStripDay(current || top.dataset.stripDay);
    }, { passive: true });
    var layout = document.createElement("div");
    layout.className = "cal-layout";
    calEl.parentNode.insertBefore(layout, calEl);
    layout.appendChild(calEl);
    var dayPanel = document.createElement("aside");
    dayPanel.className = "cal-day-panel";
    dayPanel.setAttribute("aria-label", "當日活動");
    layout.appendChild(dayPanel);
    var quick = document.createElement("div");
    quick.className = "cal-quick-filters";
    quick.setAttribute("aria-label", "常用篩選");
    calendarMain.querySelector(".filters").appendChild(quick);
    var state = { going: "all", follow: "all", school: "all", campus: "all", cat: "all", org: "all", reg: "all", fee: "all", q: "" };
    function followedOrg(id) { return !!(id && window.chumeiFollow && window.chumeiFollow.isFollowed(id)); }
    var params = new URLSearchParams(location.search);
    Object.keys(state).forEach(function (k) { if (params.get(k)) state[k] = params.get(k); });

    var cats = {};
    (bundle.categories || bundle.events.map(function (e) { return e.category || "其他"; })).forEach(function (cat) { cats[cat] = 1; });
    // 網址帶入的類型不在目前資料裡（例如舊連結）：仍列成選項並標成已選，看得出是它讓結果變少，也能移除
    if (state.cat && state.cat !== "all") cats[state.cat] = 1;

    var chipGroups = {};
    function buildChips(id, options, key) {
      var host = document.getElementById(id);
      if (!host) return;
      chipGroups[key] = { options: options, buttons: {} };
      options.forEach(function (opt) {
        var b = document.createElement("button");
        b.className = "fchip";
        b.dataset.value = opt[0];
        b.innerHTML = '<span class="fchip-label">' + esc(opt[1]) + '</span><span class="fchip-count" aria-hidden="true"></span>';
        b.setAttribute("aria-pressed", String(state[key] === opt[0]));
        chipGroups[key].buttons[opt[0]] = b;
        b.addEventListener("click", function () {
          state[key] = opt[0];
          host.querySelectorAll(".fchip").forEach(function (x) {
            x.setAttribute("aria-pressed", String(x.dataset.value === opt[0]));
          });
          redraw();
        });
        host.appendChild(b);
      });
    }
    buildChips("f-going", [["all", "全部活動"], ["on", "我會去"]], "going");
    buildChips("f-follow", [["all", "所有單位"], ["on", "已追蹤單位"]], "follow");
    buildChips("f-school", [["all", "全部"], ["nthu", "清大"], ["nycu", "陽明交大"], ["both", "兩校聯合"]], "school");
    buildChips("f-campus", [["all", "全部校區"]].concat(Object.keys(labels.campus).map(function (k) { return [k, labels.campus[k]]; })), "campus");
    buildChips("f-cat", [["all", "全部類型"]].concat(Object.keys(cats).sort().map(function (k) { return [k, k]; })), "cat");
    buildChips("f-org", [["all", "全部主辦"], ["official", "校方"], ["department", "系所"], ["club", "社團"], ["external", "校外"]], "org");
    buildChips("f-reg", [["all", "全部"], ["required", "需報名"], ["free", "自由入場"]], "reg");
    buildChips("f-fee", [["all", "全部"], ["free", "免費"], ["paid", "付費"]], "fee");
    // 已選條件：和活動總覽同一種可逐一移除的標籤
    var calActive = document.createElement("div");
    calActive.className = "active-filters";
    calActive.setAttribute("aria-label", "已選條件");
    quick.appendChild(calActive);
    calActive.addEventListener("click", function (event) {
      var chip = event.target.closest(".active-filter");
      if (chip) { state[chip.dataset.key] = "all"; redraw(); }
    });
    function renderCalActive() {
      var on = Object.keys(state).filter(function (k) { return k !== "q" && state[k] !== "all"; });
      calActive.hidden = !on.length;
      calActive.innerHTML = on.length ? '<span class="active-filters-label">已選條件</span>' + on.map(function (k) {
        var opt = chipGroups[k] && chipGroups[k].options.filter(function (o) { return o[0] === state[k]; })[0];
        var text = opt ? opt[1] : state[k];
        return '<button type="button" class="fchip active-filter" data-key="' + esc(k) + '" aria-label="移除條件：' + esc(text) + '">' + esc(text) + '<span aria-hidden="true" class="active-filter-x">×</span></button>';
      }).join("") : "";
    }
    var clearFilters = document.createElement("button"); clearFilters.className = "fchip"; clearFilters.textContent = "清除篩選";
    clearFilters.addEventListener("click", function () {
      Object.keys(state).forEach(function (key) { state[key] = key === "q" ? "" : "all"; });
      if (search) search.value = ""; redraw();
    });
    quick.appendChild(clearFilters);
    var calSheet = filterSheet(document.getElementById("more-filters"), function () { clearFilters.click(); });
    window.addEventListener("chumei-follow-change", function () { redraw(); });
    window.addEventListener("chumei-going-change", function () { if (state.going === "on") redraw(); });

    var search = document.getElementById("search");
    if (search) {
      search.value = state.q;
      search.addEventListener("input", function () { state.q = search.value.trim(); redraw(); });
    }

    var moreFilters = document.getElementById("more-filters");
    function moreActive() {
      return state.going === "on" || state.follow === "on" || state.school !== "all" || state.campus !== "all" || state.cat !== "all" ||
        state.org !== "all" || state.reg !== "all" || state.fee !== "all";
    }
    if (moreFilters && window.innerWidth <= 700 && moreActive()) moreFilters.open = true;

    function matches(e, overrideKey, overrideValue) {
      function value(k) { return overrideKey === k ? overrideValue : state[k]; }
      if (value("going") === "on" && !(window.chumeiGoing && window.chumeiGoing.isGoing(e.id))) return false;
      if (value("follow") === "on" && !followedOrg(e.org_id)) return false;
      if (value("school") !== "all" && e.school !== value("school") && !(value("school") !== "both" && e.school === "both")) return false;
      if (value("campus") !== "all" && e.campus !== value("campus")) return false;
      if (value("cat") !== "all" && (e.category || "其他") !== value("cat")) return false;
      if (value("org") !== "all" && e.organizer_type !== value("org")) return false;
      if (value("reg") !== "all" && e.reg !== value("reg")) return false;
      if (value("fee") !== "all" && e.fee !== value("fee")) return false;
      if (state.q) {
        var hay = (e.title + " " + (e.summary || "") + " " + (e.organizer || "") + " " + (e.venue || "")).toLowerCase();
        if (hay.indexOf(state.q.toLowerCase()) === -1) return false;
      }
      return true;
    }

    var monthStartStr = (function () {
      var n = new Date();
      return n.getFullYear() + "-" + String(n.getMonth() + 1).padStart(2, "0") + "-01";
    })();
    function fromThisMonth(e) {
      return ((isPeriodEvent(e) ? e.end_at : e.start_at) || "").slice(0, 10) >= monthStartStr;
    }

    function updateChipCounts() {
      Object.keys(chipGroups).forEach(function (key) {
        chipGroups[key].options.forEach(function (opt) {
          var b = chipGroups[key].buttons[opt[0]];
          if (!b) return;
          var n = bundle.events.filter(function (e) { return fromThisMonth(e) && matches(e, key, opt[0]); }).length;
          b.setAttribute("aria-pressed", String(state[key] === opt[0]));
          b.querySelector(".fchip-count").textContent = String(n);
          b.classList.toggle("is-zero", !n);
          b.setAttribute("aria-label", opt[1] + "，本月起 " + n + " 場活動");
        });
      });
    }

    // 連續月曆：目前月起往下堆疊，捲到底自動加月份
    var now = new Date();
    var firstMonth = new Date(now.getFullYear(), now.getMonth(), 1);
    var monthsAfter = 0, monthsBefore = 0;
    var fullCurrentMonth = false; // 手機議程：當月是否已展開到 1 號
    var MAX_AHEAD = 12, MAX_BACK = 6;

    var byDay = {}, periodEvents = [];
    function indexEvents() {
      byDay = {}; periodEvents = [];
      bundle.events.filter(function (e) { return matches(e); }).forEach(function (e) {
        if (isPeriodEvent(e)) { periodEvents.push(e); return; }
        var day = (e.start_at || "").slice(0, 10);
        (byDay[day] = byDay[day] || []).push(e);
      });
      Object.keys(byDay).forEach(function (day) {
        // 有時刻的在前，只有日期的在後
        byDay[day].sort(function (a, b) { return (clockLabel(a) === "未註明時間") - (clockLabel(b) === "未註明時間") || (a.start_at || "").localeCompare(b.start_at || "") || a.title.localeCompare(b.title, "zh-Hant"); });
      });
    }

    var TICKET_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 5l0 2"/><path d="M15 11l0 2"/><path d="M15 17l0 2"/><path d="M5 5h14a2 2 0 0 1 2 2v3a2 2 0 0 0 0 4v3a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-3a2 2 0 0 0 0 -4v-3a2 2 0 0 1 2 -2"/></svg>';
    function goingBtn(e, cls) {
      return '<button class="going-btn ' + cls + '" data-event-id="' + esc(e.id) + '" data-event-title="' + esc(e.title) +
        '" aria-pressed="false" aria-label="我會去：' + esc(e.title) + '" title="我會去：' + esc(e.title) + '">' + TICKET_SVG +
        '<span class="sr-only going-state-label">我會去</span><span class="going-count" hidden></span></button>';
    }

    function periodsInRange(start, end) {
      return periodEvents.filter(function (e) { return e.start_at.slice(0, 10) <= end && e.end_at.slice(0, 10) >= start; });
    }
    function monthPeriods(m, startDay) {
      var prefix = m.getFullYear() + "-" + String(m.getMonth() + 1).padStart(2, "0") + "-";
      return periodsInRange(prefix + String(startDay || 1).padStart(2, "0"), prefix + new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate());
    }
    // 期間活動常有數十場：先列快結束的幾場，其餘收進「顯示全部」
    var PERIOD_SHOWN = 5;
    function periodSection(events) {
      if (!events.length) return "";
      var today = todayStr();
      function over(e) { return e.end_at.slice(0, 10) < today ? 1 : 0; }  // 已結束的排最後
      events = events.slice().sort(function (a, b) { return over(a) - over(b) || a.end_at.localeCompare(b.end_at); });
      var rows = events.map(function (e) {
          var done = over(e);
          return '<div class="agd-ev-row"><a class="agd-ev ev-' + esc(e.school) + '" href="/event/' + e.id + '/">' +
            '<span class="agd-when">' + periodLabel(e) + '</span><span class="agd-main"><span class="agd-title">' + esc(e.title) +
            '</span></span></a>' + (done ? '<span class="ended-tag">已結束</span>' : goingBtn(e, 'agd-ev-going')) + '</div>';
        });
      return '<section class="period-events" aria-label="期間活動"><h3>期間活動<span class="cal-month-n">' + events.length + ' 場</span></h3>' +
        rows.slice(0, PERIOD_SHOWN).join('') + (rows.length > PERIOD_SHOWN
          ? '<details class="period-more"><summary>再看 ' + (rows.length - PERIOD_SHOWN) + ' 場期間活動</summary>' + rows.slice(PERIOD_SHOWN).join('') + '</details>' : '') + '</section>';
    }

    function agendaRow(e, done) {
      var where = placeLabel(e, labels);
      return '<div class="agd-ev-row' + (done ? " is-ended" : "") + '"><a class="agd-ev ev-' + esc(e.school) + '" href="/event/' + e.id + '/">' +
        '<span class="agd-when">' + clockLabel(e) + "</span>" +
        '<span class="agd-main"><span class="agd-title">' + esc(e.title) + "</span>" +
        '<span class="agd-meta">' + schoolTag(e.school) + esc(where) + "</span></span></a>" +
        (done ? '<span class="ended-tag">已結束</span>' : goingBtn(e, "agd-ev-going")) + "</div>";
    }

    function agendaMonthHtml(m) {
      // 手機：議程列表 — 只列有活動的日子
      var daysInMonth = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate();
      var t = todayStr();
      var monthTotal = 0;
      var body = "";
      // 當月從今天開始列，過去的日子不佔版面；按「更早」會先展開當月完整月份
      var startDay = 1;
      if (!fullCurrentMonth && m.getFullYear() === now.getFullYear() && m.getMonth() === now.getMonth()) startDay = now.getDate();
      var periods = monthPeriods(m, startDay);
      for (var day = startDay; day <= daysInMonth; day++) {
        var key = m.getFullYear() + "-" + String(m.getMonth() + 1).padStart(2, "0") + "-" + String(day).padStart(2, "0");
        var dayEvents = byDay[key] || [];
        if (!dayEvents.length) continue;
        // 今天已經結束的收合起來，場數也只算還能參加的；過去的日子照列並標明已結束
        var done = dayEvents.filter(function (e) { return !eventHasNotEnded(e, now); });
        var open = key === t ? dayEvents.filter(function (e) { return done.indexOf(e) < 0; }) : dayEvents;
        monthTotal += open.length;
        var d = new Date(m.getFullYear(), m.getMonth(), day);
        var wd = "日一二三四五六"[d.getDay()];
        body += '<div class="agd-day' + (key === t ? " today" : "") + '" id="day-' + key + '">' +
          '<span class="agd-date">' + (m.getMonth() + 1) + "/" + day + "（" + wd + "）</span>" +
          open.map(function (e) { return agendaRow(e, done.indexOf(e) >= 0); }).join("") +
          (key === t && done.length ? '<details class="period-more"><summary>今天已結束的 ' + done.length + " 場</summary>" +
            done.map(function (e) { return agendaRow(e, true); }).join("") + "</details>" : "") + "</div>";
      }
      return '<section class="cal-month" id="cal-' + m.getFullYear() + "-" + (m.getMonth() + 1) + '">' +
        '<h2 class="cal-month-title">' + m.getFullYear() + " 年 " + (m.getMonth() + 1) + " 月" +
        '<span class="cal-month-n">' + (startDay > 1 ? "今天起 " : "") + (monthTotal + periods.length) + " 場</span></h2>" +
        (body || (periods.length ? '' : '<p class="agd-empty">這個月（在目前篩選下）沒有活動。</p>')) + periodSection(periods) + "</section>";
    }

    // 某天的活動；今天只算還沒結束的，和活動總覽的場數一致
    function openOn(key) {
      var list = byDay[key] || [];
      return key === todayStr() ? list.filter(function (e) { return eventHasNotEnded(e, now); }) : list;
    }

    function monthHtml(m) {
      if (window.innerWidth <= 700) return agendaMonthHtml(m);
      var periods = monthPeriods(m);
      var startDow = m.getDay(); // 週日起始
      var first = new Date(m);
      first.setDate(1 - startDow);
      var daysInMonth = new Date(m.getFullYear(), m.getMonth() + 1, 0).getDate();
      var totalCells = Math.ceil((startDow + daysInMonth) / 7) * 7; // 只畫需要的列
      var t = todayStr();
      var cells = ["日", "一", "二", "三", "四", "五", "六"].map(function (d) { return '<div class="cal-dow">' + d + "</div>"; }).join("");
      var monthTotal = 0;
      for (var i = 0; i < totalCells; i++) {
        var d = new Date(first);
        d.setDate(first.getDate() + i);
        var inMonth = d.getMonth() === m.getMonth();
        if (!inMonth) {
          cells += '<div class="cal-cell cal-empty" aria-hidden="true"></div>';
          continue;
        }
        var key = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
        var cls = "cal-cell" + (key === t ? " today" : "");
        var dayEvents = openOn(key);
        monthTotal += dayEvents.length;
        var evs = dayEvents.slice(0, 2).map(function (e) {
          var ed = new Date(e.start_at);
          var tt = clockLabel(e) === "未註明時間" ? "" : clock(ed);
          return '<button class="cal-preview ev-' + esc(e.school) + '" data-cal-date="' + key + '" data-cal-event="' + esc(e.id) + '" aria-label="' + esc((tt ? tt + " " : "") + (labels.school && labels.school[e.school] ? labels.school[e.school] + "，" : "") + e.title) + '">' +
            '<span class="cal-preview-title">' + (tt ? '<b class="cal-preview-time">' + tt + "</b> " : "") + esc(e.title) + "</span></button>";
        }).join("");
        cells += '<div class="' + cls + (key === selectedDay ? " selected" : "") + '" data-day="' + key + '">' +
          '<button class="cal-date-button" data-cal-date="' + key + '" aria-pressed="' + (key === selectedDay) + '" aria-label="' + key + '，' + dayEvents.length + ' 場活動">' + d.getDate() +
          '<span>' + (dayEvents.length ? dayEvents.length + " 場" : "") + '</span></button>' + evs +
          (dayEvents.length > 2 ? '<button class="cal-more" data-cal-date="' + key + '">＋' + (dayEvents.length - 2) + ' 場</button>' : "") + "</div>";
      }
      return '<section class="cal-month" id="cal-' + m.getFullYear() + "-" + (m.getMonth() + 1) + '">' +
        '<h2 class="cal-month-title">' + m.getFullYear() + " 年 " + (m.getMonth() + 1) + " 月" +
        '<span class="cal-month-n">整月 ' + (monthTotal + periods.length) + " 場</span></h2>" +
        '<p class="cal-legend" aria-label="色條代表的學校">' + ["nthu", "nycu", "both", "external"].map(function (k) { return '<span class="lg-' + k + '">' + { nthu: "清大", nycu: "陽明交大", both: "兩校", external: "校外" }[k] + "</span>"; }).join("") + "</p>" +
        '<div class="cal-grid">' + cells + "</div>" + periodSection(periods) + "</section>";
    }

    var calendarOrgs = {};
    var calendarOrgNames = {};
    function organizerFor(e) {
      var name = (e.organizer || "").trim();
      var org = calendarOrgs[String(e.org_id)];
      // org_id identifies the publishing source, which may only be reposting.
      if (name) {
        if (org && (org.name === name || org.base_name === name)) return org;
        return calendarOrgNames[name] || null;
      }
      return null;
    }
    function organizerHtml(e, detailed) {
      var org = organizerFor(e);
      var name = (e.organizer || "").trim() || "主辦待確認";
      var avatar = '<span class="cal-org-avatar" aria-hidden="true">' + esc(name.charAt(0)) +
        (org && org.avatar ? '<img src="' + esc(org.avatar) + '" alt="" width="28" height="28" loading="lazy" decoding="async">' : '') + '</span>';
      if (!detailed) return '<span class="cal-org-line">' + avatar + '<span><span class="cal-org-label">主辦</span>' + esc(name) + '</span></span>';
      if (!org) return "";
      var schoolNames = {nthu: "清華大學", nycu: "陽明交通大學", both: "兩校聯合"};
      var kindNames = {club: "社團", official: "校方單位", department: "系所", bulletin: "公告單位", external: "校外單位"};
      var meta = [schoolNames[org.school], kindNames[org.kind], org.category].filter(Boolean).join(" · ");
      var links = (org.links || []).filter(function (link) { return /^https?:\/\//.test(link.url || ""); }).map(function (link) {
        var platform = {instagram: "Instagram", facebook: "Facebook", threads: "Threads", bulletin: "公告頁", website: "官方網站"}[link.platform] || link.label || "相關連結";
        return '<a href="' + esc(link.url) + '" target="_blank" rel="noopener noreferrer">' + esc(platform) + '</a>';
      }).join("");
      return '<div class="cal-org-card"><a class="cal-org-profile" href="/org/' + esc(String(org.id)) + '/">' + avatar + '<span>' + esc(org.name) + ' →</span></a>' +
        (meta ? '<p class="cal-org-info">' + esc(meta) + '</p>' : '') + (links ? '<div class="cal-org-links">' + links + '</div>' : '') + '</div>';
    }
    function refreshOrganizerSlots() {
      dayPanel.querySelectorAll("[data-cal-organizer]").forEach(function (slot) {
        var e = byIdCal[slot.dataset.calOrganizer];
        if (e) slot.innerHTML = organizerHtml(e, slot.dataset.orgDetail === "true");
      });
    }
    dayPanel.addEventListener("error", function (event) {
      if (event.target.matches(".cal-org-avatar img")) event.target.remove();
    }, true);

    function renderDay(eventId) {
      var events = openOn(selectedDay);
      var finished = (byDay[selectedDay] || []).filter(function (e) { return events.indexOf(e) < 0; });
      var date = new Date(selectedDay + "T12:00:00");
      dayPanel.scrollTop = 0;
      dayPanel.innerHTML = '<h2 tabindex="-1" aria-live="polite">' + (date.getMonth() + 1) + ' 月 ' + date.getDate() + ' 日（' + "日一二三四五六"[date.getDay()] + '）<span>' + events.length + ' 場</span></h2>' +
        (events.length ? events.map(function (e) {
          var done = !eventHasNotEnded(e, now);
          var d = new Date(e.start_at);
          var time = clockLabel(e);
          var where = placeLabel(e, labels);
          var cover = e.cover_image || e.poster_image;
          var thumb = cover ? '<img class="cal-detail-thumb" src="' + esc(cover) + '" alt="" width="72" height="72" loading="lazy" decoding="async">' : "";
          var poster = cover ? '<a class="cal-detail-image" href="/event/' + esc(e.id) + '/"><img src="' + esc(cover) + '" alt="' + esc(e.title + "活動圖片") + '" loading="lazy" decoding="async"></a>' : "";
          return '<details class="cal-day-event ev-' + esc(e.school) + '" data-panel-event="' + esc(e.id) + '"' + (e.id === eventId ? ' open' : '') + '><summary><span class="cal-detail-time">' + time +
            '</span><span><strong>' + esc(e.title) + '</strong><span data-cal-organizer="' + esc(e.id) + '">' + organizerHtml(e, false) + '</span><span class="cal-detail-meta">' + schoolTag(e.school) + esc(where || "地點待確認") + '</span>' + (done ? '<span class="ended-tag">已結束</span>' : "") + '</span>' + thumb + '</summary>' +
            '<div class="cal-detail-body"><div data-cal-organizer="' + esc(e.id) + '" data-org-detail="true">' + organizerHtml(e, true) + '</div>' + poster +
            (e.summary ? '<p>' + esc(e.summary) + '</p>' : '') + '<a href="/event/' + esc(e.id) + '/">完整活動資訊 →</a>' + (done ? "" : goingBtn(e, "cal-detail-going")) + '</div></details>';
        }).join("") : '<p class="cal-day-empty">這天沒有' + (finished.length ? "還沒結束的" : "符合條件的") + '定時活動。</p>') +
        (finished.length ? '<details class="period-more"><summary>已結束的 ' + finished.length + " 場</summary>" + finished.map(function (e) { return agendaRow(e, true); }).join("") + "</details>" : "") + periodSection(periodsInRange(selectedDay, selectedDay));
    }
    calEl.addEventListener("click", function (event) {
      var button = event.target.closest("[data-cal-date]");
      if (!button) return;
      selectedDay = button.dataset.calDate;
      if (hoverPop) hoverPop.hidden = true;
      calEl.querySelectorAll("[data-day]").forEach(function (cell) {
        var selected = cell.dataset.day === selectedDay;
        cell.classList.toggle("selected", selected);
        cell.querySelector(".cal-date-button").setAttribute("aria-pressed", String(selected));
      });
      renderDay(button.dataset.calEvent);
      if (button.dataset.calEvent) {
        var opened = dayPanel.querySelector("details[open]");
        if (opened) opened.scrollIntoView({block: "nearest"});
      }
      if (window.innerWidth < 1080) dayPanel.scrollIntoView({block: "start", behavior: "smooth"});
    });

    function monthAt(offset) {
      return new Date(firstMonth.getFullYear(), firstMonth.getMonth() + offset, 1);
    }

    var archiveLoading = false;
    function redraw() {
      if (monthsBefore > 0 && bundle.archive_url) {
        if (archiveLoading) return;
        archiveLoading = true;
        var status = archiveStatus(calEl, redraw, false);
        loadEventArchive(bundle).then(function () {
          archiveLoading = false; status.remove(); redraw();
        }).catch(function () {
          archiveLoading = false; archiveStatus(calEl, redraw, true);
        });
        return;
      }
      bundle.events.forEach(function (e) { byIdCal[e.id] = e; });
      indexEvents();
      updateChipCounts();
      clearFilters.hidden = !moreActive() && !state.q;
      if (moreFilters) moreFilters.classList.toggle("fon", moreActive());
      var total = bundle.events.filter(function (e) { return fromThisMonth(e) && matches(e); }).length;
      calSheet.done(total ? "看 " + total + " 場活動" : "沒有符合的活動");
      // 篩選後本月起一場都沒有：先說明並給清除入口，不再連排好幾個空月份
      var filtered = moreActive() || !!state.q;
      var html = total || !filtered ? "" : emptyState("目前的條件下，本月起沒有活動",
        "試著放寬條件，或清除篩選看全部活動。", location.pathname, "清除篩選");
      var lastOffset = total || !filtered ? monthsAfter : 0;
      for (var i = -monthsBefore; i <= lastOffset; i++) html += monthHtml(monthAt(i));
      calEl.innerHTML = html;
      renderStrip();
      renderDay();
      var count = document.getElementById("cal-count");
      if (count) count.textContent = filtered ? "符合條件的活動共 " + total + " 場。" : "";
      renderCalActive();
      var qs = new URLSearchParams();
      Object.keys(state).forEach(function (k) { if (state[k] && state[k] !== "all") qs.set(k, state[k]); });
      history.replaceState(null, "", qs.toString() ? "?" + qs.toString() : location.pathname);
      pageSEO.refresh(total + " 場活動符合條件。");
    }

    var earlier = document.getElementById("cal-earlier");
    if (earlier) earlier.addEventListener("click", function () {
      // 手機議程模式下當月只列到今天：第一按先回到當月 1 號，再按才載入上個月
      if (window.innerWidth <= 700 && !fullCurrentMonth && now.getDate() > 1) {
        fullCurrentMonth = true;
        redraw();
        return;
      }
      if (monthsBefore < MAX_BACK) { monthsBefore++; redraw(); }
      if (monthsBefore >= MAX_BACK) earlier.disabled = true;
    });
    var todayBtn = document.getElementById("cal-today");
    if (todayBtn) todayBtn.addEventListener("click", function () {
      selectedDay = todayStr(); redraw();
      var el = document.getElementById("cal-" + now.getFullYear() + "-" + (now.getMonth() + 1));
      if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });

    var sentinel = document.getElementById("cal-sentinel");
    if (sentinel && "IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        if (entries[0].isIntersecting && monthsAfter < MAX_AHEAD) {
          monthsAfter += 2;
          redraw();
        }
      }, { rootMargin: "600px" }).observe(sentinel);
    }

    var byIdCal = {};
    bundle.events.forEach(function (e) { byIdCal[e.id] = e; });
    bindEventHover(calEl, ".cal-ev, .cal-preview", function (a) { return byIdCal[a.dataset.calEvent || a.dataset.id]; }, labels);

    var calResizeT;
    window.addEventListener("resize", function () {
      clearTimeout(calResizeT);
      calResizeT = setTimeout(redraw, 200);
    });

    monthsAfter = 2;
    redraw();
    fetch("/data/sources.json").then(function (response) {
      if (!response.ok) throw new Error("Organizer directory unavailable");
      return response.json();
    }).then(function (data) {
      (data.entries || []).forEach(function (org) {
        calendarOrgs[String(org.id)] = org;
        if (!Object.prototype.hasOwnProperty.call(calendarOrgNames, org.name)) calendarOrgNames[org.name] = org;
        else calendarOrgNames[org.name] = null;
      });
      refreshOrganizerSlots();
    }).catch(function () { /* Event organizer names remain available without directory data. */ });
  }
})();

/* PWA：service worker 註冊（推播與安裝性；sw.js 不做快取）。 */
(function () {
  "use strict";
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js").catch(function () {});
  });
})();

/* 追蹤（愛心）：追蹤單位＝push 偏好的 orgs。未開推播也先記在 localStorage，
   開啟推播後（/notify/）同一份偏好直接生效。 */
(function () {
  "use strict";
  function readPrefs() {
    try { return JSON.parse(localStorage.getItem("push-prefs") || "null") || {}; } catch (e) { return {}; }
  }
  function writePrefs(p) { try { localStorage.setItem("push-prefs", JSON.stringify(p)); } catch (e) {} }
  // 換掉追蹤名單前，先把目前隱含的範圍寫下來：名單清空後仍是「只看追蹤單位」，不會變成全部
  function setOrgs(p, orgs) {
    if (!p.mode && !(p.rules || []).length && (p.orgs || []).length && !orgs.length) p.mode = "following";
    p.orgs = orgs;
  }
  function isFollowed(id) {
    return (readPrefs().orgs || []).some(function (o) { return String(o.id) === String(id); });
  }
  var syncT;
  var counts = {};
  var countsReady = false;
  var authenticated = false;
  var followSummary = { accounts: 0, follows: 0, organizations: 0 };
  var pushStats = null;

  function syncPushServer() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
    clearTimeout(syncT);
    syncT = setTimeout(function () {
      navigator.serviceWorker.getRegistration().then(function (reg) {
        return reg && reg.pushManager.getSubscription();
      }).then(function (sub) {
        if (!sub) return;
        var p = readPrefs();
        return fetch("/push/subscribe", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ subscription: sub.toJSON(), prefs: p, follows_only: true })  // 通知範圍只由 /notify/ 儲存
        }).then(function (r) {
          if (!r.ok) throw new Error("push sync refused");
        });
      }).catch(function () {
        window.dispatchEvent(new CustomEvent("chumei-push-unsaved"));
      });
    }, 500);
  }

  function numberOrZero(value) {
    value = Number(value);
    return isFinite(value) && value >= 0 ? Math.floor(value) : 0;
  }

  function renderNotifyStats() {
    var pushCard = document.getElementById("push-card");
    if (!pushCard || !countsReady) return;
    var section = document.getElementById("notify-community-stats");
    if (!section) {
      section = document.createElement("section");
      section.id = "notify-community-stats";
      section.className = "notify-community-stats";
      pushCard.parentNode.insertBefore(section, pushCard.nextSibling);
    }
    var devices = pushStats ? numberOrZero(pushStats.devices) : "—";
    section.innerHTML =
      '<span>全站 <strong>' + devices + '</strong> 個裝置開啟推播</span>' +
      '<span><strong>' + numberOrZero(followSummary.follows) + '</strong> 次單位追蹤</span>' +
      '<small>匿名統計，不會顯示誰追蹤了什麼。</small>';
  }

  function applyFollowData(data, replaceLocal) {
    if (!data || !data.ok) return;
    authenticated = !!data.authenticated;
    counts = data.counts || {};
    countsReady = true;
    followSummary = data.summary || followSummary;
    if (replaceLocal && authenticated && Array.isArray(data.following)) {
      var p = readPrefs();
      setOrgs(p, data.following);
      writePrefs(p);
      syncPushServer();
    }
    refresh();
    renderNotifyStats();
    window.dispatchEvent(new CustomEvent("chumei-follow-change", { detail: { synced: true } }));
  }

  function syncAccount() {
    return fetch("/auth/follows", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (!data.authenticated) {
          applyFollowData(data, false);
          return null;
        }
        authenticated = true;
        return fetch("/auth/follows/sync", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ orgs: readPrefs().orgs || [] })
        }).then(function (r) { return r.json(); }).then(function (merged) {
          applyFollowData(merged, true);
        }).catch(function () {
          applyFollowData(data, false);
        });
      }).catch(function () {});
  }

  function refreshLocalFollowNames() {
    var p = readPrefs();
    if (!Array.isArray(p.orgs) || !p.orgs.length) return Promise.resolve();
    return fetch("/data/sources.json").then(function (r) { return r.json(); }).then(function (data) {
      var names = {};
      (data.entries || []).forEach(function (entry) { names[String(entry.id)] = entry.name; });
      var changed = false;
      p.orgs.forEach(function (org) {
        var current = names[String(org.id)];
        if (current && current !== org.name) { org.name = current; changed = true; }
      });
      if (changed) {
        writePrefs(p);
        syncPushServer();
        refresh();
        window.dispatchEvent(new CustomEvent("chumei-follow-change", { detail: { namesRefreshed: true } }));
      }
    }).catch(function () {});
  }

  function updateAccountFollow(id, name, followed) {
    if (!authenticated) return;
    var options = {
      method: followed ? "PUT" : "DELETE",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" }
    };
    if (followed) options.body = JSON.stringify({ name: name });
    fetch("/auth/follows/" + encodeURIComponent(id), options)
      .then(function (r) { return r.json(); })
      .then(function (data) { applyFollowData(data, true); })
      .catch(syncAccount);
  }

  function toggle(id, name) {
    var p = readPrefs();
    p.orgs = p.orgs || [];
    var i = p.orgs.findIndex(function (o) { return String(o.id) === String(id); });
    var followed;
    if (i >= 0) { setOrgs(p, p.orgs.filter(function (o, at) { return at !== i; })); followed = false; }
    else { p.orgs.push({ id: isNaN(+id) ? id : +id, name: name }); followed = true; }
    writePrefs(p); syncPushServer(); refresh();
    updateAccountFollow(id, name, followed);
    window.dispatchEvent(new CustomEvent("chumei-follow-change", { detail: { id: id, followed: followed } }));
    return followed;
  }
  function refresh() {
    document.querySelectorAll(".heart-btn").forEach(function (b) {
      var followed = isFollowed(b.dataset.orgId);
      var name = b.dataset.orgName || "這個單位";
      var action = followed ? "取消追蹤主辦：" : "追蹤主辦：";
      var count = numberOrZero(counts[String(b.dataset.orgId)]);
      b.setAttribute("aria-pressed", String(followed));
      b.setAttribute("aria-label", action + name + (countsReady && count ? "，" + count + " 人追蹤" : ""));
      b.setAttribute("title", action + name + (countsReady && count ? "（" + count + " 人追蹤）" : ""));
      if (countsReady) {
        var countEl = b.querySelector(".heart-count");
        if (!countEl) {
          countEl = document.createElement("span");
          countEl.className = "heart-count";
          countEl.setAttribute("aria-hidden", "true");
          b.appendChild(countEl);
        }
        if (countEl.textContent !== (count ? String(count) : "")) countEl.textContent = count ? String(count) : "";
        countEl.hidden = !count;
      }
    });
  }
  var toastT;
  function toast(html) {
    var el = document.querySelector(".chumei-toast");
    if (!el) { el = document.createElement("div"); el.className = "chumei-toast"; document.body.appendChild(el); }
    el.innerHTML = html;
    el.classList.add("show");
    clearTimeout(toastT);
    toastT = setTimeout(function () { el.classList.remove("show"); }, 3800);
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest(".heart-btn");
    if (!b || !b.dataset.orgId) return;
    ev.preventDefault();
    var name = b.dataset.orgName || "這個單位";
    if (toggle(b.dataset.orgId, name)) {
      var pushOn = false;
      try { pushOn = "Notification" in window && Notification.permission === "granted"; } catch (e) {}
      toast("🔔 已追蹤 " + name + (pushOn ? "，有新活動會通知你" : "——<a href=\"/notify/\">開啟推播</a>才會收到通知"));
    } else {
      toast("已取消追蹤 " + name);
    }
  });
  // 河道/卡片重繪後補上愛心狀態（childList 觀察不會被 aria-pressed 自身觸發）
  new MutationObserver(refresh).observe(document.documentElement, { childList: true, subtree: true });
  if (document.readyState !== "loading") refresh();
  else document.addEventListener("DOMContentLoaded", refresh);
  window.chumeiToast = toast;   // 共用提示條（「我會去」模組也用）
  window.chumeiFollow = {
    isFollowed: isFollowed,
    toggle: toggle,
    refresh: refresh,
    sync: syncPushServer,
    authenticated: function () { return authenticated; },
    following: function () { return readPrefs().orgs || []; },
    count: function (id) { return numberOrZero(counts[String(id)]); }
  };
  refreshLocalFollowNames().then(syncAccount, syncAccount);
  if (document.getElementById("push-card")) {
    fetch("/push/stats").then(function (r) { return r.json(); }).then(function (data) {
      if (data && data.ok) pushStats = data;
      renderNotifyStats();
    }).catch(renderNotifyStats);
  }
})();


/* 「我會去」計數：綁帳號（一人一場只算一次），未登入可看數字、按下引導登入。 */
(function () {
  "use strict";
  var counts = {}, mine = {}, authed = false, ready = false;

  function n(v) { return typeof v === "number" && isFinite(v) && v > 0 ? v : 0; }
  function apply(data) {
    if (!data || !data.ok) return;
    authed = !!data.authenticated;
    counts = data.counts || {};
    mine = {};
    (data.going || []).forEach(function (id) { mine[id] = true; });
    ready = true;
    refresh();
    window.dispatchEvent(new CustomEvent("chumei-going-change"));
  }
  // 只在值真的變了才寫 DOM：寫 textContent 會產生 childList 變動，
  // 而下面的 MutationObserver 正是觀察 childList——無條件寫入會自我觸發成無限迴圈。
  function setText(el, value) {
    if (el && el.textContent !== value) el.textContent = value;
  }
  function refresh() {
    document.querySelectorAll(".going-btn[data-event-id]").forEach(function (b) {
      var id = b.dataset.eventId, v = n(counts[id]), active = !!mine[id];
      var title = b.dataset.eventTitle || "這場活動";
      var action = active ? "從我會去的活動移除：" : "我會去：";
      b.setAttribute("aria-pressed", String(active));
      b.setAttribute("aria-label", action + title + (v ? "，" + v + " 人會去" : ""));
      b.setAttribute("title", action + title + (v ? "（" + v + " 人會去）" : ""));
      var stateLabel = b.querySelector(".going-state-label");
      setText(stateLabel, active ? "已加入" : "我會去");
      var c = b.querySelector(".going-count");
      if (c) {
        setText(c, v ? String(v) : "");
        c.hidden = !v;
      }
    });
    document.querySelectorAll(".going-badge[data-event-id]").forEach(function (el) {
      var v = n(counts[el.dataset.eventId]);
      setText(el, v ? v + " 人會去" : "");
      el.hidden = !v;
    });
  }
  function toggle(id, btn) {
    if (!authed) {
      var rt = encodeURIComponent(location.pathname + location.search);
      if (window.chumeiToast) {
        window.chumeiToast('要先登入才能加入「我會去」：<a href="/auth/nycu/start?return_to=' + rt +
          '">陽明交大</a>／<a href="/auth/nthu/start?return_to=' + rt + '">清大</a>／' +
          '<a href="/auth/google/start?return_to=' + rt + '">Google</a>');
      } else {
        location.href = "/account/";
      }
      return;
    }
    var going = !mine[id];
    // 提示條：跟追蹤一樣，標記／取消都講一聲
    if (window.chumeiToast) {
      var scope = btn && btn.closest(".ev-row-wrap, .card, .event-page, main");
      var titleEl = scope && scope.querySelector(".evr-title, .card-title, h1");
      var title = (btn && btn.dataset.eventTitle) || (titleEl ? titleEl.textContent.trim() : "");
      var esc = function (t) { return t.replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); };
      window.chumeiToast(going
        ? "🎟 已加入我會去" + (title ? "：" + esc(title) : "") + '。<a href="/notify/">開啟推播</a>後，活動前一天會提醒你'
        : "已從我會去的活動移除" + (title ? "：" + esc(title) : ""));
    }
    // 樂觀更新，失敗再由回應校正
    mine[id] = going;
    counts[id] = Math.max(0, n(counts[id]) + (going ? 1 : -1));
    refresh();
    if (btn) btn.disabled = true;
    fetch("/auth/events/" + encodeURIComponent(id), {
      method: going ? "PUT" : "DELETE", credentials: "same-origin"
    }).then(function (r) {
      if (!r.ok) throw new Error("going update failed");
      return r.json();
    }).then(apply).catch(function () {
      if (window.chumeiToast) window.chumeiToast("無法更新「我會去」，請稍後再試。");
      load();
    }).then(function () { if (btn) btn.disabled = false; });
  }
  function load() {
    return fetch("/auth/events", { credentials: "same-origin" })
      .then(function (r) { return r.json(); }).then(apply).catch(function () {});
  }
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest(".going-btn[data-event-id]");
    if (!b) return;
    ev.preventDefault();
    toggle(b.dataset.eventId, b);
  });
  new MutationObserver(refresh).observe(document.documentElement, { childList: true, subtree: true });
  window.chumeiGoing = {
    count: function (id) { return n(counts[id]); },
    isGoing: function (id) { return !!mine[id]; },
    any: function () { return Object.keys(mine).some(function (id) { return mine[id]; }); },
    ready: function () { return ready; },
    refresh: refresh,
    reload: load
  };
  load();
})();
