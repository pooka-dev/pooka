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
  if (result.text) return {
    status: "COLLECTED",
    text: result.text,
    ...(result.truncated ? { truncated: true } : {}),
    ...(result.finalUrl ? { finalUrl: result.finalUrl } : {}),
  };
  if (result.png) return { status: "CANVAS_READY", png: result.png };
  return { status: "INCOMPLETE" };
}

export { inspectPage, QUIET_PERMISSIONS };
