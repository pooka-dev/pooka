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
      const hasEffectiveZeroOpacity = (element) => {
        for (let cur = element; cur && cur.nodeType === Node.ELEMENT_NODE; cur = cur.parentElement) {
          const cs = getComputedStyle(cur);
          if (cs.display !== "contents" && cs.opacity === "0") return true;
        }
        return false;
      };
      const isVisible = (element) =>
        element.checkVisibility({ visibilityProperty: true, opacityProperty: false }) &&
        !hasEffectiveZeroOpacity(element) &&
        element.getClientRects().length > 0;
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
        if (typeof CSS !== "undefined" && CSS.highlights && CSS.highlights.size > 0) {
          return { error: true };
        }
        const activeSel = window.getSelection?.();
        if (activeSel && !activeSel.isCollapsed && activeSel.rangeCount > 0) {
          return { error: true };
        }
        for (const ctrl of document.querySelectorAll("input,textarea")) {
          if (
            typeof ctrl.selectionStart === "number" &&
            typeof ctrl.selectionEnd === "number" &&
            ctrl.selectionStart !== ctrl.selectionEnd
          ) {
            return { error: true };
          }
        }
        const navName = performance.getEntriesByType?.("navigation")?.[0]?.name || "";
        if (
          (location.href && location.href.includes(":~:")) ||
          (location.hash && location.hash.includes(":~:")) ||
          navName.includes(":~:")
        ) {
          return { error: true };
        }
        const hasEffectiveZeroOpacity = (element) => {
          for (
            let cur = element;
            cur && cur.nodeType === Node.ELEMENT_NODE;
            cur = cur.parentElement
          ) {
            const cs = getComputedStyle(cur);
            if (
              cs.display !== "contents" &&
              cs.display !== "table-column" &&
              cs.display !== "table-column-group" &&
              cs.opacity === "0"
            ) {
              return true;
            }
          }
          return false;
        };
        const isBoxOpaque = (element) =>
          element.checkVisibility({ visibilityProperty: false, opacityProperty: false }) &&
          !hasEffectiveZeroOpacity(element);
        const isVisible = (element) =>
          element.checkVisibility({ visibilityProperty: true, opacityProperty: false }) &&
          !hasEffectiveZeroOpacity(element) &&
          element.getClientRects().length > 0;
        const sizeContainmentDisplays = new Set([
          "block",
          "inline-block",
          "flow-root",
          "list-item",
          "flow-root list-item",
          "inline flow-root list-item",
          "flex",
          "inline-flex",
          "grid",
          "inline-grid",
          "table",
          "inline-table",
          "table-caption",
          "-webkit-box",
          "-webkit-inline-box",
        ]);
        const isDetailsBodyHidden = (detailsEl) => {
          if (detailsEl.open) return false;
          const ps = getComputedStyle(detailsEl, "::details-content");
          return (
            ps.display === "none" ||
            (ps.contentVisibility === "hidden" && sizeContainmentDisplays.has(ps.display))
          );
        };
        const isRendered = (element) => {
          for (
            let cur = element, isAnc = false;
            cur && cur.nodeType === Node.ELEMENT_NODE;
            cur = cur.parentElement, isAnc = true
          ) {
            const cs = getComputedStyle(cur);
            if (cs.display === "none") return false;
            if (
              isAnc &&
              cur instanceof HTMLElement &&
              cs.contentVisibility === "hidden" &&
              sizeContainmentDisplays.has(cs.display)
            ) {
              return false;
            }
            const parent = cur.parentElement;
            if (parent && parent instanceof HTMLDetailsElement && isDetailsBodyHidden(parent)) {
              let firstSummary = null;
              for (const ch of parent.children) {
                if (ch instanceof HTMLElement && ch.tagName === "SUMMARY") {
                  firstSummary = ch;
                  break;
                }
              }
              if (cur !== firstSummary) return false;
            }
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
        const vpEl =
          document.scrollingElement ||
          (document.compatMode === "BackCompat" && document.body
            ? document.body
            : document.documentElement);
        if (window.visualViewport && Math.abs((window.visualViewport.scale || 1) - 1) > 0.01) {
          return { error: true };
        }
        const vvW = window.visualViewport ? window.visualViewport.width : window.innerWidth;
        const vvH = window.visualViewport ? window.visualViewport.height : window.innerHeight;
        const vw = Math.min(vpEl.clientWidth || window.innerWidth, vvW, window.innerWidth);
        const vh = Math.min(vpEl.clientHeight || window.innerHeight, vvH, window.innerHeight);
        // Require the entire scope to fit within the scrollbar-free visible viewport so
        // captureBeyondViewport is never needed and viewport scrollbars stay outside clip.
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
          const rx0 = Math.floor(x0 * 10) / 10;
          const ry0 = Math.floor(y0 * 10) / 10;
          const rw = Math.ceil((x1 - rx0) * 10) / 10;
          const rh = Math.ceil((y1 - ry0) * 10) / 10;
          return [rx0, ry0, rw, rh];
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
          "lower-latin",
          "upper-latin",
          "lower-roman",
          "upper-roman",
          "lower-greek",
          "hangul",
          "hangul-consonant",
          "korean-hangul-formal",
          "korean-hanja-informal",
          "korean-hanja-formal",
          "cjk-decimal",
          "cjk-ideographic",
          "cjk-earthly-branch",
          "cjk-heavenly-stem",
          "hiragana",
          "katakana",
          "hiragana-iroha",
          "katakana-iroha",
          "simp-chinese-informal",
          "simp-chinese-formal",
          "trad-chinese-informal",
          "trad-chinese-formal",
          "armenian",
          "georgian",
          "hebrew",
          "disclosure-closed",
          "disclosure-open",
        ]);
        const isStyleVisible = (style) =>
          style.visibility !== "hidden" &&
          style.visibility !== "collapse" &&
          (style.display === "contents" || style.opacity !== "0") &&
          style.display !== "none";
        const isListItem = (style) => style.display.split(/\s+/).includes("list-item");
        const hasUrlClipPath = (style) =>
          Boolean(
            (style.clipPath && style.clipPath !== "none" && style.clipPath.includes("url(")) ||
              (style.webkitClipPath &&
                style.webkitClipPath !== "none" &&
                style.webkitClipPath.includes("url(")),
          );
        const hasCssImageFunc = (raw) =>
          Boolean(raw && raw !== "none" && /(?:url|paint)\(/i.test(raw));
        const hasMaskMediaStyle = (style) =>
          Boolean(
            hasCssImageFunc(style.maskImage) ||
              hasCssImageFunc(style.webkitMaskImage) ||
              (style.webkitMaskBoxImageSource && style.webkitMaskBoxImageSource !== "none") ||
              (style.maskBorderSource && style.maskBorderSource !== "none"),
          );
        const hasBgMediaStyle = (style) =>
          Boolean(
            hasCssImageFunc(style.backgroundImage) ||
              (style.borderImageSource && style.borderImageSource !== "none") ||
              (isListItem(style) && style.listStyleImage && style.listStyleImage !== "none") ||
              hasMaskMediaStyle(style) ||
              hasUrlClipPath(style) ||
              (style.filter && style.filter !== "none" && style.filter.includes("url(")) ||
              (style.backdropFilter &&
                style.backdropFilter !== "none" &&
                style.backdropFilter.includes("url(")) ||
              (style.webkitBackdropFilter &&
                style.webkitBackdropFilter !== "none" &&
                style.webkitBackdropFilter.includes("url(")),
          );
        const filterExpansionPad = (raw, allowBlur) => {
          if (!raw || raw === "none") return 0;
          let pad = 0;
          let i = 0;
          while (i < raw.length) {
            while (i < raw.length && /\s/.test(raw[i])) i++;
            if (i >= raw.length) break;
            const nameStart = i;
            while (i < raw.length && /[a-z0-9_-]/i.test(raw[i])) i++;
            const name = raw.slice(nameStart, i).toLowerCase();
            if (raw[i] !== "(") return Infinity;
            i++;
            const argStart = i;
            let depth = 1;
            while (i < raw.length && depth > 0) {
              if (raw[i] === "(") depth++;
              else if (raw[i] === ")") depth--;
              i++;
            }
            if (depth !== 0) return Infinity;
            const args = raw.slice(argStart, i - 1).trim();
            if (name === "url") return Infinity;
            if (name === "blur") {
              if (!allowBlur) {
                const m = /^([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?)(px)?$/i.exec(args);
                if (!m) return Infinity;
                const val = Math.abs(Number(m[1]));
                if (!Number.isFinite(val)) return Infinity;
                if (val > 0 && !m[2]) return Infinity;
                pad += Math.ceil(3 * val);
              }
            } else if (name === "drop-shadow") {
              const stripped = args.replace(/[a-z-]+\([^)]*\)/gi, " ");
              const pxMatches = [
                ...stripped.matchAll(/([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?)px/gi),
              ];
              if (!pxMatches.length) {
                if (/^(?:0(?:\s+0)*)$/.test(stripped.trim())) continue;
                return Infinity;
              }
              const nums = pxMatches.map((m) => Math.abs(Number(m[1])));
              if (nums.some((n) => !Number.isFinite(n))) return Infinity;
              const dx = nums[0] || 0;
              const dy = nums[1] || 0;
              const blur = nums[2] || 0;
              pad += Math.ceil(Math.max(dx, dy) + 3 * blur);
            }
          }
          return pad;
        };
        const displacingFilterPad = (style) => {
          if (style.webkitBoxReflect && style.webkitBoxReflect !== "none") return Infinity;
          const fPad = filterExpansionPad(style.filter, false);
          if (!Number.isFinite(fPad)) return Infinity;
          const bdPad = filterExpansionPad(style.backdropFilter || style.webkitBackdropFilter, true);
          if (!Number.isFinite(bdPad)) return Infinity;
          return fPad + bdPad;
        };
        const hasDisplacingFilter = (style) => displacingFilterPad(style) > 0;
        const hasNonZeroOutsetValue = (raw) => {
          const outset = (raw || "").trim();
          return Boolean(outset && !/^(?:0(?:px)?(?:\s+0(?:px)?)*)$/.test(outset));
        };
        const hasGeneratedPseudoBox = (el, style) => {
          const pseudos = isListItem(style)
            ? ["::before", "::after", "::marker"]
            : ["::before", "::after"];
          for (const p of pseudos) {
            const ps = getComputedStyle(el, p);
            if (!isStyleVisible(ps)) continue;
            const raw = (ps.content || "").trim();
            if (p === "::marker" || (raw !== "" && raw !== "none" && raw !== "normal")) {
              return true;
            }
          }
          return false;
        };
        const hasInkOverflowMask = (el, style) =>
          hasMaskMediaStyle(style) &&
          Boolean(
            (style.maskClip && style.maskClip.includes("no-clip")) ||
              (style.webkitMaskClip && style.webkitMaskClip.includes("no-clip")) ||
              hasNonZeroOutsetValue(style.webkitMaskBoxImageOutset) ||
              hasNonZeroOutsetValue(style.maskBorderOutset) ||
              (style.boxShadow && style.boxShadow !== "none") ||
              (style.outlineStyle && style.outlineStyle !== "none") ||
              hasGeneratedPseudoBox(el, style) ||
              (el.childNodes.length > 0 &&
                /(?:url\([^)]*#|paint\()/i.test(
                  `${style.maskImage || ""} ${style.webkitMaskImage || ""}`,
                )),
          );
        const safeEmphasisTokens = new Set([
          "none",
          "filled",
          "open",
          "dot",
          "circle",
          "double-circle",
          "triangle",
          "sesame",
        ]);
        const hasUnsafeHyphenateChar = (style) => {
          const hc = (style.hyphenateCharacter || style.webkitHyphenateCharacter || "auto").trim();
          return Boolean(hc && hc !== "auto");
        };
        const hasUnsafeTextEmphasis = (style) => {
          const te = (style.textEmphasisStyle || style.webkitTextEmphasisStyle || "none").trim();
          return Boolean(
            te && !te.split(/\s+/).every((tok) => safeEmphasisTokens.has(tok.toLowerCase())),
          );
        };
        const hasUnsafeTextDecoration = (style) =>
          hasUnsafeHyphenateChar(style) ||
          hasUnsafeTextEmphasis(style) ||
          Boolean(
            style.textOverflow &&
              !style.textOverflow
                .trim()
                .split(/\s+/)
                .every((tok) => tok === "clip" || tok === "ellipsis"),
          );
        const hasNonZeroBorderOutset = (style) =>
          Boolean(
            style.borderImageSource &&
              style.borderImageSource !== "none" &&
              hasNonZeroOutsetValue(style.borderImageOutset),
          );
        const neverAllowedPseudoRe =
          /::(?:scroll-button|scroll-marker(?:-group)?|picker(?:-icon)?|checkmark|part)\b/i;
        const highlightPseudoRe =
          /::(?:highlight|selection|target-text|search-text|spelling-error|grammar-error)\b/i;
        let stylesheetScan = null;
        const scanStylesheets = () => {
          if (stylesheetScan) return stylesheetScan;
          const result = {
            counterStyle: false,
            neverAllowedPseudo: false,
            unsafeHighlightShadow: false,
            hasCrossOriginSheet: false,
            crossOriginSheetHrefs: [],
            unknownCrossOriginSheet: false,
          };
          const visited = new Set();
          const recordUnreadableSheet = (sheet) => {
            result.hasCrossOriginSheet = true;
            if (sheet && typeof sheet.href === "string" && sheet.href) {
              if (!result.crossOriginSheetHrefs.includes(sheet.href)) {
                result.crossOriginSheetHrefs.push(sheet.href);
              }
            } else {
              result.unknownCrossOriginSheet = true;
            }
          };
          const walkRules = (rules, inHighlight = false) => {
            for (const rule of rules) {
              if (
                rule.type === 11 ||
                (typeof CSSCounterStyleRule !== "undefined" && rule instanceof CSSCounterStyleRule)
              ) {
                result.counterStyle = true;
              }
              const isHighlightRule =
                inHighlight ||
                (typeof rule.selectorText === "string" &&
                  highlightPseudoRe.test(rule.selectorText));
              if (
                typeof rule.selectorText === "string" &&
                neverAllowedPseudoRe.test(rule.selectorText)
              ) {
                result.neverAllowedPseudo = true;
              }
              if (
                !result.unsafeHighlightShadow &&
                isHighlightRule &&
                rule.style?.textShadow &&
                !/^(?:none|initial|unset|revert|revert-layer)$/i.test(
                  rule.style.textShadow.trim(),
                )
              ) {
                result.unsafeHighlightShadow = true;
              }
              if (
                rule.type === 3 ||
                (typeof CSSImportRule !== "undefined" && rule instanceof CSSImportRule)
              ) {
                // CSSOM sets rule.styleSheet === null only when @import did not load
                // (e.g. false supports()/media condition or 404).
                if (rule.styleSheet) {
                  walkSheet(rule.styleSheet);
                }
              }
              if (rule.cssRules) walkRules(rule.cssRules, isHighlightRule);
            }
          };
          const walkSheet = (sheet) => {
            if (!sheet) {
              result.hasCrossOriginSheet = true;
              result.unknownCrossOriginSheet = true;
              return;
            }
            if (sheet.disabled || visited.has(sheet)) return;
            visited.add(sheet);
            let rules;
            try {
              rules = sheet.cssRules;
            } catch {
              // Cross-origin stylesheet cannot be inspected via CSSOM; CDP audits its text
              // via Page.getResourceTree / Page.getResourceContent if any list-item markers exist.
              recordUnreadableSheet(sheet);
              return;
            }
            if (!rules) {
              recordUnreadableSheet(sheet);
              return;
            }
            walkRules(rules);
          };
          try {
            const sheets = [...document.styleSheets, ...(document.adoptedStyleSheets || [])];
            for (const sheet of sheets) {
              walkSheet(sheet);
            }
          } catch {
            result.hasCrossOriginSheet = true;
            result.unknownCrossOriginSheet = true;
          }
          stylesheetScan = result;
          return result;
        };
        let needsCrossOriginCounterAudit = false;
        if (scanStylesheets().neverAllowedPseudo || scanStylesheets().unsafeHighlightShadow) {
          return { error: true };
        }
        const hasOwnPseudoTextShadow = (ps, style) =>
          Boolean(
            ps.textShadow &&
              ps.textShadow !== "none" &&
              (ps.textShadow !== style.textShadow ||
                style.visibility === "hidden" ||
                style.visibility === "collapse"),
          );
        const isIgnoredPseudoContent = (raw) =>
          ignoredPseudo.has(raw) || /^(?:"\s*"|'\s*')$/.test(raw);
        const isUnsafePseudoStyle = (ps, isMarker, style) => {
          if (!isStyleVisible(ps)) return false;
          const raw = (ps.content || "").trim();
          // Empty-string content ("" / '') still generates a painted box for background/border/mask/list-item.
          const generatesBox = isMarker || (raw !== "" && raw !== "none" && raw !== "normal");
          if (!generatesBox) return false;
          if (!isMarker && isListItem(ps)) return true;
          if (!isIgnoredPseudoContent(raw)) return true;
          return (
            hasBgMediaStyle(ps) ||
            hasDisplacingFilter(ps) ||
            hasOwnPseudoTextShadow(ps, style) ||
            hasUnsafeTextDecoration(ps)
          );
        };
        const hasVisiblePseudo = (element, style) => {
          if (hasEffectiveZeroOpacity(element)) return false;
          const pseudos = isListItem(style)
            ? ["::before", "::after", "::marker"]
            : ["::before", "::after"];
          for (const pseudo of pseudos) {
            if (
              isUnsafePseudoStyle(getComputedStyle(element, pseudo), pseudo === "::marker", style)
            ) {
              return true;
            }
          }
          const tag = element.tagName.toUpperCase();
          const extraPseudos = ["::first-letter", "::first-line"];
          if (tag === "INPUT" || tag === "TEXTAREA") {
            extraPseudos.push("::placeholder", "::file-selector-button");
          } else if (tag === "DETAILS") {
            extraPseudos.push("::details-content");
          }
          const hostHiddenVis = style.visibility === "hidden" || style.visibility === "collapse";
          for (const pseudo of extraPseudos) {
            const ps = getComputedStyle(element, pseudo);
            if (
              isStyleVisible(ps) &&
              (hostHiddenVis ||
                isListItem(ps) ||
                ((pseudo === "::placeholder" || pseudo === "::file-selector-button") &&
                  (ps.position !== "static" || isPositionedOrTransformed(ps))) ||
                hasBgMediaStyle(ps) ||
                hasDisplacingFilter(ps) ||
                hasOwnPseudoTextShadow(ps, style) ||
                hasUnsafeTextDecoration(ps) ||
                Boolean(ps.content && !ignoredElemContent.has(ps.content.trim())))
            ) {
              return true;
            }
          }
          if (scanStylesheets().hasCrossOriginSheet) {
            for (const pseudo of [
              "::selection",
              "::target-text",
              "::search-text",
              "::spelling-error",
              "::grammar-error",
            ]) {
              const ps = getComputedStyle(element, pseudo);
              if (isStyleVisible(ps) && hasOwnPseudoTextShadow(ps, style)) return true;
            }
          }
          return false;
        };
        const isPositionedOrTransformed = (ps) =>
          ps.position === "absolute" ||
          ps.position === "fixed" ||
          ps.position === "sticky" ||
          Boolean(ps.transform && ps.transform !== "none") ||
          Boolean(ps.scale && ps.scale !== "none") ||
          Boolean(ps.translate && ps.translate !== "none") ||
          Boolean(ps.rotate && ps.rotate !== "none") ||
          Boolean(ps.offsetPath && ps.offsetPath !== "none") ||
          Boolean(ps.zoom && ps.zoom !== "1" && ps.zoom !== "normal");
        const hasUnsafeDetailsContent = (element, style) => {
          if (!(element instanceof HTMLDetailsElement) || hasEffectiveZeroOpacity(element)) {
            return false;
          }
          // When <details> has no direct HTML <summary> child, Blink renders a UA-shadow fallback
          // <summary> ("Details"). Fail closed if its text overflows a narrow unclipped <details>.
          let hasDirectHtmlSummary = false;
          for (const ch of element.children) {
            if (ch instanceof HTMLElement && ch.tagName === "SUMMARY") {
              hasDirectHtmlSummary = true;
              break;
            }
          }
          if (!hasDirectHtmlSummary && element.scrollWidth > element.clientWidth + 1) {
            return true;
          }
          const ps = getComputedStyle(element, "::details-content");
          if (ps.display === "none") return false;
          // For closed <details>, require size-containment-eligible display + content-visibility: hidden
          // unconditionally before any visibility/opacity short-circuit so CDP closedDetailsHidden stays sound.
          if (
            !element.open &&
            (ps.contentVisibility !== "hidden" || !sizeContainmentDisplays.has(ps.display))
          ) {
            return true;
          }
          if (ps.display !== "contents" && ps.opacity === "0") return false;
          // ::details-content is a <slot> whose slotted children can override visibility:hidden
          // with visibility:visible, so never skip its paint/position/scrollbar checks on hidden visibility.
          if (
            element.open &&
            (style.visibility === "hidden" ||
              style.visibility === "collapse" ||
              ps.visibility === "hidden" ||
              ps.visibility === "collapse")
          ) {
            return true;
          }
          if (
            isListItem(ps) ||
            hasBgMediaStyle(ps) ||
            hasDisplacingFilter(ps) ||
            hasOwnPseudoTextShadow(ps, style) ||
            hasUnsafeTextDecoration(ps) ||
            Boolean(ps.content && !ignoredElemContent.has(ps.content.trim()))
          ) {
            return true;
          }
          if (
            ps.overflowX === "scroll" ||
            ps.overflowX === "auto" ||
            ps.overflowY === "scroll" ||
            ps.overflowY === "auto" ||
            (ps.resize && ps.resize !== "none")
          ) {
            return true;
          }
          if (ps.position !== "static" || isPositionedOrTransformed(ps)) {
            return true;
          }
          for (const prop of ["marginTop", "marginRight", "marginBottom", "marginLeft"]) {
            const val = parseFloat(ps[prop]);
            if (Number.isFinite(val) && val < 0) return true;
          }
          return false;
        };
        const hasEscapingPseudo = (element, style) => {
          if (hasEffectiveZeroOpacity(element)) return false;
          const pseudos = isListItem(style)
            ? ["::before", "::after", "::marker"]
            : ["::before", "::after"];
          for (const pseudo of pseudos) {
            const ps = getComputedStyle(element, pseudo);
            if (
              isUnsafePseudoStyle(ps, pseudo === "::marker", style) &&
              (ps.position === "absolute" || ps.position === "fixed" || ps.position === "sticky")
            ) {
              return true;
            }
          }
          const tag = element.tagName.toUpperCase();
          if (tag === "INPUT" || tag === "TEXTAREA") {
            const formPseudos =
              tag === "INPUT" ? ["::placeholder", "::file-selector-button"] : ["::placeholder"];
            for (const pseudo of formPseudos) {
              const ps = getComputedStyle(element, pseudo);
              if (isStyleVisible(ps) && (ps.position !== "static" || isPositionedOrTransformed(ps))) {
                return true;
              }
            }
          } else if (element instanceof HTMLDetailsElement) {
            const ps = getComputedStyle(element, "::details-content");
            if (
              ps.display !== "none" &&
              (ps.display === "contents" || ps.opacity !== "0") &&
              (ps.position !== "static" || isPositionedOrTransformed(ps))
            ) {
              return true;
            }
          }
          return false;
        };
        const hasCustomMarker = (element, style) => {
          if (!isListItem(style) || hasEffectiveZeroOpacity(element)) return false;
          const hasListImage = Boolean(style.listStyleImage && style.listStyleImage !== "none");
          if (style.listStyleType === "none" && !hasListImage) return false;
          const unsafeType = !safeListTypes.has(style.listStyleType);
          if (!unsafeType && !hasListImage) {
            const scan = scanStylesheets();
            if (!scan.counterStyle) {
              if (
                scan.hasCrossOriginSheet &&
                isStyleVisible(getComputedStyle(element, "::marker"))
              ) {
                needsCrossOriginCounterAudit = true;
              }
              return false;
            }
          }
          return isStyleVisible(getComputedStyle(element, "::marker"));
        };
        const hasUnsafeGeneratedContent = (element, style) =>
          !hasEffectiveZeroOpacity(element) &&
          (hasVisiblePseudo(element, style) ||
            hasCustomMarker(element, style) ||
            (isStyleVisible(style) && hasUnsafeTextDecoration(style)) ||
            Boolean(
              style.content &&
                !ignoredElemContent.has(style.content.trim()) &&
                isStyleVisible(style),
            ));
        const clippingDisplay = new Set([
          "block",
          "inline-block",
          "flow-root",
          "list-item",
          "flow-root list-item",
          "inline flow-root list-item",
          "flex",
          "inline-flex",
          "grid",
          "inline-grid",
          "table",
          "inline-table",
          "table-cell",
          "table-caption",
          "block ruby",
          "-webkit-box",
          "-webkit-inline-box",
        ]);
        const safeClipMargins = new Set(["", "0px", "content-box", "padding-box", "border-box"]);
        const hasBoxOverflow = (style) => {
          if (style.overflowX === "visible" || style.overflowY === "visible") return true;
          if (style.overflowX === "clip" || style.overflowY === "clip") {
            const margin = (style.overflowClipMargin || "").trim();
            return !safeClipMargins.has(margin);
          }
          return false;
        };
        const canOverflowBox = (style) =>
          !clippingDisplay.has(style.display) || hasBoxOverflow(style);
        const hasCoordinateTransform = (element) => {
          for (
            let cur = element;
            cur && cur.nodeType === Node.ELEMENT_NODE;
            cur = cur.parentElement
          ) {
            const cs = getComputedStyle(cur);
            if (
              (cs.transform && cs.transform !== "none") ||
              (cs.scale && cs.scale !== "none") ||
              (cs.rotate && cs.rotate !== "none") ||
              (cs.translate && cs.translate !== "none") ||
              (cs.offsetPath && cs.offsetPath !== "none") ||
              (cs.zoom && cs.zoom !== "1" && cs.zoom !== "normal")
            ) {
              return true;
            }
          }
          return false;
        };
        const textShadowPad = (raw) => {
          let maxPad = 0;
          let matchedAny = false;
          for (const layer of raw.split(/,(?![^(]*\))/)) {
            let sum = 0;
            for (const m of layer.matchAll(/([+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[+-]?\d+)?)px/gi)) {
              const val = Math.abs(Number(m[1]));
              if (!Number.isFinite(val)) return Infinity;
              sum += val;
              matchedAny = true;
            }
            if (sum > maxPad) maxPad = sum;
          }
          return matchedAny ? maxPad + 8 : Infinity;
        };
        const textShadowReachesClip = (element, style) => {
          if (
            !style.textShadow ||
            style.textShadow === "none" ||
            !isStyleVisible(style) ||
            hasEffectiveZeroOpacity(element)
          ) {
            return false;
          }
          if (hasCoordinateTransform(element)) return true;
          const pad = textShadowPad(style.textShadow);
          if (!Number.isFinite(pad)) return true;
          const expandHits = (rect) =>
            Boolean(
              toClipRect({
                left: rect.left - pad,
                top: rect.top - pad,
                right: rect.right + pad,
                bottom: rect.bottom + pad,
              }),
            );
          const r = element.getBoundingClientRect();
          if (style.display !== "contents" && (r.width > 0 || r.height > 0) && expandHits(r)) {
            return true;
          }
          if (
            style.display === "contents" ||
            canOverflowBox(style) ||
            r.width === 0 ||
            r.height === 0
          ) {
            for (const child of element.childNodes) {
              if (child.nodeType !== Node.TEXT_NODE || !child.nodeValue || !child.nodeValue.trim()) {
                continue;
              }
              const range = document.createRange();
              range.selectNodeContents(child);
              for (const tr of range.getClientRects()) {
                if (expandHits(tr)) return true;
              }
            }
          }
          return false;
        };
        // Modal dialogs or open popovers paint a top-layer ::backdrop over the viewport.
        try {
          if (document.querySelector(":modal, :popover-open")) return { error: true };
        } catch {
          if (document.querySelector("dialog[open]")) return { error: true };
        }
        const opaqueRects = [];
        const collectOverlappingDirectTextRects = (element) => {
          for (const child of element.childNodes) {
            if (child.nodeType !== Node.TEXT_NODE || !child.nodeValue || !child.nodeValue.trim()) {
              continue;
            }
            const range = document.createRange();
            range.selectNodeContents(child);
            for (const tr of range.getClientRects()) {
              const clipped = toClipRect(tr);
              if (!clipped) continue;
              if (opaqueRects.length >= 512) return false;
              opaqueRects.push(clipped);
            }
          }
          return true;
        };
        const collectScrollbarRects = (el, style) => {
          if (el === document.scrollingElement || hasEffectiveZeroOpacity(el)) {
            return true;
          }
          const scrollable =
            style.overflowX === "scroll" ||
            style.overflowX === "auto" ||
            style.overflowY === "scroll" ||
            style.overflowY === "auto";
          const hasResizer = Boolean(style.resize && style.resize !== "none");
          if (!scrollable && !hasResizer) return true;
          // Non-HTML elements (e.g. MathML <math> or XML-namespace boxes) lack reliable
          // offsetWidth/clientWidth scrollbar measurements; fail closed if scrollable/resizable.
          if (!(el instanceof HTMLElement)) return false;
          // In Quirks mode, body.clientWidth/Height reports viewport dimensions even when
          // document.scrollingElement is null and body has its own element scrollbar.
          if (document.compatMode === "BackCompat" && el === document.body) return false;
          if (style.display === "inline" || style.display === "contents") return true;
          if (!clippingDisplay.has(style.display)) return false;
          const bL = parseFloat(style.borderLeftWidth) || 0;
          const bR = parseFloat(style.borderRightWidth) || 0;
          const bT = parseFloat(style.borderTopWidth) || 0;
          const bB = parseFloat(style.borderBottomWidth) || 0;
          const rawVSb = scrollable ? Math.max(0, el.offsetWidth - el.clientWidth - bL - bR) : 0;
          const rawHSb = scrollable ? Math.max(0, el.offsetHeight - el.clientHeight - bT - bB) : 0;
          if (rawVSb <= 0 && rawHSb <= 0 && !hasResizer) return true;
          if (
            hasCoordinateTransform(el) ||
            (style.writingMode && style.writingMode !== "horizontal-tb")
          ) {
            return false;
          }
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0) return true;
          const pushBox = (rect) => {
            const clipped = toClipRect(rect);
            if (!clipped) return true;
            if (opaqueRects.length >= 512) return false;
            opaqueRects.push(clipped);
            return true;
          };
          if (rawVSb > 0) {
            const padW = rawVSb + 2;
            const vRect =
              style.direction === "rtl"
                ? { left: r.left + bL, top: r.top + bT, right: r.left + bL + padW, bottom: r.bottom - bB }
                : { left: r.right - bR - padW, top: r.top + bT, right: r.right - bR, bottom: r.bottom - bB };
            if (!pushBox(vRect)) return false;
          }
          if (rawHSb > 0) {
            const padH = rawHSb + 2;
            const hRect = {
              left: r.left + bL,
              top: r.bottom - bB - padH,
              right: r.right - bR,
              bottom: r.bottom - bB,
            };
            if (!pushBox(hRect)) return false;
          }
          if (hasResizer) {
            const sz = Math.max(24, rawVSb + 2, rawHSb + 2);
            const resRect =
              style.direction === "rtl"
                ? { left: r.left + bL, top: r.bottom - bB - sz, right: r.left + bL + sz, bottom: r.bottom - bB }
                : { left: r.right - bR - sz, top: r.bottom - bB - sz, right: r.right - bR, bottom: r.bottom - bB };
            if (!pushBox(resRect)) return false;
          }
          return true;
        };
        const renderedUnsafeTags = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "MARQUEE", "TEMPLATE"]);
        const isRenderedUnsafeHtmlTag = (el, tag) =>
          el instanceof HTMLElement && renderedUnsafeTags.has(tag);
        const overflowMediaTags = new Set([
          "SVG",
          "IMG",
          "VIDEO",
          "CANVAS",
          "IFRAME",
          "OBJECT",
          "EMBED",
          "SELECT",
        ]);
        const isOverflowMediaElement = (el, tag) =>
          overflowMediaTags.has(tag) ||
          (tag === "INPUT" &&
            ["image", "button", "submit", "reset", "file"].includes((el.type || "").toLowerCase()));
        const opaqueTags = new Set([
          "IMG",
          "SVG",
          "CANVAS",
          "IFRAME",
          "VIDEO",
          "AUDIO",
          "INPUT",
          "TEXTAREA",
          "SELECT",
          "OPTGROUP",
          "OPTION",
          "OBJECT",
          "EMBED",
          "PROGRESS",
          "METER",
        ]);
        // CSS Backgrounds 3 propagates <body>/<html> background-image to the root canvas
        // regardless of body box height, overlap, or body opacity:0.
        for (const canvasEl of [document.documentElement, document.body]) {
          if (!canvasEl) continue;
          const cs = getComputedStyle(canvasEl);
          if (hasBgMediaStyle(cs) && (canvasEl !== region || !isVisible(canvasEl))) {
            return { error: true };
          }
        }
        // Reject ancestor watermarks (body::after, custom list-style-type, wrapper background-image: url(...)),
        // SVG/opaque ancestors (e.g. <svg><foreignObject>), and mask overlapping direct text or scrollbars.
        for (let anc = region.parentElement; anc; anc = anc.parentElement) {
          if (anc instanceof SVGElement || opaqueTags.has(anc.tagName.toUpperCase())) {
            return { error: true };
          }
          const ancStyle = getComputedStyle(anc);
          if (
            hasUnsafeGeneratedContent(anc, ancStyle) ||
            hasUnsafeDetailsContent(anc, ancStyle) ||
            hasBgMediaStyle(ancStyle) ||
            hasDisplacingFilter(ancStyle) ||
            hasNonZeroBorderOutset(ancStyle) ||
            textShadowReachesClip(anc, ancStyle)
          ) {
            return { error: true };
          }
          if (!collectScrollbarRects(anc, ancStyle)) {
            return { error: true };
          }
          if (
            isStyleVisible(ancStyle) &&
            !hasEffectiveZeroOpacity(anc) &&
            !collectOverlappingDirectTextRects(anc)
          ) {
            return { error: true };
          }
        }
        const hasUnsafeTableColumnBg = (el, style) =>
          (style.display === "table-column" || style.display === "table-column-group") &&
          style.visibility !== "collapse" &&
          !hasEffectiveZeroOpacity(el) &&
          hasBgMediaStyle(style);
        const isInsideClippedSvg = (el, tag) => {
          if (!(el instanceof SVGElement) || tag === "SVG") return false;
          if (el.closest("foreignObject")) return false;
          let outerSvg = null;
          for (let cur = el.parentElement; cur; cur = cur.parentElement) {
            if (cur instanceof SVGElement && cur.tagName.toUpperCase() === "SVG") {
              outerSvg = cur;
            }
          }
          return Boolean(outerSvg && !hasBoxOverflow(getComputedStyle(outerSvg)));
        };
        const displacingFilterReachesClip = (el, style) => {
          const pad = displacingFilterPad(style);
          if (pad === 0) return false;
          if (!Number.isFinite(pad) || hasCoordinateTransform(el) || style.display === "contents") {
            return true;
          }
          const r = el.getBoundingClientRect();
          if (r.width === 0 || r.height === 0) return true;
          const expand = pad + 8;
          return Boolean(
            toClipRect({
              left: r.left - expand,
              top: r.top - expand,
              right: r.right + expand,
              bottom: r.bottom + expand,
            }),
          );
        };
        const regionElements = [region, ...region.querySelectorAll("*")];
        for (const el of regionElements) {
          if (!isRendered(el)) continue;
          const tag = el.tagName.toUpperCase();
          if (isInsideClippedSvg(el, tag)) continue;
          const style = getComputedStyle(el);
          const contentsDisplay = style.display === "contents";
          if (el.shadowRoot || el.tagName.includes("-") || isRenderedUnsafeHtmlTag(el, tag)) {
            return { error: true };
          }
          const zeroOpacity = hasEffectiveZeroOpacity(el);
          // Check generated content, table-column backgrounds, displacing filters, url clip-path/masks,
          // border-image-outset, and text-shadow before opaque/isVisible skips so hidden hosts cannot leak.
          if (
            hasUnsafeGeneratedContent(el, style) ||
            hasUnsafeDetailsContent(el, style) ||
            hasUnsafeTableColumnBg(el, style) ||
            (!zeroOpacity &&
              (hasDisplacingFilter(style) ||
                hasUrlClipPath(style) ||
                hasNonZeroBorderOutset(style) ||
                hasInkOverflowMask(el, style) ||
                (hasMaskMediaStyle(style) &&
                  (contentsDisplay ||
                    el.childNodes.length > 0 ||
                    style.visibility === "hidden" ||
                    style.visibility === "collapse"))))
          ) {
            return { error: true };
          }
          const opaqueVisible = opaqueTags.has(tag) && isBoxOpaque(el);
          if (
            style.textShadow &&
            style.textShadow !== "none" &&
            !zeroOpacity &&
            (isStyleVisible(style) || opaqueVisible)
          ) {
            return { error: true };
          }
          if (opaqueTags.has(tag)) {
            if (contentsDisplay) return { error: true };
            // Replaced media elements default to overflow:clip/hidden in Chromium; fail closed when
            // overflow:visible or non-zero overflow-clip-margin lets content paint outside border-box.
            if (!zeroOpacity && isOverflowMediaElement(el, tag) && hasBoxOverflow(style)) {
              return { error: true };
            }
            if (opaqueVisible) {
              const r = el.getBoundingClientRect();
              const clipped = r.width > 0 && r.height > 0 ? toClipRect(r) : null;
              if (clipped) {
                if (opaqueRects.length >= 512) return { error: true };
                opaqueRects.push(clipped);
              }
            }
            continue;
          }
          if (contentsDisplay) continue;
          if (!collectScrollbarRects(el, style)) return { error: true };
          if (!isVisible(el)) continue;
          if (hasBgMediaStyle(style)) {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) continue;
            const clipped = toClipRect(r);
            if (!clipped) continue;
            if (opaqueRects.length >= 512) return { error: true };
            opaqueRects.push(clipped);
          }
        }

        // Mask any visible element outside region that overlaps the captured clip area, regardless
        // of CSS positioning (covers fixed/sticky/absolute, negative margins, transforms, height-0 wrappers,
        // display:block <style>/<script>/<noscript>/<template>, non-ancestor <body>/<html>,
        // and hidden-host UA shadow placeholders).
        for (const el of document.querySelectorAll("*")) {
          if (el === region || region.contains(el) || el.contains(region)) continue;
          const tag = el.tagName.toUpperCase();
          if (!isRendered(el)) continue;
          if (isInsideClippedSvg(el, tag)) continue;
          if (isRenderedUnsafeHtmlTag(el, tag)) return { error: true };
          const st = getComputedStyle(el);
          const zeroOpacity = hasEffectiveZeroOpacity(el);
          if (hasUnsafeTableColumnBg(el, st)) return { error: true };
          if (
            hasUnsafeDetailsContent(el, st) ||
            textShadowReachesClip(el, st) ||
            (!zeroOpacity &&
              ((isOverflowMediaElement(el, tag) && hasBoxOverflow(st)) ||
                displacingFilterReachesClip(el, st) ||
                hasUrlClipPath(st) ||
                hasNonZeroBorderOutset(st) ||
                hasInkOverflowMask(el, st)))
          ) {
            return { error: true };
          }
          const visible = isVisible(el);
          const opaqueVisible = opaqueTags.has(tag) && isBoxOpaque(el);
          const r = el.getBoundingClientRect();
          const clipped = toClipRect(r);
          const overflows = canOverflowBox(st);
          if (!clipped) {
            if (
              hasUnsafeGeneratedContent(el, st) &&
              (st.display === "contents" ||
                isListItem(st) ||
                r.width === 0 ||
                r.height === 0 ||
                overflows ||
                hasEscapingPseudo(el, st))
            ) {
              return { error: true };
            }
            if (
              isStyleVisible(st) &&
              !zeroOpacity &&
              (overflows || r.width === 0 || r.height === 0) &&
              !collectOverlappingDirectTextRects(el)
            ) {
              return { error: true };
            }
            continue;
          }
          if (
            hasUnsafeGeneratedContent(el, st) ||
            (!zeroOpacity &&
              hasMaskMediaStyle(st) &&
              (st.display === "contents" ||
                el.childNodes.length > 0 ||
                st.visibility === "hidden" ||
                st.visibility === "collapse"))
          ) {
            return { error: true };
          }
          if (!visible && !opaqueVisible) continue;
          if (opaqueRects.length >= 512) return { error: true };
          opaqueRects.push(clipped);
          if (visible && overflows && !collectOverlappingDirectTextRects(el)) return { error: true };
        }

        const inlineDisplays = new Set([
          "inline",
          "inline-block",
          "inline-flex",
          "inline-grid",
          "inline-table",
          "inline-list-item",
          "inline flow-root list-item",
          "ruby",
          "ruby-base",
          "ruby-text",
          "ruby-base-container",
          "ruby-text-container",
          "-webkit-inline-box",
          "contents",
        ]);
        const atomicInlineDisplays = new Set([
          "inline-block",
          "inline-flex",
          "inline-grid",
          "inline-table",
          "inline-list-item",
          "inline flow-root list-item",
          "-webkit-inline-box",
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
          "PROGRESS",
          "METER",
          "AUDIO",
          "VIDEO",
          "CANVAS",
          "IFRAME",
        ]);
        const isTextParentVisible = (parent) => {
          const parentStyle = getComputedStyle(parent);
          if (
            parentStyle.display === "none" ||
            parentStyle.visibility === "hidden" ||
            parentStyle.visibility === "collapse"
          ) {
            return false;
          }
          let cur = parent;
          while (cur && getComputedStyle(cur).display === "contents") {
            cur = cur.parentElement;
          }
          if (!cur) return false;
          // Match region.innerText visibility: opacity:0 text is still rendered (and included in
          // innerText), while display:none and content-visibility:hidden descendants are excluded.
          return (
            cur.checkVisibility({ visibilityProperty: false, opacityProperty: false }) &&
            cur.getClientRects().length > 0
          );
        };
        const blockIds = new WeakMap();
        let nextBlockId = 1;
        const blockOf = (el) => {
          let cur = el;
          while (cur && cur !== region && inlineDisplays.has(getComputedStyle(cur).display)) {
            cur = cur.parentElement;
          }
          const anchor = cur || region;
          let id = blockIds.get(anchor);
          if (!id) {
            id = nextBlockId++;
            blockIds.set(anchor, id);
          }
          return id;
        };
        const fcOf = (el) => {
          let cur = el;
          while (cur && cur !== region) {
            const d = getComputedStyle(cur).display;
            if (!inlineDisplays.has(d) || atomicInlineDisplays.has(d)) break;
            cur = cur.parentElement;
          }
          return cur || region;
        };
        const lowestCommonFc = (a, b) => {
          if (a === b) return a;
          const bAnc = new Set();
          for (let cur = b; cur; cur = cur === region ? null : fcOf(cur.parentElement)) {
            bAnc.add(cur);
          }
          for (let cur = a; cur; cur = cur === region ? null : fcOf(cur.parentElement)) {
            if (bAnc.has(cur)) return cur;
          }
          return region;
        };
        const pyWsRe = /[\t\n\v\f\r \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/;
        const pyTokenRe = /[^\t\n\v\f\r \u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;
        const zeroWidthOnlyRe = /^[\u200b\u200c\u200d\u00ad\ufeff]+$/;
        const emitOpaqueBoxText = (boxEl, text) => {
          const trimmed = (text || "").trim();
          if (!trimmed) return true;
          const boxRect = toClipRect(boxEl.getBoundingClientRect());
          const re = new RegExp(pyTokenRe.source, "g");
          let m;
          while ((m = re.exec(trimmed))) {
            if (zeroWidthOnlyRe.test(m[0])) continue;
            if (segments.length >= 4000) return false;
            const gap = prevBlock === null ? "" : "\n";
            if (boxRect) {
              segments.push({ text: m[0], gap, rects: [boxRect] });
            } else {
              segments.push({ text: m[0], gap, rects: [], offscreen: true });
            }
            prevBlock = blockOf(boxEl);
            prevFc = fcOf(boxEl);
            pendingFcSet.clear();
            forceBreak = false;
          }
          return true;
        };
        const collectSvgInnerText = (svgEl) => {
          const parts = [];
          const sw = document.createTreeWalker(svgEl, NodeFilter.SHOW_TEXT);
          let sn;
          while ((sn = sw.nextNode())) {
            const p = sn.parentElement;
            if (!p) continue;
            if (p.closest("style,script,title,desc,metadata")) continue;
            const ps = getComputedStyle(p);
            if (ps.display === "none" || ps.visibility === "hidden" || ps.visibility === "collapse") {
              continue;
            }
            if (p.closest("text,tspan,textPath,foreignObject")) {
              const v = (sn.nodeValue || "").trim();
              if (v) parts.push(v);
            }
          }
          return parts.join("\n");
        };
        const segments = [];
        const walker = document.createTreeWalker(
          region,
          NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT,
        );
        let node;
        let prevBlock = null;
        let prevFc = null;
        const pendingFcSet = new Set();
        let forceBreak = false;
        while ((node = walker.nextNode())) {
          if (node.nodeType === Node.ELEMENT_NODE) {
            if (isRendered(node)) {
              const nst = getComputedStyle(node);
              const ntag = node.tagName.toUpperCase();
              if (
                nst.visibility !== "hidden" &&
                nst.visibility !== "collapse" &&
                (ntag === "BR" || ntag === "HR" || !inlineDisplays.has(nst.display))
              ) {
                forceBreak = true;
                pendingFcSet.clear();
              }
              // Emit text from already-masked <select> and <svg> boxes so segments stay aligned
              // with region.innerText while their entire bounding boxes remain masked in opaqueRects.
              if (
                ntag === "SELECT" &&
                nst.visibility !== "hidden" &&
                nst.visibility !== "collapse"
              ) {
                if (!emitOpaqueBoxText(node, node.innerText)) return { error: true };
              } else if (
                ntag === "SVG" &&
                !(node.parentElement && node.parentElement.closest("svg")) &&
                nst.visibility !== "hidden" &&
                nst.visibility !== "collapse"
              ) {
                if (!emitOpaqueBoxText(node, collectSvgInnerText(node))) return { error: true };
              }
            }
            continue;
          }
          const parent = node.parentElement;
          if (
            !parent ||
            skipTextParents.has(parent.tagName.toUpperCase()) ||
            !isTextParentVisible(parent)
          )
            continue;
          if (
            parent.closest(
              "svg,select,textarea,noscript,template,script,style,progress,meter,audio,video,canvas,iframe",
            )
          )
            continue;
          const raw = node.nodeValue || "";
          if (!raw) continue;
          const block = blockOf(parent);
          const fc = fcOf(parent);
          if (prevBlock !== null && block !== prevBlock) pendingFcSet.clear();
          const tokenRe = new RegExp(pyTokenRe.source, "g");
          if (!tokenRe.test(raw)) {
            if (prevBlock === block) pendingFcSet.add(fc);
            continue;
          }
          tokenRe.lastIndex = 0;
          let match;
          let emittedInNode = false;
          while ((match = tokenRe.exec(raw))) {
            if (zeroWidthOnlyRe.test(match[0])) continue;
            if (segments.length >= 4000) return { error: true };
            const range = document.createRange();
            range.setStart(node, match.index);
            range.setEnd(node, match.index + match[0].length);
            const rawRects = [...range.getClientRects()];
            const rects = rawRects
              .filter((r) => r.width > 0 && r.height > 0)
              .map(toClipRect)
              .filter((r) => r !== null);
            const isOffscreenOrEmpty = !rects.length && rawRects.length > 0;
            if (rects.length || isOffscreenOrEmpty) {
              let hasLeadingWs = false;
              if (emittedInNode) {
                hasLeadingWs = true;
              } else if (prevBlock === block && prevFc !== null) {
                if (fc === prevFc) {
                  hasLeadingWs = match.index > 0 || pendingFcSet.has(fc);
                } else {
                  const lca = lowestCommonFc(prevFc, fc);
                  hasLeadingWs = (fc === lca && match.index > 0) || pendingFcSet.has(lca);
                }
              }
              const gap =
                prevBlock === null
                  ? ""
                  : forceBreak || block !== prevBlock
                    ? "\n"
                    : hasLeadingWs
                      ? " "
                      : "";
              if (rects.length) {
                segments.push({ text: match[0], gap, rects });
              } else {
                segments.push({ text: match[0], gap, rects: [], offscreen: true });
              }
              prevBlock = block;
              prevFc = fc;
              for (let cur = fc; cur; cur = cur === region ? null : fcOf(cur.parentElement)) {
                pendingFcSet.delete(cur);
              }
              emittedInNode = true;
              forceBreak = false;
            }
          }
          if (emittedInNode && pyWsRe.test(raw[raw.length - 1])) pendingFcSet.add(fc);
        }
        const finalScan = scanStylesheets();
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
          hasCounterStyle: finalScan.counterStyle,
          hasCrossOriginSheet: finalScan.hasCrossOriginSheet,
          needsCrossOriginCounterAudit,
          crossOriginSheetHrefs: finalScan.crossOriginSheetHrefs,
          unknownCrossOriginSheet: finalScan.unknownCrossOriginSheet,
        };
      },
      { selector: input.selector, expectedUrl: input.url },
    );
    if (!meta || meta.error) return { screenshotError: true };

    // CDP-level audit (outside page JS SOP): fail closed on author shadow DOM, non-allowlisted
    // generated pseudo-elements (including chained UA-shadow pseudos like details::details-content::before
    // and Chromium 135+ ::scroll-button / ::scroll-marker / ::picker-icon / ::checkmark),
    // and escaping or ink-overflowing UA-shadow children.
    const cdpSafe = await (async () => {
      await page.cdp("DOM.enable");
      await page.cdp("CSS.enable");
      try {
        try {
          const hist = await page.cdp("Page.getNavigationHistory");
          const entry = hist?.entries?.[hist.currentIndex];
          if (
            (entry?.url && entry.url.includes(":~:")) ||
            (entry?.userTypedURL && entry.userTypedURL.includes(":~:"))
          ) {
            return false;
          }
        } catch {
          return false;
        }
        const domDoc = await page.cdp("DOM.getDocument", { depth: -1, pierce: true });
        if (!domDoc?.root) return false;
        const safePseudoTypes = new Set([
          "before",
          "after",
          "marker",
          "first-letter",
          "first-line",
          "placeholder",
          "file-selector-button",
          "details-content",
        ]);
        const getAttr = (node, attrName) => {
          if (!Array.isArray(node.attributes)) return null;
          for (let i = 0; i < node.attributes.length; i += 2) {
            if (node.attributes[i] === attrName) return node.attributes[i + 1] ?? "";
          }
          return null;
        };
        const hasAttr = (node, attrName) => getAttr(node, attrName) !== null;
        const parentOf = new Map();
        const nodeNameOf = new Map();
        const htmlElementIds = new Set();
        const closedDetailsHidden = new Set();
        const uaShadowHosts = [];
        let hasFallbackSummaryMarker = false;
        const walkDom = (node, parentId = null, inHiddenSubtree = false) => {
          if (!node || typeof node !== "object") return true;
          if (node.nodeId && parentId) parentOf.set(node.nodeId, parentId);
          if (node.nodeId && node.nodeName) nodeNameOf.set(node.nodeId, node.nodeName);
          if (
            node.nodeType === 1 &&
            node.nodeId &&
            node.localName &&
            node.nodeName === node.localName.toUpperCase() &&
            node.nodeName !== node.localName
          ) {
            htmlElementIds.add(node.nodeId);
          }
          if (inHiddenSubtree && node.nodeId) closedDetailsHidden.add(node.nodeId);
          const nextParentId = node.nodeType === 1 ? node.nodeId : null;
          if (Array.isArray(node.pseudoElements)) {
            for (const pe of node.pseudoElements) {
              if (!safePseudoTypes.has(pe?.pseudoType)) return false;
            }
          }
          if (Array.isArray(node.shadowRoots)) {
            for (const sr of node.shadowRoots) {
              if (sr?.shadowRootType !== "user-agent") return false;
              const elemChildren = [];
              let hasDirectShadowText = false;
              const collectUa = (cur, uaParentId, isShadowRoot = false) => {
                if (!cur || typeof cur !== "object") return true;
                if (cur.nodeId && uaParentId) parentOf.set(cur.nodeId, uaParentId);
                if (inHiddenSubtree && cur.nodeId) closedDetailsHidden.add(cur.nodeId);
                const nextUaParent = cur.nodeType === 1 ? cur.nodeId : uaParentId;
                // Reject any chained generated pseudo-element inside a UA shadow root
                // (e.g. details::details-content::before or ::marker on ::details-content),
                // allowing ::marker only on a DETAILS fallback SUMMARY element.
                if (Array.isArray(cur.pseudoElements)) {
                  for (const pe of cur.pseudoElements) {
                    const allowMarker =
                      pe?.pseudoType === "marker" &&
                      node.nodeName === "DETAILS" &&
                      cur.nodeName === "SUMMARY";
                    if (!allowMarker) return false;
                    hasFallbackSummaryMarker = true;
                  }
                }
                if (cur.nodeType === 1) {
                  if (node.nodeName !== "DETAILS" || cur.nodeName === "SUMMARY") {
                    elemChildren.push(cur);
                  }
                }
                if (Array.isArray(cur.children)) {
                  for (const ch of cur.children) {
                    if (
                      isShadowRoot &&
                      ch?.nodeType === 3 &&
                      ch.nodeValue &&
                      ch.nodeValue.trim()
                    ) {
                      hasDirectShadowText = true;
                    }
                    if (!collectUa(ch, nextUaParent, false)) return false;
                  }
                }
                if (Array.isArray(cur.shadowRoots)) {
                  for (const nestedSr of cur.shadowRoots) {
                    if (nestedSr?.shadowRootType !== "user-agent") return false;
                    if (!collectUa(nestedSr, nextUaParent, true)) return false;
                  }
                }
                return true;
              };
              if (!collectUa(sr, node.nodeId, true)) return false;
              if (elemChildren.length || hasDirectShadowText) {
                uaShadowHosts.push({
                  host: node,
                  children: elemChildren,
                  hasDirectShadowText,
                  isDetailsFallback: node.nodeName === "DETAILS",
                });
              }
            }
          }
          if (Array.isArray(node.children)) {
            const isClosedDetails =
              !inHiddenSubtree &&
              node.nodeName === "DETAILS" &&
              node.localName === "details" &&
              !hasAttr(node, "open");
            const isClosedSelect =
              !inHiddenSubtree &&
              node.nodeName === "SELECT" &&
              node.localName === "select" &&
              !hasAttr(node, "multiple") &&
              !(Number(getAttr(node, "size")) > 1);
            const firstSummary = isClosedDetails
              ? node.children.find(
                  (c) => c?.nodeType === 1 && c.nodeName === "SUMMARY" && c.localName === "summary",
                ) || null
              : null;
            for (const child of node.children) {
              const childHidden =
                inHiddenSubtree || isClosedSelect || (isClosedDetails && child !== firstSummary);
              if (!walkDom(child, nextParentId, childHidden)) return false;
            }
          }
          return true;
        };
        if (!walkDom(domDoc.root)) return false;
        if (hasFallbackSummaryMarker && meta.hasCounterStyle) return false;
        if (
          meta.needsCrossOriginCounterAudit ||
          (hasFallbackSummaryMarker && meta.hasCrossOriginSheet)
        ) {
          if (meta.unknownCrossOriginSheet) return false;
          try {
            await page.cdp("Page.enable");
            const tree = await page.cdp("Page.getResourceTree");
            const frameId = tree?.frameTree?.frame?.id;
            const resources = Array.isArray(tree?.frameTree?.resources)
              ? tree.frameTree.resources
              : null;
            if (!frameId || !resources) return false;
            const sheets = resources.filter(
              (r) => r && r.type === "Stylesheet" && !r.failed && !r.canceled && typeof r.url === "string",
            );
            if (sheets.length > 128) return false;
            if (sheets.length < (meta.crossOriginSheetHrefs?.length || 0)) return false;
            const decodeCssEscapes = (css) =>
              css
                .replace(/\r\n?/g, "\n")
                .replace(/\f/g, "\n")
                .replace(/\\(?:([0-9a-f]{1,6})[\t\n ]?|([^\n]))/gi, (_, hex, ch) => {
                  if (!hex) return ch;
                  const cp = parseInt(hex, 16);
                  return cp === 0 || cp > 0x10ffff || (cp >= 0xd800 && cp <= 0xdfff)
                    ? "\ufffd"
                    : String.fromCodePoint(cp);
                });
            for (const s of sheets) {
              const res = await page.cdp("Page.getResourceContent", { frameId, url: s.url });
              if (!res || typeof res.content !== "string" || res.base64Encoded) return false;
              if (/@counter-style(?![a-z0-9_-])/i.test(decodeCssEscapes(res.content))) {
                return false;
              }
            }
          } catch {
            return false;
          }
        }

        const quadBbox = (quad) => {
          const xs = [quad[0], quad[2], quad[4], quad[6]];
          const ys = [quad[1], quad[3], quad[5], quad[7]];
          return {
            l: Math.min(...xs),
            t: Math.min(...ys),
            r: Math.max(...xs),
            b: Math.max(...ys),
          };
        };
        const styleCache = new Map();
        const styleMap = async (nodeId) => {
          if (styleCache.has(nodeId)) return styleCache.get(nodeId);
          const res = await page.cdp("CSS.getComputedStyleForNode", { nodeId });
          const map = Object.create(null);
          for (const item of res?.computedStyle || []) map[item.name] = item.value;
          styleCache.set(nodeId, map);
          return map;
        };
        const cdpSizeContainmentDisplays = new Set([
          "block",
          "inline-block",
          "flow-root",
          "list-item",
          "flow-root list-item",
          "inline flow-root list-item",
          "flex",
          "inline-flex",
          "grid",
          "inline-grid",
          "table",
          "inline-table",
          "table-caption",
          "-webkit-box",
          "-webkit-inline-box",
        ]);
        const renderedSelfCache = new Map();
        const renderedAncCache = new Map();
        const cdpIsRendered = async (nodeId, isAncestor = false) => {
          const cache = isAncestor ? renderedAncCache : renderedSelfCache;
          if (cache.has(nodeId)) return cache.get(nodeId);
          if (closedDetailsHidden.has(nodeId)) {
            cache.set(nodeId, false);
            return false;
          }
          const s = await styleMap(nodeId);
          if (
            s.display === "none" ||
            (isAncestor &&
              htmlElementIds.has(nodeId) &&
              s["content-visibility"] === "hidden" &&
              cdpSizeContainmentDisplays.has(s.display))
          ) {
            cache.set(nodeId, false);
            return false;
          }
          const parentId = parentOf.get(nodeId);
          const ans = parentId ? await cdpIsRendered(parentId, true) : true;
          cache.set(nodeId, ans);
          return ans;
        };
        const zeroOpacityCache = new Map();
        const cdpHasEffectiveZeroOpacity = async (nodeId) => {
          if (zeroOpacityCache.has(nodeId)) return zeroOpacityCache.get(nodeId);
          const s = await styleMap(nodeId);
          if (
            s.display !== "contents" &&
            s.display !== "table-column" &&
            s.display !== "table-column-group" &&
            s.opacity === "0"
          ) {
            zeroOpacityCache.set(nodeId, true);
            return true;
          }
          const parentId = parentOf.get(nodeId);
          const ans = parentId ? await cdpHasEffectiveZeroOpacity(parentId) : false;
          zeroOpacityCache.set(nodeId, ans);
          return ans;
        };
        const cdpClippingDisplay = new Set([
          "block",
          "inline-block",
          "flow-root",
          "list-item",
          "flow-root list-item",
          "inline flow-root list-item",
          "flex",
          "inline-flex",
          "grid",
          "inline-grid",
          "table",
          "inline-table",
          "table-cell",
          "table-caption",
          "block ruby",
          "-webkit-box",
          "-webkit-inline-box",
        ]);
        const cdpSafeClipMargins = new Set(["", "0px", "content-box", "padding-box", "border-box"]);
        const cdpHasBoxOverflow = (s) => {
          if (s["overflow-x"] === "visible" || s["overflow-y"] === "visible") return true;
          if (s["overflow-x"] === "clip" || s["overflow-y"] === "clip") {
            return !cdpSafeClipMargins.has((s["overflow-clip-margin"] || "").trim());
          }
          return false;
        };
        const cdpNonZeroOutset = (raw) => {
          const outset = (raw || "").trim();
          return Boolean(outset && !/^(?:0(?:px)?(?:\s+0(?:px)?)*)$/.test(outset));
        };
        const cdpHasCssImageFunc = (raw) =>
          Boolean(raw && raw !== "none" && /(?:url|paint)\(/i.test(raw));
        const cdpUaChildHasMedia = (s) =>
          Boolean(
            cdpHasCssImageFunc(s["background-image"]) ||
              (s["border-image-source"] && s["border-image-source"] !== "none") ||
              cdpHasCssImageFunc(s["mask-image"]) ||
              cdpHasCssImageFunc(s["-webkit-mask-image"]) ||
              (s["-webkit-mask-box-image-source"] &&
                s["-webkit-mask-box-image-source"] !== "none") ||
              (s["mask-border-source"] && s["mask-border-source"] !== "none") ||
              (s["clip-path"] && s["clip-path"] !== "none" && s["clip-path"].includes("url(")) ||
              (s["-webkit-clip-path"] &&
                s["-webkit-clip-path"] !== "none" &&
                s["-webkit-clip-path"].includes("url(")) ||
              (s.content && s.content !== "normal" && s.content !== "none"),
          );
        const cdpSafeEmphasisTokens = new Set([
          "none",
          "filled",
          "open",
          "dot",
          "circle",
          "double-circle",
          "triangle",
          "sesame",
        ]);
        const cdpUaChildUnsafePaint = (s, hostTag) => {
          const filter = s.filter || "none";
          const bdFilter = s["backdrop-filter"] || s["-webkit-backdrop-filter"] || "none";
          if (
            (filter !== "none" && /(?:url\(|drop-shadow\(|blur\()/i.test(filter)) ||
            (bdFilter !== "none" && /(?:url\(|drop-shadow\()/i.test(bdFilter)) ||
            (s["-webkit-box-reflect"] && s["-webkit-box-reflect"] !== "none") ||
            (s["clip-path"] && s["clip-path"] !== "none" && s["clip-path"].includes("url(")) ||
            (s["-webkit-clip-path"] &&
              s["-webkit-clip-path"] !== "none" &&
              s["-webkit-clip-path"].includes("url("))
          ) {
            return true;
          }
          const hc = (s["hyphenate-character"] || s["-webkit-hyphenate-character"] || "auto").trim();
          if (hc && hc !== "auto") return true;
          const te = (s["text-emphasis-style"] || s["-webkit-text-emphasis-style"] || "none").trim();
          if (te && !te.split(/\s+/).every((tok) => cdpSafeEmphasisTokens.has(tok.toLowerCase()))) {
            return true;
          }
          if (
            s["border-image-source"] &&
            s["border-image-source"] !== "none" &&
            cdpNonZeroOutset(s["border-image-outset"])
          ) {
            return true;
          }
          const hasMask =
            cdpHasCssImageFunc(s["mask-image"]) ||
            cdpHasCssImageFunc(s["-webkit-mask-image"]) ||
            (s["-webkit-mask-box-image-source"] &&
              s["-webkit-mask-box-image-source"] !== "none") ||
            (s["mask-border-source"] && s["mask-border-source"] !== "none");
          if (
            hasMask &&
            ((s["mask-clip"] && s["mask-clip"].includes("no-clip")) ||
              (s["-webkit-mask-clip"] && s["-webkit-mask-clip"].includes("no-clip")) ||
              /(?:url\([^)]*#|paint\()/i.test(
                `${s["mask-image"] || ""} ${s["-webkit-mask-image"] || ""}`,
              ) ||
              cdpNonZeroOutset(s["-webkit-mask-box-image-outset"]) ||
              cdpNonZeroOutset(s["mask-border-outset"]) ||
              (s["box-shadow"] && s["box-shadow"] !== "none") ||
              (s["outline-style"] && s["outline-style"] !== "none"))
          ) {
            return true;
          }
          const tshadow = s["text-shadow"] || "none";
          const isDefaultMediaControlShadow =
            (hostTag === "AUDIO" || hostTag === "VIDEO") &&
            (tshadow === "rgb(255, 255, 255) 0px 0px 10px" ||
              tshadow === "rgb(59, 59, 59) 0px 0px 10px");
          if (tshadow !== "none" && !isDefaultMediaControlShadow) {
            return true;
          }
          return false;
        };
        const clipOriginLeft = meta.clip.x - meta.preState.scrollX;
        const clipOriginTop = meta.clip.y - meta.preState.scrollY;
        const cdpToClipRect = (b) => {
          const x0 = Math.max(0, b.l - clipOriginLeft);
          const y0 = Math.max(0, b.t - clipOriginTop);
          const x1 = Math.min(meta.clip.width, b.r - clipOriginLeft);
          const y1 = Math.min(meta.clip.height, b.b - clipOriginTop);
          if (x1 <= x0 || y1 <= y0) return null;
          const rx0 = Math.floor(x0 * 10) / 10;
          const ry0 = Math.floor(y0 * 10) / 10;
          const rw = Math.ceil((x1 - rx0) * 10) / 10;
          const rh = Math.ceil((y1 - ry0) * 10) / 10;
          return [rx0, ry0, rw, rh];
        };
        const boxCache = new Map();
        const getBox = async (nodeId) => {
          if (boxCache.has(nodeId)) return boxCache.get(nodeId);
          let box = null;
          try {
            const bm = await page.cdp("DOM.getBoxModel", { nodeId });
            if (bm?.model?.border) box = quadBbox(bm.model.border);
          } catch {
            box = null;
          }
          boxCache.set(nodeId, box);
          return box;
        };
        const boxFitsInside = (inner, outer) =>
          inner.l >= outer.l - 2 &&
          inner.t >= outer.t - 2 &&
          inner.r <= outer.r + 2 &&
          inner.b <= outer.b + 2;
        const hasPositionedUaAncestor = async (childNodeId, hostNodeId) => {
          for (let cur = parentOf.get(childNodeId); cur; cur = parentOf.get(cur)) {
            const ps = await styleMap(cur);
            if (
              (ps.position && ps.position !== "static") ||
              (ps.contain && /\b(?:paint|layout|strict|content)\b/i.test(ps.contain))
            ) {
              return true;
            }
            if (cur === hostNodeId) break;
          }
          return false;
        };
        const hasClippingUaAncestor = async (childNodeId, hostNodeId, childPos, hostBox) => {
          let sawContainingBlock = childPos !== "absolute" && childPos !== "fixed";
          for (
            let cur = parentOf.get(childNodeId);
            cur && cur !== hostNodeId;
            cur = parentOf.get(cur)
          ) {
            const ps = await styleMap(cur);
            const hasPaintContain = Boolean(
              ps.contain && /\b(?:paint|strict|content)\b/i.test(ps.contain),
            );
            const hasLayoutContain = Boolean(
              ps.contain && /\b(?:layout|strict|content)\b/i.test(ps.contain),
            );
            if ((ps.position && ps.position !== "static") || hasPaintContain || hasLayoutContain) {
              sawContainingBlock = true;
            }
            if (
              sawContainingBlock &&
              cdpClippingDisplay.has(ps.display) &&
              !cdpHasBoxOverflow(ps)
            ) {
              const ancBox = await getBox(cur);
              if (ancBox && boxFitsInside(ancBox, hostBox)) return true;
            }
          }
          return false;
        };
        const nodeHasText = (node) =>
          Array.isArray(node.children) &&
          node.children.some((c) => c.nodeType === 3 && c.nodeValue && c.nodeValue.trim());

        const cdpAllowedUaHosts = new Set([
          "INPUT",
          "TEXTAREA",
          "SELECT",
          "OPTGROUP",
          "OPTION",
          "PROGRESS",
          "METER",
          "AUDIO",
          "VIDEO",
          "IMG",
          "OBJECT",
          "EMBED",
          "USE",
        ]);
        if (uaShadowHosts.length > 4096) return false;
        let visibleUaHosts = 0;
        let auditedUaChildren = 0;
        for (const { host, children, hasDirectShadowText, isDetailsFallback } of uaShadowHosts) {
          if (!(await cdpIsRendered(host.nodeId))) continue;
          if (await cdpHasEffectiveZeroOpacity(host.nodeId)) continue;
          if (isDetailsFallback) {
            const hostBox = await getBox(host.nodeId);
            const hs = await styleMap(host.nodeId);
            const hostClips = cdpClippingDisplay.has(hs.display) && !cdpHasBoxOverflow(hs);
            for (const child of children) {
              const summaryBox = await getBox(child.nodeId);
              if (!summaryBox || (summaryBox.r <= summaryBox.l && summaryBox.b <= summaryBox.t)) {
                continue;
              }
              if (++visibleUaHosts > 256) return false;
              const cs = await styleMap(child.nodeId);
              if (cdpUaChildUnsafePaint(cs, "DETAILS")) return false;
              if (
                cs.display !== "contents" &&
                (cs.position === "fixed" ||
                  (cs.position === "absolute" &&
                    !(await hasPositionedUaAncestor(child.nodeId, host.nodeId))))
              ) {
                return false;
              }
              if (cs.visibility === "hidden" || cs.visibility === "collapse") continue;
              if (!hostBox || (!hostClips && !boxFitsInside(summaryBox, hostBox))) return false;
              const clippedSum = cdpToClipRect(summaryBox);
              if (clippedSum) {
                if (meta.opaqueRects.length >= 512) return false;
                meta.opaqueRects.push(clippedSum);
              }
            }
            continue;
          }
          const hostTag = (host.nodeName || "").toUpperCase();
          if (!cdpAllowedUaHosts.has(hostTag)) return false;
          if (++visibleUaHosts > 256) return false;
          const hostBox = await getBox(host.nodeId);
          const hs = await styleMap(host.nodeId);
          let hostClips = cdpClippingDisplay.has(hs.display) && !cdpHasBoxOverflow(hs);
          if (
            !hostClips &&
            (hostTag === "OPTGROUP" || hostTag === "OPTION") &&
            hs.position !== "fixed" &&
            hs.position !== "absolute"
          ) {
            for (let anc = parentOf.get(host.nodeId); anc; anc = parentOf.get(anc)) {
              const ancName = nodeNameOf.get(anc);
              const as = await styleMap(anc);
              if (ancName === "SELECT") {
                if (cdpClippingDisplay.has(as.display) && !cdpHasBoxOverflow(as)) {
                  hostClips = true;
                }
                break;
              }
              if (as.position === "fixed" || as.position === "absolute") {
                break;
              }
            }
          } else if (!hostClips && hostTag === "USE") {
            for (let anc = parentOf.get(host.nodeId); anc; anc = parentOf.get(anc)) {
              if ((nodeNameOf.get(anc) || "").toUpperCase() === "SVG") {
                const ss = await styleMap(anc);
                if (!cdpHasBoxOverflow(ss)) {
                  hostClips = true;
                }
                break;
              }
            }
          }
          if (hasDirectShadowText && !hostClips) return false;
          if (hostTag === "USE" && hostClips) {
            if (children.some((c) => (c.nodeName || "").toUpperCase() === "FOREIGNOBJECT")) {
              return false;
            }
            continue;
          }
          for (const child of children) {
            if (++auditedUaChildren > 2048) return false;
            if (!(await cdpIsRendered(child.nodeId))) continue;
            if (await cdpHasEffectiveZeroOpacity(child.nodeId)) continue;
            const cs = await styleMap(child.nodeId);
            // Check ink-overflow paint effects and positioning escapes BEFORE visibility:hidden
            // and DOM.getBoxModel so hidden UA containers cannot relocate or filter visible children.
            if (cdpUaChildUnsafePaint(cs, hostTag)) return false;
            if (cs.display !== "contents") {
              const escapesPos =
                cs.position === "fixed" ||
                (cs.position === "absolute" &&
                  !(await hasPositionedUaAncestor(child.nodeId, host.nodeId)));
              if (escapesPos) return false;
            }
            if (cs.visibility === "hidden" || cs.visibility === "collapse") continue;
            if (cs.display === "contents") {
              if (cdpUaChildHasMedia(cs)) return false;
              if (
                !hostClips &&
                nodeHasText(child) &&
                (!hostBox ||
                  !(await hasClippingUaAncestor(child.nodeId, host.nodeId, "static", hostBox)))
              ) {
                return false;
              }
              continue;
            }
            if (hostClips && hostBox) continue;
            const hasText = nodeHasText(child);
            const childBox = await getBox(child.nodeId);
            const hasNonEmptyBox = Boolean(
              childBox && (childBox.r > childBox.l || childBox.b > childBox.t),
            );
            const overflowsHost =
              hasNonEmptyBox && hostBox ? !boxFitsInside(childBox, hostBox) : false;
            const childClipsSelf =
              Boolean(childBox) &&
              !overflowsHost &&
              cdpClippingDisplay.has(cs.display) &&
              !cdpHasBoxOverflow(cs);
            if (
              !hostClips &&
              hasText &&
              !childClipsSelf &&
              (!hostBox ||
                !(await hasClippingUaAncestor(child.nodeId, host.nodeId, cs.position, hostBox)))
            ) {
              return false;
            }
            if (!hasNonEmptyBox) continue;
            if (!hostBox) return false;
            if (overflowsHost && !hostClips) {
              if (hasText || cdpUaChildHasMedia(cs)) {
                return false;
              }
              const clippedChild = cdpToClipRect(childBox);
              if (clippedChild) {
                if (meta.opaqueRects.length >= 512) return false;
                meta.opaqueRects.push(clippedChild);
              }
            }
          }
        }
        return true;
      } finally {
        await page.cdp("CSS.disable").catch(() => {});
        await page.cdp("DOM.disable").catch(() => {});
      }
    })();
    if (!cdpSafe) return { screenshotError: true };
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

// A runner's approved steps, done in order on the page that is read next. `ops` adapts the browser
// and every step receives the time left. The page must be on the approved site before each step,
// so a redirect never receives a typed value; a failed step, a page off the site or a near deadline
// skips the rest, and the page is still read so the runner sees where it stopped.
function onSite(address, site) {
  try {
    const url = new URL(address);
    if (url.protocol !== "https:" && (url.protocol !== "http:" || site?.secure === true)) return false;
    const host = url.hostname.toLowerCase().replace(/\.$/, "").replace(/^www\./, "");
    return typeof site?.host === "string" && site.host.length > 0 &&
      (host === site.host || (site.subdomains === true && host.endsWith("." + site.host)));
  } catch {
    return false;
  }
}

class OffSite extends Error {}

async function runActions(ops, input) {
  const actions = Array.isArray(input.actions) ? input.actions : [];
  // Adapters call this with the address of the document that holds the target, in the same step
  // that acts on it, so a navigation in between cannot move the input to another site.
  const allowed = (address) => {
    if (!onSite(address, input.site)) throw new OffSite("off_site");
  };
  // Keep time for the read that follows.
  const until = (input.deadline ?? Date.now() + 45000) - 15000;
  for (let index = 0; index < actions.length; index += 1) {
    const left = until - Date.now();
    if (left < 250) return { done: index, failed: index, reason: "timeout" };
    const action = actions[index];
    const budget = Math.min(5000, left);
    try {
      if (!onSite(await ops.url(), input.site)) return { done: index, failed: index, reason: "moved" };
      if (action.type === "click" && typeof action.selector === "string") await ops.click(action.selector, budget, allowed);
      else if (action.type === "click" && typeof action.text === "string") await ops.clickText(action.text, budget, allowed);
      else if (action.type === "type") {
        // Find the field first, then check the site again: a redirect may land while it waits.
        await ops.resolve(action.selector, budget);
        if (!onSite(await ops.url(), input.site)) return { done: index, failed: index, reason: "moved" };
        await ops.fill(action.selector, action.text, 1000, allowed);
      } else if (action.type === "press") await ops.press(action.key);
      else if (action.type === "wait") await ops.wait(Math.min(budget, Math.max(0, Number(action.ms) || 0)));
      else return { done: index, failed: index, reason: "not_done" };
      await ops.settle(Math.max(1, Math.min(3000, until - Date.now()))).catch(() => {});
    } catch (error) {
      if (error instanceof OffSite) return { done: index, failed: index, reason: "moved" };
      const timedOut = /time ?out|timed out/i.test(String(error?.message ?? error));
      return { done: index, failed: index, reason: timedOut ? "timeout" : "not_done" };
    }
    if (!onSite(await ops.url(), input.site)) return { done: index + 1, failed: index, reason: "moved" };
  }
  return { done: actions.length };
}

export { inspectPage, QUIET_PERMISSIONS, runActions };

