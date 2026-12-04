"""Prueba el backend S3 (el que usara R2) contra un S3 simulado en memoria con moto."""
import os
from datetime import datetime, timezone

import boto3
import pytest

moto = pytest.importorskip("moto")

from core import cdc
from core.storage import S3Storage


@pytest.fixture()
def s3():
    with moto.mock_aws():
        os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="test-bucket")
        yield S3Storage("test-bucket", "", "k", "s", prefix="pfx")


def test_roundtrip_list_delete(s3):
    assert s3.get("a/x.bin") is None
    s3.put("a/x.bin", b"1")
    s3.put("a/y.bin", b"2")
    assert s3.get("a/x.bin") == b"1"
    assert s3.list("a/") == ["a/x.bin", "a/y.bin"]
    s3.delete("a/x.bin")
    assert s3.list("a/") == ["a/y.bin"]


def test_cdc_on_s3(s3):
    t = lambda m: datetime(2026, 12, 4, 0, m, tzinfo=timezone.utc)
    assert cdc.write_cycle(s3, "x", "NL", {"a": (1, "AVAILABLE")}, "r1", t(0)) == 1
    assert cdc.write_cycle(s3, "x", "NL", {"a": (5, "CHARGING")}, "r2", t(15)) == 1
    assert any("events_" in k for k in s3.list("dynamic/"))
