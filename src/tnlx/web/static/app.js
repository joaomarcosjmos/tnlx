  // Theme toggle
  document.getElementById('btn-theme').addEventListener('click', () => {
    document.documentElement.classList.toggle('dark');
    try { localStorage.setItem('tnlx-theme', document.documentElement.classList.contains('dark') ? 'dark' : 'light'); } catch (e) {}
  });

  // Cmd/Ctrl+K → focus search
  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      document.getElementById('search').focus();
    }
  });

  // ── Unified filter state ──────────────────────────────────────────────
  // Single source of truth for what's currently filtered. Read by
  // tnlxApplyFilters, written by the pill/search/freetext handlers.
  // Survives HTMX swaps (the swap only replaces tbody rows; this object
  // lives on window).
  window.tnlxState = { state: '', q: '' };

  // ── Apply filters ─────────────────────────────────────────────────────
  // Single pass over the table. Reads tnlxState, decides per-row whether
  // it should be visible. Sets/clears the .hidden Tailwind utility and
  // refreshes the counters in one shot. Idempotent — call as often as
  // you want.
  window.tnlxApplyFilters = function () {
    const { state, q } = window.tnlxState;
    let visible = 0, up = 0, down = 0, conflict = 0;
    document.querySelectorAll('#status-table tbody tr.row').forEach(tr => {
      const rowState = tr.dataset.state || '';
      const hay = tr.dataset.haystack || '';
      if      (rowState === 'up')       up++;
      else if (rowState === 'conflict') conflict++;
      else                              down++;
      const stateOk = !state || rowState === state;
      const textOk  = !q     || hay.includes(q);
      if (stateOk && textOk) { tr.classList.remove('hidden'); visible++; }
      else                   { tr.classList.add('hidden'); }
    });
    const setText = (id, n) => {
      const el = document.getElementById(id);
      if (el) el.textContent = n;
    };
    setText('visible-count', visible);
    setText('up-count', up);
    setText('down-count', down);
    setText('conflict-count', conflict);
  };

  // ── Public filter mutators ────────────────────────────────────────────
  // tnlxFilterRows + tnlxFilterByState are the legacy names called from
  // inline onclick/oninput attributes in the template. They're kept as
  // thin shims over tnlxApplyFilters so the DOM doesn't need to change.
  window.tnlxFilterRows = function (q) {
    window.tnlxState.q = (q || '').trim().toLowerCase();
    // Keep the two filter inputs in sync without focus-jacking.
    const a = document.getElementById('search');
    const b = document.getElementById('freetext');
    if (a && b && document.activeElement !== a && document.activeElement !== b) {
      a.value = b.value = window.tnlxState.q;
    }
    window.tnlxApplyFilters();
  };

  window.tnlxFilterByState = function (state) {
    window.tnlxState.state = state || '';
    window.tnlxApplyFilters();
  };

  // Push the freetext filter into the URL as ?q= (bookmarkable).
  window.tnlxSyncQ = function (q) {
    const url = new URL(window.location.href);
    if (q) url.searchParams.set('q', q); else url.searchParams.delete('q');
    history.replaceState(null, '', url.toString());
  };

  // ── Pill selection ────────────────────────────────────────────────────
  // env pill: toggle .is-active visually, update hidden input that the
  //   HTMX polling reads (so polling continues with the chosen env).
  // state pill: toggle .is-active, update tnlxState.state, reapply.
  window.tnlxSelectPill = function (groupName, value) {
    document.querySelectorAll(`[data-pill-group="${groupName}"] [data-pill-value]`)
      .forEach(el => {
        const on = (el.getAttribute('data-pill-value') === value);
        el.classList.toggle('is-active', on);
      });
    if (groupName === 'env') {
      const hidden = document.getElementById('env-group-hidden');
      if (hidden) hidden.value = value;
    }
    if (groupName === 'state') {
      window.tnlxState.state = value || '';
      window.tnlxApplyFilters();
    }
  };

  // Kept for backwards-compat with the old API; alias of tnlxApplyFilters.
  window.tnlxUpdateCounts = window.tnlxApplyFilters;

  // ── Re-apply after every HTMX swap of the status table ────────────────
  // Single handler, listening to both afterSwap (DOM injected) and
  // afterSettle (animations done). One of them firing is enough — both
  // is fine because tnlxApplyFilters is idempotent.
  const reapply = (evt) => {
    const tgt = evt && evt.target;
    if (tgt && tgt.id === 'status-table') window.tnlxApplyFilters();
  };
  document.body.addEventListener('htmx:afterSwap',   reapply);
  document.body.addEventListener('htmx:afterSettle', reapply);

  // ── Initial-load priming ──────────────────────────────────────────────
  // Pick up ?q=, ?state=, ?group= from the URL and apply once the DOM
  // is ready. Keeps bookmark-with-filter behaviour working.
  window.addEventListener('DOMContentLoaded', () => {
    const params = new URLSearchParams(location.search);
    const q = params.get('q');
    const st = params.get('state');
    if (q)  window.tnlxFilterRows(q);
    if (st) window.tnlxSelectPill('state', st);
    window.tnlxApplyFilters();
  });

  // ── Form: open for new / edit ─────────────────────────────────────────
  window.tnlxOpenForm = function (target /* "GROUP/SERVICE" or null */) {
    const form = document.getElementById('tunnel-form');
    const titleEl = document.getElementById('form-title');
    const targetEl = document.getElementById('form-target');
    const deleteBtn = document.getElementById('form-delete');
    form.reset();
    form._edit_target.value = target || '';

    if (target) {
      // Find the row in the table and seed the form from its data attrs.
      const safe = target.replace('/', '-');
      const row = document.getElementById('row-' + safe);
      if (row) {
        form.group.value       = row.dataset.group;
        form.service.value     = row.dataset.service;
        form.local_port.value  = row.dataset.localPort;
        form.remote_ip.value   = row.dataset.remoteIp;
        form.remote_port.value = row.dataset.remotePort;
      }
      titleEl.textContent = 'Edit tunnel';
      targetEl.textContent = '· ' + target;
      deleteBtn.classList.remove('hidden');
      // Switch the form to PUT for edits.
      form.setAttribute('hx-put',  '/api/tunnels/' + target);
      form.removeAttribute('hx-post');
      // Wire delete to the matching DELETE endpoint.
      deleteBtn.setAttribute('hx-delete', '/api/tunnels/' + target);
      deleteBtn.setAttribute('hx-target', '#status-table');
      deleteBtn.setAttribute('hx-swap', 'innerHTML');
      deleteBtn.setAttribute('hx-confirm', 'Delete ' + target + '?');
    } else {
      titleEl.textContent = 'New tunnel';
      targetEl.textContent = '';
      deleteBtn.classList.add('hidden');
      form.setAttribute('hx-post', '/api/tunnels');
      form.removeAttribute('hx-put');
    }
    // Let HTMX pick up the swapped attributes.
    if (window.htmx) window.htmx.process(form);
    if (window.htmx) window.htmx.process(deleteBtn);

    document.getElementById('settings').setAttribute('aria-hidden','true');
    document.getElementById('form').setAttribute('aria-hidden','false');
    setTimeout(() => form.service.focus(), 50);
    updateFormPreview();
  };

  function updateFormPreview() {
    const f = document.getElementById('tunnel-form');
    const lp = f.local_port.value || '????';
    const ip = f.remote_ip.value || '0.0.0.0';
    const rp = f.remote_port.value || '????';
    document.getElementById('form-preview').textContent = 'ssh -L ' + lp + ':' + ip + ':' + rp;
  }
  document.getElementById('tunnel-form').addEventListener('input', updateFormPreview);

  // Toggles: flip data-on + sync the matching hidden input for form submit.
  document.querySelectorAll('.toggle').forEach(t => {
    t.addEventListener('click', () => {
      const on = t.getAttribute('data-on') === 'true' ? 'false' : 'true';
      t.setAttribute('data-on', on);
      const hidden = t.parentElement.querySelector('input[type=hidden]');
      if (hidden) hidden.value = (on === 'true') ? '1' : '0';
    });
  });

  // Delegate row edit/delete clicks (handlers are wired via HTMX too, but
  // we open the form for edit and confirm for delete in JS).
  document.body.addEventListener('click', (e) => {
    const editBtn = e.target.closest('[data-edit]');
    if (editBtn) { window.tnlxOpenForm(editBtn.getAttribute('data-edit')); return; }
  });

  // N → new tunnel (when not typing in a field)
  document.addEventListener('keydown', (e) => {
    const inField = e.target && ['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName);
    if (inField) return;
    if (e.key.toLowerCase() === 'n') {
      e.preventDefault();
      window.tnlxOpenForm(null);
    }
  });

  // Server can also close the form after a successful save by responding
  // with HX-Trigger: tnlx:formSaved.
  document.body.addEventListener('tnlx:formSaved', () => {
    document.getElementById('form').setAttribute('aria-hidden','true');
  });

  // ── Settings: live wiring ─────────────────────────────────────────────
  // Most settings are persisted via PATCH /api/config when the user
  // clicks Save. But several of them also have to TAKE EFFECT on the
  // current page without a reload.

  // Refresh interval: rewrite the hx-trigger on #status-table so polling
  // changes immediately. Also persist the choice as the body data attr so
  // the next tunnel start/stop computes the right value.
  window.tnlxSetInterval = function (s) {
    const el = document.getElementById('status-table');
    if (!el) return;
    el.setAttribute('hx-trigger', `every ${s}s, tnlx:refresh`);
    document.body.setAttribute('data-refresh-interval', String(s));
    if (window.htmx && htmx.process) htmx.process(el);
  };

  // Pause polling while the window is in the background. We do this by
  // briefly removing the trigger when the document hides and restoring
  // it when it shows again. Cheap, reversible, no extension needed.
  (function () {
    document.addEventListener('visibilitychange', () => {
      if (document.body.getAttribute('data-pause-on-blur') !== 'true') return;
      const el = document.getElementById('status-table');
      if (!el) return;
      const seconds = document.body.getAttribute('data-refresh-interval') || '5';
      if (document.hidden) el.setAttribute('hx-trigger', 'tnlx:refresh');
      else                 el.setAttribute('hx-trigger', `every ${seconds}s, tnlx:refresh`);
      if (window.htmx && htmx.process) htmx.process(el);
    });
  })();

  // Default env filter: applied at load IF the URL doesn't already carry
  // a ?group= choice. Persists via app_config.json/settings.default_group
  // and the template renders it onto data-default-group.
  (function () {
    const params = new URLSearchParams(location.search);
    if (params.get('group')) return;
    const def = document.body.getAttribute('data-default-group') || '';
    if (!def) return;
    window.tnlxSelectPill('env', def);
    // Trigger an HTMX swap so the table reloads filtered.
    const hidden = document.getElementById('env-group-hidden');
    if (hidden) hidden.value = def;
    htmx.trigger('#status-table', 'tnlx:refresh');
  })();

  // Confirm before delete: gate every "delete" button (data-confirm
  // attribute set/removed) according to the toggle. Re-applied after
  // every table swap because the buttons are replaced.
  function applyConfirmDelete() {
    const on = document.body.getAttribute('data-confirm-delete') === 'true';
    document.querySelectorAll('#status-table [hx-delete]').forEach(btn => {
      if (on) btn.setAttribute('hx-confirm', 'Delete ' + (btn.closest('tr')?.dataset.group || '?') + '/' + (btn.closest('tr')?.dataset.service || '?') + '?');
      else    btn.removeAttribute('hx-confirm');
      if (window.htmx && htmx.process) htmx.process(btn);
    });
  }
  document.body.addEventListener('htmx:afterSwap', (evt) => {
    if (evt.target && evt.target.id === 'status-table') applyConfirmDelete();
  });
  window.addEventListener('DOMContentLoaded', applyConfirmDelete);

  // Show latency column: class on <body> drives the CSS rule.
  window.tnlxToggleLatency = function (show) {
    document.body.classList.toggle('tnlx-no-latency', !show);
  };

  // Toggle widget: any element with [data-toggle="<key>"] flips state on
  // click. The matching hidden input (name=<key>, value=1|0) is updated
  // so the form submit ships the right value. Side-effect wiring (e.g.
  // tnlxToggleLatency, pause-on-blur attr) happens here so the change is
  // live BEFORE the user clicks Save.
  (function () {
    document.body.addEventListener('click', (e) => {
      const t = e.target.closest('[data-toggle]');
      if (!t) return;
      const on = t.getAttribute('data-on') !== 'true';
      t.setAttribute('data-on', on ? 'true' : 'false');
      const key = t.getAttribute('data-toggle');
      const hidden = t.parentElement.querySelector(`input[name="${key}"]`);
      if (hidden) hidden.value = on ? '1' : '0';
      if (key === 'show_latency')   window.tnlxToggleLatency(on);
      if (key === 'pause_on_blur')  document.body.setAttribute('data-pause-on-blur', on ? 'true' : 'false');
      if (key === 'confirm_delete') {
        document.body.setAttribute('data-confirm-delete', on ? 'true' : 'false');
        applyConfirmDelete();
      }
    });
  })();

document.querySelectorAll('[data-interval]').forEach(el => {
  el.addEventListener('change', () => window.tnlxSetInterval(Number(el.value)));
});
document.querySelectorAll('[data-action="env"],[data-action="state"]').forEach(el => {
  el.addEventListener('click', () => {
    const value = el.dataset.pillValue || '';
    window.tnlxSelectPill(el.dataset.action, value);
    if (el.dataset.action === 'state') window.tnlxFilterByState(value);
  });
});
document.body.addEventListener('htmx:afterRequest', event => {
  const el = event.detail.elt;
  if (!el.hasAttribute('data-refresh')) return;
  if (el.tagName === 'FORM') {
    if (!event.detail.successful) return;
    el.reset();
  }
  htmx.trigger('#status-table', 'tnlx:refresh');
});
document.querySelectorAll('[data-action="filter"]').forEach(el => {
  el.addEventListener('input', function () { window.tnlxFilterRows(this.value); });
});
document.querySelectorAll('[data-action="diagnose"]').forEach(el => {
  el.addEventListener('click', function () { document.getElementById('doctor').setAttribute('aria-hidden','false'); });
});
document.querySelectorAll('[data-action="settings"]').forEach(el => {
  el.addEventListener('click', function () { document.getElementById('settings').setAttribute('aria-hidden','false'); document.getElementById('form').setAttribute('aria-hidden','true'); });
});
document.querySelectorAll('[data-action="search"]').forEach(el => {
  el.addEventListener('input', function () { window.tnlxFilterRows(this.value); window.tnlxSyncQ(this.value); });
});
document.querySelectorAll('[data-action="add"]').forEach(el => {
  el.addEventListener('click', function () { window.tnlxOpenForm(null); });
});
document.querySelectorAll('[data-action="close-doctor"]').forEach(el => {
  el.addEventListener('click', function () { document.getElementById('doctor').setAttribute('aria-hidden','true'); });
});
document.querySelectorAll('[data-action="close-settings"]').forEach(el => {
  el.addEventListener('click', function () { document.getElementById('settings').setAttribute('aria-hidden','true'); });
});
document.querySelectorAll('[data-action="close-form"]').forEach(el => {
  el.addEventListener('click', function () { document.getElementById('form').setAttribute('aria-hidden','true'); });
});
