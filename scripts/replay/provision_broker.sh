#!/bin/sh
# Provision the isolated historical-replay broker (run once, as root, --network none, in the qualified Kafka image).
# Secrets are random, generated here, and written only into role-scoped volumes:
#   /broker   (uid 1000, broker only)  : keystore, server.properties with JAAS, admin client config
#   /producer (uid 1002, producer job) : CA + SASL credentials of replay_producer
#   /consumer (uid 1002, consumer job) : CA + SASL credentials of replay_consumer
# Nothing is printed. Refuses to run twice.
set -eu
[ -e /broker/server.properties ] && { echo "already provisioned"; exit 0; }
rnd() { head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
ADMIN=$(rnd); PROD=$(rnd); CONS=$(rnd); KS=$(rnd)
W=$(mktemp -d); cd "$W"
keytool -genkeypair -alias ca -keyalg EC -groupname secp256r1 -dname "CN=stokora-frn-replay-ca" -ext bc:c \
  -validity 30 -keystore ca.p12 -storetype PKCS12 -storepass "$KS" >/dev/null 2>&1
keytool -genkeypair -alias kafka -keyalg EC -groupname secp256r1 -dname "CN=kafka" -validity 30 \
  -keystore server.p12 -storetype PKCS12 -storepass "$KS" >/dev/null 2>&1
keytool -certreq -alias kafka -keystore server.p12 -storepass "$KS" -file kafka.csr >/dev/null 2>&1
keytool -gencert -alias ca -keystore ca.p12 -storepass "$KS" -infile kafka.csr -outfile kafka.crt -rfc -validity 30 \
  -ext SAN=dns:kafka -ext KU=digitalSignature -ext EKU=serverAuth >/dev/null 2>&1
keytool -exportcert -alias ca -keystore ca.p12 -storepass "$KS" -rfc -file ca.pem >/dev/null 2>&1
keytool -importcert -alias ca -file ca.pem -keystore server.p12 -storepass "$KS" -noprompt >/dev/null 2>&1
keytool -importcert -alias kafka -file kafka.crt -keystore server.p12 -storepass "$KS" -noprompt >/dev/null 2>&1
LOGIN="org.apache.kafka.common.security.plain.PlainLoginModule required"
JAAS="$LOGIN username=\"replay_admin\" password=\"$ADMIN\" user_replay_admin=\"$ADMIN\" user_replay_producer=\"$PROD\" user_replay_consumer=\"$CONS\";"
cat > /broker/server.properties <<CFG
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@127.0.0.1:9093
controller.listener.names=CONTROLLER
listeners=BROKER://0.0.0.0:9092,CONTROLLER://127.0.0.1:9093
advertised.listeners=BROKER://kafka:9092
inter.broker.listener.name=BROKER
listener.security.protocol.map=BROKER:SASL_SSL,CONTROLLER:SASL_SSL
sasl.enabled.mechanisms=PLAIN
sasl.mechanism.controller.protocol=PLAIN
sasl.mechanism.inter.broker.protocol=PLAIN
ssl.keystore.type=PKCS12
ssl.keystore.location=/broker/server.p12
ssl.keystore.password=$KS
ssl.key.password=$KS
ssl.truststore.type=PEM
ssl.truststore.location=/broker/ca.pem
ssl.endpoint.identification.algorithm=
authorizer.class.name=org.apache.kafka.metadata.authorizer.StandardAuthorizer
super.users=User:replay_admin
allow.everyone.if.no.acl.found=false
auto.create.topics.enable=false
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
group.initial.rebalance.delay.ms=0
log.dirs=/var/lib/kafka/log
listener.name.broker.plain.sasl.jaas.config=$JAAS
listener.name.controller.plain.sasl.jaas.config=$JAAS
CFG
client() { printf 'security.protocol=SASL_SSL\nsasl.mechanism=PLAIN\nssl.truststore.type=PEM\nssl.truststore.location=%s/ca.pem\nsasl.jaas.config=%s username="%s" password="%s";\n' "$1" "$LOGIN" "$2" "$3"; }
cp server.p12 ca.pem /broker/; client /broker replay_admin "$ADMIN" > /broker/admin.properties
cp ca.pem /producer/; client /producer replay_producer "$PROD" > /producer/client.properties
cp ca.pem /consumer/; client /consumer replay_consumer "$CONS" > /consumer/client.properties
# a deliberately wrong credential, for the negative authentication test
client /consumer replay_consumer "$(rnd)" > /consumer/wrong.properties
chown -R 1000:1000 /broker; chmod 700 /broker; chmod 400 /broker/*
chown -R 1002:1002 /producer /consumer; chmod 700 /producer /consumer; chmod 400 /producer/* /consumer/*
cd /; rm -rf "$W"
echo provisioned
