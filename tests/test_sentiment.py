import pytest

from mizan.nlp.sentiment import HFSentiment, from_probabilities


def test_from_probabilities():
    s = from_probabilities({"Positive": 0.7, "negative": 0.1, "neutral": 0.2}, "m")
    assert s.label == "positive"
    assert s.score == pytest.approx(0.6)
    binary = from_probabilities({"positive": 0.2, "negative": 0.8}, "m")
    assert binary.label == "negative"
    assert binary.neutral == pytest.approx(0.0)


def test_hf_sentiment_routes_by_language_and_caches():
    created = []

    def factory(model):
        created.append(model)

        def pipe(texts, top_k, truncation):
            assert top_k is None
            return [
                [{"label": "positive", "score": 0.9}, {"label": "negative", "score": 0.1}]
                for _ in texts
            ]

        return pipe

    s = HFSentiment(pipeline_factory=factory)
    assert s.score([], "ar") == []
    out = s.score(["ربح قياسي", "نمو"], "ar")
    s.score(["record profit"], "en")
    s.score(["أرباح"], "ar")
    assert len(out) == 2
    assert out[0].label == "positive"
    assert created == [s.settings.arabic_model, s.settings.english_model]
    s.release()
    assert s._pipes == {}
