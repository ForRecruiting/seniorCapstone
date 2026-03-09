from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def partition_path(dt: datetime) -> str:
    # Partitioning makes Athena queries faster/cheaper (date/hour pruning).
    return f"date={dt:%Y-%m-%d}/hour={dt:%H}"


class S3JsonlEventLogger:
    """
    Simple JSONL event logger that uploads batches to S3.
    """
    def __init__(
        self,
        bucket: str,
        prefix: str = "events/raw",
        max_events: int = 200,
        flush_interval_seconds: int = 30,
        max_bytes: int = 1_000_000,
        s3_client: Optional[Any] = None,
        *,
        region: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
    ) -> None:
        self.bucket = bucket
        self.prefix = prefix
        self.max_events = max_events
        self.flush_interval_seconds = flush_interval_seconds
        self.max_bytes = max_bytes

        # Resolve credentials and region from env (no hardcoded secrets)
        resolved_region = region or os.environ.get("AWS_REGION", "us-east-2")
        resolved_key = aws_access_key_id or os.environ.get("AWS_ACCESS_KEY_ID")
        resolved_secret = aws_secret_access_key or os.environ.get("AWS_SECRET_ACCESS_KEY")

        if resolved_key and resolved_secret:
            self.s3_client = s3_client or boto3.client(
                "s3",
                region_name=resolved_region,
                aws_access_key_id=resolved_key,
                aws_secret_access_key=resolved_secret,
            )
        else:
            self.s3_client = s3_client or boto3.client("s3", region_name=resolved_region)

        self._buffer: List[Dict[str, Any]] = []
        self._buffer_bytes: int = 0
        self._last_flush_time: float = time.time()

    def log_event(self, event: Dict[str, Any]) -> Optional[str]:
        """
        Add an event to the in-memory buffer.
        Returns the S3 key if a flush happened, otherwise None.
        """
        # Add standard fields (do this in backend, not browser)
        if "event_id" not in event:
            event["event_id"] = str(uuid.uuid4())
        if "timestamp" not in event:
            event["timestamp"] = utc_now_iso()

        # Track size roughly (string length in bytes)
        payload = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
        self._buffer.append(event)
        self._buffer_bytes += len(payload.encode("utf-8")) + 1  # + newline

        # Decide whether to flush
        if self._should_flush():
            key = self.flush()
            if key:
                print(f"Flushed to S3: s3://{self.bucket}/{key}")
            return key
        return None

    def _should_flush(self) -> bool:
        now = time.time()
        if len(self._buffer) >= self.max_events:
            return True
        if self._buffer_bytes >= self.max_bytes:
            return True
        if (now - self._last_flush_time) >= self.flush_interval_seconds and len(self._buffer) > 0:
            return True
        return False

    def flush(self) -> Optional[str]:
        """
        Serialize buffered events to JSONL and upload as a NEW S3 object.
        Returns the S3 key written, or None if buffer was empty.
        """
        if not self._buffer:
            self._last_flush_time = time.time()
            return None

        # Build JSONL content
        lines = [
            json.dumps(e, separators=(",", ":"), ensure_ascii=False)
            for e in self._buffer
        ]
        body = ("\n".join(lines) + "\n").encode("utf-8")

        # Partition by current time (write time). You could also partition by event time,
        # but that's more complex; for a project, write-time partitioning is fine.
        dt = datetime.now(timezone.utc)
        key = (
            f"{self.prefix}/"
            f"part-{dt:%Y%m%dT%H%M%S}-{uuid.uuid4().hex}.jsonl"
        )

        # Upload with a tiny bit of safety: only clear buffer after success.
        try:
            resp = self.s3_client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=body,
                ContentType="application/x-ndjson",  # JSONL / NDJSON
            )
            status = resp.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status == 200:
                print(f"S3 put success: s3://{self.bucket}/{key} ({len(body)} bytes)")
            else:
                print(f"S3 put returned status {status}: s3://{self.bucket}/{key}")
        except ClientError as e:
            # Don't clear buffer if upload failed (so you can retry).
            raise RuntimeError(f"Failed to write events to S3: {e}") from e

        # Clear buffer AFTER successful upload
        self._buffer.clear()
        self._buffer_bytes = 0
        self._last_flush_time = time.time()
        return key



    # Make sure your AWS credentials/IAM role allow s3:PutObject on this bucket/prefix.
_bucket = os.environ.get("AWS_S3_BUCKET", "techtrajectories")
roadmapPicked = S3JsonlEventLogger(
    bucket=_bucket,
    prefix="events/roadmaps_picked",
    max_events=50,
    flush_interval_seconds=15,
    max_bytes=250_000,
    region="us-east-2",
)
projectGenerated = S3JsonlEventLogger(
    bucket=_bucket,
    prefix="events/projects_generated",
    max_events=50,
    flush_interval_seconds=15,
    max_bytes=250_000,
    region="us-east-2",
)
   