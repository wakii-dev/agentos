/**
 * Which recorded fields are secrets (spec cowork-recording-reliability R-6).
 *
 * A secret's value never leaves the page: the recorder reports `value: null,
 * sensitive: true`. Passwords and one-time codes usually say what they are
 * (`type=password`, `autocomplete=one-time-code`, a name or a label); a captcha
 * often does not — a neutral id like `#cvalue`, no label, just a picture next
 * to a short text box. So the decision is a small score over GENERIC signals
 * the page exposes, never a list of sites or ids.
 *
 * | signal                                                         | score |
 * |----------------------------------------------------------------|-------|
 * | `type=password`                                                |  10   |
 * | `autocomplete` = one-time-code / current-password / new-password |  10 |
 * | name / id / placeholder / aria-label / title / label text says  |  10   |
 * |   password, mật khẩu, OTP, one-time, captcha, verification or    |       |
 * |   security code, mã xác nhận / xác thực / kiểm tra / bảo mật     |       |
 * | the field's own picture (below) is described as a captcha      |  10   |
 * | a short field (`maxlength` 1..8) in a sign-in form / dialog    |  10   |
 * |   (one that holds a password field) where ANY picture is       |       |
 * |   described as a captcha                                       |       |
 * | a captcha-shaped picture next to a text field (below)          |   2   |
 * | a password field in the same form / dialog                     |   1   |
 * | `maxlength` 1..8                                               |   1   |
 *
 * Sensitive at [`SENSITIVE_THRESHOLD`] (3): a named secret on its own; a
 * picture next to a text box only together with a password field nearby or a
 * short `maxlength` — a lone picture beside a field (a logo by a search box)
 * is not enough.
 *
 * "Next to" is found by the page (`RECORDER_SOURCE`): walking up at most four
 * ancestors of the field while the container holds no OTHER text field, the
 * largest `img` / `canvas` / `svg` found. "Captcha-shaped" is a banner-like box,
 * 50–320 × 18–100 px with a width/height ratio of 1.5–8 — an eye or magnifier
 * icon (≈16–24 px square) is not. That walk stops at the first container
 * holding another text field, so a captcha box whose picture sits one level
 * further out (beside the password row) has no picture of its own (TD-0607);
 * the sign-in-form row above covers it by searching the whole form for a
 * picture *described* as a captcha — a description only, never the size rule,
 * so a logo in the form does not make the user-name field a secret.
 */

/** What the page measures about one form field. Plain data, no DOM. */
export type FieldFeatures = {
  /** Lower-case tag name: `input`, `textarea`. */
  tag: string;
  /** Lower-case `type` attribute ("" when absent). */
  type: string;
  /** Lower-case `autocomplete` attribute. */
  autocomplete: string;
  /** `name` + `id`, lower-case. */
  idents: string;
  /** placeholder + aria-label + title + label texts, lower-case. */
  texts: string;
  /** `maxlength`, or -1 when absent. */
  maxLength: number;
  /** The picture next to the field, if any. */
  image: { text: string; width: number; height: number } | null;
  /** A password field shares the field's form or dialog. */
  passwordNearby: boolean;
  /**
   * What describes every picture in the field's form / dialog (src, alt, id,
   * class, title, aria-label, parent id/class), lower-case; "" when none.
   */
  scopePictures: string;
};

/** Score at which a field is a secret. */
export const SENSITIVE_THRESHOLD = 3;

/**
 * Scores a field (table above). Self-contained ON PURPOSE — no outer names —
 * because its source is injected into the page as-is (`toString()`).
 */
