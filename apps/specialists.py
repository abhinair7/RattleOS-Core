"""Optional local CPU models. Only the pinned, operator-provisioned weights are accepted."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

TAB = "tabicl-classifier-v2-20260212.ckpt"
BOLT = "model.safetensors"
DIGESTS = {
    TAB: "bdc7dbd5e4ff21f8f0456fcf90c6b7cdf72dbea960f2d05b19bec19f9b3d4ed0",
    BOLT: "75068728d376d2bec670379eeef4bfb4d24c0cfe24d957451f8d19b447030a32",
}


class LocalModels:
    def __init__(self, directory):
        self.folder = Path(directory).resolve()
        self.bolt = None


    def copy(self, name, place):
        # Load the verified copy. Do not let a model loader choose a different file.
        source = self.folder / name
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 160_000_000:
            raise ValueError(f"Provision the documented local file {name}.")
        digest = hashlib.sha256()
        target = Path(place) / name
        with source.open("rb") as inp, target.open("xb") as out:
            for block in iter(lambda: inp.read(1048576), b""):
                digest.update(block)
                out.write(block)
        if digest.hexdigest() != DIGESTS[name]:
            raise ValueError(f"Unexpected weights for {name}. Check the version and download.")
        return target

    @staticmethod
    def offline():
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                          TORCH_FORCE_WEIGHTS_ONLY_LOAD="1")
        import torch
        torch.set_num_threads(min(4, torch.get_num_threads()))
        return torch

    def classify(self, training, inputs):
        with tempfile.TemporaryDirectory() as folder:
            path = self.copy(TAB, folder)
            self.offline()
            import numpy as np
            from tabicl import TabICLClassifier
            model = TabICLClassifier(model_path=str(path), allow_auto_download=False, device="cpu",
                                     n_estimators=2, random_state=42)
            x, y = zip(*training)
            model.fit(np.asarray(x), np.asarray(y, dtype=int))
            return model.predict_proba(np.asarray(inputs))[:, list(model.classes_).index(1)].tolist()

    @staticmethod
    def controls(training, inputs):
        """Fit local controls afresh on the same dated prefix as TabICL."""
        from sklearn.ensemble import GradientBoostingClassifier
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        x, y = zip(*training)
        models = {
            "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(
                solver="liblinear", random_state=42, max_iter=500)),
            "Boosted trees": GradientBoostingClassifier(
                n_estimators=60, learning_rate=.08, max_depth=2, min_samples_leaf=5, random_state=42),
        }
        return {name: model.fit(x, y).predict_proba(inputs)[:, 1].tolist() for name, model in models.items()}

    def forecast(self, contexts):
        torch = self.offline()
        if self.bolt is None:
            with tempfile.TemporaryDirectory() as folder:
                self.copy(BOLT, folder)
                # Only model parameters. Never read a user-supplied loader or config.
                config = dict(architectures=["ChronosBoltModelForForecasting"], model_type="t5",
                              chronos_pipeline_class="ChronosBoltPipeline", d_model=256, d_ff=1024,
                              d_kv=64, num_heads=4, num_layers=4, num_decoder_layers=4, vocab_size=2,
                              feed_forward_proj="relu", decoder_start_token_id=0, reg_token_id=1,
                              chronos_config=dict(context_length=2048, input_patch_size=16, input_patch_stride=16,
                                                  prediction_length=64, quantiles=[i/10 for i in range(1, 10)],
                                                  use_reg_token=True))
                (Path(folder) / "config.json").write_text(json.dumps(config))
                from chronos import ChronosBoltPipeline
                self.bolt = ChronosBoltPipeline.from_pretrained(folder, device_map="cpu", torch_dtype=torch.float32,
                                                               local_files_only=True, use_safetensors=True)
        history = [torch.tensor(h, dtype=torch.float32) for h in contexts]
        q, _ = self.bolt.predict_quantiles(history, prediction_length=1, quantile_levels=[0.5])
        return q[:, 0, 0].tolist()
