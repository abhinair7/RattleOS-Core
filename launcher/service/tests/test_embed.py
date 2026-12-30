import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")
from tiny import small  # noqa: E402


def test_padding_doesnt_change_the_meaning():
    from transformers import BertConfig, BertModel

    from service.embed import Meaning

    _, tokenizer = small()
    tokenizer.pad_token = "<end>"
    torch.manual_seed(0)
    model = BertModel(BertConfig(vocab_size=17, hidden_size=32, num_hidden_layers=1, num_attention_heads=2, intermediate_size=32, max_position_embeddings=64))
    meaning = Meaning("", model=model, tokenizer=tokenizer)
    alone, beside = meaning(["say it"])[0], meaning(["say it", "say it politely please now a b c"])[0]
    assert abs(alone - beside).max() < 1e-4 and abs((alone**2).sum() - 1) < 1e-4
