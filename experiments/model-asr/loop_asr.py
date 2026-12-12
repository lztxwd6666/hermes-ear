"""Transcribe WAV audio with a frozen R2T2 model and vary encoder or decoder depth."""

import argparse
import json
import math
import os
import re
import unicodedata
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch
from scipy.io import wavfile
from scipy.signal import resample_poly
from torch import nn
from transformers import (
    AutoProcessor,
    GenerationConfig,
    Qwen3ASRConfig,
    Qwen3ASRFeatureExtractor,
    Qwen3ASRForConditionalGeneration,
)

DEFAULT_CHECKPOINT = Path(os.getenv("R2T2_MODEL_DIR", "models/Confucius4-R2T2"))


def load_checkpoint(path, device):
    """Load the original thinker-format checkpoint into Transformers 5 in memory."""
    thinker = json.loads((path / "config.json").read_text())["thinker_config"]
    audio = thinker["audio_config"].copy()
    audio["model_type"] = "qwen3_asr_encoder"
    audio["max_position_embeddings"] = audio.pop("max_source_positions")
    text = thinker["text_config"].copy()
    # The original ASR model gives all three M-RoPE axes the same position IDs.
    if text.pop("rope_scaling")["rope_type"] != "default":
        raise ValueError("This loader expects the original R2T2 default RoPE.")
    text["rope_parameters"] = {
        "rope_type": "default",
        "rope_theta": text.pop("rope_theta"),
    }

    config = Qwen3ASRConfig(
        audio_config=audio,
        text_config=text,
        audio_token_id=thinker["audio_token_id"],
        tie_word_embeddings=text["tie_word_embeddings"],
    )
    key_mapping = {
        r"^thinker\.audio_tower\.proj1\.": "model.multi_modal_projector.linear_1.",
        r"^thinker\.audio_tower\.proj2\.": "model.multi_modal_projector.linear_2.",
        r"^thinker\.audio_tower\.": "model.audio_tower.",
        r"^thinker\.model\.": "model.language_model.",
    }
    generation = json.loads((path / "generation_config.json").read_text())
    generation.update(do_sample=False, temperature=1.0)
    model, info = Qwen3ASRForConditionalGeneration.from_pretrained(
        path,
        config=config,
        generation_config=GenerationConfig(**generation),
        key_mapping=key_mapping,
        dtype=torch.bfloat16 if device.type == "cuda" else torch.float32,
        device_map={"": device},
        attn_implementation="sdpa",
        local_files_only=True,
        output_loading_info=True,
    )
    if any(info.values()):
        raise RuntimeError(f"Incomplete checkpoint load: {info}")
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    # The native encoder expects mel frames padded to a multiple of its chunk size.
    processor.feature_extractor = Qwen3ASRFeatureExtractor.from_pretrained(
        path, n_window=audio["n_window"], local_files_only=True
    )
    return model.eval(), processor


def layer_order(depth, start, end, passes):
    if not 0 <= start < end <= depth or passes < 0:
        raise ValueError(f"Require 0 <= start < end <= {depth} and passes >= 0")
    if passes == 0 and end - start == depth:
        raise ValueError("At least one layer must run.")
    return (
        list(range(start)) + list(range(start, end)) * passes + list(range(end, depth))
    )


@contextmanager
def loop_encoder(encoder, start, end, passes):
    original = encoder.layers
    order = layer_order(len(original), start, end, passes)
    if passes == 1:
        yield len(original)
        return
    try:
        encoder.layers = nn.ModuleList(original[i] for i in order)
        encoder.config.encoder_layers = len(order)
        yield len(order)
    finally:
        encoder.layers = original
        encoder.config.encoder_layers = len(original)


@contextmanager
def loop_decoder(decoder, start, end, passes):
    """Run [start, end) a total of 'passes' times in one inference session."""
    original = decoder.layers
    depth = len(original)
    order = layer_order(depth, start, end, passes)
    if passes == 1:
        yield depth
        return

    config = decoder.config
    original_types = config.layer_types
    expanded = nn.ModuleList()
    for cache_index, source_index in enumerate(order):
        layer = original[source_index]
        if cache_index != source_index:
            # Share every Parameter. Only module metadata, including the KV slot, is independent.
            shared = {id(param): param for param in layer.parameters()}
            shared[id(config)] = config
            layer = deepcopy(layer, memo=shared)
            layer.self_attn.layer_idx = cache_index
        expanded.append(layer)

    try:
        decoder.layers = expanded
        config.num_hidden_layers = len(order)
        config.layer_types = [original_types[index] for index in order]
        yield len(order)
    finally:
        decoder.layers = original
        config.num_hidden_layers = depth
        config.layer_types = original_types


def read_wav(path, target_rate):
    rate, samples = wavfile.read(path)
    if samples.size == 0:
        raise ValueError(f"Empty WAV: {path}")
    waveform = samples.astype(np.float32)
    if np.issubdtype(samples.dtype, np.integer):
        scale = float(2 ** (8 * samples.dtype.itemsize - 1))
        if np.issubdtype(samples.dtype, np.unsignedinteger):
            waveform -= scale
        waveform /= scale
    if waveform.ndim == 2:
        waveform = waveform.mean(axis=1)
    if rate != target_rate:
        factor = math.gcd(rate, target_rate)
        waveform = resample_poly(waveform, target_rate // factor, rate // factor)
    return waveform


def prepare_inputs(processor, path, language, context=""):
    rate = processor.feature_extractor.sampling_rate
    audio = read_wav(path, rate)
    messages = [
        {"role": "system", "content": context},
        {"role": "user", "content": [{"type": "audio"}]},
    ]
    prompt = processor.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )
    if language:
        prompt += f"language {language}<asr_text>"
    return processor(
        text=[prompt], audio=[audio], sampling_rate=rate, return_tensors="pt"
    )


