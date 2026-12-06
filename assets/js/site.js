/* 양대천 포트폴리오 — 작은 상호작용 모음 (라이브러리 없음, 약 6KB).
   이 파일이 없어도 모든 내용·링크·차트 값이 보인다. 여기서는 더하기만 한다. */
(function () {
  "use strict";
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var hasIO = "IntersectionObserver" in window;

  /* 1. 화면에 들어오면 .in (나타남, 막대 자람, 단계 점) */
  $$(".flow").forEach(function (ol) { $$("li", ol).forEach(function (li, k) { li.style.setProperty("--k", k); }); });
  var targets = $$(".reveal, .chart, .flow");
  if (hasIO) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } });
    }, { rootMargin: "0px 0px -8% 0px", threshold: 0.12 });
    targets.forEach(function (t) { io.observe(t); });
  } else {
    targets.forEach(function (t) { t.classList.add("in"); });
  }
  // 인쇄하거나 주소의 #으로 바로 들어온 경우를 위해: 위쪽에 있는 것은 모두 보이게
  window.addEventListener("beforeprint", function () { targets.forEach(function (t) { t.classList.add("in"); }); });

  /* 2. 지금 읽는 구역을 머리 메뉴·목차에 표시 */
  function spy(links) {
    if (!hasIO || !links.length) return;
    var map = {};
    links.forEach(function (a) { var id = a.hash.slice(1); var s = id && document.getElementById(id); if (s) map[id] = a; });
    var ids = Object.keys(map);
    if (!ids.length) return;
    var sio = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return;
        links.forEach(function (a) { a.removeAttribute("aria-current"); });
        map[e.target.id].setAttribute("aria-current", "true");
      });
    }, { rootMargin: "-40% 0px -55% 0px" });
    ids.forEach(function (id) { sio.observe(document.getElementById(id)); });
  }
  if ($(".hero")) spy($$(".site-nav a[href*='#']"));
  spy($$(".toc a"));

  /* 3. 차트 툴팁 (마우스를 올리거나 키보드로 고르면) */
  var tip = null;
  function showTip(el) {
    var t = el.getAttribute("data-tip"); if (!t) return;
    if (!tip) { tip = document.createElement("div"); tip.className = "ch-tip"; tip.setAttribute("role", "tooltip"); document.body.appendChild(tip); }
    tip.textContent = t; tip.hidden = false;
    var r = el.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight;
    var x = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), window.innerWidth - w - 8);
    var y = r.top - h - 8; if (y < 8) y = r.bottom + 8;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { if (tip) tip.hidden = true; }
  $$(".chart [data-tip]").forEach(function (el) {
    el.addEventListener("pointerenter", function () { showTip(el); });
    el.addEventListener("pointerleave", hideTip);
    el.addEventListener("focus", function () { showTip(el); });
    el.addEventListener("blur", hideTip);
  });
  window.addEventListener("scroll", function () {
    var a = document.activeElement;
    if (a && a.closest && a.closest(".chart") && a.hasAttribute("data-tip")) showTip(a); else hideTip();
  }, { passive: true });

  /* 4. 전체 프로젝트 거르기 */
  var pf = $(".pfilter");
  if (pf) {
    pf.hidden = false;
    var items = $$(".plist > li"), live = $("#pf-live");
    pf.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      var f = b.getAttribute("data-f"), n = 0;
      $$("button", pf).forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      items.forEach(function (li) {
        var on = f === "all" || (" " + li.getAttribute("data-tags") + " ").indexOf(" " + f + " ") > -1;
        li.hidden = !on; if (on) n++;
      });
      if (live) live.textContent = b.firstChild.textContent.trim() + " 프로젝트 " + n + "개";
    });
  }

  /* 5. 사진 크게 보기 (dialog). JS가 없으면 그림 파일이 열린다 */
  var zooms = $$("a.zoom");
  if (zooms.length && window.HTMLDialogElement) {
    var dlg = document.createElement("dialog");
    dlg.className = "lb"; dlg.setAttribute("aria-label", "사진 크게 보기");
    dlg.innerHTML = '<div class="lb-in"><img alt=""><p></p></div><button class="x" type="button" aria-label="닫기">×</button>' +
      '<button class="pv" type="button" aria-label="이전 사진">‹</button><button class="nx" type="button" aria-label="다음 사진">›</button>';
    document.body.appendChild(dlg);
    var lbImg = $("img", dlg), lbCap = $("p", dlg), cur = 0, group = [], opener = null;
    function show(i) {
      cur = (i + group.length) % group.length;
      var a = group[cur], im = $("img", a);
      lbImg.src = a.getAttribute("href"); lbImg.alt = im ? im.alt : "";
      lbCap.textContent = a.getAttribute("data-cap") || "";
      $(".pv", dlg).hidden = $(".nx", dlg).hidden = group.length < 2;
    }
    zooms.forEach(function (a) {
      a.addEventListener("click", function (e) {
        if (e.metaKey || e.ctrlKey || e.shiftKey) return;
        e.preventDefault();
        var scope = a.closest(".psec, #activities, .pcover") || document;
        group = $$("a.zoom", scope); opener = a;
        show(group.indexOf(a)); dlg.showModal();
      });
    });
    $(".x", dlg).addEventListener("click", function () { dlg.close(); });
    $(".pv", dlg).addEventListener("click", function () { show(cur - 1); });
    $(".nx", dlg).addEventListener("click", function () { show(cur + 1); });
    dlg.addEventListener("click", function (e) { if (e.target === dlg || e.target.classList.contains("lb-in")) dlg.close(); });
    dlg.addEventListener("keydown", function (e) {
      if (e.key === "ArrowLeft") show(cur - 1);
      if (e.key === "ArrowRight") show(cur + 1);
    });
    dlg.addEventListener("close", function () { lbImg.removeAttribute("src"); if (opener) opener.focus(); });
  }

  /* 6. 스크롤 이야기: 글 단계가 화면 가운데 오면 차트 상태를 바꾼다 */
  $$(".scrolly").forEach(function (sc) {
    var fig = $(".chart", sc), steps = $$(".scrolly-steps li", sc);
    if (!fig || !hasIO) return;
    var sio = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return;
        steps.forEach(function (s) { s.classList.toggle("on", s === e.target); });
        fig.setAttribute("data-step", e.target.getAttribute("data-step"));
      });
    }, { rootMargin: "-45% 0px -45% 0px" });
    steps.forEach(function (s) { sio.observe(s); });
  });

  /* 7. 거래 흐름 단계 버튼 (BILLAGE) */
  $$(".stepper").forEach(function (st) {
    var tabs = $(".stepper-tabs", st), shots = $$(".gallery.steps .shot", st);
    if (!tabs || !shots.length) return;
    tabs.hidden = false; st.classList.add("on");
    function go(i) {
      $$("button", tabs).forEach(function (b, k) { b.setAttribute("aria-pressed", String(k === i)); });
      shots.forEach(function (s, k) { s.classList.toggle("cur", k === i); });
    }
    tabs.addEventListener("click", function (e) { var b = e.target.closest("button"); if (b) go(+b.getAttribute("data-i")); });
    go(0);
  });

  /* 8. 메일 주소 복사 */
  $$("button[data-copy]").forEach(function (b) {
    if (!navigator.clipboard) return;
    b.hidden = false;
    b.addEventListener("click", function () {
      navigator.clipboard.writeText(b.getAttribute("data-copy")).then(function () {
        var t = b.textContent; b.textContent = "복사했습니다";
        var live = $("#copy-live"); if (live) live.textContent = "메일 주소를 복사했습니다";
        setTimeout(function () { b.textContent = t; }, 1600);
      });
    });
  });
})();
