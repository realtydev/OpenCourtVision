"""The callout cache only needs each transcript's text and language."""

import json
import sys
from types import SimpleNamespace

import numpy as np

from opencourtvision.scoring import callouts


def test_callout_stt_skips_word_alignment_and_reuses_cache(monkeypatch, tmp_path):
    (tmp_path / "audio_16k_norm.wav").touch()
    monkeypatch.setattr(callouts, "stt_model", lambda model: model)
    monkeypatch.setattr(callouts, "read_wav", lambda path: (10, np.arange(80)))
    requests = []

    def transcribe(samples, **options):
        requests.append(options)
        np.testing.assert_array_equal(samples, np.arange(38))
        return {"text": "  Thirty, quince.  ", "language": "en"}

    monkeypatch.setitem(sys.modules, "mlx_whisper", SimpleNamespace(transcribe=transcribe))
    rallies = [{"t0": 4.0, "t1": 5.0}]

    result = callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, model="local-model")
    assert result == {"0.00": {"a": 0, "b": 3.85, "first_hit": 4.0, "lang": "en", "text": "Thirty, quince."}}
    assert requests == [{"path_or_hf_repo": "local-model", "word_timestamps": False,
                         "condition_on_previous_text": False, "temperature": 0.0}]
    assert json.loads((tmp_path / "stt_cache.json").read_text()) == result
    assert callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, model="local-model") == result
    assert len(requests) == 1
