#!/bin/sh
set -eu
# Existing files were created by the earlier root pipeline container.
# Give the shared application user ownership without changing file contents.
chown -R 50000:0 /app/data /app/logs /app/outputs /app/models
chmod -R u+rwX /app/data /app/logs /app/outputs /app/models
