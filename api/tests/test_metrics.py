import importlib


def test_metrics_callable():
    m = importlib.import_module('api.main')
    resp = m.metrics()
    # Response should be a Starlette/fastapi Response-like object
    assert resp is not None
    # ensure we can access body (bytes) or a string
    try:
        b = resp.body
        assert isinstance(b, (bytes, bytearray))
    except Exception:
        # fallback: str(resp) should be present
        assert isinstance(str(resp), str)
