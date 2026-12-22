"""Optional adapter. Only use a locally reviewed SpatialBot snapshot."""

import os
from pathlib import Path


def load_spatialbot(directory: Path):
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError("SPATIALBOT_DIR must name an absolute local directory")

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = torch.device(os.getenv("DEPTH_DEVICE", "cpu"))
    # SpatialBot requires custom Python code. Never supply a Hub ID or user input.
    options = dict(local_files_only=True, trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        directory,
        torch_dtype=torch.float16 if device.type == "cuda" else torch.float32,
        use_safetensors=True,
        **options,
    ).to(device).eval()
    tokenizer = AutoTokenizer.from_pretrained(directory, **options)

    @torch.inference_mode()
    def generate(prompt, images):
        pixels = model.process_images(images, model.config).to(dtype=model.dtype, device=device)
        prefix = (
            "A chat between a curious user and an artificial intelligence assistant. "
            "The assistant gives helpful, detailed, and polite answers to the user's questions. USER: "
        )
        tokens = tokenizer(prefix).input_ids + [-201, -202] + tokenizer(prompt + " ASSISTANT:").input_ids
        inputs = torch.tensor([tokens], dtype=torch.long, device=device)
        output = model.generate(inputs, images=pixels, max_new_tokens=100, use_cache=True)[0]
        return tokenizer.decode(output[inputs.shape[1]:], skip_special_tokens=True).strip()

    return generate
