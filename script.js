/**
 * Quick Notes - frontend logic (vanilla ES6).
 *
 * Talks to the Flask REST API with fetch():
 *   GET    /api/notes[?q=term]   list / search
 *   POST   /api/notes            create
 *   PUT    /api/notes/<id>       update
 *   DELETE /api/notes/<id>       delete
 *
 * SECURITY: user text is only ever inserted with textContent / text nodes,
 * never innerHTML, so stored notes cannot inject markup or scripts (no XSS).
 */
(() => {
  "use strict";

  // ------------------------------------------------------------------ //
  // DOM references
  // ------------------------------------------------------------------ //
  const $ = (id) => document.getElementById(id);

  const els = {
    dashboard: $("dashboard"),
    authScreen: $("authScreen"),
    searchBox: $("searchBox"),
    accountBar: $("accountBar"),
    currentUsername: $("currentUsername"),
    dashboardUsername: $("dashboardUsername"),
    heroCompose: $("heroComposeBtn"),
    logout: $("logoutBtn"),
    authHeading: $("authHeading"),
    authDescription: $("authDescription"),
    loginTab: $("loginTab"),
    registerTab: $("registerTab"),
    loginForm: $("loginForm"),
    loginUsername: $("loginUsername"),
    loginPassword: $("loginPassword"),
    loginError: $("loginError"),
    loginBtn: $("loginBtn"),
    registerForm: $("registerForm"),
    registerUsername: $("registerUsername"),
    registerPassword: $("registerPassword"),
    confirmPassword: $("confirmPassword"),
    registerError: $("registerError"),
    registerBtn: $("registerBtn"),
    form: $("noteForm"),
    title: $("titleInput"),
    content: $("contentInput"),
    contentError: $("contentError"),
    charCount: $("charCount"),
    saveBtn: $("saveBtn"),
    search: $("searchInput"),
    grid: $("notesGrid"),
    loading: $("loadingState"),
    empty: $("emptyState"),
    noResults: $("noResults"),
    noResultsText: $("noResultsText"),
    emptyCta: $("emptyCta"),
    clearSearch: $("clearSearchBtn"),
    totalCount: $("totalCount"),
    matchPill: $("matchPill"),
    matchCount: $("matchCount"),
    editDialog: $("editDialog"),
    editForm: $("editForm"),
    editTitle: $("editTitle"),
    editContent: $("editContent"),
    editError: $("editError"),
    editSave: $("editSaveBtn"),
    deleteDialog: $("deleteDialog"),
    deleteText: $("deleteText"),
    confirmDelete: $("confirmDeleteBtn"),
    toasts: $("toasts"),
  };

  const CONTENT_MAX = Number(els.content.getAttribute("maxlength")) || 5000;

  // Application state
  let notes = [];            // notes currently displayed
  let searchTerm = "";       // active search text
  let editingId = null;      // note id open in the edit dialog
  let deletingId = null;     // note id awaiting delete confirmation
  let requestSeq = 0;        // guards against out-of-order search responses
  let newestId = null;       // id of the note just created (for the pop animation)

  // ------------------------------------------------------------------ //
  // API helper
  // ------------------------------------------------------------------ //
  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(path, {
        headers: { "Content-Type": "application/json" },
        ...options,
      });
    } catch (_) {
      throw new Error("Can't reach the server. Check that the app is running.");
    }

    let data = null;
    try { data = await response.json(); } catch (_) { /* non-JSON body */ }

    if (!response.ok) {
      const error = new Error((data && data.error) || `Request failed (${response.status}).`);
      error.status = response.status;
      if (response.status === 401 && path.startsWith("/api/notes")) showAuth();
      throw error;
    }
    return data;
  }

  function selectAuthMode(mode) {
    const registering = mode === "register";
    els.loginForm.hidden = registering;
    els.registerForm.hidden = !registering;
    els.loginTab.classList.toggle("is-active", !registering);
    els.registerTab.classList.toggle("is-active", registering);
    els.loginTab.setAttribute("aria-pressed", String(!registering));
    els.registerTab.setAttribute("aria-pressed", String(registering));
    els.authHeading.textContent = registering ? "Create your account" : "Welcome back";
    els.authDescription.textContent = registering
      ? "Create an account to keep your notes private."
      : "Log in to continue to your notes.";
    els.loginError.textContent = "";
    els.registerError.textContent = "";
  }

  function showAuth(mode = "login") {
    els.dashboard.hidden = true;
    els.searchBox.hidden = true;
    els.accountBar.hidden = true;
    els.authScreen.hidden = false;
    els.grid.replaceChildren();
    els.loading.hidden = true;
    notes = [];
    searchTerm = "";
    els.search.value = "";
    document.querySelectorAll("dialog[open]").forEach((dialog) => dialog.close());
    selectAuthMode(mode);
  }

  function showDashboard(username) {
    els.authScreen.hidden = true;
    els.dashboard.hidden = false;
    els.searchBox.hidden = false;
    els.accountBar.hidden = false;
    els.currentUsername.textContent = username;
    els.dashboardUsername.textContent = username;
    notes = [];
    searchTerm = "";
    els.search.value = "";
    loadNotes();
  }

  // ------------------------------------------------------------------ //
  // Small DOM utilities
  // ------------------------------------------------------------------ //
  const SVG_NS = "http://www.w3.org/2000/svg";

  /** Build an inline SVG icon from a list of path "d" strings. */
  function icon(paths, size = 16, extra = {}) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    paths.forEach((d) => {
      const p = document.createElementNS(SVG_NS, "path");
      p.setAttribute("d", d);
      svg.appendChild(p);
    });
    Object.entries(extra).forEach(([k, v]) => svg.setAttribute(k, v));
    return svg;
  }

  const ICONS = {
    edit: ["M12 20h9", "M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"],
    trash: ["M3 6h18", "M8 6V4h8v2", "m6 6 1 14h10l1-14"],
    clock: ["M12 6v6l4 2", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z"],
    check: ["M20 6 9 17l-5-5"],
    alert: ["M12 8v4", "M12 16h.01", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z"],
  };

  /** Create an element with optional class and text. */
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /** Return a fragment of text nodes with search matches wrapped in <mark>. */
  function highlight(text, term) {
    const frag = document.createDocumentFragment();
    if (!term) { frag.appendChild(document.createTextNode(text)); return frag; }

    const lower = text.toLowerCase();
    const needle = term.toLowerCase();
    let pos = 0;
    let idx;
    while ((idx = lower.indexOf(needle, pos)) !== -1) {
      if (idx > pos) frag.appendChild(document.createTextNode(text.slice(pos, idx)));
      frag.appendChild(el("mark", "", text.slice(idx, idx + needle.length)));
      pos = idx + needle.length;
    }
    if (pos < text.length) frag.appendChild(document.createTextNode(text.slice(pos)));
    return frag;
  }

  const dateFmt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
  function formatDate(iso) {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : dateFmt.format(d);
  }

  // ------------------------------------------------------------------ //
  // Toast notifications
  // ------------------------------------------------------------------ //
  function toast(message, type = "success") {
    const node = el("div", `toast${type === "error" ? " toast--error" : ""}`);
    node.appendChild(icon(type === "error" ? ICONS.alert : ICONS.check, 18));
    node.appendChild(el("span", "", message));
    els.toasts.appendChild(node);
    while (els.toasts.children.length > 3) els.toasts.firstElementChild.remove(); // cap the stack

    setTimeout(() => {
      node.classList.add("is-leaving");
      setTimeout(() => node.remove(), 260);
    }, type === "error" ? 5000 : 3000);
  }

  // ------------------------------------------------------------------ //
  // Authentication
  // ------------------------------------------------------------------ //
  els.loginTab.addEventListener("click", () => selectAuthMode("login"));
  els.registerTab.addEventListener("click", () => selectAuthMode("register"));

  els.loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    els.loginError.textContent = "";
    els.loginBtn.disabled = true;
    try {
      const result = await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          username: els.loginUsername.value.trim(),
          password: els.loginPassword.value,
        }),
      });
      els.loginPassword.value = "";
      showDashboard(result.user.username);
      toast("You're logged in.");
    } catch (err) {
      els.loginError.textContent = err.status === 401
        ? "Invalid username or password. If you haven't registered yet, select Create account first."
        : err.message;
    } finally {
      els.loginBtn.disabled = false;
    }
  });

  els.registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    els.registerError.textContent = "";
    if (els.registerPassword.value !== els.confirmPassword.value) {
      els.registerError.textContent = "Passwords do not match.";
      els.confirmPassword.focus();
      return;
    }

    els.registerBtn.disabled = true;
    try {
      const result = await api("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          username: els.registerUsername.value.trim(),
          password: els.registerPassword.value,
        }),
      });
      els.registerPassword.value = "";
      els.confirmPassword.value = "";
      showDashboard(result.user.username);
      toast("Account created.");
    } catch (err) {
      els.registerError.textContent = err.message;
    } finally {
      els.registerBtn.disabled = false;
    }
  });

  els.logout.addEventListener("click", async () => {
    els.logout.disabled = true;
    try {
      await api("/api/auth/logout", { method: "POST" });
      els.loginPassword.value = "";
      els.registerPassword.value = "";
      els.confirmPassword.value = "";
      showAuth();
      toast("You're logged out.");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      els.logout.disabled = false;
    }
  });

  // ------------------------------------------------------------------ //
  // Rendering
  // ------------------------------------------------------------------ //
  function buildCard(note) {
    const card = el("article", "card");
    card.dataset.id = note.id;
    if (note.id === newestId) card.classList.add("is-new");

    if (note.title) {
      const h = el("h3", "card__title");
      h.appendChild(highlight(note.title, searchTerm));
      card.appendChild(h);
    }

    const body = el("p", "card__body");
    body.appendChild(highlight(note.content, searchTerm));
    card.appendChild(body);

    // Footer: date/time + actions
    const foot = el("div", "card__foot");
    const dates = el("div", "card__date");
    const created = el("span");
    created.appendChild(icon(ICONS.clock, 13));
    created.appendChild(document.createTextNode(formatDate(note.created_at)));
    dates.appendChild(created);
    if (note.updated_at !== note.created_at) {
      dates.appendChild(el("span", "", `Edited ${formatDate(note.updated_at)}`));
    }

    const actions = el("div", "card__actions");
    const editBtn = el("button", "icon-btn");
    editBtn.type = "button";
    editBtn.setAttribute("aria-label", "Edit note");
    editBtn.title = "Edit";
    editBtn.appendChild(icon(ICONS.edit, 17));
    editBtn.addEventListener("click", () => openEdit(note.id));

    const delBtn = el("button", "icon-btn icon-btn--danger");
    delBtn.type = "button";
    delBtn.setAttribute("aria-label", "Delete note");
    delBtn.title = "Delete";
    delBtn.appendChild(icon(ICONS.trash, 17));
    delBtn.addEventListener("click", () => openDelete(note.id));

    actions.append(editBtn, delBtn);
    foot.append(dates, actions);
    card.appendChild(foot);
    return card;
  }

  function render(total) {
    els.loading.hidden = true;
    els.grid.replaceChildren(...notes.map(buildCard));
    newestId = null;

    els.totalCount.textContent = total;

    const searching = searchTerm !== "";
    els.matchPill.hidden = !searching;
    els.matchCount.textContent = notes.length;

    els.empty.hidden = !(total === 0);
    const noMatches = total > 0 && notes.length === 0;
    els.noResults.hidden = !noMatches;
    if (noMatches) {
      els.noResultsText.textContent = `Nothing matches "${searchTerm}". Try a different word or clear the search.`;
    }
  }

  // ------------------------------------------------------------------ //
  // Data loading
  // ------------------------------------------------------------------ //
  async function loadNotes() {
    const seq = ++requestSeq;
    const url = searchTerm ? `/api/notes?q=${encodeURIComponent(searchTerm)}` : "/api/notes";
    try {
      const data = await api(url);
      if (seq !== requestSeq) return;       // a newer request superseded this one
      notes = data.notes;
      render(data.total);
    } catch (err) {
      if (seq !== requestSeq) return;
      els.loading.hidden = true;
      toast(err.message, "error");
    }
  }

  // ------------------------------------------------------------------ //
  // Create
  // ------------------------------------------------------------------ //
  function setComposerError(message) {
    els.contentError.textContent = message || "";
    els.content.closest(".field").classList.toggle("is-invalid", Boolean(message));
  }

  function updateCharCount() {
    els.charCount.textContent = `${els.content.value.length} / ${CONTENT_MAX}`;
  }

  els.content.addEventListener("input", () => {
    updateCharCount();
    if (els.content.value.trim()) setComposerError("");
  });

  els.form.addEventListener("submit", async (event) => {
    event.preventDefault();

    // Client-side validation (the server validates again)
    if (!els.content.value.trim()) {
      setComposerError("Write something before saving.");
      els.content.focus();
      toast("Note content cannot be empty.", "error");
      return;
    }
    setComposerError("");

    els.saveBtn.disabled = true;
    try {
      const created = await api("/api/notes", {
        method: "POST",
        body: JSON.stringify({ title: els.title.value, content: els.content.value }),
      });
      newestId = created.id;
      els.form.reset();
      updateCharCount();
      toast("Note saved.");
      await loadNotes();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      els.saveBtn.disabled = false;
    }
  });

  // Ctrl/Cmd + Enter saves from the textarea
  els.content.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") els.form.requestSubmit();
  });

  // ------------------------------------------------------------------ //
  // Edit
  // ------------------------------------------------------------------ //
  function openEdit(id) {
    const note = notes.find((n) => n.id === id);
    if (!note) return;
    editingId = id;
    els.editTitle.value = note.title;
    els.editContent.value = note.content;
    els.editError.textContent = "";
    els.editContent.closest(".field").classList.remove("is-invalid");
    els.editDialog.showModal();
    els.editContent.focus();
  }

  els.editForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    if (!els.editContent.value.trim()) {
      els.editError.textContent = "A note can't be empty. Add text or cancel.";
      els.editContent.closest(".field").classList.add("is-invalid");
      return;
    }

    els.editSave.disabled = true;
    try {
      await api(`/api/notes/${editingId}`, {
        method: "PUT",
        body: JSON.stringify({ title: els.editTitle.value, content: els.editContent.value }),
      });
      els.editDialog.close();
      toast("Changes saved.");
      await loadNotes();
    } catch (err) {
      els.editError.textContent = err.message;
      toast(err.message, "error");
    } finally {
      els.editSave.disabled = false;
    }
  });

  // ------------------------------------------------------------------ //
  // Delete (with confirmation)
  // ------------------------------------------------------------------ //
  function openDelete(id) {
    const note = notes.find((n) => n.id === id);
    if (!note) return;
    deletingId = id;
    const label = note.title || note.content;
    const short = label.length > 60 ? `${label.slice(0, 60)}…` : label;
    els.deleteText.textContent = `"${short}" will be permanently removed.`;
    els.deleteDialog.showModal();
  }

  els.confirmDelete.addEventListener("click", async () => {
    els.confirmDelete.disabled = true;
    try {
      await api(`/api/notes/${deletingId}`, { method: "DELETE" });
      els.deleteDialog.close();

      // Fade the card out before re-rendering
      const card = els.grid.querySelector(`[data-id="${deletingId}"]`);
      if (card) {
        card.classList.add("is-leaving");
        await new Promise((resolve) => setTimeout(resolve, 220));
      }
      toast("Note deleted.");
      await loadNotes();
    } catch (err) {
      els.deleteDialog.close();
      toast(err.message, "error");
    } finally {
      els.confirmDelete.disabled = false;
      deletingId = null;
    }
  });

  // ------------------------------------------------------------------ //
  // Dialog close helpers (buttons, backdrop click)
  // ------------------------------------------------------------------ //
  document.querySelectorAll("dialog").forEach((dialog) => {
    dialog.querySelectorAll("[data-close]").forEach((btn) =>
      btn.addEventListener("click", () => dialog.close())
    );
    dialog.addEventListener("click", (e) => {
      if (e.target === dialog) dialog.close();   // click on the backdrop
    });
  });

  // ------------------------------------------------------------------ //
  // Search (debounced, server-side)
  // ------------------------------------------------------------------ //
  let searchTimer;
  els.search.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      searchTerm = els.search.value.trim();
      loadNotes();
    }, 250);
  });

  els.clearSearch.addEventListener("click", () => {
    els.search.value = "";
    searchTerm = "";
    loadNotes();
    els.search.focus();
  });

  els.emptyCta.addEventListener("click", () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
    els.content.focus();
  });

  els.heroCompose.addEventListener("click", () => {
    els.content.scrollIntoView({ behavior: "smooth", block: "center" });
    els.content.focus({ preventScroll: true });
  });

  // ------------------------------------------------------------------ //
  // Init
  // ------------------------------------------------------------------ //
  updateCharCount();
  api("/api/auth/me")
    .then((result) => showDashboard(result.user.username))
    .catch((err) => {
      showAuth();
      if (err.status !== 401) toast(err.message, "error");
    });
})();
