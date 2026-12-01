// Shared helpers for the customer, server and admin pages
window.HT = (() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const money = (n) => "$" + Number(n || 0).toFixed(2);
  const to12h = (t) => { const [h, m] = t.split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`; };
  const timeOf = (iso) => new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const minsSince = (iso) => Math.max(0, Math.round((Date.now() - new Date(iso)) / 60000));
  const isoDate = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

  const store = {
    get(k, d, s = localStorage) { try { return JSON.parse(s.getItem(k)) ?? d; } catch { return d; } },
    set(k, v, s = localStorage) { try { s.setItem(k, JSON.stringify(v)); } catch { /* storage unavailable */ } },
  };

  let staffKey = store.get("ht_staff", "", sessionStorage);
  const setStaffKey = (k) => { staffKey = k; store.set("ht_staff", k, sessionStorage); };

  async function api(path, { method = "GET", body, staff = false } = {}) {
    const headers = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (staff) headers["X-Staff-Key"] = staffKey;
    const res = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
    if (res.status === 204) return null;
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  let toastTimer;
  function toast(msg, bad = false) {
    const t = $("toast");
    t.textContent = msg;
    t.classList.toggle("bad", bad);
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
  }

  // Bill breakdown used by guest, server and admin views
  const billHtml = (b, guests) => `
    <div class="sum"><span>Subtotal</span><span>${money(b.subtotal)}</span></div>
    ${b.gratuity ? `<div class="sum"><span>Gratuity 18% (party of ${guests})</span><span>${money(b.gratuity)}</span></div>` : ""}
    <div class="sum"><span>HST 13%</span><span>${money(b.tax)}</span></div>
    <div class="sum t"><span>Total after tax</span><span>${money(b.total)}</span></div>`;

  // Staff login: calls onReady(role) once the key works
  function staffLogin(needRole, onReady) {
    const form = $("loginF");
    async function check() {
      try {
        const { role } = await api("/api/staff/whoami", { staff: true });
        if (needRole === "admin" && role !== "admin") throw Object.assign(new Error("This page needs the admin key."), { status: 403 });
        form.hidden = true;
        $("app").hidden = false;
        onReady(role);
      } catch (e) {
        form.hidden = false;
        $("app").hidden = true;
        if (staffKey) { toast(e.status === 401 ? "Key is incorrect" : e.message, true); setStaffKey(""); }
      }
    }
    form.addEventListener("submit", (e) => { e.preventDefault(); setStaffKey($("staffKey").value); check(); });
    $("logout")?.addEventListener("click", () => { setStaffKey(""); location.reload(); });
    if (staffKey) check(); else { form.hidden = false; $("app").hidden = true; }
  }

  return { $, esc, money, to12h, timeOf, minsSince, isoDate, store, api, toast, billHtml, staffLogin };
})();
