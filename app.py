# app.py

import os                                      # read environment variables
from datetime import timedelta, datetime       # timedelta (expiry) + datetime (timestamp)

import boto3                                   # S3-compatible client, used against B2's endpoint
from botocore.client import Config             # forces SigV4 signing (required by B2)
from botocore.exceptions import ClientError     # raised by head_object when the key is missing
from flask import Flask, request, jsonify      # Flask web framework + helpers
from dotenv import load_dotenv                 # loads .env file into the environment

# Pull the .env values into the environment so os.environ can read them.
# This must run BEFORE we read any config or create the storage client.
load_dotenv()

# Read our config from the environment (these came from .env).
BUCKET_NAME = os.environ.get("B2_BUCKET_NAME")
B2_KEY_ID = os.environ.get("B2_KEY_ID")
B2_APPLICATION_KEY = os.environ.get("B2_APPLICATION_KEY")
B2_ENDPOINT_URL = os.environ.get("B2_ENDPOINT_URL")

# B2 checks the region baked into the SigV4 signature against its own region,
# so boto3's "us-east-1" default (used when no region is given) fails auth.
# The region is the second dot-separated segment of the endpoint host, e.g.
# "s3.us-west-004.backblazeb2.com" -> "us-west-004".
B2_REGION = B2_ENDPOINT_URL.split(".")[1] if B2_ENDPOINT_URL else None

# How long each presigned URL stays valid. The TTL = the security story.
URL_EXPIRY_MINUTES = 0.17
URL_EXPIRY_SECONDS = 10

# Create the Flask app object — this IS our web service.
app = Flask(__name__)

# Tiny in-memory metadata store: a list of recorded uploads.
# Scope guardrail says no real DB — a list is enough to prove the flow.
# (Resets every time the server restarts — fine for a demo.)
uploaded_files = []

# Create the S3-compatible client ONCE at startup (not per request — it's reusable).
# B2 speaks the S3 API, so boto3's "s3" client works against B2's endpoint as-is.
# signature_version="s3v4" is required — B2 rejects the older signing scheme.
s3_client = boto3.client(
    "s3",
    endpoint_url=B2_ENDPOINT_URL,
    region_name=B2_REGION,
    aws_access_key_id=B2_KEY_ID,
    aws_secret_access_key=B2_APPLICATION_KEY,
    config=Config(signature_version="s3v4"),
)


# Define the endpoint: POST /upload-url
# Purpose: hand the client a time-limited, single-object PUT URL so it can
# upload directly to B2 without ever sending bytes through this API.
# Change this when: the upload contract changes (e.g. adding content-type
# pinning, switching to POST policies, or changing the TTL).
@app.route("/upload-url", methods=["POST"])
def create_upload_url():
    # Read the JSON body the client sent, e.g. {"filename": "report.pdf"}
    data = request.get_json()

    # Guard: if there's no body or no filename, reject with 400 Bad Request.
    if not data or "filename" not in data:
        return jsonify({"error": "filename is required"}), 400

    filename = data["filename"]

    # Generate the presigned URL — the "permission slip".
    # ClientMethod="put_object" -> this slip allows ONLY upload, nothing else
    # ExpiresIn                 -> when the slip dies (seconds from now)
    upload_url = s3_client.generate_presigned_url(
        ClientMethod="put_object",
        Params={"Bucket": BUCKET_NAME, "Key": filename},
        ExpiresIn=int(timedelta(minutes=URL_EXPIRY_MINUTES).total_seconds()),
    )

    # Hand the client the URL + how long it lasts. The big file never touches us.
    return jsonify({
        "upload_url": upload_url,
        "expires_in_minutes": URL_EXPIRY_MINUTES,
    }), 200


# Define the endpoint: POST /complete
# Purpose: the client calls this AFTER it has finished uploading to the
# bucket; we verify the object actually landed before trusting the claim.
# Change this when: verification needs more than existence (e.g. checking
# size, content-type, or a checksum against what the client claims).
@app.route("/complete", methods=["POST"])
def complete_upload():
    # Read the JSON body, e.g. {"filename": "test-upload.txt"}
    data = request.get_json()

    # Guard: same validation as before — reject if filename is missing.
    if not data or "filename" not in data:
        return jsonify({"error": "filename is required"}), 400

    filename = data["filename"]

    # VERIFY: actually check the object exists in the bucket.
    # head_object makes a real call to B2 and raises ClientError (404) if
    # the key doesn't exist — there's no boolean equivalent of blob.exists().
    try:
        s3_client.head_object(Bucket=BUCKET_NAME, Key=filename)
    except ClientError:
        # The client claims it uploaded, but nothing is there → 404 Not Found.
        return jsonify({"error": "object not found in bucket"}), 404

    # Record the metadata. Note: just the file's INFO, never its contents.
    record = {
        "filename": filename,
        "uploaded_at": datetime.utcnow().isoformat() + "Z",  # timestamp in UTC
    }
    uploaded_files.append(record)

    # Confirm back to the client what we recorded.
    return jsonify({"status": "recorded", "file": record}), 200


# Define the endpoint: GET /files
# Purpose: return everything recorded so far — a read-only dump of the
# in-memory list, so the demo has something to show.
# Change this when: metadata moves to a real store and this needs to query
# it instead of reading a list.
@app.route("/files", methods=["GET"])
def list_files():
    # Return the recorded metadata plus a count, so the demo is easy to read.
    return jsonify({
        "count": len(uploaded_files),
        "files": uploaded_files,
    }), 200


# Run the dev server when you execute `python app.py`.
if __name__ == "__main__":
    app.run(debug=True, port=5000)
