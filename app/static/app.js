(() => {
  "use strict";

  const state = {
    deckId: null,
    name: "เด็คใหม่",
    format: "BO1",
    banlistVersion: "2569-12",
    main: [], // [{ card_id, quantity }]
    life: [],
    side: [],
    cardsMeta: {}, // card_id -> full card object
    validation: { is_valid: false, errors: [], warnings: [], stats: {} },
    sortBy: "recommended",
    searchTimer: null,
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);

  function showToast(msg) {
    const toast = $("toast");
    toast.textContent = msg;
    toast.classList.remove("hidden");
    clearTimeout(showToast._timer);
    showToast._timer = setTimeout(() => toast.classList.add("hidden"), 2800);
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  }

  function zoneSum(entries) {
    return entries.reduce((sum, e) => sum + (Number(e.quantity) || 0), 0);
  }

  function getMeta(cardId) {
    return state.cardsMeta[cardId] || { card_id: cardId, name: cardId };
  }

  function sortEntries(entries) {
    const typeOrder = { Avatar: 0, Magic: 1, Construct: 2, LIFE: 3, Token: 4 };
    const copy = [...entries];
    copy.sort((a, b) => {
      const ma = getMeta(a.card_id);
      const mb = getMeta(b.card_id);
      switch (state.sortBy) {
        case "type":
          return (typeOrder[ma.card_type] ?? 9) - (typeOrder[mb.card_type] ?? 9) || a.card_id.localeCompare(b.card_id);
        case "name":
          return (ma.name || "").localeCompare(mb.name || "", "th");
        case "cost":
          return (ma.cost ?? 99) - (mb.cost ?? 99) || (ma.name || "").localeCompare(mb.name || "", "th");
        case "gem":
          return (ma.gem_value ?? 99) - (mb.gem_value ?? 99) || (ma.name || "").localeCompare(mb.name || "", "th");
        case "color":
          return (ma.color || "zzz").localeCompare(mb.color || "zzz", "th") || a.card_id.localeCompare(b.card_id);
        case "recommended":
        default:
          return (
            (mb.is_only_one ? 1 : 0) - (ma.is_only_one ? 1 : 0) ||
            (typeOrder[ma.card_type] ?? 9) - (typeOrder[mb.card_type] ?? 9) ||
            (ma.cost ?? 99) - (mb.cost ?? 99) ||
            a.card_id.localeCompare(b.card_id)
          );
      }
    });
    return copy;
  }

  function adjustCard(zone, cardId, delta, cardMeta = null) {
    if (cardMeta) {
      state.cardsMeta[cardId] = cardMeta;
    }
    const list = state[zone];
    const idx = list.findIndex((e) => e.card_id === cardId);
    if (idx === -1) {
      if (delta > 0) {
        list.push({ card_id: cardId, quantity: delta });
      }
    } else {
      const nextQty = list[idx].quantity + delta;
      if (nextQty <= 0) {
        list.splice(idx, 1);
      } else {
        list[idx].quantity = nextQty;
      }
    }
    renderAll();
    scheduleValidation();
  }

  let validationTimer = null;
  function scheduleValidation() {
    clearTimeout(validationTimer);
    validationTimer = setTimeout(runValidation, 120);
  }

  async function runValidation() {
    try {
      const payload = {
        main: state.main,
        life: state.life,
        side: state.side,
        format: state.format,
        banlist_version: state.banlistVersion || null,
      };
      const res = await apiFetch("/api/decks/validate", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.validation = {
        is_valid: res.is_valid,
        errors: res.errors || [],
        warnings: res.warnings || [],
        stats: res.stats || {},
      };
      if (res.cards) {
        Object.assign(state.cardsMeta, res.cards);
      }
      renderValidation();
      renderSummary();
    } catch (err) {
      console.error("Validation error:", err);
    }
  }

  function createCardTile(entry, zone) {
    const card = getMeta(entry.card_id);
    const tile = document.createElement("div");
    tile.className = "card-tile" + (card.is_only_one ? " is-only-one" : "");

    if (card.image_url) {
      const img = document.createElement("img");
      img.src = card.image_url;
      img.alt = card.name || entry.card_id;
      img.loading = "lazy";
      img.onerror = () => {
        img.replaceWith(createFallbackNode(card));
      };
      tile.appendChild(img);
    } else {
      tile.appendChild(createFallbackNode(card));
    }

    if (card.is_only_one) {
      const onlyTag = document.createElement("span");
      onlyTag.className = "only-one-tag";
      onlyTag.textContent = "Only #1";
      tile.appendChild(onlyTag);
    }

    const qtyBadge = document.createElement("span");
    qtyBadge.className = "qty-badge";
    qtyBadge.textContent = `×${entry.quantity}`;
    tile.appendChild(qtyBadge);

    const overlay = document.createElement("div");
    overlay.className = "tile-overlay";

    const title = document.createElement("div");
    title.className = "tile-title";
    title.textContent = card.name || entry.card_id;
    title.title = `${card.name || entry.card_id} (${entry.card_id})`;

    const controls = document.createElement("div");
    controls.className = "tile-controls";

    const btnMinus = document.createElement("button");
    btnMinus.type = "button";
    btnMinus.className = "tile-btn";
    btnMinus.textContent = "−";
    btnMinus.title = "ลดจำนวน 1 ใบ";
    btnMinus.addEventListener("click", (e) => {
      e.stopPropagation();
      adjustCard(zone, entry.card_id, -1);
    });

    const btnPlus = document.createElement("button");
    btnPlus.type = "button";
    btnPlus.className = "tile-btn";
    btnPlus.textContent = "+";
    btnPlus.title = "เพิ่มจำนวน 1 ใบ";
    btnPlus.addEventListener("click", (e) => {
      e.stopPropagation();
      adjustCard(zone, entry.card_id, 1);
    });

    controls.append(btnMinus, btnPlus);
    overlay.append(title, controls);
    tile.appendChild(overlay);
    return tile;
  }

  function createFallbackNode(card) {
    const div = document.createElement("div");
    div.className = "card-fallback";
    div.innerHTML = `
      <span class="card-fallback-id">${escapeHtml(card.card_id || "")}</span>
      <span class="card-fallback-name">${escapeHtml(card.name || "")}</span>
      <span class="card-fallback-id">${escapeHtml(card.card_type || "")}</span>
    `;
    return div;
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderZoneGrid(gridId, zone, emptyText) {
    const grid = $(gridId);
    grid.innerHTML = "";
    const sorted = sortEntries(state[zone]);
    if (sorted.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-zone";
      empty.textContent = emptyText;
      grid.appendChild(empty);
      return;
    }
    for (const entry of sorted) {
      grid.appendChild(createCardTile(entry, zone));
    }
  }

  function renderSummary() {
    const mainTotal = zoneSum(state.main);
    const lifeTotal = zoneSum(state.life);
    const sideTotal = zoneSum(state.side);

    let avatar = 0;
    let magic = 0;
    let construct = 0;
    for (const e of state.main) {
      const t = getMeta(e.card_id).card_type;
      if (t === "Avatar") avatar += e.quantity;
      else if (t === "Magic") magic += e.quantity;
      else if (t === "Construct") construct += e.quantity;
    }

    $("cntAvatar").textContent = avatar;
    $("cntMagic").textContent = magic;
    $("cntConstruct").textContent = construct;
    $("cntLife").textContent = `${lifeTotal}/5`;
    $("cntMain").textContent = `${mainTotal}/50`;
    $("cntSide").textContent = `${sideTotal}/15`;

    $("lifeHeaderCount").textContent = `(${lifeTotal}/5)`;
    $("mainHeaderCount").textContent = `(${mainTotal}/50)`;
    $("sideHeaderCount").textContent = `(${sideTotal}/15)`;

    $("badgeLife").className = "badge badge-zone " + (lifeTotal === 5 ? "badge-ok" : "badge-warn");
    $("badgeMain").className = "badge badge-zone " + (mainTotal === 50 ? "badge-ok" : "badge-warn");

    const showSide = state.format === "BO3" || sideTotal > 0;
    $("badgeSide").classList.toggle("hidden", !showSide);
    $("sideZonePanel").classList.toggle("hidden", !showSide);

    renderCurves(avatar, magic, construct);
  }

  function renderCurves(avatar, magic, construct) {
    const costBuckets = { 0: 0, 1: 0, 2: 0, 3: 0, 4: 0, "5+": 0 };
    const gemBuckets = { 0: 0, 1: 0, 2: 0, "3+": 0 };
    let costSum = 0;
    let costCount = 0;

    for (const e of state.main) {
      const m = getMeta(e.card_id);
      if (m.cost !== null && m.cost !== undefined) {
        const c = Number(m.cost);
        costSum += c * e.quantity;
        costCount += e.quantity;
        const key = c >= 5 ? "5+" : String(c);
        if (costBuckets[key] !== undefined) costBuckets[key] += e.quantity;
      }
      if (m.gem_value !== null && m.gem_value !== undefined) {
        const g = Number(m.gem_value);
        const key = g >= 3 ? "3+" : String(g);
        if (gemBuckets[key] !== undefined) gemBuckets[key] += e.quantity;
      }
    }

    $("avgCostText").textContent = `ค่าร่ายเฉลี่ย: ${costCount ? (costSum / costCount).toFixed(2) : "0.00"}`;

    renderBarChart("costCurveChart", costBuckets, false);
    renderBarChart("gemCurveChart", gemBuckets, true);

    $("typeBreakdown").innerHTML = `
      <span class="breakdown-chip">Avatar <strong>${avatar}</strong></span>
      <span class="breakdown-chip">Magic <strong>${magic}</strong></span>
      <span class="breakdown-chip">Construct <strong>${construct}</strong></span>
    `;
  }

  function renderBarChart(containerId, buckets, isGem) {
    const el = $(containerId);
    const maxVal = Math.max(1, ...Object.values(buckets));
    el.innerHTML = "";
    for (const [label, count] of Object.entries(buckets)) {
      const pct = Math.round((count / maxVal) * 44);
      const col = document.createElement("div");
      col.className = "bar-col";
      col.innerHTML = `
        <span class="bar-count">${count}</span>
        <div class="bar-fill ${isGem ? "bar-fill-gem" : ""}" style="height:${Math.max(2, pct)}px"></div>
        <span class="bar-label">${label}</span>
      `;
      el.appendChild(col);
    }
  }

  function renderValidation() {
    const { is_valid, errors, warnings } = state.validation;
    const pill = $("statusPillBtn");
    const pillText = $("statusPillText");
    const badge = $("validationSummaryBadge");
    const list = $("validationList");

    if (is_valid) {
      pill.className = "status-pill status-valid";
      pillText.textContent = "✓ ผ่านการตรวจสอบ";
      badge.className = "val-badge ok";
      badge.textContent = "ถูกต้อง";
    } else {
      pill.className = "status-pill status-invalid";
      pillText.textContent = `✗ พบข้อผิดพลาด (${errors.length})`;
      badge.className = "val-badge err";
      badge.textContent = `${errors.length} ข้อผิดพลาด`;
    }

    list.innerHTML = "";
    if (errors.length === 0 && warnings.length === 0) {
      const ok = document.createElement("li");
      ok.className = "validation-ok-msg";
      ok.textContent = "เด็คนี้ผ่านกฎการเล่นและ Banlist เรียบร้อยแล้ว";
      list.appendChild(ok);
      return;
    }

    for (const err of errors) {
      const li = document.createElement("li");
      li.className = "validation-item";
      li.textContent = `[${err.code}] ${err.message}`;
      list.appendChild(li);
    }
    for (const warn of warnings) {
      const li = document.createElement("li");
      li.className = "validation-item warning";
      li.textContent = `[${warn.code}] ${warn.message}`;
      list.appendChild(li);
    }
  }

  function renderAll() {
    $("deckNameInput").value = state.name;
    $("formatSelect").value = state.format;
    if (state.banlistVersion) {
      $("banlistSelect").value = state.banlistVersion;
    }
    renderZoneGrid("lifeGrid", "life", "ยังไม่มีไลฟ์การ์ด — ค้นหาหรือนำเข้ารหัสเด็ค");
    renderZoneGrid("mainGrid", "main", "ยังไม่มีการ์ดหลัก — เพิ่มการ์ดจากแถบค้นหาด้านขวา");
    renderZoneGrid("sideGrid", "side", "ยังไม่มีการ์ดใน Side Deck");
    renderSummary();
    renderValidation();
  }

  async function searchCards() {
    const q = $("searchInput").value.trim();
    const cardType = $("filterType").value;
    const color = $("filterColor").value;
    const symbol = $("filterSymbol").value;

    const params = new URLSearchParams({
      q,
      card_type: cardType,
      color,
      symbol,
      limit: "60",
      offset: "0",
    });

    try {
      const data = await apiFetch(`/api/cards?${params.toString()}`);
      const cards = data.cards || [];
      $("searchCountText").textContent = `${cards.length} ใบ`;
      renderSearchResults(cards);
    } catch (err) {
      $("searchResults").innerHTML = `<div class="empty-zone">ค้นหาไม่สำเร็จ: ${escapeHtml(err.message)}</div>`;
    }
  }

  function renderSearchResults(cards) {
    const container = $("searchResults");
    container.innerHTML = "";
    if (cards.length === 0) {
      container.innerHTML = '<div class="empty-zone">ไม่พบการ์ดที่ตรงกับเงื่อนไข</div>';
      return;
    }

    for (const card of cards) {
      state.cardsMeta[card.card_id] = card;
      const row = document.createElement("div");
      row.className = "search-row";

      const img = document.createElement("img");
      img.className = "search-thumb";
      img.src = card.image_url || "";
      img.alt = card.name;
      img.loading = "lazy";

      const info = document.createElement("div");
      info.className = "search-info";

      const metaParts = [card.card_id, card.card_type];
      if (card.color) metaParts.push(card.color);
      if (card.cost !== null && card.cost !== undefined) metaParts.push(`Cost ${card.cost}`);
      if (card.gem_value !== null && card.gem_value !== undefined) metaParts.push(`GEM ${card.gem_value}`);
      if (card.is_only_one) metaParts.push("Only #1");

      info.innerHTML = `
        <div class="search-name" title="${escapeHtml(card.name)}">${escapeHtml(card.name)}</div>
        <div class="search-meta">${escapeHtml(metaParts.join(" · "))}</div>
      `;

      const actions = document.createElement("div");
      actions.className = "search-actions";

      if (card.card_type === "LIFE") {
        const btnLife = document.createElement("button");
        btnLife.type = "button";
        btnLife.className = "btn btn-secondary btn-xs";
        btnLife.textContent = "+LIFE";
        btnLife.addEventListener("click", () => adjustCard("life", card.card_id, 1, card));
        actions.appendChild(btnLife);
      } else {
        const btnMain = document.createElement("button");
        btnMain.type = "button";
        btnMain.className = "btn btn-primary btn-xs";
        btnMain.textContent = "+Main";
        btnMain.addEventListener("click", () => adjustCard("main", card.card_id, 1, card));
        actions.appendChild(btnMain);

        const btnSide = document.createElement("button");
        btnSide.type = "button";
        btnSide.className = "btn btn-ghost btn-xs";
        btnSide.textContent = "+Side";
        btnSide.addEventListener("click", () => adjustCard("side", card.card_id, 1, card));
        actions.appendChild(btnSide);
      }

      row.append(img, info, actions);
      container.appendChild(row);
    }
  }

  function applyHydratedDeck(data, deckId = null) {
    state.deckId = deckId;
    state.name = data.name || "Untitled Deck";
    state.format = data.format || "BO1";
    state.banlistVersion = data.banlist_version || "2569-12";

    const hydrate = (rows) =>
      (rows || []).map((r) => {
        state.cardsMeta[r.card_id] = r;
        return { card_id: r.card_id, quantity: Number(r.quantity) };
      });

    state.main = hydrate(data.main);
    state.life = hydrate(data.life);
    state.side = hydrate(data.side);
    if (data.validation) {
      state.validation = data.validation;
    }
    renderAll();
  }

  async function openExportModal() {
    try {
      const data = await apiFetch("/api/decks/export-code", {
        method: "POST",
        body: JSON.stringify({
          deck_name: state.name || "Untitled Deck",
          main: state.main,
          life: state.life,
          side: state.side,
        }),
      });
      $("exportSummaryText").textContent =
        `${zoneSum(state.main)} การ์ดหลัก + ${zoneSum(state.life)} ไลฟ์การ์ด + ${zoneSum(state.side)} Side Deck`;
      $("exportCodeTextarea").value = data.code || "";
      $("copyConfirmText").classList.add("hidden");
      $("exportModal").classList.remove("hidden");
    } catch (err) {
      showToast(`สร้างรหัสเด็คไม่สำเร็จ: ${err.message}`);
    }
  }

  async function confirmImport() {
    const code = $("importCodeTextarea").value.trim();
    const save = $("importSaveCheckbox").checked;
    const errBox = $("importErrorBox");
    errBox.classList.add("hidden");

    if (!code) {
      errBox.textContent = "กรุณาวางรหัสเด็คก่อนนำเข้า";
      errBox.classList.remove("hidden");
      return;
    }

    try {
      const data = await apiFetch("/api/decks/import-code", {
        method: "POST",
        body: JSON.stringify({
          code,
          format: state.format,
          banlist_version: state.banlistVersion || "2569-12",
          save,
        }),
      });
      applyHydratedDeck(data, data.deck_id || null);
      $("importModal").classList.add("hidden");
      showToast(save ? `นำเข้าและบันทึกเด็ค "${data.name}" แล้ว` : `นำเข้าเด็ค "${data.name}" สำเร็จ`);
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("hidden");
    }
  }

  async function saveCurrentDeck() {
    const payload = {
      name: state.name.trim() || "Untitled Deck",
      format: state.format,
      banlist_version: state.banlistVersion || null,
      main: state.main,
      life: state.life,
      side: state.side,
    };

    try {
      let data;
      if (state.deckId) {
        data = await apiFetch(`/api/decks/${state.deckId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
      } else {
        data = await apiFetch("/api/decks", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      }
      applyHydratedDeck(
        { ...data.deck, validation: data.validation },
        data.deck.id
      );
      showToast(`บันทึกเด็ค "${data.deck.name}" เรียบร้อย`);
    } catch (err) {
      showToast(`บันทึกไม่สำเร็จ: ${err.message}`);
    }
  }

  async function openSavedDecksModal() {
    $("savedDecksModal").classList.remove("hidden");
    const container = $("savedDecksList");
    container.innerHTML = '<div class="empty-zone">กำลังโหลดรายการเด็ค...</div>';
    try {
      const data = await apiFetch("/api/decks");
      const decks = data.decks || [];
      container.innerHTML = "";
      if (decks.length === 0) {
        container.innerHTML = '<div class="empty-zone">ยังไม่มีเด็คที่บันทึกไว้</div>';
        return;
      }
      for (const d of decks) {
        const row = document.createElement("div");
        row.className = "saved-deck-row";
        row.innerHTML = `
          <div>
            <div class="saved-deck-title">${escapeHtml(d.name)}</div>
            <div class="saved-deck-meta">
              ${escapeHtml(d.format)} · Banlist ${escapeHtml(d.banlist_version || "-")} ·
              Main ${d.main_count} / LIFE ${d.life_count} / Side ${d.side_count}
            </div>
          </div>
        `;
        const actions = document.createElement("div");
        actions.className = "saved-deck-actions";

        const btnLoad = document.createElement("button");
        btnLoad.type = "button";
        btnLoad.className = "btn btn-primary btn-xs";
        btnLoad.textContent = "โหลดเด็ค";
        btnLoad.addEventListener("click", async () => {
          try {
            const loaded = await apiFetch(`/api/decks/${d.id}`);
            applyHydratedDeck({ ...loaded.deck, validation: loaded.validation }, loaded.deck.id);
            $("savedDecksModal").classList.add("hidden");
            showToast(`โหลดเด็ค "${loaded.deck.name}" แล้ว`);
          } catch (err) {
            showToast(`โหลดเด็คไม่สำเร็จ: ${err.message}`);
          }
        });

        const btnDel = document.createElement("button");
        btnDel.type = "button";
        btnDel.className = "btn btn-danger btn-xs";
        btnDel.textContent = "ลบ";
        btnDel.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/decks/${d.id}`, { method: "DELETE" });
            if (state.deckId === d.id) state.deckId = null;
            row.remove();
            showToast(`ลบเด็ค "${d.name}" แล้ว`);
          } catch (err) {
            showToast(`ลบไม่สำเร็จ: ${err.message}`);
          }
        });

        actions.append(btnLoad, btnDel);
        row.appendChild(actions);
        container.appendChild(row);
      }
    } catch (err) {
      container.innerHTML = `<div class="empty-zone">โหลดไม่สำเร็จ: ${escapeHtml(err.message)}</div>`;
    }
  }

  async function loadBanlists() {
    try {
      const data = await apiFetch("/api/banlists");
      const banlists = data.banlists || [];
      if (banlists.length > 0) {
        const select = $("banlistSelect");
        select.innerHTML = "";
        for (const b of banlists) {
          const opt = document.createElement("option");
          opt.value = b.version;
          opt.textContent = `Banlist ${b.version}`;
          select.appendChild(opt);
        }
        state.banlistVersion = banlists[0].version;
      }
    } catch (err) {
      console.warn("Could not load banlists:", err);
    }
  }

  function bindEvents() {
    $("deckNameInput").addEventListener("input", (e) => {
      state.name = e.target.value;
    });

    $("formatSelect").addEventListener("change", (e) => {
      state.format = e.target.value;
      renderSummary();
      runValidation();
    });

    $("banlistSelect").addEventListener("change", (e) => {
      state.banlistVersion = e.target.value;
      runValidation();
    });

    $("statusPillBtn").addEventListener("click", () => {
      const box = $("validationBox");
      box.scrollIntoView({ behavior: "smooth", block: "center" });
      box.classList.add("flash");
      setTimeout(() => box.classList.remove("flash"), 1100);
    });

    $("btnNewDeck").addEventListener("click", () => {
      state.deckId = null;
      state.name = "เด็คใหม่";
      state.main = [];
      state.life = [];
      state.side = [];
      renderAll();
      runValidation();
      showToast("เริ่มสร้างเด็คใหม่");
    });

    $("btnExportModal").addEventListener("click", openExportModal);
    $("btnImportModal").addEventListener("click", () => {
      $("importErrorBox").classList.add("hidden");
      $("importModal").classList.remove("hidden");
    });
    $("btnConfirmImport").addEventListener("click", confirmImport);
    $("btnSaveDeck").addEventListener("click", saveCurrentDeck);
    $("btnSavedDecks").addEventListener("click", openSavedDecksModal);

    $("btnCopyCode").addEventListener("click", async () => {
      const text = $("exportCodeTextarea").value;
      try {
        await navigator.clipboard.writeText(text);
        $("copyConfirmText").classList.remove("hidden");
      } catch {
        $("exportCodeTextarea").select();
        document.execCommand("copy");
        $("copyConfirmText").classList.remove("hidden");
      }
    });

    document.querySelectorAll("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $(btn.getAttribute("data-close-modal")).classList.add("hidden");
      });
    });

    document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop) backdrop.classList.add("hidden");
      });
    });

    $("sortPills").addEventListener("click", (e) => {
      const pill = e.target.closest(".sort-pill");
      if (!pill) return;
      document.querySelectorAll(".sort-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      state.sortBy = pill.dataset.sort;
      renderAll();
    });

    const triggerSearch = () => {
      clearTimeout(state.searchTimer);
      state.searchTimer = setTimeout(searchCards, 200);
    };
    $("searchInput").addEventListener("input", triggerSearch);
    $("filterType").addEventListener("change", searchCards);
    $("filterColor").addEventListener("change", searchCards);
    $("filterSymbol").addEventListener("change", searchCards);
  }

  async function init() {
    bindEvents();
    renderAll();
    await loadBanlists();
    await Promise.all([searchCards(), runValidation()]);
  }

  init();
})();
