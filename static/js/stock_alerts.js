"use strict";
const endpoint = window.LH_LOW_STOCK_URL ?? "";
function renderBanner(root, payload) {
    const list = document.createElement("ul");
    list.className = "lh-alert-list";
    if (!payload.items.length) {
        const li = document.createElement("li");
        li.textContent = "All consumables are above their low-stock thresholds.";
        list.appendChild(li);
        root.classList.remove("is-alerting");
    }
    else {
        root.classList.add("is-alerting");
        for (const item of payload.items) {
            const li = document.createElement("li");
            const name = String(item.name ?? "");
            const qty = String(item.quantity_on_hand ?? "");
            const threshold = String(item.low_stock_threshold ?? "");
            const unit = String(item.unit_label ?? "").trim() || "units";
            const cat = String(item.category ?? "").trim();
            const catPart = cat ? ` <span class="text-slate-500">(${cat})</span>` : "";
            li.innerHTML = `<strong>${name}</strong>${catPart} — ${qty} ${unit} vs threshold ${threshold}`;
            list.appendChild(li);
        }
    }
    const heading = document.createElement("h3");
    heading.textContent = "Low stock pulse";
    root.replaceChildren(heading, list);
}
async function poll() {
    if (!endpoint) {
        return;
    }
    const root = document.querySelector("#lh-stock-monitor");
    if (!root) {
        return;
    }
    try {
        const response = await fetch(endpoint, {
            headers: { Accept: "application/json" },
            credentials: "same-origin",
        });
        const body = (await response.json());
        if (!body.ok) {
            return;
        }
        renderBanner(root, body);
    }
    catch (error) {
        console.warn("LOUNGE HOTEL stock pulse failed", error);
    }
}
void poll();
setInterval(poll, 30000);
