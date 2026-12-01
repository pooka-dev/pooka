// Only the serialized rule comes from the host. Page content is always data.
const MONITOR_PROFILE_INDEX = 1; // One-based position in the ego-lite profile list.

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
  const result = await inspectPage(page, input);
  if (result.status === "WAITING_AUTH" || result.status === "WAITING_CAPTCHA") {
    await task.handOff();
    delegated = true;
    result.space = task.spaceId;
  } else {
    await task.finish({ keep: [] });
  }
  console.log("POOKA_RESULT " + JSON.stringify(result));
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
