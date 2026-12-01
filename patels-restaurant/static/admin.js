// Patel's Restaurant admin dashboard: sales, live tables, closed bills, takeout, reservations, menu
(() => {
  "use strict";
  const { $, esc, money, to12h, timeOf, minsSince, api, toast } = HT;
  const ORDER_STATUSES = ["Received", "Preparing", "Ready", "Completed", "Cancelled"];
  let tab = "tables";

  const kpi = (l, v) => `<div class="kpi"><b>${esc(v)}</b><span>${l}</span></div>`;

  async function refresh() {
    try {
      const [s, t] = await Promise.all([api("/api/admin/stats", { staff: true }), api("/api/staff/tables", { staff: true })]);
      $("kpis").innerHTML = kpi("Revenue today (incl. tax)", money(s.total_revenue)) + kpi("Dine-in bills paid", `${s.dinein.bills} · ${money(s.dinein.revenue)}`)
        + kpi("Takeout & delivery", `${s.takeout.orders} · ${money(s.takeout.revenue)}`) + kpi("HST collected", money(s.total_tax));
      $("kpis2").innerHTML = kpi("Tables occupied now", `${t.summary.open_tables} / ${t.summary.open_tables + t.summary.free_tables}`)
        + kpi("Open bills after tax", money(t.summary.open_total)) + kpi("Gratuity collected", money(s.dinein.gratuity))
        + kpi("Top dish today", s.top_items[0] ? `${s.top_items[0].name.replace("Unlimited Gujarati Thali - ", "Thali ")} ×${s.top_items[0].qty}` : "—");
      document.querySelectorAll("[data-tab]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.tab === tab));
      if (!$("view").contains(document.activeElement)) await renderTab(t, s);
      $("updated").textContent = "Updated " + new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
    } catch (e) {
      if (e.status === 401 || e.status === 403) location.reload(); else toast(e.message, true);
    }
  }

  async function renderTab(t, s) {
    const v = $("view");
    if (tab === "tables") {
      const occ = t.tables.filter((x) => x.session);
      v.innerHTML = occ.length ? `<table class="stack"><thead><tr><th>Table</th><th>Server</th><th>Guests</th><th>Seated</th><th>Ordered</th><th>Subtotal</th><th>Gratuity</th><th>HST</th><th>Total after tax</th></tr></thead><tbody>
        ${occ.map((x) => { const se = x.session; return `<tr><td><b>T${x.number}</b></td><td>${esc(se.server_name) || "—"}</td><td class="n">${se.guests}${se.diet !== "Regular" ? `<br><span class="note">${esc(se.diet)}</span>` : ""}</td>
          <td style="white-space:nowrap">${timeOf(se.opened_at)}<br><span class="note">${minsSince(se.opened_at)} min</span></td>
          <td>${se.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join("<br>")}</td><td class="n">${money(se.bill.subtotal)}</td>
          <td class="n">${se.bill.gratuity ? money(se.bill.gratuity) : "—"}</td><td class="n">${money(se.bill.tax)}</td><td class="n"><b>${money(se.bill.total)}</b></td></tr>`; }).join("")}
        </tbody><tfoot><tr><td>All</td><td></td><td class="n">${t.summary.guests_seated}</td><td></td><td></td><td class="n">${money(t.summary.open_subtotal)}</td><td></td><td class="n">${money(t.summary.open_tax)}</td><td class="n">${money(t.summary.open_total)}</td></tr></tfoot></table>`
        : `<p class="empty">No tables occupied right now. Servers seat tables from the <a href="/server">server view</a>.</p>`;
    } else if (tab === "bills") {
      const { bills } = await api("/api/staff/bills", { staff: true });
      const pay = s.payments.map((p) => `${esc(p.method)}: ${p.bills} (${money(p.total)})`).join(" · ");
      v.innerHTML = bills.length ? `<p class="note">${pay}</p><table class="stack"><thead><tr><th>Table</th><th>Closed</th><th>Guests</th><th>Items</th><th>Subtotal</th><th>Gratuity</th><th>HST</th><th>Total</th><th>Paid by</th></tr></thead><tbody>
        ${bills.map((b) => `<tr><td>T${b.table_number}<br><span class="note">${esc(b.server_name)}</span></td><td style="white-space:nowrap">${timeOf(b.closed_at)}</td><td class="n">${b.guests}</td>
          <td>${b.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join("<br>")}</td><td class="n">${money(b.bill.subtotal)}</td><td class="n">${b.bill.gratuity ? money(b.bill.gratuity) : "—"}</td>
          <td class="n">${money(b.bill.tax)}</td><td class="n"><b>${money(b.bill.total)}</b></td><td>${esc(b.payment_method)}</td></tr>`).join("")}
        </tbody><tfoot><tr><td>Total</td><td></td><td class="n">${s.dinein.guests_served}</td><td></td><td></td><td class="n">${money(s.dinein.gratuity)}</td><td class="n">${money(s.dinein.tax)}</td><td class="n">${money(s.dinein.revenue)}</td><td></td></tr></tfoot></table>`
        : `<p class="empty">No dine-in bills closed today yet.</p>`;
    } else if (tab === "orders") {
      const { orders } = await api("/api/staff/orders", { staff: true });
      v.innerHTML = orders.length ? `<table class="stack"><thead><tr><th>Order</th><th>Customer</th><th>Items</th><th>Type</th><th>HST</th><th>Total</th><th>Status</th></tr></thead><tbody>
        ${orders.map((o) => `<tr><td>#${esc(o.code)}<br><span class="note">${new Date(o.created_at).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span></td>
          <td>${esc(o.customer_name)}<br><span class="note">${esc(o.phone)}</span></td><td>${o.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join("<br>")}${o.diet !== "Regular" ? `<br><b>${esc(o.diet)}</b>` : ""}</td>
          <td>${o.mode === "delivery" ? "Delivery<br><span class='note'>" + esc(o.address) + "</span>" : "Pickup"}</td><td class="n">${money(o.tax)}</td><td class="n">${money(o.total)}</td>
          <td><select data-order="${esc(o.code)}" aria-label="Status for order ${esc(o.code)}">${ORDER_STATUSES.map((x) => `<option ${x === o.status ? "selected" : ""}>${x}</option>`).join("")}</select></td></tr>`).join("")}
        </tbody></table>` : `<p class="empty">No takeout or delivery orders yet.</p>`;
    } else if (tab === "res") {
      const { reservations } = await api("/api/staff/reservations", { staff: true });
      v.innerHTML = reservations.length ? `<table class="stack"><thead><tr><th>Date</th><th>Time</th><th>Guest</th><th>Party</th><th>Preparation</th><th>Notes</th><th></th></tr></thead><tbody>
        ${reservations.map((r) => `<tr><td style="white-space:nowrap">${esc(r.res_date)}</td><td style="white-space:nowrap">${to12h(r.res_time)}</td><td>${esc(r.customer_name)}<br><span class="note">${esc(r.code)} · ${esc(r.phone)}</span></td>
          <td class="n">${r.party_size}</td><td>${esc(r.diet)}</td><td>${esc(r.notes)}</td><td><button class="ghost" data-cancel="${esc(r.code)}">Cancel</button></td></tr>`).join("")}
        </tbody></table>` : `<p class="empty">No upcoming reservations.</p>`;
    } else {
      const { items } = await api("/api/admin/menu", { staff: true });
      v.innerHTML = `<table class="stack"><thead><tr><th>Item</th><th>Category</th><th>Sold for</th><th>Price</th><th>Status</th></tr></thead><tbody>
        ${items.map((m) => `<tr><td>${esc(m.name)}</td><td>${esc(m.category)}</td><td>${{ dinein: "Dine-in", takeout: "Takeout", both: "Both" }[m.channel]}</td>
          <td><input type="number" min="0" step="0.01" value="${m.price}" data-price="${m.id}" aria-label="Price for ${esc(m.name)}"></td>
          <td><select data-avail="${m.id}" aria-label="Availability for ${esc(m.name)}"><option value="1" ${m.available ? "selected" : ""}>Available</option><option value="0" ${m.available ? "" : "selected"}>Sold out</option></select></td></tr>`).join("")}
        </tbody></table>`;
    }
  }

  async function act(fn, msg) {
    try { await fn(); toast(msg); } catch (e) { toast(e.message, true); }
    document.activeElement?.blur();
    refresh();
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.tab) { tab = b.dataset.tab; $("view").innerHTML = `<p class="empty">Loading…</p>`; refresh(); }
    else if (b.dataset.cancel) {
      if (b.dataset.sure) act(() => api("/api/admin/reservations/" + b.dataset.cancel, { method: "DELETE", staff: true }), "Reservation cancelled");
      else { b.dataset.sure = "1"; b.textContent = "Confirm cancel"; }
    }
  });
  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.dataset.order) act(() => api("/api/staff/orders/" + t.dataset.order, { method: "PATCH", staff: true, body: { status: t.value } }), "Order updated");
    else if (t.dataset.price) act(() => api("/api/admin/menu/" + t.dataset.price, { method: "PATCH", staff: true, body: { price: Number(t.value) } }), "Price updated");
    else if (t.dataset.avail) act(() => api("/api/admin/menu/" + t.dataset.avail, { method: "PATCH", staff: true, body: { available: t.value === "1" } }), "Menu updated");
  });

  HT.staffLogin("admin", () => { refresh(); setInterval(refresh, 8000); });
})();
