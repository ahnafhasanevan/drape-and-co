// Keeps the message counters in the menus current while the page stays open.
(() => {
  const badges = [...document.querySelectorAll("[data-message-badge]")];
  if (!badges.length) return;
  let timer;

  function show(badge, count) {
    const counter = badge.querySelector("[data-message-count]");
    counter.hidden = !count;
    counter.firstElementChild.textContent = count;
  }

  async function refresh() {
    clearTimeout(timer);
    if (document.hidden) return;  // Coming back to the page checks again.
    try {
      for (const badge of badges) {
        const response = await fetch(badge.dataset.messageBadge, {headers: {Accept: "application/json"}, cache: "no-store"});
        if (response.redirected) return;  // Signed out in another tab.
        if (response.ok) show(badge, (await response.json()).count);
      }
    } catch {
      // The next check recovers after a lost connection.
    }
    timer = setTimeout(refresh, 10000);
  }

  document.addEventListener("visibilitychange", refresh);
  document.addEventListener("messages-read", refresh);
  timer = setTimeout(refresh, 10000);
})();
