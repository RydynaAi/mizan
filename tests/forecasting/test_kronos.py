import numpy as np
import pandas as pd
import pytest

from mizan.config import ForecastSettings
from mizan.forecasting.base import BootstrapForecaster, FallbackForecaster
from mizan.forecasting.calendar import next_trading_days
from mizan.forecasting.kronos import KronosForecaster, create_forecaster
from tests.conftest import make_prices


class FakePredictor:
    def __init__(self):
        self.calls = []

    def predict_batch(self, df_list, x_ts, y_ts, pred_len, T, top_p, sample_count, verbose):  # noqa: N803
        self.calls.append(
            {
                "n": len(df_list),
                "rows": len(df_list[0]),
                "y": y_ts[0],
                "sample_count": sample_count,
                "verbose": verbose,
            }
        )
        last = df_list[0]["close"].iloc[-1]
        return [
            pd.DataFrame({"close": last * (1 + 0.01 * (k + 1)) * np.ones(pred_len)}, index=y_ts[0])
            for k in range(len(df_list))
        ]


def test_next_trading_days_skip_friday_and_saturday():
    days = next_trading_days(pd.Timestamp("2024-05-16"), 3)
    assert [d.day_name() for d in days] == ["Sunday", "Monday", "Tuesday"]


def test_kronos_batches_independent_single_samples():
    fake = FakePredictor()
    f = KronosForecaster(
        ForecastSettings(batch_size=4, max_context=100), predictor_factory=lambda: fake
    )
    paths = f.sample_paths(make_prices(), horizon=5, samples=10)
    assert paths.shape == (10, 5)
    assert [c["n"] for c in fake.calls] == [4, 4, 2]
    assert all(c["sample_count"] == 1 and c["verbose"] is False for c in fake.calls)
    assert fake.calls[0]["rows"] == 100
    assert fake.calls[0]["y"].iloc[0] > make_prices().index[-1]
    f.release()
    assert f._predictor is None


def test_kronos_needs_history():
    f = KronosForecaster(predictor_factory=FakePredictor)
    with pytest.raises(ValueError, match="60"):
        f.sample_paths(make_prices().tail(30), 5, 8)


def test_fallback_reports_which_model_ran():
    class Broken:
        name = "kronos-small"
        released = False

        def sample_paths(self, *a):
            raise RuntimeError("no weights")

        def release(self):
            Broken.released = True

    fb = FallbackForecaster(Broken(), BootstrapForecaster())
    paths = fb.sample_paths(make_prices(), 5, 16)
    assert paths.shape == (16, 5)
    assert fb.name == "historical-bootstrap"
    assert "no weights" in fb.last_error
    assert Broken.released


def test_create_forecaster_modes():
    assert isinstance(create_forecaster(ForecastSettings(engine="bootstrap")), BootstrapForecaster)
    assert isinstance(create_forecaster(ForecastSettings(engine="kronos")), KronosForecaster)
    auto = create_forecaster(ForecastSettings(engine="auto"))
    assert isinstance(auto, BootstrapForecaster | FallbackForecaster)


def test_vendored_kronos_imports_when_ml_extra_installed():
    pytest.importorskip("torch")
    pytest.importorskip("einops")
    from mizan.forecasting._kronos import KronosPredictor

    assert hasattr(KronosPredictor, "predict_batch")