export function sensitivityScore(f: FieldFeatures): number {
  const SECRET =
    /password|passwd|passcode|pwd|mật\s*khẩu|captcha|capcha|(^|[^a-z])otp|otp($|[^a-z])|one[-\s]?time|verification\s*code|security\s*code|mã\s*(xác\s*(nhận|thực|minh)|kiểm\s*tra|bảo\s*mật|otp|captcha)/i;
  const CAPTCHA_PICTURE = /captcha|capcha|mã\s*(xác|kiểm|bảo)/i;
  if (f.type === "password") {
    return 10;
  }
  if (/one-time-code|current-password|new-password/.test(f.autocomplete)) {
    return 10;
  }
  if (SECRET.test(f.idents) || SECRET.test(f.texts)) {
    return 10;
  }
  const textLike =
    f.tag === "input" && ["", "text", "tel", "number", "search"].indexOf(f.type) >= 0;
  if (!textLike) {
    return 0;
  }
  let score = 0;
  if (f.image) {
    if (CAPTCHA_PICTURE.test(f.image.text)) {
      return 10;
    }
    const { width, height } = f.image;
    const ratio = height > 0 ? width / height : 0;
    if (width >= 50 && width <= 320 && height >= 18 && height <= 100
      && ratio >= 1.5 && ratio <= 8) {
      score += 2;
    }
  }
  // TD-0607: a short box in a sign-in form whose captcha picture is not
  // "next to" it by the walk above (another text field sits in between).
  if (f.passwordNearby && f.maxLength > 0 && f.maxLength <= 8
    && CAPTCHA_PICTURE.test(f.scopePictures)) {
    return 10;
  }
  if (f.passwordNearby) {
    score += 1;
  }
  if (f.maxLength > 0 && f.maxLength <= 8) {
    score += 1;
  }
  return score;
}

/**
 * In-page signal: every secret field the person typed into is gone (F-2).
 * Not a step — it marks the step before it as the end of the sign-in.
 */
export const SECRETS_GONE = "secrets_gone";

/**
 * The page half, spliced into `RECORDER_SOURCE` (which defines `BINDING`,
 * `text`): measures a field into [`FieldFeatures`], scores it with the
 * function above, and watches the secret fields the person used so the end of
 * a sign-in that never changes the address can be told (F-2).
 */
