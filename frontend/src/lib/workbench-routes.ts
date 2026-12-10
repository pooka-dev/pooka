const uuid = "[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}";
const room = `conversations/${uuid}`;
const runs = `${room}/documents/runs`;
const columns = `${runs}/${uuid}/column-rules`;
const column = `${columns}/[a-fA-F0-9]{32}`;
const monitors = `${room}/monitors`;
const cliLogin = "runtime/cli-accounts/(?:codex|claude|agy)/login";
const runnerAccounts = "runtime/runner-accounts/(?:codex|claude)";
const runnerAccount = `${runnerAccounts}/[0-9a-f]{16}`;

// Only these operations may receive the session's bearer token from this proxy.
const allowed = {
  GET: [
    "attention",
    "pages",
    `runtime/rooms/${uuid}/cli-chat`,
    `runtime/rooms/${uuid}/cli-runs/${uuid}/events`,
    `runtime/rooms/${uuid}/aliases`,
    "storage",
    `runtime/doctor`,
    "runtime/browser-profiles",
    "runtime/document-tools",
    "analytics",
    cliLogin,
    runnerAccounts,
    "runtime/runner-usage/(?:claude|agy)",
    "runtime/local-model",
    "runtime/token-usage",
    `runtime/rooms/${uuid}/token-usage`,
    `${room}/workspace`,
    runs,
    `${room}/documents/workbooks/${uuid}`,
    `${room}/documents/hancom/${uuid}/page/[0-9]{1,3}`,
    `${runs}/${uuid}`,
    `${runs}/${uuid}/restore-preview`,
    `${runs}/${uuid}/(?:approved|draft)-file`,
    columns,
    monitors,
    "schedules/missed",
    `${monitors}/(?:task-sources|external-destinations|posts)`,
    `${monitors}/${uuid}/history`,
    `${monitors}/runs/${uuid}`,
    `${monitors}/runs/${uuid}/screenshot`,
    `${monitors}/${uuid}/notices/history`,
  ],
  POST: [
    "schedules/missed/run",
    "storage/repair",
    "runtime/local-model/probe",
    "runtime/chrome-profile",
    "runtime/masking-preview",
    "runtime/browser-profiles/import",
    "analytics/page-views",
    cliLogin,
    "runtime/cli-accounts/claude/login/code",
    "runtime/cli-accounts/(?:codex|claude|agy)/(?:terminal|install)",
    "runtime/installers/ego-lite",
    runnerAccounts,
    `${runnerAccount}/login`,
    "pages",
    `runtime/rooms/${uuid}/alias-candidates`,
    `runtime/rooms/${uuid}/cli-input-plan`,
    `runtime/rooms/${uuid}/web-sources`,
    `runtime/rooms/${uuid}/cli-runs/${uuid}/(?:input|input-plan|answer|page-requests|page-logins)`,
    `${room}/documents/image-redactions`,
    `${room}/file-pseudonyms`,
    `runtime/rooms/${uuid}/cli-chat`,
    runs,
    `${room}/documents/workspace-workbook`,
    `${room}/documents/workbooks/${uuid}/edits`,
    `${runs}/${uuid}/(?:preview|propose|correct|approve|reject|execute|restore)`,
    monitors,
    `${monitors}/(?:preview|search|schedule-detection|schedule-draft-context|proposals)`,
    `${monitors}/proposals/${uuid}/confirm`,
    `${monitors}/${uuid}/(?:run|resume|confirm|skip|cancel)`,
    `${monitors}/${uuid}/runs/${uuid}/(?:consent|notice-review)`,
    `${monitors}/${uuid}/(?:convert-notice|notices)`,
  ],
  PUT: [
    column,
    `pages/${uuid}`,
    `runtime/rooms/${uuid}/aliases`,
    `runtime/rooms/${uuid}/cli-preferences`,
    "runtime/priorities",
    "runtime/browser-profile",
    "runtime/local-model",
    "runtime/default-models/(?:codex|claude|agy|anthropic|openai|google)",
    `${runnerAccounts}/active`,
    "analytics",
    "storage",
  ],
  PATCH: [`${monitors}/${uuid}/notices`, `${monitors}/${uuid}`, `${monitors}/${uuid}/runs/${uuid}/checklist/(?:[0-9]|1[0-9])`],
  DELETE: [cliLogin, "runtime/cli-accounts/(?:codex|claude|agy)", runnerAccount, `${room}/documents/workbooks/${uuid}/edits/${uuid}`, column, `pages/${uuid}`, `runtime/rooms/${uuid}/aliases`, `${monitors}/${uuid}`, `${monitors}/proposals/${uuid}`, `${monitors}/runs/${uuid}/screenshot`],
};
const routes = new Map(
  Object.entries(allowed).map(([method, paths]) => [
    method,
    new RegExp(`^(?:${paths.join("|")})$`),
  ]),
);
export function workbenchBackendPath(method: string, segments: string[]): string | undefined {
  if (segments.some((part) => !/^[a-zA-Z0-9-]+$/.test(part))) return;
  const path = segments.join("/");
  if (routes.get(method)?.test(path)) return "/api/v1/" + path;
}
