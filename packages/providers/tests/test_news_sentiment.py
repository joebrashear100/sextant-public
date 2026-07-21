"""News + sentiment provider: fixture mapping, idempotence, fail-soft."""

from __future__ import annotations

from finforge_core.models.facts import NewsItem
from finforge_providers.news_sentiment import NewsSentimentProvider
from finforge_providers.news_sentiment import client as news_client


def test_maps_articles_to_news_items() -> None:
    facts = NewsSentimentProvider().fetch("AAPL")
    assert all(isinstance(f, NewsItem) for f in facts)
    # Two valid articles; the third (no headline) is dropped.
    assert len(facts) == 2
    top = facts[0]
    assert top.ticker == "AAPL"
    assert "guidance" in top.headline.lower()
    assert top.sentiment == -0.62
    assert top.publisher == "ExampleWire"


def test_observed_at_is_published_instant_stable() -> None:
    # observed_at from the article's published time keeps content_hash idempotent.
    a = NewsSentimentProvider().fetch("AAPL")
    b = NewsSentimentProvider().fetch("AAPL")
    assert [f.content_hash for f in a] == [f.content_hash for f in b]
    assert a[0].observed_at.year == 2026


def test_unknown_ticker_is_fail_soft() -> None:
    assert NewsSentimentProvider().fetch("NOPE") == []


def test_alpaca_transport_normalizes_payload(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """FINFORGE_NEWS_TRANSPORT=alpaca maps Alpaca's news shape onto NewsItem."""
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FINFORGE_NEWS_TRANSPORT", "alpaca")
    monkeypatch.setenv("ALPACA_API_KEY", "key")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "secret")

    captured: dict = {}

    def fake_get(url, *, params=None, headers=None, timeout=None):  # type: ignore[no-untyped-def]
        captured.update({"url": url, "params": params, "headers": headers})
        return {
            "news": [
                {
                    "headline": "MNKD announces FDA acceptance",
                    "source": "benzinga",
                    "created_at": "2026-07-20T13:30:00Z",
                    "summary": "The FDA accepted the sNDA.",
                    "url": "https://example.com/a",
                },
                # No headline: dropped by the mapper.
                {"source": "benzinga", "created_at": "2026-07-20T14:00:00Z"},
            ]
        }

    monkeypatch.setattr(news_client, "http_get_json", fake_get)
    facts = news_client.NewsSentimentProvider().fetch("MNKD")

    assert captured["url"] == "https://data.alpaca.markets/v1beta1/news"
    assert captured["params"] == {"symbols": "MNKD", "limit": 50}
    assert captured["headers"]["APCA-API-KEY-ID"] == "key"
    assert len(facts) == 1
    assert facts[0].headline == "MNKD announces FDA acceptance"
    assert facts[0].publisher == "benzinga"
    assert facts[0].sentiment is None
    assert facts[0].observed_at.isoformat().startswith("2026-07-20T13:30")


def test_alpaca_transport_missing_keys_is_fail_soft(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("FINFORGE_FIXTURE_MODE", "0")
    monkeypatch.setenv("FINFORGE_NEWS_TRANSPORT", "alpaca")
    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    monkeypatch.delenv("ALPACA_SECRET_KEY", raising=False)
    assert NewsSentimentProvider().fetch("MNKD") == []
