/* Zepto search crawler - paste into the DevTools console on https://www.zepto.com
 *
 * Zepto only accepts API calls from the browser that holds your session, so this runs there.
 * It calls Zepto's JSON API directly; it never clicks, scrolls or reads the page.
 *
 * Steps:
 *  1. Paste this, then do one normal search on the site (we copy the headers it sends).
 *  2. For each address, ask Zepto which store delivers there.
 *  3. Search the 10 keywords at that store, a couple of pages each.
 *  4. Download everything as one JSON file for `python zepto_crawler.py import-browser`.
 * Cookies and session headers are never written to the file.
 */
(() => {
  // What to crawl
  const LOCALITIES = {            // map point for each address
    Koramangala: [12.9352156, 77.6199608],
    Whitefield: [12.9860, 77.7300],
    Yelahanka: [13.1005, 77.5960],
  };
  const KEYWORDS = ["protein bar", "peanut butter", "greek yogurt", "cold coffee", "energy drink",
    "dark chocolate", "muesli", "ice cream", "chips", "paneer"];
  const MAX_PAGES = 2;            // 30 products per page
  const GAP_MS = [1500, 2500];    // wait 1.5-2.5s between calls

  // Small helpers: waiting, ids and logging
  const API = "https://bff-gateway.zepto.com";
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const gap = () => sleep(GAP_MS[0] + Math.random() * (GAP_MS[1] - GAP_MS[0]));
  const uuid = () => crypto.randomUUID();
  const LOG = (window.__zeptoLog = []);
  const stamp = () => new Date().toISOString().slice(11, 19);
  const log = (msg, css = "") => { LOG.push(stamp() + " " + msg); console.log("%c[zepto] " + msg, css); };
  const warn = msg => { LOG.push(stamp() + " WARN " + msg); console.warn("[zepto] " + msg); };
  const fail = msg => { LOG.push(stamp() + " ERROR " + msg); console.error("[zepto] " + msg); };
  const saveLog = () => {             // download the log as a text file
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([LOG.join("\r\n")], { type: "text/plain" }));
    a.download = `zepto_log_${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}.txt`;
    document.body.appendChild(a); a.click(); a.remove();
  };
  let captured = null;

  // ---- 1. Copy the headers from the site's own search request
  // We briefly wrap the browser's request functions, note the first search call, then put them back.
  const isSearch = (u, m) => /\/user-search-service\/api\/v3\/search$/.test(String(u).split("?")[0]) && String(m).toUpperCase() === "POST";
  const XO = XMLHttpRequest.prototype.open, XH = XMLHttpRequest.prototype.setRequestHeader, XS = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u) { this.__z = { m, u, h: {} }; return XO.apply(this, arguments); };
  XMLHttpRequest.prototype.setRequestHeader = function (k, v) { if (this.__z) this.__z.h[k.toLowerCase()] = v; return XH.apply(this, arguments); };
  XMLHttpRequest.prototype.send = function (b) {
    if (this.__z && !captured && isSearch(this.__z.u, this.__z.m)) captured = { url: this.__z.u, headers: this.__z.h, body: b };
    return XS.apply(this, arguments);
  };
  const F = window.fetch;
  window.fetch = function (input, init = {}) {
    const u = typeof input === "string" ? input : input.url, m = init.method || (input.method ?? "GET");
    if (!captured && isSearch(u, m)) {
      const h = {}; new Headers(init.headers || (input.headers ?? {})).forEach((v, k) => (h[k.toLowerCase()] = v));
      captured = { url: u, headers: h, body: init.body };
    }
    return F.apply(this, arguments);
  };
  const unhook = () => { XMLHttpRequest.prototype.open = XO; XMLHttpRequest.prototype.setRequestHeader = XH; XMLHttpRequest.prototype.send = XS; window.fetch = F; };

  // ---- 2. Make one API call; retry up to 5 times on rate limits, server errors or network errors
  async function call(method, url, headers, body) {
    for (let attempt = 1; attempt <= 5; attempt++) {
      let err = "";
      try {
        const h = { ...headers, request_id: uuid(), requestid: uuid() };
        const r = await F(url, { method, headers: h, body: body && JSON.stringify(body), credentials: "include" });
        if (r.headers.get("x-amzn-waf-action")) err = "WAF challenge";               // bot check
        else if (r.ok) return { status: r.status, data: await r.json() };            // success
        else if (r.status === 429 || r.status >= 500) {                             // busy: wait, retry
          err = "HTTP " + r.status; const ra = +r.headers.get("retry-after"); if (ra) await sleep(ra * 1000);
        } else return { status: r.status, data: null, error: "HTTP " + r.status + " " + (await r.text()).slice(0, 200) };
      } catch (e) { err = String(e); }
      // Wait longer after each failure (2s, 4s, 8s...)
      const back = Math.min(60000, 1000 * 2 ** attempt) + Math.random() * 1000;
      warn(`${method} ${url.split("?")[0].split("/").slice(-2).join("/")}: ${err}; retry ${attempt}/5 in ${(back / 1000).toFixed(0)}s`);
      await sleep(back);
    }
    return { status: 0, data: null, error: "gave up after 5 tries" };
  }

  // ---- 3. Set the delivery location: ask which store serves this lat/lng
  // Returns the store id plus the store headers every search must carry.
  async function storeFor(lat, lng, base) {
    const q = new URLSearchParams({
      latitude: lat, longitude: lng, page_type: "HOME", version: "v2",
      show_new_eta_banner: "true", page_size: "3", enforce_platform_type: "DESKTOP"
    });
    const h = { ...base }; delete h["content-type"];
    const r = await call("GET", `${API}/lms/api/v2/get_page?${q}`, h);
    const ssr = r.data && r.data.storeServiceableResponse;
    if (!ssr || !ssr.serviceable || !ssr.storeId) return { error: r.error || "not serviceable: " + JSON.stringify(ssr) };
    // Main + backup store and their delivery times, sent with each search
    const svc = (r.data.storeServiceableInfo || {}).storeServiceability || {};
    const etas = {};
    for (const [id, v] of Object.entries(svc.data || {})) if (/PRIMARY|SECONDARY/.test(v.type)) etas[id] = v.eta;
    const ids = [ssr.storeId, ...(ssr.secondaryStoreIds || [])];
    return {
      store_id: ssr.storeId, store_name: (r.data.storeDetailsResponse || {}).name || null,
      headers: {
        store_id: ssr.storeId, storeid: ssr.storeId, store_ids: ids.join(","),
        store_etas: JSON.stringify(etas), store_serviceability: JSON.stringify(svc)
      },
    };
  }

  // Count the product cards in a search response (results live in SEARCHED_PRODUCTS_* widgets)
  const countProducts = d => (d.layout || []).filter(w => String(w.widgetName || "").startsWith("SEARCHED_PRODUCTS"))
    .reduce((n, w) => n + ((((w.data || {}).resolver || {}).data || {}).items?.length || 0), 0);

  // Download the results as a JSON file
  function download(obj) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(obj)], { type: "application/json" }));
    a.download = `zepto_crawl_${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}.json`;
    document.body.appendChild(a); a.click(); a.remove();
  }

  // ---- 4. The crawl itself
  async function run() {
    unhook();
    const base = { ...captured.headers, "content-type": "application/json" };
    const userSessionId = (() => { try { return JSON.parse(captured.body).userSessionId; } catch { return uuid(); } })();
    log("captured the app's search headers. Sending ONE test search...", "color:#0a0");

    // One test search first, so we stop early if the session doesn't work
    const test = await call("POST", captured.url, base, { query: "peanut butter", pageNumber: 0, mode: "SHOW_ALL_RESULTS", userSessionId });
    if (!test.data || !Array.isArray(test.data.layout)) {
      fail(`TEST FAILED: ${test.error || test.status}`);
      saveLog();
      return;
    }
    log(`TEST OK (${countProducts(test.data)} products). Crawling 3 localities x ${KEYWORDS.length} keywords...`, "color:#0a0");

    const out = { source: "zepto_console_crawler.js", endpoint: captured.url, started_at: new Date().toISOString(), localities: {}, pages: [] };
    for (const [loc, [lat, lng]] of Object.entries(LOCALITIES)) {
      // Find the store for this address (skip the address if it fails)
      await gap();
      const st = await storeFor(lat, lng, base);
      if (st.error) { fail(`${loc}: could not set location - ${st.error}`); out.localities[loc] = { lat, lng, error: st.error }; continue; }
      out.localities[loc] = { lat, lng, store_id: st.store_id, store_name: st.store_name };
      log(`${loc}: store ${st.store_id} (${st.store_name})`, "color:#06f;font-weight:bold");
      const h = { ...base, ...st.headers };

      // Search each keyword page by page; failed pages are recorded, not skipped silently
      for (const kw of KEYWORDS) {
        for (let p = 0; p < MAX_PAGES; p++) {
          await gap();
          const body = { query: kw, pageNumber: p, mode: "SHOW_ALL_RESULTS", userSessionId };
          const r = await call("POST", captured.url, h, body);
          const ok = r.data && Array.isArray(r.data.layout);
          const n = ok ? countProducts(r.data) : 0;
          out.pages.push({
            locality: loc, store_id: st.store_id, keyword: kw, page: p, status: r.status,
            error: ok ? null : (r.error || "no layout"), crawled_at: new Date().toISOString(),
            request: body, response: ok ? r.data : null
          });
          log(`${loc} | ${kw} | page ${p}: ${ok ? n + " products" : "FAILED " + (r.error || "")}`);
          if (!ok || !n || r.data.hasReachedEnd) break;   // no more pages
        }
      }
    }

    // Save the data and the log
    out.finished_at = new Date().toISOString();
    download(out);
    const failed = out.pages.filter(x => !x.response).length;
    log(`DONE: ${out.pages.length} pages, ${failed} failed. Data + log files downloaded to your Downloads folder.`, "color:#0a0;font-weight:bold");
    saveLog();
  }

  // Wait for the user's search to be captured, then start
  log("Ready. Now type any keyword in Zepto's search box and press Enter.", "color:#06f;font-weight:bold");
  const wait = setInterval(() => {
    if (captured) { clearInterval(wait); run().catch(e => { fail("CRASH " + (e && e.stack || e)); saveLog(); }); }
  }, 300);
})();
