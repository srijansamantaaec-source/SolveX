/* SolveX — Reusable Motion & Micro-Interaction Engine (transform & opacity only) */
(function () {
  const prefersReducedMotion = () =>
    Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);

  document.documentElement.classList.add("motion-ready");

  /* 1. Scroll-Reveal Observer (plays once per element) */
  let revealObserver = null;
  function initScrollReveals(scope = document) {
    if (!scope) return;
    const els = scope.querySelectorAll(".reveal");
    if (prefersReducedMotion() || typeof IntersectionObserver === "undefined") {
      els.forEach((el) => el.classList.add("in-view"));
      return;
    }

    if (!revealObserver) {
      revealObserver = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("in-view");
              revealObserver.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.1, rootMargin: "0px 0px -20px 0px" }
      );
    }

    els.forEach((el) => {
      if (!el.classList.contains("in-view")) {
        revealObserver.observe(el);
      }
    });
  }

  /* 2. Sliding Active-Tab Pill Indicator (Customer & Admin Navs) */
  function moveNavIndicator(activeBtn, navId = "mainNav", indicatorId = "navIndicator") {
    const nav = document.getElementById(navId);
    const indicator = document.getElementById(indicatorId);
    if (!nav || !indicator || !activeBtn || nav.style.display === "none") return;

    const btnLeft = activeBtn.offsetLeft;
    const btnWidth = activeBtn.offsetWidth;
    if (!btnWidth) return;

    indicator.style.width = `${btnWidth}px`;
    indicator.style.transform = `translateX(${btnLeft}px)`;
    indicator.style.opacity = "1";
  }

  /* 3. Cursor Spotlight + Subtle 3D Hover Tilt */
  function initSpotlights(scope = document) {
    if (prefersReducedMotion() || !scope) return;
    scope.querySelectorAll(".spotlight-card").forEach((card) => {
      if (card.dataset.spotlightBound === "1") return;
      card.dataset.spotlightBound = "1";

      card.addEventListener("pointermove", (e) => {
        const rect = card.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        card.style.setProperty("--mx", `${x}px`);
        card.style.setProperty("--my", `${y}px`);

        const rx = (y / rect.height - 0.5) * -4;
        const ry = (x / rect.width - 0.5) * 4;
        card.style.transform = `perspective(760px) rotateX(${rx.toFixed(2)}deg) rotateY(${ry.toFixed(2)}deg) translateY(-2px)`;
      });

      card.addEventListener("pointerleave", () => {
        card.style.transform = "";
      });
    });
  }

  /* 4. Smooth Numeric Count-Up */
  function animateCount(el, targetValue, options = {}) {
    if (!el || typeof targetValue !== "number" || Number.isNaN(targetValue)) return;
    const { decimals = 0, suffix = "", duration = 650 } = options;

    const format = (v) =>
      decimals > 0
        ? `${v.toFixed(decimals)}${suffix}`
        : `${Math.round(v).toLocaleString()}${suffix}`;

    if (prefersReducedMotion()) {
      el.textContent = format(targetValue);
      return;
    }

    const start = performance.now();
    const tick = (now) => {
      const t = Math.min((now - start) / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = format(targetValue * eased);
      if (t < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /* 5. Radial Ring & Confidence Gauge Arc */
  function setRingPercent(circleEl, circumference, pct) {
    if (!circleEl) return;
    const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    const offset = circumference * (1 - clamped / 100);
    circleEl.style.strokeDashoffset = `${offset}`;
  }

  /* 6. GPU-Composited Bar Scale (transform: scaleX only) */
  function setBarPercent(barEl, pct) {
    if (!barEl) return;
    const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
    barEl.style.transform = `scaleX(${(clamped / 100).toFixed(4)})`;
  }

  /* 7. Overview Live Sample Simulator (Front-End Only, Labelled Sample) */
  const SAMPLES = [
    {
      text: "My card was charged twice today and my account looks hacked!!",
      priority: "High",
      badgeClass: "badge-high",
      tone: "Negative Tone",
      toneClass: "tone-negative",
      responseTime: "within 2 hours",
      probs: [89, 8, 3],
    },
    {
      text: "My delivery is three days past estimate and tracking has stalled.",
      priority: "Medium",
      badgeClass: "badge-medium",
      tone: "Negative Tone",
      toneClass: "tone-negative",
      responseTime: "12-24 hours",
      probs: [14, 77, 9],
    },
    {
      text: "Love how clean SolveX is, where can I download older receipts?",
      priority: "Low",
      badgeClass: "badge-low",
      tone: "Positive Tone",
      toneClass: "tone-positive",
      responseTime: "48-72 hours",
      probs: [3, 13, 84],
    },
  ];

  let sampleTimer = null;
  let sampleIdx = 0;

  function applySampleOutput(sample) {
    const badge = document.getElementById("sampleBadge");
    const tone = document.getElementById("sampleTone");
    const resp = document.getElementById("sampleResponseTime");
    const stage = document.getElementById("sampleStageLabel");
    if (!badge) return;

    badge.textContent = `${sample.priority} Priority`;
    badge.className = `badge ${sample.badgeClass} badge-pop`;
    if (tone) {
      tone.textContent = sample.tone;
      tone.className = `badge badge-tone ${sample.toneClass}`;
    }
    if (resp) resp.textContent = `Response: ${sample.responseTime}`;
    if (stage) stage.textContent = "Classified";

    const [h, m, l] = sample.probs;
    const pH = document.getElementById("samplePctHigh");
    const pM = document.getElementById("samplePctMed");
    const pL = document.getElementById("samplePctLow");
    if (pH) pH.textContent = `${h}%`;
    if (pM) pM.textContent = `${m}%`;
    if (pL) pL.textContent = `${l}%`;

    setBarPercent(document.getElementById("sampleBarHigh"), h);
    setBarPercent(document.getElementById("sampleBarMed"), m);
    setBarPercent(document.getElementById("sampleBarLow"), l);
  }

  function stopSampleLoop() {
    clearTimeout(sampleTimer);
    sampleTimer = null;
  }

  function startSampleLoop() {
    const textEl = document.getElementById("sampleTypedText");
    const scanEl = document.getElementById("sampleScanLine");
    const stage = document.getElementById("sampleStageLabel");
    if (!textEl || !scanEl) return;

    stopSampleLoop();

    if (prefersReducedMotion()) {
      textEl.textContent = SAMPLES[0].text;
      applySampleOutput(SAMPLES[0]);
      return;
    }

    const runCycle = () => {
      const sample = SAMPLES[sampleIdx % SAMPLES.length];
      sampleIdx += 1;
      textEl.textContent = "";
      if (stage) stage.textContent = "Receiving sample...";

      setBarPercent(document.getElementById("sampleBarHigh"), 0);
      setBarPercent(document.getElementById("sampleBarMed"), 0);
      setBarPercent(document.getElementById("sampleBarLow"), 0);

      let charPos = 0;
      const typeNext = () => {
        charPos += 1;
        textEl.textContent = sample.text.slice(0, charPos);
        if (charPos < sample.text.length) {
          sampleTimer = setTimeout(typeNext, 26);
        } else {
          if (stage) stage.textContent = "Scanning features...";
          scanEl.classList.remove("scanning");
          void scanEl.offsetWidth;
          scanEl.classList.add("scanning");

          sampleTimer = setTimeout(() => {
            applySampleOutput(sample);
            sampleTimer = setTimeout(runCycle, 3400);
          }, 680);
        }
      };
      typeNext();
    };

    runCycle();
  }

  /* 8. Monospace Typewriter for Ticket IDs */
  function typeMonoText(el, fullText) {
    if (!el) return;
    const str = String(fullText || "");
    if (prefersReducedMotion()) {
      el.textContent = str;
      return;
    }
    el.textContent = "";
    let i = 0;
    const step = () => {
      i += 1;
      el.textContent = str.slice(0, i);
      if (i < str.length) setTimeout(step, 38);
    };
    step();
  }

  /* 9. Star Rating Pop Animation (transform + opacity only) */
  function triggerStarPop(containerEl, selectedCount) {
    if (!containerEl) return;
    const stars = containerEl.querySelectorAll(".star-btn");
    stars.forEach((btn, idx) => {
      btn.classList.remove("star-pop");
      if (idx < selectedCount && !prefersReducedMotion()) {
        btn.style.setProperty("--star-i", String(idx));
        void btn.offsetWidth;
        btn.classList.add("star-pop");
      }
    });
  }

  /* 10. Animated Checkmark Stroke Helper */
  function animateCheckmark(containerEl) {
    if (!containerEl) return;
    containerEl.classList.remove("animate-check");
    void containerEl.offsetWidth;
    containerEl.classList.add("animate-check");
  }

  /* 11. Status Badge Transition Pop */
  function pulseStatusBadge(badgeEl) {
    if (!badgeEl || prefersReducedMotion()) return;
    badgeEl.classList.remove("status-pop");
    void badgeEl.offsetWidth;
    badgeEl.classList.add("status-pop");
  }

  /* 12. Slide-In Detail Drawer Motion & Focus Restoration */
  let lastDrawerOpener = null;

  function openDrawer(backdropId, focusTargetId) {
    const backdrop = document.getElementById(backdropId);
    if (!backdrop) return;
    lastDrawerOpener = document.activeElement;
    backdrop.classList.add("open");
    backdrop.setAttribute("aria-hidden", "false");
    document.body.classList.add("drawer-open");

    const focusTarget = focusTargetId ? document.getElementById(focusTargetId) : null;
    if (focusTarget) {
      requestAnimationFrame(() => focusTarget.focus());
    }
  }

  function closeDrawer(backdropId) {
    const backdrop = document.getElementById(backdropId);
    if (!backdrop) return;
    backdrop.classList.remove("open");
    backdrop.setAttribute("aria-hidden", "true");
    document.body.classList.remove("drawer-open");

    if (lastDrawerOpener && typeof lastDrawerOpener.focus === "function") {
      lastDrawerOpener.focus();
      lastDrawerOpener = null;
    }
  }

  window.Motion = {
    prefersReducedMotion,
    initScrollReveals,
    moveNavIndicator,
    initSpotlights,
    animateCount,
    setRingPercent,
    setBarPercent,
    startSampleLoop,
    stopSampleLoop,
    typeMonoText,
    triggerStarPop,
    animateCheckmark,
    pulseStatusBadge,
    openDrawer,
    closeDrawer,
  };

  window.addEventListener("DOMContentLoaded", () => {
    initScrollReveals();
    initSpotlights();
    startSampleLoop();
  });

  window.addEventListener("resize", () => {
    const activeCustBtn = document.querySelector("#mainNav .nav-btn.active");
    if (activeCustBtn) moveNavIndicator(activeCustBtn, "mainNav", "navIndicator");
    const activeAdminBtn = document.querySelector("#adminNav .nav-btn.active");
    if (activeAdminBtn) moveNavIndicator(activeAdminBtn, "adminNav", "adminNavIndicator");
  });
})();