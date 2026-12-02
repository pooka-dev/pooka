// Only the serialized rule comes from the host. Page content is always data.
const MONITOR_PROFILE_INDEX = 1; // One-based position in the ego-lite profile list.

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

async function createMonitorSpace() {
  const profile = (await beforeDeadline(profiles(), "browser_unreachable"))[MONITOR_PROFILE_INDEX - 1];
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
  }
  const result = await inspectPage(page, input);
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
  console.error(error?.stack ?? String(error));
  const reason = error instanceof Stage ? error.reason : "browser_script";
  console.log("POOKA_RESULT " + JSON.stringify({ status: "BROWSER_ERROR", reason }));
}
