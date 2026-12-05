(() => {
  const panel = document.getElementById("fixtureOwnerPair");
  const status = panel.querySelector("[role=status]");
  const range = panel.querySelector("[data-scope]");
  const expires = panel.querySelector("time");
  const preview = panel.querySelector("[data-preview]");
  const confirm = panel.querySelector("[data-confirm]");
  const labels = {
    ENABLED_UNPAIRED: "插件已启用 · 未配对",
    SITE_PERMISSION_REQUIRED: "插件已启用 · 缺少站点授权",
    AWAITING_CONFIRMATION: "等待确认只读范围",
    PAIRED_READ_ONLY: "已配对 · 只读",
    EXPIRED: "只读授权已过期",
  };
  let requestId;
  let timer;

  async function update(action = "status") {
    preview.disabled = confirm.disabled = true;
    clearTimeout(timer);
    try {
      const data = await chrome.runtime.sendMessage({ type: "FIXTURE_OWNER_PAIR", action, requestId });
      if (data?.error || !labels[data?.status]) throw new Error(data?.error || "PAIR_UNAVAILABLE");
      requestId = data.requestId;
      status.dataset.state = data.status;
      status.textContent = labels[data.status];
      range.textContent = data.scope
        ? data.scope.displayId + " · " + data.scope.fieldId + " · " + data.scope.onesOrigin : "";
      expires.dateTime = data.expiresAt ? new Date(data.expiresAt * 1000).toISOString() : "";
      expires.textContent = expires.dateTime ? "到期时间 " + expires.dateTime : "";
      preview.disabled = !["ENABLED_UNPAIRED", "EXPIRED"].includes(data.status);
      confirm.disabled = data.status !== "AWAITING_CONFIRMATION";
      if (data.expiresAt && data.status !== "EXPIRED") {
        timer = setTimeout(() => update(), Math.max(0, data.expiresAt * 1000 - Date.now()) + 50);
      }
    } catch (error) {
      status.dataset.state = "ERROR";
      status.textContent = "配对状态待核 · " + error.message;
      expires.textContent = range.textContent = "";
    }
  }
  preview.addEventListener("click", (event) => { if (event.isTrusted) update("preview"); });
  confirm.addEventListener("click", (event) => { if (event.isTrusted) update("confirm"); });
  chrome.permissions.onRemoved.addListener(() => update());
  update();
})();
