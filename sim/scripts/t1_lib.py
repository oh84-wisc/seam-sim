"""T1 helpers (throwaway): region area check and CSV notes. No model, no image needed (testable on dummy data).
The face in T1 is ONE AI-generated illustration face; results are illustrations, not predictions."""
import numpy as np


def area_pct(mask):
    """Region area as a percentage of the image, the same rule as F0 (s2_masks.py): 100 * pixels / total."""
    m = np.asarray(mask) > 0
    return 100.0 * float(m.sum()) / m.size


def area_check(area, proc):
    """Compare with the frozen bounds. Returns 'ok', 'below_min' or 'above_max' (reported, never hidden)."""
    if area < proc["min_area_pct"]:
        return "below_min"
    if area > proc["max_area_pct"]:
        return "above_max"
    return "ok"


def swap_gate(swap_used_mb, limit_mb=1024.0):
    """D57 / T1-5: B2 may start only if swap used is below 1.0 GB."""
    return swap_used_mb < limit_mb
