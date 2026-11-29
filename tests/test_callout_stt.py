"""The callout cache only needs each transcript's text and language."""

import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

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
    monkeypatch.setattr(callouts, "read_wav", lambda _: pytest.fail("an exact cache hit should skip audio loading"))
    assert callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, model="local-model") == result
    assert len(requests) == 1


def test_live_callout_cache_retranscribes_changed_window_and_drops_removed_rally(monkeypatch, tmp_path):
    (tmp_path / "audio_16k_norm.wav").touch()
    cache = tmp_path / "stt_cache.json"
    original = {
        "0.00": {"a": 0, "b": 3.85, "first_hit": 4.0, "lang": "en", "text": "fifteen love"},
        "5.80": {"a": 5.8, "b": 7.85, "first_hit": 8.0, "lang": "en", "text": "thirty love"},
    }
    cache.write_text(json.dumps(original))
    rallies = [{"t0": 4.6, "t1": 5.1}]
    assert callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, run_stt=False) == original

    monkeypatch.setattr(callouts, "stt_model", lambda model: model)
    monkeypatch.setattr(callouts, "read_wav", lambda path: (10, np.arange(80)))
    requests = []

    def transcribe(samples, **options):
        requests.append(samples)
        return {"text": "love fifteen", "language": "en"}

    monkeypatch.setitem(sys.modules, "mlx_whisper", SimpleNamespace(transcribe=transcribe))
    result = callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, model="local-model")
    assert len(requests) == 1
    np.testing.assert_array_equal(requests[0], np.arange(int((4.6 - 0.15) * 10)))
    assert set(result) == {"0.00"}
    assert result["0.00"]["first_hit"] == 4.6
    assert result["0.00"]["b"] == 4.6 - 0.15
    assert result["0.00"]["text"] == "love fifteen"
    assert json.loads(cache.read_text()) == result

    assert callouts.transcribe_callouts(rallies, 0.0, "unused.wav", tmp_path, model="local-model") == result
    assert len(requests) == 1


def test_interrupted_cache_replacement_leaves_previous_callouts(monkeypatch, tmp_path):
    cache = tmp_path / "stt_cache.json"
    old = {"0.00": {"a": 0, "b": 3.85, "first_hit": 4.0, "lang": "en", "text": "fifteen love"}}
    cache.write_text(json.dumps(old))
    monkeypatch.setattr(callouts, "stt_model", lambda model: model)

    def fail_replace(source, target):
        raise OSError("failed to replace")

    with monkeypatch.context() as interrupted:
        interrupted.setattr(callouts.os, "replace", fail_replace)
        with pytest.raises(OSError, match="failed to replace"):
            callouts.transcribe_callouts([], 0.0, "unused.wav", tmp_path, model="local-model")
    assert json.loads(cache.read_text()) == old
    assert list(tmp_path.iterdir()) == [cache]
    assert callouts.transcribe_callouts([], 0.0, "unused.wav", tmp_path, model="local-model") == {}
    assert json.loads(cache.read_text()) == {}
