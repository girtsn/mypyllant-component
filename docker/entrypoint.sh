#!/bin/sh

set -eu

python3 /opt/mypyllant-dev/initialize.py \
  --config-dir /config \
  --component-dir /opt/mypyllant-component

# Use the image's standard S6 startup and clean shutdown behavior.
exec /init
