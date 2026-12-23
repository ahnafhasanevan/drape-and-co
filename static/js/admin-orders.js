(() => {
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const EASE = "cubic-bezier(.33, .7, .3, 1)";
  // The panel unrolls like cloth. The spare inset keeps its shadow visible.
  const ROLLED = {opacity: 0, transform: "translateY(-6px)", clipPath: "inset(-4px -24px 100% -24px)"};
  const UNROLLED = {opacity: 1, transform: "none", clipPath: "inset(-4px -24px -32px -24px)"};
  let active = null;

  const panelOf = menu => menu.querySelector(".order-menu-panel");

  // The results table scrolls sideways and would clip the panel, so it is placed on the viewport.
  function place(menu) {
    const panel = panelOf(menu);
    const trigger = menu.querySelector("summary").getBoundingClientRect();
    const gap = 6;
    const edge = 8;
    panel.style.maxHeight = "";
    const height = panel.offsetHeight;
    const below = window.innerHeight - trigger.bottom - gap - edge;
    const above = trigger.top - gap - edge;
    const upward = height > below && above > below;
    const room = Math.max(160, upward ? above : below);
    panel.style.maxHeight = `${room}px`;
    panel.style.left = `${Math.max(edge, Math.min(trigger.right - panel.offsetWidth, window.innerWidth - panel.offsetWidth - edge))}px`;
    panel.style.top = `${upward ? trigger.top - gap - Math.min(height, room) : trigger.bottom + gap}px`;
  }

  function animate(menu, frames, duration) {
    menu.motion?.cancel();
    menu.motion = panelOf(menu).animate(frames, {
      duration: reducedMotion.matches ? 0 : duration, easing: EASE, fill: "both",
    });
    return menu.motion.finished;
  }

  function open(menu) {
    if (active && active !== menu) close(active);
    active = menu;
    menu.open = true;
    menu.classList.add("is-floating", "is-open");
    place(menu);
    animate(menu, [ROLLED, UNROLLED], 420).then(() => menu.motion.cancel()).catch(() => {});
    if (reducedMotion.matches) return;
    panelOf(menu).querySelectorAll(".order-menu-steps > li, .order-menu-links > *").forEach((item, index) => {
      item.animate([{opacity: 0, transform: "translateY(-8px)"}, {opacity: 1, transform: "none"}], {
        duration: 260, delay: 70 + index * 34, easing: EASE, fill: "backwards",
      });
    });
  }

  function close(menu, returnFocus = false) {
    if (active === menu) active = null;
    menu.classList.remove("is-open");
    if (returnFocus) menu.querySelector("summary").focus();
    return animate(menu, [UNROLLED, ROLLED], 280).then(() => {
      menu.open = false;
      menu.classList.remove("is-floating");
      menu.motion.cancel();
    }).catch(() => {});  // Reopened before the closing motion ended.
  }

  const status = document.createElement("p");
  status.className = "order-toast";
  status.setAttribute("role", "status");
  // Django's order list loads this script in the head, before the body exists.
  if (document.body) document.body.append(status);
  else document.addEventListener("DOMContentLoaded", () => document.body.append(status));
  let statusTimer;
  function announce(message, ok) {
    clearTimeout(statusTimer);
    status.textContent = message;
    status.classList.toggle("is-warning", !ok);
    status.classList.add("is-visible");
    statusTimer = setTimeout(() => status.classList.remove("is-visible"), 4500);
  }

  async function process(menu, button) {
    const row = button.closest("tr");
    const data = new FormData();
    data.set("csrfmiddlewaretoken", button.form.elements.csrfmiddlewaretoken.value);
    if (button.name) data.set(button.name, button.value);
    const buttons = menu.querySelectorAll("button");
    buttons.forEach(item => { item.disabled = true; });
    menu.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(button.formAction, {
        method: "POST", headers: {Accept: "application/json"}, body: data,
      });
      if (response.redirected) {
        window.location.reload();
        return;
      }
      if (!response.ok) throw new Error("Order update failed");
      const result = await response.json();
      await close(menu);
      for (const [name, html] of Object.entries(result.cells)) {
        const template = document.createElement("template");
        template.innerHTML = html;
        row.querySelector(`[data-order-cell="${name}"]`).replaceWith(template.content);
      }
      row.classList.remove("order-updated");
      void row.offsetWidth;  // Restart the highlight when the same order moves twice.
      row.classList.add("order-updated");
      row.querySelector("[data-order-menu] summary").focus({preventScroll: true});
      announce(result.message, result.ok);
    } catch {
      buttons.forEach(item => { item.disabled = false; });
      menu.removeAttribute("aria-busy");
      announce("The order could not be updated. Try again.", false);
    }
  }

  document.addEventListener("click", event => {
    const summary = event.target.closest("[data-order-menu] > summary");
    if (summary) {
      event.preventDefault();
      const menu = summary.parentElement;
      if (menu.classList.contains("is-open")) close(menu);
      else open(menu);
      return;
    }
    if (active && !active.contains(event.target)) close(active);
    // The list updates its row in place. The order page reloads to show its full history.
    const task = event.target.closest("[data-order-task]");
    if (task?.closest("#changelist-form")) {
      event.preventDefault();
      process(task.closest("[data-order-menu]"), task);
    }
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && active) close(active, true);
  });
  document.addEventListener("focusin", event => {
    if (active && !active.contains(event.target)) close(active);
  });
  const follow = () => { if (active) place(active); };
  window.addEventListener("resize", follow);
  window.addEventListener("scroll", event => {
    if (active && !panelOf(active).contains(event.target)) follow();
  }, {capture: true, passive: true});
})();
