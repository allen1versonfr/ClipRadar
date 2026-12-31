"""
Make src/models/visual_heads.npz: the classifier that finds a real gun or smoking in the picture check (src/visual.py).

  pip install numpy torch
  python scripts/visual_heads.py examples.npz src/models/visual_heads.npz

It's one row of weights for each kind, fitted (logistic regression) to the numbers SigLIP 2 gives a picture
(visual._numbers). examples.npz has, for each kind K in KINDS:
  K_x  the numbers of every example, a row each: a picture's whole frame and its three squares are four rows
  K_y  1 where it shows K, 0 where it doesn't
  K_m  how much each row counts; the rows of one group of examples share that group's part (below)
Groups and their parts: pictures that show it 0.3, the same pictures pasted small into stream frames 0.2, pictures that
only look like it 0.2, those pasted small 0.1, stream frames 0.2 for each of the two sets of clips.

Where the pictures came from, and how it was measured: docs/audits/picture-check-2026-12-31.md. The stream frames are the
owner's own recordings, so the examples aren't in the repo. After making it again: raise visual.VERSION, choose the
limits (visual.LIMITS) on clips it wasn't fitted to, then measure on clips used for neither.
"""
import sys

import numpy as np

KINDS = ("gun", "smoke")
SCALE, SMALL = 10.0, 1e-3       # the rows are unit vectors, so they're scaled up; SMALL keeps the weights small


def fit(x: np.ndarray, y: np.ndarray, mass: np.ndarray) -> tuple:
    import torch
    torch.manual_seed(0)
    xt, yt = torch.tensor(x, dtype=torch.float32), torch.tensor(y, dtype=torch.float32)
    part = torch.tensor(mass / mass.sum(), dtype=torch.float32)
    w, b = torch.zeros(x.shape[1], requires_grad=True), torch.zeros(1, requires_grad=True)
    opt = torch.optim.LBFGS([w, b], max_iter=150, line_search_fn="strong_wolfe")

    def loss():
        opt.zero_grad()
        each = torch.nn.functional.binary_cross_entropy_with_logits(SCALE * (xt @ w) + b, yt, reduction="none")
        out = (part * each).sum() + SMALL * (w * w).sum()
        out.backward()
        return out
    opt.step(loss)
    return SCALE * w.detach().numpy(), float(b.detach())


def main(examples: str, out: str) -> None:
    with np.load(examples, allow_pickle=False) as z:
        rows = [fit(z[f"{k}_x"], z[f"{k}_y"], z[f"{k}_m"]) for k in KINDS]
    np.savez(out, kinds=np.array(KINDS), weights=np.stack([w for w, _ in rows]).astype(np.float32),
             bias=np.array([b for _, b in rows], np.float32))
    print(f"{', '.join(KINDS)} -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
