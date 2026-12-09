// Runs before each read's page scripts: a permission prompt would stop ego lite and hand the task to the user.
const QUIET_PERMISSIONS = `(() => {
  const denied = () => Promise.resolve("denied");
  try {
    if (window.Notification) {
      Object.defineProperty(Notification, "permission", { get: () => "denied" });
      Notification.requestPermission = denied;
    }
  } catch {}
  try {
    if (navigator.geolocation) {
      const refuse = (_found, failed) => failed && failed({ code: 1, message: "denied" });
      navigator.geolocation.getCurrentPosition = refuse;
      navigator.geolocation.watchPosition = (found, failed) => { refuse(found, failed); return 0; };
    }
  } catch {}
  try {
    if (window.PushManager)
      PushManager.prototype.subscribe = () => Promise.reject(new DOMException("denied", "NotAllowedError"));
  } catch {}
})();`;

function valuesAt(document, field) {
  let values = [document];
  for (const part of field.split(".")) {
    const many = part.endsWith("[]");
    const name = many ? part.slice(0, -2) : part;
    const next = [];
    for (const item of values) {
      if (!item || typeof item !== "object" || !Object.hasOwn(item, name))
        return null;
      const value = item[name];
      if (many && !Array.isArray(value)) return null;
      if (many) {
        if (value.length + next.length > 500) return null;
        next.push(...value);
      } else next.push(value);
    }
    values = next;
  }
  return values;
}

function selectedValues(document, field) {
  const values = valuesAt(document, field);
  if (
    !values?.length ||
    values.some((v) => !["string", "number", "boolean"].includes(typeof v))
  )
    return null;
  const text = values.join("\n").trim();
  return text && text.length <= 32000 ? text : null;
}

