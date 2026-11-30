// Only the serialized rule comes from the host. Page content is always data.
const MONITOR_PROFILE_INDEX = 1; // One-based position in the ego-lite profile list.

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

async function readVisible(page) {
  return page.evaluate(
    ({ selector, expectedUrl }) => {
      const here = new URL(location.href),
        expected = new URL(expectedUrl);
      if (
        here.origin !== expected.origin ||
        here.pathname !== expected.pathname ||
        here.search !== expected.search
      )
        return { auth: true };
      if (
        [
          ...document.querySelectorAll(
            "input[type=password],input[autocomplete=one-time-code]",
          ),
        ].some((el) => el.getClientRects().length)
      )
        return { auth: true };
      const nodes = document.querySelectorAll(selector);
      if (
        nodes.length !== 1 ||
        !(nodes[0] instanceof HTMLElement) ||
        !nodes[0].getClientRects().length
      )
        return { error: true };
      const element = nodes[0];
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
      return text && text.length <= 32000 ? { text } : { error: true };
    },
    { selector: input.selector, expectedUrl: input.url },
  );
}

async function semanticText(page, visible) {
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

async function responseField(page, scope) {
  // The owner authorized this exact same-origin response. Only page-initiated requests are observed.
  await page.cdp("Network.enable", {
    maxTotalBufferSize: 1000000,
    maxResourceBufferSize: 200000,
  });
  try {
    await page.events();
    await page.reload();
    await page.waitForLoadState();
    const visible = await readVisible(page);
    if (!visible.text) return visible.auth ? visible : { error: true };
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

async function createMonitorSpace() {
  const profile = (await profiles())[MONITOR_PROFILE_INDEX - 1];
  if (typeof profile?.id !== "string" || !profile.id) {
    throw new Error("The monitoring browser profile is unavailable.");
  }
  return taskSpace("pooka " + input.run, { profileId: profile.id });
}

let task;
let delegated = false;
try {
  task =
    input.space === null
      ? await createMonitorSpace()
      : await takeOverTaskSpace(input.space);
  let page = task.page("p1");
  if (input.space === null) await page.goto(input.url);
  else {
    const active = (await task.tabs()).find(
      (tab) => tab.active && tab.url === input.url,
    );
    if (active)
      page = active.label
        ? task.page(active.label)
        : await task.adopt(active.page);
  }
  let result = await readVisible(page);
  if (input.responseScope && !result.auth)
    result = result.text
      ? await responseField(page, input.responseScope)
      : { error: true };
  else if (result.text) result = await semanticText(page, result);
  if (result.auth) {
    delegated = true;
    await task.handOff();
    console.log(
      "POOKA_RESULT " +
        JSON.stringify({ status: "WAITING_AUTH", space: task.spaceId }),
    );
  } else {
    await task.finish({ keep: [] });
    console.log(
      "POOKA_RESULT " +
        JSON.stringify(
          result.scopeMismatch
            ? { status: "SCOPE_MISMATCH" }
            : result.text
            ? { status: "COLLECTED", text: result.text }
            : result.png
              ? { status: "CANVAS_READY", png: result.png }
              : { status: "INCOMPLETE" },
        ),
    );
  }
} catch {
  if (task && !delegated && task.ownership === "agent") {
    try {
      await task.finish({ keep: [] });
    } catch {
      /* The user may now hold control. */
    }
  }
  console.log('POOKA_RESULT {"status":"BROWSER_ERROR"}');
}
