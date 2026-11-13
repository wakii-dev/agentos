// Test-only fixture (record lane R7). What a password manager's inline
// autofill menu does: while a password field has focus, an iframe of the
// extension's OWN page (chrome-extension://<other id>/menu.html) sits in the
// document; it goes away when the field loses focus.
//
// Chrome refuses a debugger client of one extension access to a frame of
// another, so the frame appearing detaches the recorder (`target_closed`, tab
// still open) and re-attaching fails ("Cannot access a chrome-extension:// URL
// of different extension") for as long as the frame is there.
//
// Opt-in per page (`<html data-foreign-frame="on">`) so the replay lane and the
// other record scenarios are untouched.
(() => {
  if (document.documentElement.dataset.foreignFrame !== "on") return;
  const ID = "__e2e_foreign_menu";
  document.addEventListener("focusin", (event) => {
    const node = event.target;
    if (!node || node.type !== "password" || document.getElementById(ID)) return;
    const frame = document.createElement("iframe");
    frame.id = ID;
    frame.src = chrome.runtime.getURL("menu.html");
    frame.style.cssText = "position:fixed;top:0;right:0;width:220px;height:80px;border:1px solid #888";
    document.body.appendChild(frame);
  });
  document.addEventListener("focusout", (event) => {
    if (event.target?.type === "password") document.getElementById(ID)?.remove();
  });
})();
