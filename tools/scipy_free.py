"""Small helpers for scripts that run in Blender's Python, which has no scipy."""
import numpy as np


def nearest(A, B, chunk=2000):
    """For each point of B the index of the nearest point of A."""
    out = np.empty(len(B), int)
    for i in range(0, len(B), chunk):
        q = B[i:i + chunk]
        out[i:i + chunk] = (((q[:, None] - A[None]) ** 2).sum(2)).argmin(1)
    return out
