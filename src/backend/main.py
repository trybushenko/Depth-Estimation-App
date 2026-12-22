import base64
import logging
import os
from contextlib import asynccontextmanager, contextmanager
from io import BytesIO
from pathlib import Path
from threading import Lock

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from PIL import Image, ImageOps

from src.backend.models.depth_model import load_depth
from src.backend.models.lvlm_model import load_spatialbot

logger = logging.getLogger(__name__)
MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 12_000_000
FORMATS = {"image/jpeg": "JPEG", "image/jpg": "JPEG", "image/png": "PNG",
           "image/gif": "GIF", "image/bmp": "BMP", "image/tiff": "TIFF", "image/webp": "WEBP"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.predict = None
    app.state.generate = None
    app.state.spatialbot = os.getenv("SPATIALBOT_DIR")
    app.state.lock = Lock()
    try:
        app.state.predict = load_depth()
    except Exception:
        logger.exception("Depth initialization failed. Check the weights and restart.")
    try:
        yield
    finally:
        app.state.predict = app.state.generate = None


app = FastAPI(title="Depth Estimation API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8080"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/healthz")
async def health():
    return {"status": "ok"}


@app.get("/readyz")
async def ready():
    if app.state.predict is None:
        raise HTTPException(503, "Depth model unavailable")
    return {"status": "ready", "depthgpt_configured": bool(app.state.spatialbot)}


def decode(upload: UploadFile) -> Image.Image:
    expected = FORMATS.get(upload.content_type)
    if not expected:
        raise HTTPException(415, "Unsupported file type")
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Image exceeds 5 MiB")
    try:
        with Image.open(BytesIO(data), formats=[expected]) as image:
            w, h = image.size
            # The encoder resizes the short edge to 518. Bound the long edge too.
            if w * h > MAX_PIXELS or max(w, h) > 3 * min(w, h):
                raise HTTPException(413, "Image exceeds 12 MP or 3:1 aspect ratio")
            return ImageOps.exif_transpose(image).convert("RGB")
    except Image.DecompressionBombError:
        raise HTTPException(413, "Image too large")
    except (OSError, ValueError, SyntaxError):
        raise HTTPException(400, "Invalid image or mismatched content type")


def png(image: Image.Image) -> str:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


@contextmanager
def inference():
    # Bound memory and avoid concurrent access to shared models.
    if not app.state.lock.acquire(blocking=False):
        raise HTTPException(503, "Model busy. Retry shortly.", headers={"Retry-After": "1"})
    try:
        yield
    except HTTPException:
        raise
    except Exception:
        logger.exception("Inference failed")
        raise HTTPException(500, "Inference failed")
    finally:
        app.state.lock.release()


def predict(image):
    if app.state.predict is None:
        raise HTTPException(503, "Depth model unavailable")
    return app.state.predict(image)


def require_generator(prompt):
    if not prompt.strip() or len(prompt) > 1024:
        raise HTTPException(400, "Prompt must contain 1 to 1024 characters")
    if not app.state.spatialbot:
        raise HTTPException(503, "DepthGPT is disabled on this server")
    if app.state.generate is None:
        try:
            app.state.generate = load_spatialbot(Path(app.state.spatialbot))
        except Exception:
            logger.exception("SpatialBot initialization failed")
            raise HTTPException(503, "DepthGPT unavailable")
    return app.state.generate


def answer(generate, prompt, images):
    text = generate(prompt, images)
    if not isinstance(text, str) or not text.strip():
        raise HTTPException(502, "Invalid DepthGPT response")
    return text


@app.post("/predict")
def predict_depth_map(file: UploadFile = File(...)):
    with inference():
        return {"depth_map": png(predict(decode(file)))}


@app.post("/depthgpt")
def depth_gpt(file: UploadFile = File(...), prompt: str = Form(...)):
    with inference():
        image = decode(file)
        generate = require_generator(prompt)
        depth = predict(image)
        return {
            "lvlm_response": answer(generate, prompt, [image, depth]),
            "depth_map": png(depth),
            "rgb_image": png(image),
        }


@app.post("/analyze")
def analyze_image(prompt: str = Form(...), images: list[UploadFile] = File(...)):
    if len(images) != 2:
        raise HTTPException(400, "Provide two images in RGB, depth order")
    with inference():
        pair = [decode(upload) for upload in images]
        return {"response": answer(require_generator(prompt), prompt, pair)}
