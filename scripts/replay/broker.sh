#!/bin/sh
# Start the isolated replay broker (uid 1000). Formats KRaft storage on first start only.
set -eu
if [ ! -e /var/lib/kafka/log/meta.properties ]; then
  kafka-storage.sh format -t "$(kafka-storage.sh random-uuid)" -c /broker/server.properties >/dev/null
fi
export KAFKA_HEAP_OPTS="-Xms128m -Xmx512m" LOG_DIR=/tmp/kafka-logs
exec kafka-server-start.sh /broker/server.properties
