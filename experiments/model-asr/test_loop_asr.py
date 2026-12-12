import pytest
import torch
from transformers import (
    BatchFeature,
    Qwen3ASRConfig,
    Qwen3ASRForConditionalGeneration,
    Qwen3Config,
    Qwen3Model,
)

from loop_asr import encode_prompt, loop_decoder, loop_encoder


@pytest.mark.parametrize(
    ("passes", "order"), [(0, [0, 3]), (3, [0, 1, 2, 1, 2, 1, 2, 3])]
)
@torch.inference_mode()
def test_loop_shares_parameters_and_caches_each_depth_independently(passes, order):
    torch.manual_seed(17)
    config = Qwen3Config(
        vocab_size=31,
        hidden_size=32,
        intermediate_size=64,
        num_hidden_layers=4,
        num_attention_heads=4,
        num_key_value_heads=2,
        head_dim=8,
    )
    decoder = Qwen3Model(config).eval()
    original = decoder.layers
    layer_types = config.layer_types
    ids = torch.tensor([[1, 3, 5, 7, 9]])
    baseline = decoder(ids, use_cache=False).last_hidden_state
    with loop_decoder(decoder, 1, 3, 1) as depth:
        assert depth == 4 and decoder.layers is original
        torch.testing.assert_close(
            decoder(ids, use_cache=False).last_hidden_state, baseline, rtol=0, atol=0
        )

    with loop_decoder(decoder, 1, 3, passes) as depth:
        assert depth == config.num_hidden_layers == len(order)
        for i, source in enumerate(order):
            layer = decoder.layers[i]
            assert layer.self_attn.layer_idx == i
            assert all(
                a is b
                for a, b in zip(
                    layer.parameters(), original[source].parameters(), strict=True
                )
            )

        full = decoder(ids, use_cache=False).last_hidden_state
        assert not torch.allclose(full, baseline)
        cache = decoder(ids[:, :2], use_cache=True).past_key_values
        for i in range(2, ids.shape[1]):
            step = decoder(ids[:, i : i + 1], past_key_values=cache, use_cache=True)
            torch.testing.assert_close(
                step.last_hidden_state[:, 0], full[:, i], rtol=1e-5, atol=1e-5
            )
            assert [cache.get_seq_length(j) for j in range(depth)] == [i + 1] * depth

    assert decoder.layers is original and config.layer_types is layer_types
    assert config.num_hidden_layers == len(original)
    with (
        pytest.raises(RuntimeError, match="interrupted"),
        loop_decoder(decoder, 0, 4, 2),
    ):
        raise RuntimeError("interrupted")
    torch.testing.assert_close(
        decoder(ids, use_cache=False).last_hidden_state, baseline, rtol=0, atol=0
    )


@torch.inference_mode()
def test_encoder_loop_and_reused_audio_prompt():
    torch.manual_seed(19)
    config = Qwen3ASRConfig(
        audio_config={
            "d_model": 16,
            "encoder_attention_heads": 2,
            "encoder_layers": 3,
            "encoder_ffn_dim": 32,
            "downsample_hidden_size": 2,
            "num_mel_bins": 16,
            "output_dim": 16,
        },
        text_config={
            "hidden_size": 16,
            "num_hidden_layers": 2,
            "vocab_size": 32,
            "head_dim": 8,
            "intermediate_size": 32,
            "num_attention_heads": 2,
            "num_key_value_heads": 1,
        },
        audio_token_id=30,
        pad_token_id=0,
        eos_token_id=2,
    )
    model = Qwen3ASRForConditionalGeneration(config).eval()
    encoder = model.model.audio_tower
    original = encoder.layers
    inputs = BatchFeature(
        {
            "input_ids": torch.tensor([[1, 30, 3]]),
            "attention_mask": torch.ones(1, 3, dtype=torch.long),
            "input_features": torch.randn(1, 16, 100),
            "input_features_mask": (torch.arange(100) < 8)[None, :],
        }
    )
    with loop_encoder(encoder, 1, 2, 2) as depth:
        assert depth == 4 and encoder.layers[1] is encoder.layers[2]
        expected = model.generate(**inputs, max_new_tokens=3, do_sample=False)
        reused = model.generate(
            **encode_prompt(model, inputs), max_new_tokens=3, do_sample=False
        )
        assert torch.equal(reused, expected)
    assert encoder.layers is original and encoder.config.encoder_layers == 3
