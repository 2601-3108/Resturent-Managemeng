// Patel's Restaurant customer site: menu, cart (pickup / delivery / at my table), tracking, booking
(() => {
  "use strict";
  const { $, esc, money, to12h, isoDate, store, api, toast, billHtml } = HT;

  const state = {
    info: null, menu: [], fullMenu: [], categories: [], cat: "All",
    cart: store.get("ht_cart", {}), mode: store.get("ht_mode", "pickup"),
    trackCode: store.get("ht_track", null), myTable: store.get("ht_table", null),
  };

  const plateSvg = (col) => `<svg viewBox="0 0 230 110" aria-hidden="true"><rect width="230" height="110" fill="${esc(col)}" opacity=".16"/><ellipse cx="115" cy="66" rx="78" ry="30" fill="#5a1426" opacity=".18"/><ellipse cx="115" cy="58" rx="78" ry="30" fill="#d4d6d7"/><ellipse cx="115" cy="56" rx="66" ry="24" fill="#eceeee"/><ellipse cx="96" cy="54" rx="26" ry="10" fill="${esc(col)}"/><ellipse cx="140" cy="58" rx="20" ry="8" fill="#ecc27f"/></svg>`;

  // ---------------------------------------------------------------- info
  async function loadInfo() {
    try {
      state.info = await api("/api/info");
      const t = state.info.thali_today;
      $("today").innerHTML = `Today's unlimited thali <b>${money(t.adult)}</b> adults · ${money(t.kid)} kids 5–10`;
      $("cDiet").innerHTML = $("bDiet").innerHTML = state.info.diets.map((d) => `<option>${esc(d)}</option>`).join("");
      $("cTable").innerHTML = state.info.tables.map((n) => `<option value="${n}">Table ${n}</option>`).join("");
      if (state.myTable) $("cTable").value = state.myTable;
      const all = (await api("/api/menu?channel=dinein")).items.filter((i) => i.category === "Unlimited Thali");
      $("thaliPrices").innerHTML = all.map((i) => `<div class="kpi"><b>${money(i.price)}</b><span>${esc(i.name.replace("Unlimited Gujarati Thali - ", ""))}</span></div>`).join("");
    } catch (e) { toast("Could not reach the server: " + e.message, true); }
  }

  // ---------------------------------------------------------------- menu
  let menuReq = 0;
  async function loadMenu() {
    const id = ++menuReq;
    const p = new URLSearchParams({ channel: "takeout", category: state.cat, q: $("q").value.trim() });
    try {
      const data = await api("/api/menu?" + p);
      if (id !== menuReq) return;
      state.menu = data.items;
      if (!state.categories.length) { state.categories = ["All", ...data.categories]; renderCats(); }
      renderMenu();
    } catch (e) {
      $("dishes").innerHTML = `<p class="empty">Could not load the menu: ${esc(e.message)}</p>`;
    }
  }
  async function loadFullMenu() {
    try { state.fullMenu = (await api("/api/menu?channel=takeout")).items; } catch { state.fullMenu = []; }
    for (const id of Object.keys(state.cart)) if (!state.fullMenu.some((m) => m.id == id)) delete state.cart[id];
    renderCart();
  }
  function renderCats() {
    $("cats").innerHTML = state.categories.map((c) => `<button class="chip" data-cat="${esc(c)}" aria-pressed="${c === state.cat}">${esc(c)}</button>`).join("");
  }
  function renderMenu() {
    $("dishes").innerHTML = state.menu.length ? state.menu.map((m) => `
      <article class="dish">${plateSvg(m.color)}
        <div class="row"><h3>${esc(m.name)}</h3><span class="price">${money(m.price)}</span></div>
        <p>${esc(m.description)}</p>
        <div class="tags"><span class="tag veg">Pure veg</span><span class="tag">${esc(m.category)}</span></div>
        <button class="btn" data-add="${m.id}">${state.cart[m.id] ? `In cart (${state.cart[m.id]}) · add one` : "Add to order"}</button>
      </article>`).join("") : `<p class="empty">Nothing matches. Try another search or category.</p>`;
  }

  // ---------------------------------------------------------------- cart
  const cartItems = () => Object.entries(state.cart).map(([id, quantity]) => ({ id: Number(id), quantity }));

  function setMode(mode) {
    state.mode = mode; store.set("ht_mode", mode);
    document.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.mode === mode));
    $("addrF").hidden = mode !== "delivery";
    $("tableF").hidden = $("noteF").hidden = mode !== "table";
    $("custF").hidden = mode === "table";
    $("placeBtn").textContent = mode === "table" ? "Send to kitchen (adds to table bill)" : "Place order";
    renderCart();
  }

  let quoteReq = 0;
  async function renderCart() {
    store.set("ht_cart", state.cart);
    const items = cartItems();
    $("navCount").textContent = items.reduce((s, i) => s + i.quantity, 0);
    $("checkout").hidden = !items.length;
    $("lines").innerHTML = items.length ? items.map(({ id, quantity }) => {
      const m = state.fullMenu.find((x) => x.id === id) || { name: "Item " + id, price: 0 };
      return `<div class="line"><span>${esc(m.name)}</span>
        <span class="qty"><button data-dec="${id}" aria-label="Remove one ${esc(m.name)}">−</button><b>${quantity}</b><button data-inc="${id}" aria-label="Add one ${esc(m.name)}">+</button></span>
        <span class="price">${money(m.price * quantity)}</span></div>`;
    }).join("") : `<p class="empty">Your cart is empty.</p>`;
    if (!items.length) { $("totals").innerHTML = ""; return; }
    if (state.mode === "table") {
      const sub = items.reduce((s, i) => s + (state.fullMenu.find((m) => m.id === i.id)?.price || 0) * i.quantity, 0);
      $("totals").innerHTML = `<div class="sum t"><span>Adds to your table</span><span>${money(sub)}</span></div><p class="note">Tax (and gratuity for 6+) is calculated on your table's bill.</p>`;
      return;
    }
    const id = ++quoteReq;
    try {
      const q = await api("/api/orders/quote", { method: "POST", body: { items, mode: state.mode } });
      if (id !== quoteReq) return;
      $("totals").innerHTML = `<div class="sum"><span>Subtotal</span><span>${money(q.subtotal)}</span></div>
        ${q.delivery_fee ? `<div class="sum"><span>Delivery</span><span>${money(q.delivery_fee)}</span></div>` : ""}
        <div class="sum"><span>HST 13%</span><span>${money(q.tax)}</span></div>
        <div class="sum t"><span>Total</span><span>${money(q.total)}</span></div>`;
    } catch (e) { $("totals").innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  }

  function changeQty(id, d) {
    state.cart[id] = (state.cart[id] || 0) + d;
    if (state.cart[id] <= 0) delete state.cart[id];
    renderCart(); renderMenu();
  }

  async function placeOrder(e) {
    e.preventDefault();
    const items = cartItems();
    $("placeBtn").disabled = true;
    try {
      if (state.mode === "table") {
        const n = Number($("cTable").value);
        const view = await api(`/api/tables/${n}/items`, { method: "POST", body: { items, note: $("cNote").value.trim() } });
        state.myTable = n; store.set("ht_table", n);
        state.cart = {}; $("cNote").value = "";
        toast(`Sent to the kitchen for table ${n}`);
        startTablePoll(view);
      } else {
        const payload = { name: $("cName").value.trim(), phone: $("cPhone").value.trim(), mode: state.mode,
          address: $("cAddr").value.trim(), diet: $("cDiet").value, items };
        const err = !payload.name ? "Please enter your name."
          : payload.phone.replace(/\D/g, "").length < 10 ? "Please enter a 10-digit phone number."
          : state.mode === "delivery" && !payload.address ? "Please enter a delivery address." : "";
        $("cErr").textContent = err;
        if (err) return;
        const order = await api("/api/orders", { method: "POST", body: payload });
        state.cart = {};
        toast(`Order #${order.code} placed`);
        startOrderPoll(order.code, order);
      }
      $("cErr").textContent = "";
      renderCart(); renderMenu();
    } catch (ex) {
      $("cErr").textContent = ex.message;
    } finally { $("placeBtn").disabled = false; }
  }

  // ---------------------------------------------------------------- live tracking (takeout order or my table)
  let poll;
  const STAGES = ["Received", "Preparing", "Ready", "Completed"];
  function startOrderPoll(code, first) {
    state.trackCode = code; store.set("ht_track", code); store.set("ht_table", null); state.myTable = null;
    clearInterval(poll);
    const tick = async () => {
      try { renderOrder(await api("/api/orders/" + encodeURIComponent(code))); }
      catch (e) { if (e.status === 404) { $("track").innerHTML = `<p class="err">No order with code ${esc(code)}.</p>`; clearInterval(poll); } }
    };
    first ? renderOrder(first) : tick();
    poll = setInterval(tick, 5000);
  }
  function renderOrder(o) {
    const i = STAGES.indexOf(o.status);
    if (["Completed", "Cancelled"].includes(o.status)) clearInterval(poll);
    $("track").innerHTML = `<div class="ticket"><b>Order #${esc(o.code)}</b> · ${o.mode === "delivery" ? "Delivery" : "Pickup"}${o.diet !== "Regular" ? " · " + esc(o.diet) : ""}<br>
      Status: <b>${esc(o.status)}</b>${o.status === "Cancelled" ? "" : `<div class="steps">${STAGES.map((s, k) => `<i class="${k <= i ? "on" : ""}" title="${s}"></i>`).join("")}</div>`}
      <div class="note" style="margin-top:6px">${o.items.map((it) => `${it.quantity}× ${esc(it.name)}`).join(", ")} · ${money(o.total)}</div></div>`;
  }
  function startTablePoll(first) {
    const n = state.myTable;
    clearInterval(poll);
    const tick = async () => {
      try { renderTable(await api(`/api/tables/${n}/bill`)); }
      catch (e) { $("track").innerHTML = `<div class="ticket">Table ${n}: ${esc(e.message)}</div>`; clearInterval(poll); store.set("ht_table", null); }
    };
    first ? renderTable(first) : tick();
    poll = setInterval(tick, 8000);
  }
  function renderTable(v) {
    $("track").innerHTML = `<div class="ticket"><b>Table ${v.table_number}</b> · ${v.guests} guest${v.guests === 1 ? "" : "s"}
      <div class="note" style="margin:6px 0">${v.items.map((i) => `${i.quantity}× ${esc(i.name)} <span class="st-${esc(i.status)}">(${esc(i.status)})</span>`).join("<br>")}</div>
      ${billHtml(v.bill, v.guests)}<p class="note">Your server will bring the final bill.</p></div>`;
  }

  // ---------------------------------------------------------------- booking
  async function loadSlots() {
    const day = $("bDate").value;
    if (!day) return;
    const size = Number($("bSize").value), prev = $("bTime").value;
    try {
      const { slots } = await api("/api/reservations/availability?date=" + day);
      const now = new Date(), nowHM = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
      const open = slots.filter((s) => s.seats_left >= size && !(day === isoDate(now) && s.time <= nowHM));
      $("bTime").innerHTML = open.length ? open.map((s) => `<option value="${s.time}">${to12h(s.time)}</option>`).join("")
        : `<option value="">No times left this day</option>`;
      if (open.some((s) => s.time === prev)) $("bTime").value = prev;
      else if (open.some((s) => s.time === "19:00")) $("bTime").value = "19:00";
    } catch (e) { $("bErr").textContent = e.message; }
  }
  async function book(e) {
    e.preventDefault();
    const p = { name: $("bName").value.trim(), phone: $("bPhone").value.trim(), date: $("bDate").value, time: $("bTime").value,
      party_size: Number($("bSize").value), diet: $("bDiet").value, notes: $("bNote").value.trim() };
    const err = !p.name ? "Please enter your name." : p.phone.replace(/\D/g, "").length < 10 ? "Please enter a 10-digit phone number."
      : !p.time ? "That day is fully booked. Please pick another date." : "";
    $("bErr").textContent = err;
    if (err) return;
    $("bookBtn").disabled = true;
    try {
      const r = await api("/api/reservations", { method: "POST", body: p });
      $("bOk").innerHTML = `<div class="ticket">Booked: <b>${esc(r.customer_name)}</b>, ${r.party_size} guests, ${esc(r.res_date)} at ${to12h(r.res_time)}${r.diet !== "Regular" ? `, ${esc(r.diet)}` : ""}. Confirmation <b>${esc(r.code)}</b>.${r.gratuity_note ? "<br>An 18% gratuity applies to groups of 6 or more." : ""}</div>`;
      ["bName", "bPhone", "bNote"].forEach((id) => ($(id).value = ""));
      loadSlots();
    } catch (ex) { $("bErr").textContent = ex.message; } finally { $("bookBtn").disabled = false; }
  }

  // ---------------------------------------------------------------- events
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.cat) { state.cat = b.dataset.cat; renderCats(); loadMenu(); }
    else if (b.dataset.add) { changeQty(Number(b.dataset.add), 1); toast((state.fullMenu.find((m) => m.id == b.dataset.add)?.name || "Item") + " added"); }
    else if (b.dataset.inc) changeQty(Number(b.dataset.inc), 1);
    else if (b.dataset.dec) changeQty(Number(b.dataset.dec), -1);
    else if (b.dataset.mode) setMode(b.dataset.mode);
  });
  let st;
  $("q").addEventListener("input", () => { clearTimeout(st); st = setTimeout(loadMenu, 200); });
  $("cartJump").addEventListener("click", () => $("cart").scrollIntoView());
  $("checkout").addEventListener("submit", placeOrder);
  $("lookupF").addEventListener("submit", (e) => { e.preventDefault(); const c = $("lookupCode").value.trim().toUpperCase(); if (c) startOrderPoll(c); });
  $("bookF").addEventListener("submit", book);
  $("bDate").addEventListener("change", loadSlots);
  $("bSize").addEventListener("change", loadSlots);

  // ---------------------------------------------------------------- init
  const today = new Date();
  $("bDate").min = isoDate(today);
  $("bDate").max = isoDate(new Date(today.getTime() + 30 * 864e5));
  $("bDate").value = isoDate(today);
  $("bSize").innerHTML = Array.from({ length: 20 }, (_, i) => `<option${i === 1 ? " selected" : ""}>${i + 1}</option>`).join("");
  loadInfo().then(() => {
    setMode(state.mode);
    if (state.myTable) startTablePoll(); else if (state.trackCode) startOrderPoll(state.trackCode);
  });
  loadMenu(); loadFullMenu(); loadSlots();
})();
