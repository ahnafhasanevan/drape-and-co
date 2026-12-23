(() => {
  const form = document.getElementById("chat-form");
  if (!form) return;
  const history = document.getElementById("chat-history");
  const status = document.getElementById("chat-status");
  const submit = form.querySelector('button[type="submit"]');
  let cursor = history.lastElementChild?.dataset.messageId || "0";
  let synchronizing = false;
  let refreshRequested = false;
  let reconnectDelay = 500;

  function append(entry) {
    const item = document.createElement("li");
    const meta = document.createElement("div");
    const sender = document.createElement("strong");
    const time = document.createElement("time");
    const body = document.createElement("p");
    item.className = entry.own ? "chat-message chat-own" : "chat-message";
    item.dataset.messageId = entry.id;
    meta.className = "message-meta";
    sender.textContent = entry.author;
    time.dateTime = entry.sent;
    time.textContent = entry.time;
    body.textContent = entry.body;
    meta.append(sender, " ", time);
    item.append(meta, body);
    history.append(item);
    document.querySelector(".admin-chat-empty")?.remove();
    cursor = entry.id;
  }

  async function sync() {
    if (synchronizing) {
      refreshRequested = true;
      return;
    }
    synchronizing = true;
    try {
      do {
        refreshRequested = false;
        const response = await fetch(`${form.dataset.updates}?after=${cursor}${document.hidden ? "" : "&seen=1"}`, {
          headers: {Accept: "application/json"},
          cache: "no-store",
        });
        if (!response.ok || response.redirected) return;
        const data = await response.json();
        const nearBottom = history.scrollHeight - history.scrollTop - history.clientHeight < 80;
        data.entries.forEach(append);
        if (data.entries.length) document.dispatchEvent(new Event("messages-read"));
        if (nearBottom) history.scrollTop = history.scrollHeight;
        refreshRequested ||= data.more;
      } while (refreshRequested);
    } catch {
      // The next socket event or periodic refresh recovers the history.
    } finally {
      synchronizing = false;
    }
  }

  function connect() {
    const url = new URL(form.dataset.socket, window.location.href);
    url.protocol = "wss:";
    const socket = new WebSocket(url);
    socket.addEventListener("open", () => {
      reconnectDelay = 500;
      sync();
    });
    socket.addEventListener("message", sync);
    socket.addEventListener("close", () => {
      window.setTimeout(connect, reconnectDelay);
      reconnectDelay = Math.min(reconnectDelay * 2, 10000);
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    submit.disabled = true;
    form.elements.body.readOnly = true;
    status.textContent = "Sending…";
    try {
      const response = await fetch(form.action, {
        method: "POST",
        headers: {Accept: "application/json"},
        body: data,
      });
      if (response.redirected || !response.headers.get("content-type")?.includes("application/json")) {
        throw new Error("Sign in again or reconnect to send your message.");
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      form.elements.body.value = "";
      form.elements.client_id.value = crypto.randomUUID();
      status.textContent = "Sent";
      sync();
    } catch (error) {
      status.textContent = error.message || "Could not send. Try again.";
    } finally {
      submit.disabled = false;
      form.elements.body.readOnly = false;
      form.elements.body.focus();
    }
  });

  document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
  history.scrollTop = history.scrollHeight;
  connect();
  window.setInterval(sync, 8000);
})();