def error_rate(reference, transcript, metric):
    def units(text):
        text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
        if metric == "cer":
            return [char for char in text if char.isalnum()]
        return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)

    ref, hyp = units(reference), units(transcript)
    if not ref:
        raise ValueError("The normalized reference is empty.")
    previous = list(range(len(hyp) + 1))
    for i, expected in enumerate(ref, 1):
        row = [i]
        for j, actual in enumerate(hyp, 1):
            row.append(
                min(
                    previous[j] + 1, row[-1] + 1, previous[j - 1] + (expected != actual)
                )
            )
        previous = row
    return {
        "edits": previous[-1],
        "units": len(ref),
        "percent": round(100 * previous[-1] / len(ref), 2),
    }


@contextmanager
def convolution_backend(device):
    if device.type == "cuda" and os.getenv("R2T2_ATEN_CONV") == "1":
        # Opt in to ATen on backends that cannot run the BF16 convolution.
        previous = torch.backends.cudnn.enabled
        try:
            torch.backends.cudnn.enabled = False
            yield
        finally:
            torch.backends.cudnn.enabled = previous
    else:
        yield


@torch.inference_mode()
def encode_prompt(model, inputs):
    """Materialize the same audio/text embeddings used by the native ASR forward."""
    with convolution_backend(model.device):
        features = model.get_audio_features(
            inputs.input_features, inputs.input_features_mask, return_dict=True
        ).pooler_output
    embeds = model.get_input_embeddings()(inputs.input_ids)
    mask = model.model.get_placeholder_mask(inputs.input_ids, embeds, features)
    return {
        "input_ids": inputs.input_ids,
        "attention_mask": inputs.attention_mask,
        "inputs_embeds": embeds.masked_scatter(mask, features.to(embeds)),
    }


@torch.inference_mode()
def compare_loops(
    model,
    processor,
    audio,
    *,
    language,
    start,
    end,
    passes,
    max_new_tokens,
    context="",
    target="decoder",
):
    inputs = prepare_inputs(processor, audio, language, context).to(
        model.device, model.dtype
    )
    encoder = model.model.audio_tower
    decoder = model.model.language_model
    if target == "encoder":
        stack, schedule = encoder, loop_encoder
        shared_prompt = None
    elif target == "decoder":
        stack, schedule = decoder, loop_decoder
        shared_prompt = encode_prompt(model, inputs)
    else:
        raise ValueError(f"Unknown target: {target}")
    for count in passes:
        with schedule(stack, start, end, count):
            prompt = (
                encode_prompt(model, inputs) if shared_prompt is None else shared_prompt
            )
            audio_depth, text_depth = len(encoder.layers), len(decoder.layers)
            ids = model.generate(
                **prompt,
                max_new_tokens=max_new_tokens,
                use_cache=True,
                cache_implementation="dynamic",
            )
        tokens = ids[0, inputs.input_ids.shape[1] :].tolist()
        text = processor.tokenizer.decode(tokens, skip_special_tokens=True)
        if not language:
            text = text.split("<asr_text>", 1)[-1]
        yield {
            "target": target,
            "passes": count,
            "encoder_layers": audio_depth,
            "decoder_layer_calls": text_depth,
            "text": text.strip(),
            "generated_tokens": len(tokens),
            "hit_token_limit": len(tokens) == max_new_tokens
            and tokens[-1] not in model.generation_config.eos_token_id,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_CHECKPOINT)
    parser.add_argument(
        "--audio", type=Path, required=True, help="Local PCM or float WAV"
    )
    parser.add_argument(
        "--language",
        help="Force a checkpoint language, e.g. Chinese or English (default: detect)",
    )
    parser.add_argument("--context", default="", help="Optional topic or hotword hint")
    parser.add_argument("--target", choices=["encoder", "decoder"], default="decoder")
    parser.add_argument(
        "--start", type=int, default=12, help="First loop layer, zero based"
    )
    parser.add_argument(
        "--end", type=int, default=16, help="Exclusive end of the loop block"
    )
    parser.add_argument(
        "--passes",
        type=int,
        nargs="+",
        default=[1, 2],
        help="Total passes through the block (0 skips it, 1 is the baseline)",
    )
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument(
        "--device", default="cuda" if torch.cuda.is_available() else "cpu"
    )
    parser.add_argument("--reference", help="Optional reference transcription to score")
    parser.add_argument("--metric", choices=["cer", "wer"], default="cer")
    args = parser.parse_args()

    checkpoint = args.model.expanduser()
    raw_config = json.loads((checkpoint / "config.json").read_text())
    subconfig = "audio_config" if args.target == "encoder" else "text_config"
    depth = raw_config["thinker_config"][subconfig]["num_hidden_layers"]
    try:
        layer_order(depth, args.start, args.end, min(args.passes))
    except ValueError as exc:
        parser.error(str(exc))
    if args.max_new_tokens < 1:
        parser.error("max-new-tokens must be positive.")
    if args.language and args.language not in raw_config["support_languages"]:
        parser.error(
            f"Supported language names: {', '.join(raw_config['support_languages'])}"
        )
    model, processor = load_checkpoint(checkpoint, torch.device(args.device))
    for result in compare_loops(
        model,
        processor,
        args.audio.expanduser(),
        language=args.language,
        context=args.context,
        target=args.target,
        start=args.start,
        end=args.end,
        passes=args.passes,
        max_new_tokens=args.max_new_tokens,
    ):
        if args.reference is not None:
            result[args.metric] = error_rate(
                args.reference, result["text"], args.metric
            )
        print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
