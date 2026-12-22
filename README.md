# Depth Estimation App

Upload a photo or use a webcam to visualize relative depth with Depth Anything V2 ViT-S. React sends one multipart image at a time through Nginx to FastAPI. The result is a colorized PNG. Its colors show relative depth within the image and do not measure distances in meters.

## Run on CPU

Use Docker Compose with Linux x86-64 containers. No GPU, Hugging Face login or SpatialBot installation is needed.

```bash
docker compose up --build --wait --wait-timeout 240
curl -fsS http://localhost:8080/readyz
curl -fsS -F file=@photo.jpg http://localhost:8080/predict > response.json
```

Open [the app](http://localhost:8080) or [the API docs](http://localhost:8000/docs). The camera waits for the current prediction before requesting another frame. Stop with `docker compose down`.

The first start downloads the [official checkpoint](https://huggingface.co/depth-anything/Depth-Anything-V2-Small/commit/65ae6e3ee054faf5f2a0b3d079fbf181aaad86a0) into the named weights volume. The loader verifies SHA-256 before installing or loading the checkpoint. Set `DOWNLOAD_WEIGHTS=0` for cached-only startup. If readiness fails, check `docker compose logs backend` and restart the backend after fixing access to the checkpoint.

The service uses the Python 3.12 requirements in `src/backend`. The root Poetry environment is for the original research notebooks. To run locally without Docker on Linux x86-64, use a fresh Python 3.12 virtual environment from the repository root.

```bash
python -m pip install --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.10.0+cpu torchvision==0.25.0+cpu
python -m pip install -r src/backend/requirements-cpu.txt
DOWNLOAD_WEIGHTS=1 OMP_NUM_THREADS=2 python -m uvicorn src.backend.main:app
```

Local weights default to `tmp/model-weights`. Override with `WEIGHTS_DIR`. The default `DEPTH_DEVICE=cpu` applies to model parameters and inputs.

## API

| Route | Request and response |
| --- | --- |
| GET /healthz | Liveness |
| GET /readyz | 200 after depth initialization, 503 on failure |
| POST /predict | Multipart `file` → `depth_map` as base64 RGB PNG |
| GET /depthgpt | React page at the frontend origin |
| POST /depthgpt | `file` and `prompt` → `rgb_image`, `depth_map`, `lvlm_response` |
| POST /analyze | Two `images` fields in RGB and depth order, plus `prompt` → `response` |

The API checks MIME type and decodes JPEG, PNG, GIF, BMP, TIFF and WebP. Limits are 5 MiB and 12 megapixels per image and a maximum 3:1 aspect ratio in either orientation. The encoder scales the short edge to 518 pixels, so panoramas can otherwise consume excessive memory. Invalid files return 400, oversized images 413, unsupported MIME types 415 and missing required fields 422. Each worker accepts one inference at a time and returns 503 when busy.

### Optional SpatialBot experiment

Both experimental POST routes return 503 by default. The CPU image omits Transformers. To experiment in a separate environment with compatible Transformers and PyTorch, set `SPATIALBOT_DIR` to an absolute, administrator-reviewed local SpatialBot snapshot with tokenizer, custom Python modules and safetensors. Set `HF_HUB_OFFLINE=1` and provide local dependencies. The first valid request triggers loading. **The loader executes custom Python from the snapshot. Only use code you have reviewed.** Never use an upload directory. The experiment consumes colorized depth and has only been tested with a mock generator.

## Verification

Run the following checks without any checkpoint or GPU.

```bash
python -m pip install -r tests/requirements.txt
python -m unittest discover -s tests -v
cd src/frontend
npm ci
CI=true npm test -- --watchAll=false --runInBand
CI=true npm run build
```

### CPU smoke benchmark

With Compose running and the test dependencies installed, run `python scripts/benchmark.py` from the repository root. It checks liveness, readiness, the React route and disabled-model responses, then validates every prediction as a nonconstant RGB PNG of the correct size.

[Recorded samples](benchmarks/cpu-smoke.json) came from a Linux x86-64 sandbox reporting AMD EPYC 9V74, Python 3.12.16, PyTorch 2.10.0+cpu and two OpenMP threads. Nginx 1.28.2 served the built React entry page and proxied to a local Uvicorn process. This run used local processes with loopback ports in place of Compose networking. With two warm-ups and ten sequential requests, median latency was **2,074 ms** and nearest-rank p95 was **2,869 ms**. Timings cover HTTP upload through response receipt, excluding client-side PNG verification. The synthetic 256×256 gradient checks integration only. This small sample does not establish accuracy, production capacity or real-time performance.

See [the notebooks](notebooks/) for the original model variant comparisons and resource measurements.
