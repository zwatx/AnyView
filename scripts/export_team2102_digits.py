"""Export the pinned Team 2102 roster scorer to ONNX in an export environment.

Use Python 3.11+, torch, timm and onnx, plus the pinned upstream source tree.
AnyView's server only needs the exported ONNX file.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

import torch
from torch import nn

CHECKPOINT_SHA256 = "9edc40fb5600a7e75b8c9d72b6d721d6a315361894f2b074c4b765dcb4973c62"
UPSTREAM_FILES = {
    "digit_reader.py": "be128804e82b1141024eab5c34caa14a4c24f538445538d362778efc7ca66965",
    "parseq.py": "72856cc9dc4f83f8ba78980be14b608201fa3797d5a6dd95c1dda5788d43a4b3",
}


class RosterScorer(nn.Module):
    """Score one image against six tokenized team numbers."""

    def __init__(self, model: nn.Module) -> None:
        super().__init__()
        self.model = model
        steps = model.max_label_length + 1
        self.register_buffer("causal_mask", torch.triu(torch.ones(steps, steps, dtype=torch.bool), 1))

    def forward(self, crop, candidates):
        memory = self.model.encode(crop).expand(candidates.shape[0], -1, -1)
        context, targets = candidates[:, :-1], candidates[:, 1:]
        decoded = self.model.decode(
            context, memory, self.causal_mask, tgt_query_mask=self.causal_mask,
        )
        log_probs = self.model.head(decoded).log_softmax(-1)
        selected = log_probs.gather(2, targets.clamp(max=10).unsqueeze(-1)).squeeze(-1)
        return (selected * (targets != 12)).sum(dim=1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Pinned frc-vision-scorer source tree")
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    with args.checkpoint.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != CHECKPOINT_SHA256:
            parser.error("use the pinned Team 2102 s1_digits.pt checkpoint")
    for filename, checksum in UPSTREAM_FILES.items():
        content = (args.source / "web" / "students" / filename).read_bytes()
        if hashlib.sha256(content).hexdigest() != checksum:
            parser.error(f"use the Team 2102 source at revision 9f2f9e9 ({filename} differs)")
    sys.path.insert(0, str(args.source.resolve()))
    from web.students.digit_reader import load_ckpt

    torch.set_num_threads(4)
    torch.backends.mha.set_fastpath_enabled(False)
    model, _ = load_ckpt(args.checkpoint, device="cpu")
    scorer = RosterScorer(model).eval()
    # Use real token sequences, with both short and long team numbers.
    teams = ["1", "72", "971", "2102", "11015", "123456"]
    crop = torch.zeros(1, 3, 32, 128)
    candidates = model.tok.encode(teams, length=model.max_label_length)
    with torch.inference_mode():
        expected = model.score_strings(model.encode(crop), [teams])[0]
        torch.testing.assert_close(scorer(crop, candidates), expected)
    torch.onnx.export(
        scorer, (crop, candidates), str(args.output),
        input_names=["crop", "candidates"], output_names=["log_probs"],
        opset_version=17, dynamo=False,
    )


if __name__ == "__main__":
    main()
