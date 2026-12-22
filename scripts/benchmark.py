"""Smoke-test the default Compose deployment and time sequential /predict calls."""

import argparse
import base64
import hashlib
import io
import json
import math
import statistics
import time

import httpx
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--runs", type=int, default=10)
    args = parser.parse_args()
    if args.runs < 1 or args.warmup < 0:
        parser.error("Use positive runs and nonnegative warmup")
    image = Image.linear_gradient("L").convert("RGB")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    file = ("gradient.png", buffer.getvalue(), "image/png")
    with httpx.Client(base_url=args.url, timeout=180, trust_env=False) as client:
        client.get("/healthz").raise_for_status()
        ready = client.get("/readyz").raise_for_status().json()
        page = client.get("/depthgpt").raise_for_status()
        if "<html" not in page.text.lower():
            raise ValueError("Expected the React page at GET /depthgpt")
        if not ready["depthgpt_configured"]:
            for path, uploads in [
                ("/depthgpt", {"file": file}),
                ("/analyze", [("images", file), ("images", file)]),
            ]:
                response = client.post(path, files=uploads, data={"prompt": "Describe."})
                if response.status_code != 503 or "disabled" not in response.json()["detail"]:
                    raise ValueError(f"{path} failed the disabled-model check")

        samples = []
        for i in range(args.warmup + args.runs):
            start = time.perf_counter()
            response = client.post("/predict", files={"file": file}).raise_for_status()
            elapsed = time.perf_counter() - start
            output = base64.b64decode(response.json()["depth_map"], validate=True)
            with Image.open(io.BytesIO(output)) as result:
                if result.format != "PNG" or result.mode != "RGB" or result.size != image.size:
                    raise ValueError("Unexpected depth map")
                if all(low == high for low, high in result.getextrema()):
                    raise ValueError("Constant depth map")
            if i >= args.warmup:
                samples.append(elapsed * 1000)
    print(json.dumps({
        "fixture": "Pillow linear gradient, 256x256 RGB PNG",
        "input_sha256": hashlib.sha256(file[1]).hexdigest(),
        "warmup": args.warmup,
        "runs": args.runs,
        "samples_ms": [round(x, 2) for x in samples],
        "median_ms": round(statistics.median(samples), 2),
        "p95_nearest_rank_ms": round(sorted(samples)[math.ceil(len(samples) * 0.95) - 1], 2),
        "mean_ms": round(statistics.mean(samples), 2),
    }, indent=2))


if __name__ == "__main__":
    main()
