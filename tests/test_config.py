from mizan.config import load_config


def test_defaults_match_agreed_settings():
    cfg = load_config()
    assert cfg.model_name == "qwen3:4b"
    assert cfg.debate.rounds == 1
    assert cfg.shariah.denominator == "market_cap"
    assert cfg.llm.think is False
    assert cfg.data.interim_report_lag_days == 30
    assert cfg.data.annual_report_lag_days == 90


def test_yaml_env_and_override_precedence(tmp_path, monkeypatch):
    path = tmp_path / "mizan.yaml"
    path.write_text("profile: dev\nshariah:\n  denominator: total_assets\ndebate:\n  rounds: 3\n")
    monkeypatch.setenv("MIZAN_DEBATE__ROUNDS", "2")
    cfg = load_config(path, valuation={"risk_free_rate": 0.04})
    assert cfg.model_name == "qwen3:1.7b"
    assert cfg.shariah.denominator == "total_assets"
    assert cfg.debate.rounds == 2
    assert cfg.valuation.risk_free_rate == 0.04


def test_explicit_model_wins_over_profile(monkeypatch):
    monkeypatch.setenv("MIZAN_LLM__MODEL", "glm4:9b")
    assert load_config().model_name == "glm4:9b"


def test_api_key_never_appears_in_dumps(monkeypatch):
    from mizan.config import load_config

    monkeypatch.setenv("MIZAN_LLM__OPENAI_API_KEY", "sk-test-very-secret")
    config = load_config()
    assert config.llm.openai_api_key.get_secret_value() == "sk-test-very-secret"
    for text in (repr(config), str(config.model_dump()), config.model_dump_json()):
        assert "sk-test-very-secret" not in text
