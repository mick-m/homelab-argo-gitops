#!/bin/sh
# Paperless pre-consume script (PAPERLESS_PRE_CONSUME_SCRIPT): runs before OCR with
# DOCUMENT_WORKING_PATH set. See shrink_images.py. Always exits 0.
python3 /usr/src/paperless/scripts/shrink_images.py || true
exit 0
