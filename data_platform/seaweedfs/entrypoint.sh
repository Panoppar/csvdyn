#!/bin/sh
# Renders s3.json from this container's own environment (S3 credentials
# never baked into the image or committed to this template file) and
# starts SeaweedFS as a single all-in-one server: master + volume +
# filer + S3 gateway. Fine for this stack's scale; a real production
# deployment would typically split these into separate replicated
# services.
set -eu

envsubst < /etc/seaweedfs/s3.json.template > /etc/seaweedfs/s3.json

exec weed server \
    -dir=/data \
    -master.volumeSizeLimitMB=1024 \
    -volume.max=0 \
    -s3 \
    -s3.config=/etc/seaweedfs/s3.json \
    -s3.port=8333 \
    -filer \
    -filer.port=8888 \
    -master.port=9333 \
    -volume.port=8080
