/**
 * Builds the documents that HTML and React artifacts run in (P04, PD-58).
 *
 * The frame is sandboxed without same-origin access; this policy is the first thing in the
 * document, so no artifact script can run before it applies. Libraries are inlined, so the
 * frame never needs to request anything.
 */
export const ARTIFACT_CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  "img-src data:",
  "font-src data:",
  "media-src data:",
  "connect-src 'none'",
  "frame-src 'none'",
  "worker-src 'none'",
  "form-action 'none'",
  "base-uri 'none'",
].join("; ");

const CSP_META = `<meta http-equiv="Content-Security-Policy" content="${ARTIFACT_CSP}">`;

/** Signals between the frame and the panel: ready, error, and answers to the panel's ping. */
export const ARTIFACT_BOOTSTRAP = `(function(){
var post=function(m){try{parent.postMessage(m,"*")}catch(e){}};
window.__pookaReport=function(err){post({type:"pooka-error",message:String((err&&err.message)||err||"")})};
addEventListener("message",function(e){if(e.source===parent&&e.data&&e.data.type==="pooka-ping")post({type:"pooka-pong",id:e.data.id})});
addEventListener("error",function(e){post({type:"pooka-error",message:String(e.message||"")})});
addEventListener("unhandledrejection",function(e){window.__pookaReport(e.reason)});
addEventListener("load",function(){post({type:"pooka-ready"})});
})();`;

const escapeScript = (code: string) => code.replace(/<\/script/gi, "<\\/script");

/** An HTML artifact with the offline policy placed before any of its own content. */
export function buildHtmlArtifactDocument(source: string): string {
  const head = `${CSP_META}<script>${ARTIFACT_BOOTSTRAP}</script>`;
  const doctype = source.match(/^\s*<!doctype[^>]*>/i);
  if (doctype) return doctype[0] + head + source.slice(doctype[0].length);
  return head + source;
}

export interface ReactArtifactParts {
  code: string;
  css: string;
  runtime: string;
  /** Third-party notices, kept in exported files (PD-59). */
  licenses?: string;
}

/** A React artifact: policy, styles, signals, bundled libraries, the component, then mount. */
export function buildReactArtifactDocument({ code, css, runtime, licenses }: ReactArtifactParts): string {
  // At the end, so the charset stays within the first bytes a browser scans.
  const notice = licenses ? `\n<!--\n${licenses.replace(/--+>?/g, "- -")}\n-->\n` : "";
  const mount = `(function(){var M=window.__pookaModules;var module={exports:{}};var exports=module.exports;
function require(n){if(!Object.prototype.hasOwnProperty.call(M,n))throw new Error("Unsupported library: "+n);return M[n];}
try{${code}
;var C=module.exports.default;var R=M["react-dom/client"].createRoot(document.getElementById("root"),{onUncaughtError:function(e){window.__pookaReport(e)}});R.render(M.react.createElement(C));}catch(e){window.__pookaReport(e)}})();`;
  return (
    `<!doctype html><html><head>${CSP_META}<meta charset="utf-8">` +
    `<style>${css.replace(/<\/style/gi, "<\\/style")}</style>` +
    `<script>${ARTIFACT_BOOTSTRAP}</script></head><body><div id="root"></div>` +
    `<script>${escapeScript(runtime)}</script><script>${escapeScript(mount)}</script></body></html>${notice}`
  );
}