async function readVisible(page, input) {
  return page.evaluate(
    ({ selector, expectedUrl, chat }) => {
      const here = new URL(location.href);
      const expected = new URL(expectedUrl);
      const redirected = here.origin !== expected.origin ||
        here.pathname !== expected.pathname || here.search !== expected.search;
      const isVisible = (element) => element.checkVisibility({
        visibilityProperty: true, opacityProperty: true,
      }) && element.getClientRects().length > 0;
      const credentials = document.querySelectorAll(
        "input[type=password],input[autocomplete=one-time-code],input[autocomplete=username]",
      );
      const signIn = chat
        ? /(?:^|[/-])(?:log-?in|sign-?in|signin|session|sessions|auth|oauth2?|sso|servicelogin|accounts?)(?:$|[/.?-])/i
        : /(?:^|[/-])(?:login|sign-?in)(?:$|[/.])/i;
      if ([...credentials].some(isVisible) || (redirected && signIn.test(here.pathname)))
        return { auth: true };

      // A chat read takes the whole document; some sites ship markup that parses into two bodies.
      const nodes = chat ? [document.body].filter(Boolean) : document.querySelectorAll(selector);
      const region = nodes.length === 1 && isVisible(nodes[0]) ? nodes[0] : null;
      const challengeFrames = document.querySelectorAll(
        'iframe[src*="/recaptcha/"],iframe[src*="hcaptcha.com/"],iframe[src*="challenges.cloudflare.com/"]',
      );
      for (const frame of challengeFrames) {
        const url = new URL(frame.src);
        const provider =
          (["www.google.com", "www.recaptcha.net", "recaptcha.google.com"].includes(url.hostname)
            && /\/recaptcha\/(?:api2|enterprise)\/(?:anchor|bframe)$/.test(url.pathname)) ||
          ((url.hostname === "hcaptcha.com" || url.hostname.endsWith(".hcaptcha.com"))
            && url.pathname.endsWith("/hcaptcha.html")) ||
          (url.hostname === "challenges.cloudflare.com" && url.pathname.includes("/turnstile/"));
        const rect = frame.getBoundingClientRect();
        if (!provider || !isVisible(frame) || rect.width < 30 || rect.height < 30 ||
            url.searchParams.get("size") === "invisible" ||
            frame.closest('.grecaptcha-badge,[data-size="invisible"]')) continue;
        if (redirected || !region || frame.closest('dialog[open],[aria-modal="true"]'))
          return { captcha: true };
        if (!region.contains(frame)) continue;
        const secondary = frame.closest('aside,footer,[role="complementary"],[role="contentinfo"]');
        if (secondary && region.contains(secondary) && secondary !== region) continue;
        return { captcha: true };
      }
      // A schedule must keep reading the same address; a one-time chat read follows the site's own routing.
      if (redirected && !chat) return { auth: true };
      if (!(region instanceof HTMLElement)) return { error: true };
      const element = region;
      if (
        element instanceof HTMLCanvasElement &&
        /^canvas(?:$|[#.\[])/i.test(selector)
      ) {
        if (element.width * element.height > 4000000) return { error: true };
        try {
          const png = element.toDataURL("image/png");
          return png.length <= 1400000 ? { png } : { error: true };
        } catch {
          return { error: true };
        }
      }
      const text = element.innerText.trim();
      if (chat && text) return { text: text.slice(0, 32000), truncated: text.length > 32000, finalUrl: here.href };
      return text && text.length <= 32000 ? { text } : { error: true };
    },
    { selector: input.selector, expectedUrl: input.url, chat: input.mode === "chat" },
  );
}

async function semanticText(page, visible, input) {
  // Read the chosen element's accessibility subtree. Keep the exact visible projection as the boundary.
  try {
    const { root } = await page.cdp("DOM.getDocument", { depth: 0 });
    const { nodeId } = await page.cdp("DOM.querySelector", {
      nodeId: root.nodeId,
      selector: input.selector,
    });
    const { nodes } = await page.cdp("Accessibility.queryAXTree", {
      nodeId,
      role: "StaticText",
    });
    const parts = nodes
      .filter((n) => !n.ignored)
      .map((n) => n.name?.value)
      .filter((v) => typeof v === "string" && v.trim());
    const text = parts.join("\n").trim();
    const collapse = (value) => value.replace(/\s+/g, " ").trim();
    if (
      text &&
      text.length <= 32000 &&
      collapse(text) === collapse(visible.text)
    )
      return { text };
  } catch {
    /* Pages without an accessible subtree still have the verified visible text. */
  }
  return visible;
}

async function responseField(page, scope, input) {
  // The owner authorized this exact same-origin response. Only page-initiated requests are observed.
  await page.cdp("Network.enable", {
    maxTotalBufferSize: 1000000,
    maxResourceBufferSize: 200000,
  });
  try {
    await page.events();
    await page.reload();
    await page.waitForLoadState();
    const visible = await readVisible(page, input);
    if (!visible.text) return visible.auth || visible.captcha ? visible : { error: true };
    const path = new URL(scope.path, input.url).href;
    const events = await page.events();
    const navigation = events.findLast(
      (e) =>
        e.method === "Network.responseReceived" &&
        e.params.type === "Document" &&
        e.params.response.url === input.url,
    );
    if (!navigation) return { error: true };
    const matches = events.filter(
      (e) =>
        e.params?.loaderId === navigation.params.loaderId &&
        e.method === "Network.responseReceived" &&
        ["XHR", "Fetch"].includes(e.params.type) &&
        e.params.response.url === path &&
        e.params.response.status === 200 &&
        /json/i.test(e.params.response.mimeType),
    );
    if (matches.length !== 1) return { error: true };
    const { body, base64Encoded } = await page.cdp("Network.getResponseBody", {
      requestId: matches[0].params.requestId,
    });
    if (typeof body !== "string" || body.length > 270000)
      return { error: true };
    const json = base64Encoded
      ? new TextDecoder("utf-8", { fatal: true }).decode(
          Buffer.from(body, "base64"),
        )
      : body;
    if (json.length > 200000) return { error: true };
    const data = JSON.parse(json);
    if (scope.account_field) {
      const account = valuesAt(data, scope.account_field)?.[0];
      if (
        typeof scope.expected_account !== "string" ||
        typeof account !== "string" ||
        account.trim() !== scope.expected_account
      ) return { scopeMismatch: true };
    }
    return { text: selectedValues(data, scope.field) };
  } finally {
    await page.cdp("Network.disable");
  }
}

// Script-rendered pages keep changing after load: a chat read waits until two reads 0.5 s apart
// agree, for at most 6 s and never past the capture deadline.
async function settledVisible(page, input) {
  const until = Math.min(Date.now() + 6000, (input.deadline ?? Date.now() + 45000) - 8000);
  let last = null;
  for (;;) {
    const current = await readVisible(page, input).catch(() => null);
    if (current?.auth || current?.captcha) return current;
    if (current?.text && last?.text?.length === current.text.length && last.finalUrl === current.finalUrl)
      return current;
    if (Date.now() + 500 > until) return current ?? last ?? { error: true };
    last = current;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
}

async function inspectPage(page, input) {
  let result = input.mode === "chat" ? await settledVisible(page, input) : await readVisible(page, input);
  if (input.responseScope && !result.auth && !result.captcha)
    result = result.text
      ? await responseField(page, input.responseScope, input)
      : { error: true };
  else if (result.text && input.mode !== "chat") result = await semanticText(page, result, input);
  if (result.auth) return { status: "WAITING_AUTH" };
  if (result.captcha) return { status: input.skipCaptcha ? "SKIPPED_CAPTCHA" : "WAITING_CAPTCHA" };
  if (result.scopeMismatch) return { status: "SCOPE_MISMATCH" };
  if (result.text) {
    const out = {
      status: "COLLECTED",
      text: result.text,
      ...(result.truncated ? { truncated: true } : {}),
      ...(result.finalUrl ? { finalUrl: result.finalUrl } : {}),
    };
    if (input.captureScreenshot && input.mode !== "chat") {
      Object.assign(out, await captureScopedScreenshot(page, input));
    }
    return out;
  }
  if (result.png) return { status: "CANVAS_READY", png: result.png };
  return { status: "INCOMPLETE" };
}

async function captureScopedScreenshot(page, input) {
  // Capture only the authorized selector bounds + visible text/media coordinates for local redaction.
  try {
    // Fail closed if any open or closed Shadow DOM exists in the document (CDP pierces closed roots).
    const domDoc = await page.cdp("DOM.getDocument", { depth: -1, pierce: true });
    const hasShadowRoot = (node) => {
      if (!node || typeof node !== "object") return false;
      if (Array.isArray(node.shadowRoots) && node.shadowRoots.length > 0) return true;
      if (Array.isArray(node.children) && node.children.some(hasShadowRoot)) return true;
      return false;
    };
    if (!domDoc?.root || hasShadowRoot(domDoc.root)) {
      return { screenshotError: true };
    }

    const meta = await page.evaluate(
      ({ selector, expectedUrl }) => {
        const here = new URL(location.href);
        const expected = new URL(expectedUrl);
        if (
          here.origin !== expected.origin ||
          here.pathname !== expected.pathname ||
          here.search !== expected.search
        )
          return { error: true };
        if (window.visualViewport && Math.abs(window.visualViewport.scale - 1) > 0.01) {
          return { error: true };
        }
        const isVisible = (element) =>
          element.checkVisibility({ visibilityProperty: true, opacityProperty: true }) &&
          element.getClientRects().length > 0;
        const isRendered = (element) => {
          for (let cur = element; cur && cur.nodeType === Node.ELEMENT_NODE; cur = cur.parentElement) {
            if (getComputedStyle(cur).display === "none") return false;
          }
          return true;
        };
        const credentials = document.querySelectorAll(
          "input[type=password],input[autocomplete=one-time-code],input[autocomplete=username]",
        );
        if ([...credentials].some(isVisible)) return { error: true };
        const nodes = document.querySelectorAll(selector);
        if (nodes.length !== 1 || !(nodes[0] instanceof HTMLElement) || !isVisible(nodes[0]))
          return { error: true };
        const region = nodes[0];
        for (let cur = region; cur && cur.nodeType === Node.ELEMENT_NODE; cur = cur.parentElement) {
          const z = getComputedStyle(cur).zoom;
          if (z && z !== "1" && z !== "normal") return { error: true };
        }
        region.scrollIntoView({ behavior: "instant", block: "nearest", inline: "nearest" });
        const box = region.getBoundingClientRect();
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        // Require the entire scope to fit within the current visible viewport so captureBeyondViewport
        // is never needed (preventing vh/fixed layout reflow and clipped text mismatches).
        if (box.left < 0 || box.top < 0 || box.right > vw || box.bottom > vh) {
          return { error: true };
        }
        const clipX = Math.max(0, Math.floor(box.left + window.scrollX));
        const clipY = Math.max(0, Math.floor(box.top + window.scrollY));
        const clipRight = Math.min(
          Math.floor(vw + window.scrollX),
          Math.ceil(box.right + window.scrollX),
          clipX + 1280,
        );
        const clipBottom = Math.min(
          Math.floor(vh + window.scrollY),
          Math.ceil(box.bottom + window.scrollY),
          clipY + 2400,
        );
        const width = clipRight - clipX;
        const height = clipBottom - clipY;
        if (width < 2 || height < 2 || width * height > 4000000) return { error: true };
        const dpr = Math.max(1, Number(window.devicePixelRatio) || 1);
        const originLeft = clipX - window.scrollX;
        const originTop = clipY - window.scrollY;
        const clip = {
          x: clipX,
          y: clipY,
          width,
          height,
          scale: Math.min(1, 1 / dpr),
        };
        const toClipRect = (r) => {
          const x0 = Math.max(0, r.left - originLeft);
          const y0 = Math.max(0, r.top - originTop);
          const x1 = Math.min(width, r.right - originLeft);
          const y1 = Math.min(height, r.bottom - originTop);
          if (x1 <= x0 || y1 <= y0) return null;
          return [
            Math.round(x0 * 10) / 10,
            Math.round(y0 * 10) / 10,
            Math.round((x1 - x0) * 10) / 10,
            Math.round((y1 - y0) * 10) / 10,
          ];
        };

        // Fail closed when Shadow DOM or CSS generated/replaced content could render unwalkable PII.
        const ignoredPseudo = new Set([
          "",
          "none",
          "normal",
          '""',
          "''",
          "no-open-quote",
          "no-close-quote",
        ]);
        const ignoredElemContent = new Set(["", "none", "normal"]);
        const safeListTypes = new Set([
          "none",
          "disc",
          "circle",
          "square",
          "decimal",
          "decimal-leading-zero",
          "lower-alpha",
          "upper-alpha",
          "lower-roman",
          "upper-roman",
        ]);
        const hasUnsafePseudo = (element) => {
          for (const pseudo of ["::before", "::after", "::marker"]) {
            const content = getComputedStyle(element, pseudo).content;
            if (content && !ignoredPseudo.has(content.trim())) return true;
          }
          return false;
        };
        const opaqueRects = [];
        const opaqueTags = new Set([
          "IMG",
          "SVG",
          "CANVAS",
          "IFRAME",
          "VIDEO",
          "INPUT",
          "TEXTAREA",
          "SELECT",
          "OBJECT",
          "EMBED",
        ]);
        const regionElements = [region, ...region.querySelectorAll("*")];
        for (const el of regionElements) {
          if (!isRendered(el)) continue;
          const style = getComputedStyle(el);
          const contentsDisplay = style.display === "contents";
          if (!contentsDisplay && !isVisible(el)) continue;
          if (el.shadowRoot || el.tagName.includes("-")) {
            return { error: true };
          }
          if (hasUnsafePseudo(el)) {
            return { error: true };
          }
          if (style.content && !ignoredElemContent.has(style.content.trim())) {
            return { error: true };
          }
          if (style.display === "list-item" && !safeListTypes.has(style.listStyleType)) {
            return { error: true };
          }
          if (contentsDisplay) continue;
          const hasBgMedia =
            (style.backgroundImage && style.backgroundImage !== "none" && style.backgroundImage.includes("url(")) ||
            (style.borderImageSource && style.borderImageSource !== "none") ||
            (style.listStyleImage && style.listStyleImage !== "none") ||
            (style.maskImage && style.maskImage !== "none" && style.maskImage.includes("url(")) ||
            (style.webkitMaskImage &&
              style.webkitMaskImage !== "none" &&
              style.webkitMaskImage.includes("url("));
          const tag = el.tagName.toUpperCase();
          if (tag === "SVG" && (style.overflowX === "visible" || style.overflowY === "visible")) {
            return { error: true };
          }
          if (opaqueTags.has(tag) || hasBgMedia) {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) continue;
            const clipped = toClipRect(r);
            if (!clipped) continue;
            if (opaqueRects.length >= 512) return { error: true };
            opaqueRects.push(clipped);
          }
        }

        // Mask any visible element outside region that overlaps the captured clip area, regardless
        // of CSS positioning (covers fixed/sticky/absolute, negative margins, transforms, height-0 wrappers).
        const skipOverlayTags = new Set(["HTML", "BODY", "HEAD", "SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE"]);
        for (const el of document.querySelectorAll("*")) {
          if (el === region || region.contains(el) || el.contains(region)) continue;
          if (skipOverlayTags.has(el.tagName.toUpperCase()) || !isRendered(el)) continue;
          const st = getComputedStyle(el);
          if (st.display !== "contents" && !isVisible(el)) continue;
          const r = el.getBoundingClientRect();
          const clipped = toClipRect(r);
          if (!clipped) {
            if (st.display === "contents" && hasUnsafePseudo(el)) return { error: true };
            continue;
          }
          if (hasUnsafePseudo(el)) return { error: true };
          if (opaqueRects.length >= 512) return { error: true };
          opaqueRects.push(clipped);
        }

        const blockTags = new Set([
          "ADDRESS", "ARTICLE", "ASIDE", "BLOCKQUOTE", "DD", "DIV", "DL", "DT",
          "FIELDSET", "FIGCAPTION", "FIGURE", "FOOTER", "FORM", "H1", "H2", "H3",
          "H4", "H5", "H6", "HEADER", "HR", "LI", "MAIN", "NAV", "OL", "P", "PRE",
          "SECTION", "TABLE", "TBODY", "TD", "TFOOT", "TH", "THEAD", "TR", "UL",
        ]);
        const skipTextParents = new Set([
          "SCRIPT",
          "STYLE",
          "NOSCRIPT",
          "TEMPLATE",
          "OPTION",
          "SELECT",
          "SVG",
          "TEXTAREA",
        ]);
        const blockIds = new WeakMap();
        let nextBlockId = 1;
        const blockOf = (el) => {
          let cur = el;
          while (cur && cur !== region && !blockTags.has(cur.tagName)) cur = cur.parentElement;
          const anchor = cur || region;
          let id = blockIds.get(anchor);
          if (!id) {
            id = nextBlockId++;
            blockIds.set(anchor, id);
          }
          return id;
        };
        const segments = [];
        const walker = document.createTreeWalker(
          region,
          NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
        );
        let node;
        let prevBlock = null;
        let pendingSpace = false;
        let forceBreak = false;
        while ((node = walker.nextNode())) {
          if (node.nodeType === Node.ELEMENT_NODE) {
            if (node.tagName === "BR") {
              forceBreak = true;
              pendingSpace = false;
            }
            continue;
          }
          const parent = node.parentElement;
          if (!parent || skipTextParents.has(parent.tagName.toUpperCase()) || !isVisible(parent))
            continue;
          if (parent.closest("svg,select,textarea,noscript,template")) continue;
          const raw = node.nodeValue || "";
          if (!raw) continue;
          const block = blockOf(parent);
          if (prevBlock !== null && block !== prevBlock) pendingSpace = false;
          if (!/\S/.test(raw)) {
            if (prevBlock === block) pendingSpace = true;
            continue;
          }
          const tokenRe = /\S+/g;
          let match;
          while ((match = tokenRe.exec(raw))) {
            if (segments.length >= 4000) return { error: true };
            const range = document.createRange();
            range.setStart(node, match.index);
            range.setEnd(node, match.index + match[0].length);
            const rects = [...range.getClientRects()]
              .filter((r) => r.width > 0 && r.height > 0)
              .map(toClipRect)
              .filter((r) => r !== null);
            if (rects.length) {
              const hasLeadingWs = match.index > 0 || pendingSpace;
              const gap =
                prevBlock === null
                  ? ""
                  : forceBreak || block !== prevBlock
                    ? "\n"
                    : hasLeadingWs
                      ? " "
                      : "";
              segments.push({ text: match[0], gap, rects });
              prevBlock = block;
              pendingSpace = false;
              forceBreak = false;
            }
          }
          if (/\s$/.test(raw)) pendingSpace = true;
        }
        return {
          clip,
          clipped: false,
          preState: {
            left: box.left,
            top: box.top,
            width: box.width,
            height: box.height,
            scrollX: window.scrollX,
            scrollY: window.scrollY,
          },
          visibleText: region.innerText.trim(),
          segments,
          opaqueRects,
        };
      },
      { selector: input.selector, expectedUrl: input.url },
    );
    if (!meta || meta.error) return { screenshotError: true };
    const shot = await page.cdp("Page.captureScreenshot", {
      format: "png",
      fromSurface: true,
      clip: meta.clip,
    });
    if (!shot || typeof shot.data !== "string" || shot.data.length > 2800000)
      return { screenshotError: true };

    // Post-capture stability check: reject if layout/scroll/text shifted between measurement and shot.
    const stable = await page.evaluate(
      ({ selector, preState, visibleText }) => {
        const nodes = document.querySelectorAll(selector);
        if (nodes.length !== 1 || !(nodes[0] instanceof HTMLElement)) return false;
        const r = nodes[0].getBoundingClientRect();
        return (
          Math.abs(r.left - preState.left) <= 0.5 &&
          Math.abs(r.top - preState.top) <= 0.5 &&
          Math.abs(r.width - preState.width) <= 0.5 &&
          Math.abs(r.height - preState.height) <= 0.5 &&
          window.scrollX === preState.scrollX &&
          window.scrollY === preState.scrollY &&
          nodes[0].innerText.trim() === visibleText
        );
      },
      { selector: input.selector, preState: meta.preState, visibleText: meta.visibleText },
    );
    if (!stable) return { screenshotError: true };

    const payload = {
      screenshot: shot.data,
      screenshotMeta: {
        width: meta.clip.width,
        height: meta.clip.height,
        clipped: meta.clipped,
        visibleText: meta.visibleText,
        segments: meta.segments,
        opaqueRects: meta.opaqueRects,
      },
    };
    // Keep the combined JSON well below the 3.5 MB browser-adapter IPC cap so screenshots never
    // abort the text capture itself.
    if (Buffer.byteLength(JSON.stringify(payload), "utf8") > 2900000) {
      return { screenshotError: true };
    }
    return payload;
  } catch {
    return { screenshotError: true };
  }
}

export { inspectPage, QUIET_PERMISSIONS };

