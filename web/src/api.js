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
