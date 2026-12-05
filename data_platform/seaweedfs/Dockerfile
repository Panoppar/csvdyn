FROM chrislusf/seaweedfs:3.75

# Base image is a minimal busybox-based image without gettext (envsubst);
# install it so the entrypoint can render s3.json from env vars at
# startup rather than baking secrets into the image.
USER root
RUN apk add --no-cache gettext

COPY s3.json.template /etc/seaweedfs/s3.json.template
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

ENTRYPOINT ["/entrypoint.sh"]
