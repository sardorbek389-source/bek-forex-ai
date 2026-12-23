from app.market_data import TwelveDataClient


def test_each_timeframe_has_a_cache_ttl():
    for interval in ("1min", "5min", "15min", "1h", "4h"):
        assert interval in TwelveDataClient.CACHE_TTL
        assert TwelveDataClient.CACHE_TTL[interval] > 0


def test_quota_credit_exhaustion_is_classified_separately():
    assert TwelveDataClient._quota_exhausted(
        "You have run out of API credits for the day"
    )
    assert TwelveDataClient._quota_exhausted(
        "Daily API limit reached", "429"
    )


def test_temporary_rate_limit_is_not_misclassified_as_quota():
    assert not TwelveDataClient._quota_exhausted(
        "Too many requests. Please retry after 30 seconds.", "429"
    )
