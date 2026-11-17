// Visible text comes only from the backend strings file (no text is written in the code).
// The UI shows the Korean ("ko") map.

// Return the lines for a key. Label keys hold two lines (a list); others hold one string.
export function lines(strings, key) {
  const value = strings && strings.ko ? strings.ko[key] : undefined;
  if (value === undefined || value === null) {
    return [key];
  }
  return Array.isArray(value) ? value : [String(value)];
}

// Return one text for a key, filling {name} placeholders from vars.
export function text(strings, key, vars) {
  let out = lines(strings, key).join(" / ");
  if (vars) {
    for (const name of Object.keys(vars)) {
      out = out.split("{" + name + "}").join(String(vars[name]));
    }
  }
  return out;
}
