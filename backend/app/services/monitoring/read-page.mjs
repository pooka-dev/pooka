// Only the serialized rule comes from the host. Page content is always data.

class Stage extends Error {
  constructor(reason) {
    super(reason);
    this.reason = reason;
  }
}

// Ends a step before the host stops this process, so the run reports why it stopped.
function beforeDeadline(step, reason) {
  const remaining = (input.deadline ?? Date.now() + 45000) - Date.now();
  if (remaining <= 0) return Promise.reject(new Stage("timeout"));
  let timer;
  return Promise.race([
    step,
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Stage(reason)), remaining);
    }),
  ]).finally(() => clearTimeout(timer));
}

// The profile chosen in settings, or ego lite's own default profile with the user's sign-ins.
// A chosen profile that no longer exists is not replaced by another person's profile.
async function createMonitorSpace() {
  const list = await beforeDeadline(profiles(), "browser_unreachable");
  const profile = input.profile
    ? list.find((entry) => entry.id === input.profile)
    : list.find((entry) => entry.isDefault === true) ?? list[0];
  if (typeof profile?.id !== "string" || !profile.id) throw new Stage("no_profile");
  return taskSpace("pooka " + input.run, { profileId: profile.id });
}

let task;
let delegated = false;
let quietScript;
try {
  task =
    input.space === null
      ? await createMonitorSpace()
      : await takeOverTaskSpace(input.space).catch(() => {
          throw new Stage("space_gone");
        });
  let page = task.page("p1");
  if (input.space === null) {
    // Best effort: a page that still asks for a permission is reported as browser_prompt.
    // The timer is cleared so the script exits as soon as the read ends.
    let timer;
    quietScript = await Promise.race([
      (async () => page.cdp("Page.addScriptToEvaluateOnNewDocument", { source: QUIET_PERMISSIONS }))(),
      new Promise((resolve) => { timer = setTimeout(resolve, 3000); }),
    ]).catch(() => undefined).finally(() => clearTimeout(timer));
    await beforeDeadline(page.goto(input.url), "timeout");
  }
  else {
    const active = (await task.tabs()).find(
      (tab) => tab.active && tab.url === input.url,
    );
    if (active)
      page = active.label
        ? task.page(active.label)
        : await task.adopt(active.page);
    // After a sign-in a chat read opens the requested page in the same tab, then closes it.
    else if (input.mode === "chat") await beforeDeadline(page.goto(input.url), "timeout");
  }
  // CSS selectors only, and text as an exact quoted match: other prefixes are ego lite locators.
  // The host refuses selectors with locator syntax and text with quotes or backslashes.
  const acted = input.actions?.length
    ? await runActions({
        click: (selector, timeout) => page.click("loc=css:" + selector, { timeout }),
        clickText: (text, timeout) => page.click('text="' + text + '"', { timeout }),
        // The field must be in the top document; ego lite's own fill would also look in frames.
        resolve: (selector, timeout) =>
          page.waitForFunction((css) => document.querySelector(css) !== null, selector, { timeout }),
        // Focus and select the top-document field and report its document's address in one call,
        // then insert the text into that focused field.
        fill: async (selector, text, _timeout, allowed) => {
          const target = await page.evaluate((css) => {
            const field = document.querySelector(css);
            if (!field?.isConnected || field.ownerDocument !== document) return null;
            field.focus();
            if (document.activeElement !== field) return null;
            if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) field.select();
            else if (field.isContentEditable) {
              const range = document.createRange();
              range.selectNodeContents(field);
              const selection = getSelection();
              selection.removeAllRanges();
              selection.addRange(range);
            } else return null;
            return location.href;
          }, selector);
          if (target === null) throw new Error("Field not found in the page");
          allowed(target);
          allowed(await page.url());
          await page.keyboard.insertText(text);
        },
        press: (key) => page.keyboard.press(key),
        wait: (ms) => page.waitForTimeout(ms),
        settle: (timeout) => page.waitForLoadState("load", { timeout }),
        url: () => page.url(),
      }, input)
    : null;
  const result = await inspectPage(page, input);
  if (acted) result.actions = acted;
  if (result.status === "WAITING_AUTH" || result.status === "WAITING_CAPTCHA") {
    // The user signs in with the site's own permission prompts.
    if (quietScript?.identifier)
      await page.cdp("Page.removeScriptToEvaluateOnNewDocument", { identifier: quietScript.identifier })
        .catch(() => {});
    await task.handOff();
    delegated = true;
    result.space = task.spaceId;
  } else {
    await task.finish({ keep: [] });
  }
  console.log("POOKA_RESULT " + JSON.stringify(result));
} catch (error) {
  if (task && !delegated && task.ownership === "agent") {
    try {
      await task.finish({ keep: [] });
    } catch {
      /* The user may now hold control. */
    }
  }
  // Details go to the host's local log only; the result carries a fixed code.
  // Keep stderr under POSIX PIPE_BUF so it cannot interleave with stdout's POOKA_RESULT line.
  console.error(String(error?.stack ?? error).slice(0, 2048));
  const reason = error instanceof Stage ? error.reason : "browser_script";
  console.log("\nPOOKA_RESULT " + JSON.stringify({ status: "BROWSER_ERROR", reason }));
}
