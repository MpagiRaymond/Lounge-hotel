/**
 * Polls unread staff DMs / guest notifications and shows WhatsApp-style toasts
 * when counts increase while the user is logged in.
 */
const POLL_MS = 35000;

function showLhToast(title, text) {
  let host = document.getElementById("lh-wa-toast-host");
  if (!host) {
    host = document.createElement("div");
    host.id = "lh-wa-toast-host";
    host.className =
      "pointer-events-none fixed bottom-4 left-4 z-[100] flex max-w-sm flex-col gap-2";
    document.body.appendChild(host);
  }
  const el = document.createElement("div");
  el.className =
    "pointer-events-auto flex gap-3 rounded-2xl border border-emerald-600/40 bg-gradient-to-br from-emerald-950 via-slate-900 to-slate-950 p-4 text-sm text-white shadow-2xl shadow-black/50 ring-1 ring-emerald-500/30";
  el.setAttribute("role", "status");
  el.innerHTML = `
    <div class="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-emerald-500 text-lg font-bold text-slate-950">!</div>
    <div class="min-w-0 flex-1">
      <p class="font-semibold text-emerald-100">${escapeHtml(title)}</p>
      <p class="mt-1 leading-snug text-slate-200">${escapeHtml(text)}</p>
    </div>
    <button type="button" class="shrink-0 rounded-lg px-2 py-1 text-xs text-slate-400 hover:bg-white/10 hover:text-white" aria-label="Dismiss">✕</button>
  `;
  const btn = el.querySelector("button");
  const remove = () => {
    el.classList.add("opacity-0", "translate-y-2", "transition");
    setTimeout(() => el.remove(), 200);
  };
  btn.addEventListener("click", remove);
  host.appendChild(el);
  setTimeout(remove, 12000);
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function pollOnce(role, prevStaff, prevGuest, prevManagerLowStock) {
  const url = window.LH_NOTIFY_PULSE_URL;
  if (!url) return { prevStaff, prevGuest, prevManagerLowStock };
  let res;
  try {
    res = await fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" } });
  } catch {
    return { prevStaff, prevGuest, prevManagerLowStock };
  }
  if (!res.ok) return { prevStaff, prevGuest, prevManagerLowStock };
  const data = await res.json();
  if (!data.ok) return { prevStaff, prevGuest, prevManagerLowStock };

  let nextStaff = prevStaff;
  let nextGuest = prevGuest;
  let nextManagerLowStock = prevManagerLowStock;

  if (data.staff_dm_unread != null) {
    const n = data.staff_dm_unread;
    if (prevStaff !== null && n > prevStaff) {
      const delta = n - prevStaff;
      showLhToast(
        "LOUNGE HOTEL — Staff messages",
        `You have ${n} unread message(s) waiting (${delta} new). Open Staff messages from the menu or tabs.`
      );
    }
    nextStaff = n;
  }

  if (data.guest_notifications_unread != null) {
    const n = data.guest_notifications_unread;
    if (prevGuest !== null && n > prevGuest) {
      const delta = n - prevGuest;
      showLhToast(
        "LOUNGE HOTEL — Notifications",
        `You have ${n} unread notification(s) (${delta} new). Open Notifications in the sidebar.`
      );
    }
    nextGuest = n;
  }

  if (data.manager_low_stock_count != null) {
    const n = data.manager_low_stock_count;
    if (prevManagerLowStock !== null && n > prevManagerLowStock) {
      const delta = n - prevManagerLowStock;
      showLhToast(
        "LOUNGE HOTEL — Inventory",
        `${n} consumable line(s) at or below threshold (${delta} more than last check). Open Inventory in the manager tabs to review.`
      );
    }
    nextManagerLowStock = n;
  }

  return { prevStaff: nextStaff, prevGuest: nextGuest, prevManagerLowStock: nextManagerLowStock };
}

function main() {
  const role = window.LH_USER_ROLE || "";
  if (!window.LH_NOTIFY_PULSE_URL) return;

  let prevStaff = null;
  let prevGuest = null;
  let prevManagerLowStock = null;

  const tick = async () => {
    const out = await pollOnce(role, prevStaff, prevGuest, prevManagerLowStock);
    prevStaff = out.prevStaff;
    prevGuest = out.prevGuest;
    prevManagerLowStock = out.prevManagerLowStock;
  };

  tick();
  setInterval(tick, POLL_MS);
}

main();