export const PAGE_FIELD_SOURCE = `  // R-6: \`sensitivityScore\` is the function above, injected verbatim;
  // this part only measures the page.
  const sensitivityScore = ${sensitivityScore.toString()};
  const TEXT_FIELDS = "input:not([type]), input[type=text], input[type=tel], "
    + "input[type=number], input[type=search], input[type=password], input[type=email]";
  const PASSWORD_FIELDS = "input[type=password], input[autocomplete*=password], "
    + "input[name*=pass i], input[id*=pass i]";
  const attr = (el, name) => (el && el.getAttribute && el.getAttribute(name)) || "";

  const PICTURES = "img, canvas, svg";
  const pictureText = (el) => {
    const parent = el.parentElement;
    return [attr(el, "src").slice(0, 300), attr(el, "alt"), el.id, attr(el, "class"),
      attr(el, "title"), attr(el, "aria-label"), parent ? parent.id : "",
      attr(parent, "class")].join(" ");
  };
  const nestedInSvg = (el) => Boolean(el.parentElement && el.parentElement.closest("svg"));

  // The largest picture beside the field, looking up at most 4 ancestors and
  // stopping at the first container that also holds another text field.
  const neighbourImage = (node) => {
    let box = node.parentElement;
    for (let depth = 0; box && depth < 4; depth += 1, box = box.parentElement) {
      if (box.querySelectorAll(TEXT_FIELDS).length > 1) { return null; }
      let best = null;
      box.querySelectorAll(PICTURES).forEach((el) => {
        if (nestedInSvg(el)) { return; }
        const rect = el.getBoundingClientRect();
        if (!best || rect.width * rect.height > best.width * best.height) {
          best = { text: pictureText(el), width: rect.width, height: rect.height };
        }
      });
      if (best) { return best; }
    }
    return null;
  };

  // TD-0607: what describes every picture in the field's form / dialog (capped,
  // a page with hundreds of icons must not make each keystroke slow).
  const scopePicturesOf = (scope) => {
    if (!scope) { return ""; }
    const out = [];
    const all = scope.querySelectorAll(PICTURES);
    for (let i = 0; i < all.length && out.length < 20; i += 1) {
      if (!nestedInSvg(all[i])) { out.push(pictureText(all[i])); }
    }
    return out.join(" ").toLowerCase();
  };

  // The labels that name the field. \`node.labels\` follows \`for=\` through
  // getElementById, i.e. to the FIRST element with that id in the document: a
  // sign-in modal rendered after a page form that reuses the id (KB-2 F-1 —
  // the tax portal's home-page lookup form and its login dialog both have
  // \`#cvalue\` + \`<label for="cvalue">\`) gets no label at all. So the
  // \`label[for=id]\` nearest the field also counts — the first ancestor that
  // holds one, as long as that ancestor holds no other element with the id.
  const labelsOf = (node) => {
    const out = node.labels ? Array.prototype.slice.call(node.labels) : [];
    if (!node.id) { return out; }
    const id = CSS.escape(node.id);
    let box = node.parentElement;
    for (let depth = 0; box && depth < 8; depth += 1, box = box.parentElement) {
      const near = box.querySelectorAll("label[for='" + id + "']");
      if (near.length === 0) { continue; }
      if (box.querySelectorAll("[id='" + id + "']").length === 1) {
        near.forEach((label) => { if (out.indexOf(label) < 0) { out.push(label); } });
      }
      break;
    }
    return out;
  };

  const featuresOf = (node) => {
    const scope = node.closest("form, dialog, [role=dialog], [role=alertdialog], [aria-modal=true]")
      || (node.parentElement && node.parentElement.parentElement
        && node.parentElement.parentElement.parentElement);
    const others = scope ? Array.prototype.filter.call(
      scope.querySelectorAll(PASSWORD_FIELDS), (el) => el !== node) : [];
    const labels = labelsOf(node).map(text).join(" ");
    const max = node.maxLength;
    return {
      tag: node.tagName.toLowerCase(),
      type: attr(node, "type").toLowerCase(),
      autocomplete: attr(node, "autocomplete").toLowerCase(),
      idents: (attr(node, "name") + " " + node.id).toLowerCase(),
      texts: [attr(node, "placeholder"), attr(node, "aria-label"), attr(node, "title"), labels]
        .join(" ").toLowerCase(),
      maxLength: typeof max === "number" && max > 0 ? max : -1,
      image: neighbourImage(node),
      passwordNearby: others.length > 0,
      scopePictures: others.length > 0 ? scopePicturesOf(scope) : "",
    };
  };

  const sensitive = (node) => {
    const tag = node.tagName.toLowerCase();
    if (tag !== "input" && tag !== "textarea") { return false; }
    // \`type\` read live: a password shown by an eye toggle is type=text now.
    const features = featuresOf(node);
    features.type = (node.type || features.type).toLowerCase();
    return sensitivityScore(features) >= ${SENSITIVE_THRESHOLD};
  };

  // F-2: the sign-in is over when every secret field the person used is gone
  // (detached or hidden — a modal closed after its XHR) and no field with the
  // same id/name took its place (a re-render). Reported once per sign-in; a
  // full navigation needs no signal, the navigate step says it.
  const watched = [];
  let watchTimer = 0;
  const shown = (el) => el.isConnected && el.getClientRects().length > 0
    && getComputedStyle(el).visibility !== "hidden";
  const replaced = (el) => {
    const keys = [el.id ? "#" + CSS.escape(el.id) : "",
      attr(el, "name") ? "[name='" + CSS.escape(attr(el, "name")) + "']" : ""]
      .filter(Boolean).join(", ");
    return keys ? Array.prototype.some.call(document.querySelectorAll(keys),
      (other) => other !== el && shown(other)) : false;
  };
  const checkGone = () => {
    if (watched.length === 0 || !watched.every((el) => !shown(el) && !replaced(el))) { return; }
    watched.length = 0;
    clearInterval(watchTimer);
    watchTimer = 0;
    try { window[BINDING](JSON.stringify({ signal: ${JSON.stringify(SECRETS_GONE)} })); }
    catch (error) { /* the recording ended */ }
  };
  const watch = (node) => {
    if (watched.indexOf(node) < 0) { watched.push(node); }
    if (!watchTimer) { watchTimer = setInterval(checkGone, 250); }
  };

`;
