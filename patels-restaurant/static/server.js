// Patel's Restaurant server (waiter) dashboard: floor plan, per-table orders and bills after tax
(() => {
  "use strict";
  const { $, esc, money, to12h, timeOf, minsSince, store, api, toast, billHtml, staffLogin } = HT;
  const ITEM_STATUSES = ["Ordered", "Preparing", "Served"];
  const ORDER_STATUSES = ["Received", "Preparing", "Ready", "Completed", "Cancelled"];
  const PAYMENTS = ["Cash", "Debit", "Credit card"];

  const state = { tables: [], summary: null, menu: [], diets: ["Regular", "Jain", "Swaminarayan"], selected: null, receipt: null };

  // ---------------------------------------------------------------- data
  async function refresh() {
    try {
      const data = await api("/api/staff/tables", { staff: true });
      state.tables = data.tables; state.summary = data.summary;
      renderKpis(); renderFloor(); renderBills();
      if (!$("panel").contains(document.activeElement)) renderPanel();
      $("updated").textContent = "Updated " + new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });
    } catch (e) {
      if (e.status === 401) location.reload(); else toast(e.message, true);
    }
  }
  async function refreshSide() {
    try {
      const [{ orders }, { reservations }] = await Promise.all([
        api("/api/staff/orders", { staff: true }), api("/api/staff/reservations", { staff: true })]);
      renderOrders(orders); renderRes(reservations);
    } catch (e) { toast(e.message, true); }
  }

  // ---------------------------------------------------------------- render: KPIs, floor, bills table
  function renderKpis() {
    const s = state.summary;
    $("kpis").innerHTML = [["Tables occupied", `${s.open_tables} / ${s.open_tables + s.free_tables}`], ["Guests seated", s.guests_seated],
      ["Open bills before tax", money(s.open_subtotal)], ["Open bills after tax", money(s.open_total)]]
      .map(([l, v]) => `<div class="kpi"><b>${esc(v)}</b><span>${l}</span></div>`).join("");
  }

  function renderFloor() {
    $("floorGrid").innerHTML = state.tables.map((t) => {
      const s = t.session;
      const cls = ["tbl", s ? "busy" : "", s && s.gratuity_applies ? "big" : "", state.selected === t.number ? "sel" : ""].join(" ");
      return `<button class="${cls}" data-table="${t.number}" aria-label="Table ${t.number}${s ? ", occupied, total " + money(s.bill.total) : ", free"}">
        <span class="pill">${s ? "Occupied" : "Free"}</span>
        <span class="no">T${t.number}</span>
        <span class="meta">${s ? `${s.guests} guests · ${minsSince(s.opened_at)} min` : `${t.seats} seats`}</span>
        ${s ? `<span class="meta">${s.items.reduce((n, i) => n + i.quantity, 0)} items${s.server_name ? " · " + esc(s.server_name) : ""}</span><span class="amt">${money(s.bill.total)}</span>` : ""}
      </button>`;
    }).join("");
  }

  function renderBills() {
    const occ = state.tables.filter((t) => t.session);
    if (!occ.length) { $("billTable").innerHTML = `<p class="empty">No tables are occupied right now.</p>`; return; }
    const sum = (k) => money(occ.reduce((s, t) => s + t.session.bill[k], 0));
    $("billTable").innerHTML = `<table class="stack"><thead><tr><th>Table</th><th>Server</th><th>Guests</th><th>Ordered</th><th>Subtotal</th><th>Gratuity</th><th>HST</th><th>Total after tax</th></tr></thead><tbody>
      ${occ.map((t) => { const s = t.session; return `<tr><td><b>T${t.number}</b><br><span class="note">since ${timeOf(s.opened_at)}</span></td>
        <td>${esc(s.server_name) || "—"}</td><td class="n">${s.adults} + ${s.kids} kids${s.diet !== "Regular" ? `<br><span class="note">${esc(s.diet)}</span>` : ""}</td>
        <td>${s.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join("<br>") || "—"}</td>
        <td class="n">${money(s.bill.subtotal)}</td><td class="n">${s.bill.gratuity ? money(s.bill.gratuity) : "—"}</td>
        <td class="n">${money(s.bill.tax)}</td><td class="n"><b>${money(s.bill.total)}</b></td></tr>`; }).join("")}
      </tbody><tfoot><tr><td>All tables</td><td></td><td class="n">${state.summary.guests_seated}</td><td></td><td class="n">${sum("subtotal")}</td><td class="n">${sum("gratuity")}</td><td class="n">${sum("tax")}</td><td class="n">${sum("total")}</td></tr></tfoot></table>`;
  }

  // ---------------------------------------------------------------- render: table panel
  function renderPanel() {
    const p = $("panel");
    if (state.receipt) {
      const r = state.receipt;
      p.innerHTML = `<h3>Table ${r.table_number} · paid</h3><p class="note">${esc(r.payment_method)} · closed ${timeOf(r.closed_at)}</p>
        <div class="ticket">${r.items.map((i) => `<div class="sum"><span>${i.quantity}× ${esc(i.name)}</span><span>${money(i.line_total)}</span></div>`).join("")}<hr style="border:0;border-top:1px dashed var(--line)">${billHtml(r.bill, r.guests)}</div>
        <button class="btn" style="width:100%;margin-top:12px" id="doneReceipt">Done</button>`;
      return;
    }
    const t = state.tables.find((x) => x.number === state.selected);
    if (!t) { p.innerHTML = `<p class="note">Select a table on the floor to seat guests, add items or close the bill.</p>`; return; }
    if (!t.session) {
      p.innerHTML = `<h3>Seat table ${t.number}</h3><p class="note">${t.seats} seats. One unlimited thali per guest is added at today's price.</p>
        <form id="seatF" novalidate>
          <div class="two"><div class="f"><label for="sAdults">Adults</label><input id="sAdults" type="number" min="0" max="20" value="2" inputmode="numeric"></div>
          <div class="f"><label for="sKids">Kids 5–10</label><input id="sKids" type="number" min="0" max="20" value="0" inputmode="numeric"></div></div>
          <div class="f"><label for="sDiet">Preparation</label><select id="sDiet">${state.diets.map((d) => `<option>${d}</option>`).join("")}</select></div>
          <div class="f"><label for="sServer">Your name</label><input id="sServer" value="${esc(store.get("ht_server_name", ""))}" placeholder="e.g. Ravi"></div>
          <label style="display:flex;gap:8px;align-items:center;margin-top:10px;font-weight:400"><input type="checkbox" id="sThali" checked style="width:20px;min-height:20px"> Add unlimited thalis automatically</label>
          <div class="err" id="sErr" role="alert"></div>
          <button class="btn" style="width:100%">Seat guests</button></form>`;
      return;
    }
    const s = t.session;
    p.innerHTML = `<h3>Table ${t.number}</h3>
      <p class="note">${s.adults} adults, ${s.kids} kids · ${esc(s.diet)} · seated ${timeOf(s.opened_at)} (${minsSince(s.opened_at)} min)${s.server_name ? " · " + esc(s.server_name) : ""}</p>
      <div class="items">${s.items.length ? s.items.map((i) => `<div class="it">
          <span>${i.quantity}× ${esc(i.name)} ${i.source === "guest" ? '<span class="src">Guest order</span>' : ""}${i.note ? `<br><span class="note">${esc(i.note)}</span>` : ""}</span><span class="price">${money(i.line_total)}</span>
          <span class="ctl"><select data-istatus="${i.id}" aria-label="Status of ${esc(i.name)}">${ITEM_STATUSES.map((st) => `<option ${st === i.status ? "selected" : ""}>${st}</option>`).join("")}</select>
          <span class="qty"><button data-iq="${i.id}" data-q="${i.quantity - 1}" aria-label="One less ${esc(i.name)}">−</button><button data-iq="${i.id}" data-q="${i.quantity + 1}" aria-label="One more ${esc(i.name)}">+</button></span>
          <button class="ghost" data-iq="${i.id}" data-q="0" style="min-height:36px;padding:0 10px">Void</button></span></div>`).join("") : `<p class="empty">No items yet.</p>`}</div>
      <form class="addrow" id="addF"><select id="aItem" aria-label="Menu item">${menuOptions()}</select><input id="aQty" type="number" min="1" max="50" value="1" aria-label="Quantity"><button class="btn">Add</button></form>
      <div style="margin-top:12px">${billHtml(s.bill, s.guests)}</div>
      ${s.gratuity_applies ? `<p class="note">Party of ${s.guests}: 18% gratuity applies.</p>` : ""}
      <div class="addrow" style="grid-template-columns:minmax(0,1fr) auto"><select id="payM" aria-label="Payment method">${PAYMENTS.map((m) => `<option>${m}</option>`).join("")}</select><button class="btn" id="closeBill">Close &amp; mark paid</button></div>
      <button class="ghost" id="voidTable" style="margin-top:10px;width:100%">Free table without billing</button>`;
  }

  function menuOptions() {
    const cats = [...new Set(state.menu.map((m) => m.category))];
    return cats.map((c) => `<optgroup label="${esc(c)}">${state.menu.filter((m) => m.category === c)
      .map((m) => `<option value="${m.id}">${esc(m.name)} · ${money(m.price)}</option>`).join("")}</optgroup>`).join("");
  }

  // ---------------------------------------------------------------- render: takeout + reservations
  function renderOrders(orders) {
    const active = orders.filter((o) => !["Completed", "Cancelled"].includes(o.status));
    $("orderTable").innerHTML = active.length ? `<table class="stack"><thead><tr><th>Order</th><th>Customer</th><th>Items</th><th>Type</th><th>Total</th><th>Status</th></tr></thead><tbody>
      ${active.map((o) => `<tr><td>#${esc(o.code)}<br><span class="note">${timeOf(o.created_at)}</span></td><td>${esc(o.customer_name)}<br><span class="note">${esc(o.phone)}</span></td>
        <td>${o.items.map((i) => `${i.quantity}× ${esc(i.name)}`).join("<br>")}${o.diet !== "Regular" ? `<br><b>${esc(o.diet)}</b>` : ""}</td>
        <td>${o.mode === "delivery" ? "Delivery<br><span class='note'>" + esc(o.address) + "</span>" : "Pickup"}</td><td class="n">${money(o.total)}</td>
        <td><select data-order="${esc(o.code)}" aria-label="Status for order ${esc(o.code)}">${ORDER_STATUSES.map((s) => `<option ${s === o.status ? "selected" : ""}>${s}</option>`).join("")}</select></td></tr>`).join("")}
      </tbody></table>` : `<p class="empty">No open takeout or delivery orders.</p>`;
  }
  function renderRes(list) {
    $("resTable").innerHTML = list.length ? `<table class="stack"><thead><tr><th>Date</th><th>Time</th><th>Guest</th><th>Party</th><th>Preparation</th><th>Notes</th></tr></thead><tbody>
      ${list.slice(0, 30).map((r) => `<tr><td style="white-space:nowrap">${esc(r.res_date)}</td><td style="white-space:nowrap">${to12h(r.res_time)}</td>
        <td>${esc(r.customer_name)}<br><span class="note">${esc(r.code)} · ${esc(r.phone)}</span></td><td class="n">${r.party_size}</td><td>${esc(r.diet)}</td><td>${esc(r.notes)}</td></tr>`).join("")}
      </tbody></table>` : `<p class="empty">No upcoming reservations.</p>`;
  }

  // ---------------------------------------------------------------- actions
  const tableUrl = () => `/api/staff/tables/${state.selected}`;
  async function act(fn, okMsg) {
    try { await fn(); if (okMsg) toast(okMsg); } catch (e) { toast(e.message, true); }
    if ($("panel").contains(document.activeElement)) document.activeElement.blur();
    await refresh();
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.table) { state.selected = Number(b.dataset.table); state.receipt = null; renderFloor(); renderPanel(); if (innerWidth < 1000) $("panel").scrollIntoView(); }
    else if (b.dataset.iq) act(() => api("/api/staff/table-items/" + b.dataset.iq, { method: "PATCH", staff: true, body: { quantity: Number(b.dataset.q) } }), b.dataset.q === "0" ? "Item voided" : null);
    else if (b.id === "closeBill") {
      const method = $("payM").value;
      act(async () => { state.receipt = await api(tableUrl() + "/close", { method: "POST", staff: true, body: { payment_method: method } }); }, `Table ${state.selected} closed`);
    } else if (b.id === "voidTable") {
      if (b.dataset.sure) act(() => api(tableUrl(), { method: "DELETE", staff: true }), `Table ${state.selected} freed`);
      else { b.dataset.sure = "1"; b.textContent = "Tap again to discard this bill"; }
    } else if (b.id === "doneReceipt") { state.receipt = null; renderPanel(); }
  });

  document.addEventListener("change", (e) => {
    const t = e.target;
    if (t.dataset.istatus) act(() => api("/api/staff/table-items/" + t.dataset.istatus, { method: "PATCH", staff: true, body: { status: t.value } }));
    else if (t.dataset.order) act(async () => { await api("/api/staff/orders/" + t.dataset.order, { method: "PATCH", staff: true, body: { status: t.value } }); refreshSide(); }, "Order updated");
  });

  document.addEventListener("submit", (e) => {
    if (e.target.id === "seatF") {
      e.preventDefault();
      const adults = Number($("sAdults").value), kids = Number($("sKids").value);
      if (!Number.isInteger(adults) || !Number.isInteger(kids) || adults < 0 || kids < 0 || adults + kids < 1) { $("sErr").textContent = "Enter at least one guest."; return; }
      store.set("ht_server_name", $("sServer").value.trim());
      const body = { adults, kids, diet: $("sDiet").value, server_name: $("sServer").value.trim(), add_thalis: $("sThali").checked };
      document.activeElement?.blur();
      act(() => api(tableUrl() + "/seat", { method: "POST", staff: true, body }), `Table ${state.selected} seated`);
    } else if (e.target.id === "addF") {
      e.preventDefault();
      const body = { items: [{ id: Number($("aItem").value), quantity: Number($("aQty").value) || 1 }] };
      document.activeElement?.blur();
      act(() => api(tableUrl() + "/items", { method: "POST", staff: true, body }), "Added to bill");
    }
  });

  // ---------------------------------------------------------------- start
  staffLogin("server", async () => {
    try {
      const [{ items }, info] = await Promise.all([api("/api/menu?channel=all"), api("/api/info")]);
      state.menu = items; state.diets = info.diets;
    } catch (e) { toast(e.message, true); }
    await refresh(); refreshSide();
    setInterval(refresh, 5000);
    setInterval(refreshSide, 15000);
  });
})();
