# Migrate presigned-upload-service from GCS to Backblaze B2

## Why
GCS billing is blocked. B2 exposes an S3-compatible API, so we can swap the
storage backend while keeping the exact same Flask API contract.

## Bucket
Reuse the existing `felipe-prompt-gate` bucket (user's choice) instead of
creating a new one.

## Changes
1. `app.py`
   - Replace `google.cloud.storage` client with `boto3` S3 client configured
     for B2's endpoint (`endpoint_url=B2_ENDPOINT_URL`, `region_name` derived
     from the endpoint, SigV4 signing).
   - `POST /upload-url`: replace `blob.generate_signed_url(...)` with
     `s3_client.generate_presigned_url("put_object", Params={"Bucket":..., "Key":...}, ExpiresIn=...)`.
   - `POST /complete`: replace `blob.exists()` with
     `s3_client.head_object(Bucket=..., Key=...)` wrapped in try/except for
     `ClientError` (404 -> "not found").
   - `GET /files`: unchanged (reads in-memory list only).
   - Keep same request/response JSON shapes, same routes, same TTL constants.
2. `.env`
   - Remove `GCS_BUCKET`, `GCS_PROJECT`, `GOOGLE_APPLICATION_CREDENTIALS`.
   - Add `B2_KEY_ID`, `B2_APPLICATION_KEY`, `B2_BUCKET_NAME=felipe-prompt-gate`,
     `B2_ENDPOINT_URL`.
3. `requirements.txt`
   - Remove `google-cloud-storage`, add `boto3`, keep `flask`, `python-dotenv`.
4. `README.me`
   - Update flow diagram, tech stack, setup instructions, S3-equivalence
     table (now literal, not analogy) to describe B2 instead of GCS.
5. Do not delete `signer-key.json` reference blindly from `.gitignore` — just
   stop using it; leave gitignore entries harmless.

## Testing
Walk through curl flow end-to-end after user supplies real B2 credentials:
upload-url -> PUT file -> complete -> GET /files, plus expiry-rejection test
with the existing 10s TTL path.
