// Small helpers for talking to the local backend.
// Every call is a plain fetch to a relative /api path (same machine, no outside network).

// Fetch JSON; throw when the server answers with an error status.
export async function getJson(path) {
  const res = await fetch(path, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    throw new Error("http " + res.status);
  }
  return res.json();
}

export function loadStrings() {
  return getJson("/api/strings");
}

export function loadFaces() {
  return getJson("/api/sim/faces");
}

export function loadFaceTreatments(faceId) {
  return getJson("/api/sim/faces/" + encodeURIComponent(faceId));
}

export function loadTreatment(faceId, treatment) {
  return getJson(
    "/api/sim/faces/" + encodeURIComponent(faceId) + "/treatments/" + encodeURIComponent(treatment)
  );
}

// Every image link of a treatment answer (both views: original, outline, illustration).
export function treatmentImageLinks(detail) {
  const links = [];
  const views = detail && detail.views ? detail.views : {};
  for (const name of Object.keys(views)) {
    for (const kind of ["original", "outline", "illustration"]) {
      if (views[name] && views[name][kind]) {
        links.push(views[name][kind]);
      }
    }
  }
  return links;
}

// Download every image of a treatment answer now (called from click handlers only), and return
// a copy of the answer whose view links point at the downloaded copies (blob: links in this page).
// The backend sends images with "no-store", so a normal browser cache would not keep them;
// with these local copies the view switcher swaps images at once, without a new request.
// A link that fails to download keeps its server link (the image then loads as usual).
export async function preloadTreatmentImages(detail) {
  const links = treatmentImageLinks(detail);
  const local = {};
  await Promise.all(
    links.map(async (src) => {
      try {
        const res = await fetch(src);
        if (res.ok) {
          local[src] = URL.createObjectURL(await res.blob());
        }
      } catch {
        // keep the server link
      }
    })
  );
  const views = {};
  for (const name of Object.keys(detail.views || {})) {
    views[name] = {};
    for (const kind of Object.keys(detail.views[name])) {
      const src = detail.views[name][kind];
      views[name][kind] = local[src] || src;
    }
  }
  return { detail: { ...detail, views }, localLinks: Object.values(local) };
}

// Free downloaded copies that are no longer shown.
export function releaseLinks(links) {
  for (const link of links) {
    URL.revokeObjectURL(link);
  }
}
