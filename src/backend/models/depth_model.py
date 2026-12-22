"""Small, verified Depth Anything V2 checkpoint and CPU inference adapter."""

import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

from PIL import Image

WEIGHTS = "depth_anything_v2_vits.pth"
REVISION = "65ae6e3ee054faf5f2a0b3d079fbf181aaad86a0"
SHA256 = "715fade13be8f229f8a70cc02066f656f2423a59effd0579197bbf57860e1378"
URL = f"https://huggingface.co/depth-anything/Depth-Anything-V2-Small/resolve/{REVISION}/{WEIGHTS}"


def verify(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError(f"Checkpoint checksum mismatch. Remove {path} and restart.")


def prepare_weights(directory: Path, download: bool):
    path = directory / WEIGHTS
    if path.exists() or not download:
        verify(path)
        return
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as target:
        temp = Path(target.name)
        try:
            with urlopen(URL, timeout=60) as source:
                shutil.copyfileobj(source, target)
            target.close()
            verify(temp)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def load_depth():
    directory = Path(os.getenv("WEIGHTS_DIR", "tmp/model-weights"))
    prepare_weights(directory, os.getenv("DOWNLOAD_WEIGHTS") == "1")

    import cv2
    import numpy as np
    import torch

    from src.depth_estimation.estimation_model import DepthModel

    model = DepthModel("v2_vits", device=os.getenv("DEPTH_DEVICE", "cpu"), model_load_dir=directory)

    @torch.inference_mode()
    def predict(image: Image.Image) -> Image.Image:
        bgr = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)
        depth = model.infer([bgr])[0]
        return Image.fromarray(cv2.cvtColor(depth, cv2.COLOR_BGR2RGB))

    return predict
