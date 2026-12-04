from tinyolly_common.storage_spans import SpansMixin


def test_summary_lists_every_service_in_the_trace():
    spans = [{"spanId": "a", "serviceName": "frontend"},
             {"spanId": "b", "parentSpanId": "a", "serviceName": "ad"},
             {"spanId": "c", "parentSpanId": "a", "serviceName": "ad"}]
    assert SpansMixin()._summarize_spans("t", spans)["services"] == ["ad", "frontend"]


def test_each_service_gets_its_entry_span():
    spans = [{"spanId": "a", "serviceName": "frontend", "name": "GET /", "startTimeUnixNano": 1},
             {"spanId": "c", "parentSpanId": "b", "serviceName": "ad", "name": "inner", "startTimeUnixNano": 2},
             {"spanId": "b", "parentSpanId": "a", "serviceName": "ad", "name": "GetAds", "startTimeUnixNano": 3}]
    entries = SpansMixin()._summarize_spans("t", spans)["service_entries"]
    assert entries["ad"]["name"] == "GetAds"      # even though its child started earlier
    assert entries["frontend"]["name"] == "GET /"
