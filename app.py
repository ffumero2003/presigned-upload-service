# app.py

import os                                      # read environment variables
from datetime import timedelta                 # express the URL's lifespan (e.g. 15 minutes)

from flask import Flask, request, jsonify      # Flask web framework + helpers
from google.cloud import storage               # Google Cloud Storage client library
from dotenv import load_dotenv                 # loads .env file into the environment

from datetime import timedelta, datetime       # timedelta (expiry) + datetime (timestamp)

# Pull the .env values into the environment so os.environ can read them.
# This must run BEFORE we read any config or create the storage client.
load_dotenv()

# Read our config from the environment (these came from .env).
BUCKET_NAME = os.environ.get("GCS_BUCKET")     # which bucket to use

# How long each signed URL stays valid. The TTL = the security story.
URL_EXPIRY_MINUTES = 0.17
URL_EXPIRY_SECONDS = 10

# Create the Flask app object — this IS our web service.
app = Flask(__name__)

# Tiny in-memory metadata store: a list of recorded uploads.
# Scope guardrail says no real DB — a list is enough to prove the flow.
# (Resets every time the server restarts — fine for a demo.)
uploaded_files = []

# Create the GCS client ONCE at startup (not per request — it's reusable).
# It automatically finds the key via GOOGLE_APPLICATION_CREDENTIALS from .env.
storage_client = storage.Client()


# Define the endpoint: POST /upload-url
@app.route("/upload-url", methods=["POST"])
def create_upload_url():
    # Read the JSON body the client sent, e.g. {"filename": "report.pdf"}
    data = request.get_json()

    # Guard: if there's no body or no filename, reject with 400 Bad Request.
    if not data or "filename" not in data:
        return jsonify({"error": "filename is required"}), 400

    filename = data["filename"]

    # Point at our bucket, then at the specific object (file) by name.
    # The blob doesn't have to exist yet — we're just naming the target.
    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(filename)

    # Generate the signed URL — the "permission slip".
    # version="v4"   -> the current signing algorithm
    # expiration     -> when the slip dies (timedelta = relative time from now)
    # method="PUT"   -> this slip allows ONLY upload, nothing else
    upload_url = blob.generate_signed_url(
        version="v4",
        expiration=timedelta(minutes=URL_EXPIRY_MINUTES),
        method="PUT",
    )
    # upload_url = blob.generate_signed_url(
    #         version="v4",
    #         expiration=timedelta(seconds=URL_EXPIRY_SECONDS),   # 10-second TTL for the test
    #         method="PUT",
    #     )
    # Hand the client the URL + how long it lasts. The big file never touches us.
    return jsonify({
        "upload_url": upload_url,
        "expires_in_minutes": URL_EXPIRY_MINUTES,
    }), 200

    # Define the endpoint: POST /complete
# The client calls this AFTER it has finished uploading to the bucket.
@app.route("/complete", methods=["POST"])
def complete_upload():
    # Read the JSON body, e.g. {"filename": "test-upload.txt"}
    data = request.get_json()

    # Guard: same validation as before — reject if filename is missing.
    if not data or "filename" not in data:
        return jsonify({"error": "filename is required"}), 400

    filename = data["filename"]

    # OPTIONAL VERIFY: actually check the object exists in the bucket.
    # blob.exists() makes a real call to GCS and returns True/False.
    bucket = storage_client.bucket(BUCKET_NAME)
    blob = bucket.blob(filename)

    if not blob.exists():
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
# Returns everything recorded so far. Read-only — just dumps the in-memory list.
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