"""Isolated MLX process so a Metal failure cannot terminate the API."""

from __future__ import annotations

import contextlib
import json
import sys


def max_tokens_for(*, has_image: bool) -> int:
    """Output budget.  Structured answers (equations, results, chapters) are long JSON lists:
    at 1400 tokens they were cut off mid-string and failed as "invalid structured output"."""

    return 2048 if has_image else 4096


def _generate(model, processor, request: dict[str, str]) -> str:
    from mlx_vlm import generate
    from mlx_vlm.prompt_utils import apply_chat_template
    from mlx_vlm.utils import load_image

    with contextlib.redirect_stdout(sys.stderr):
        image = [load_image(request["image"])] if request.get("image") else None
        prompt = apply_chat_template(processor, model.config, request["prompt"], num_images=1 if image else 0)
        result = generate(
            model,
            processor,
            image=image,
            prompt=prompt,
            max_tokens=max_tokens_for(has_image=bool(image)),
            temperature=0.0,
            top_p=1.0,
            repetition_penalty=1.05,
            verbose=False,
        )
    return result.text if hasattr(result, "text") else str(result)


def main() -> None:
    from mlx_vlm import load

    if len(sys.argv) > 2 and sys.argv[1] == "--stream":
        with contextlib.redirect_stdout(sys.stderr):
            model, processor = load(sys.argv[2])
        print('{"ready":true}', flush=True)
        for line in sys.stdin:
            try:
                print(json.dumps({"text": _generate(model, processor, json.loads(line))}), flush=True)
            except Exception:
                print('{"error":"Local MLX generation failed."}', flush=True)
        return
    request = json.load(sys.stdin)
    with contextlib.redirect_stdout(sys.stderr):
        model, processor = load(request["model"])
    print(_generate(model, processor, request))


if __name__ == "__main__":
    main()
