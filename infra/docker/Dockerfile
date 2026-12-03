FROM python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370 AS python
COPY infra/docker/spark-gx.lock /tmp/gx.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes --target=/opt/gx -r /tmp/gx.lock

FROM apache/kafka:4.3.2@sha256:852a0d49fc4e656b022e7f23785411802c9a088c78a7c5e39f33969de9c227a7 AS broker
FROM spark:4.0.5-python3@sha256:95949da1491f7fcec98169c1d4039648aa73330bcd73a9628f7b2e6dc66ffab0 AS spark
FROM postgres:16.16-bookworm@sha256:a49f7438ba03589f9b1ca062f2da82e899b48ea1dc50d2449fa09a70be83ebca
COPY --from=python /usr/local/ /usr/local/
COPY --from=python /opt/gx /opt/gx
COPY --from=spark /opt/java/openjdk /opt/java/openjdk
COPY --from=spark /opt/spark /opt/spark
# SEC-01 Cycle 01: coherent supported Spark runtime dependency updates and qualified omissions of unused optional Spark tooling.
RUN rm -rf /opt/spark/examples /opt/spark/jars/connect-repl \
    /opt/spark/jars/hadoop-client-api-3.4.1.jar \
    /opt/spark/jars/hadoop-client-runtime-3.4.1.jar \
    /opt/spark/jars/bcprov-jdk18on-1.80.jar \
    /opt/spark/jars/netty-*-4.1.118.Final*.jar
ADD --chmod=0444 --checksum=sha256:6443332781f26a7199009d9517cd1eb013fbf54ca1c9759a2a9e487542b1d52a https://repo.maven.apache.org/maven2/org/apache/hadoop/hadoop-client-api/3.4.3/hadoop-client-api-3.4.3.jar /opt/spark/jars/hadoop-client-api-3.4.3.jar
ADD --chmod=0444 --checksum=sha256:bd20267b0555766ae84697dd888f074ca326d8e2ec3c0008928a6ac2966c67de https://repo.maven.apache.org/maven2/org/apache/hadoop/hadoop-client-runtime/3.4.3/hadoop-client-runtime-3.4.3.jar /opt/spark/jars/hadoop-client-runtime-3.4.3.jar
ADD --chmod=0444 --checksum=sha256:12d2d3dd82a9ec15e92ec7c7943ee64f6097c6dc12c07e984f1693b77565b9aa https://repo.maven.apache.org/maven2/org/bouncycastle/bcprov-jdk18on/1.87/bcprov-jdk18on-1.87.jar /opt/spark/jars/bcprov-jdk18on-1.87.jar
ADD --chmod=0444 --checksum=sha256:f8422fcc2df168ca690ec6ef50e1f63abc54b9f0be0bf6e105f00259b4a7dc2f https://repo.maven.apache.org/maven2/io/netty/netty-all/4.1.141.Final/netty-all-4.1.141.Final.jar /opt/spark/jars/netty-all-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:1d9fbe43dd93c5a447ec13a9f877cfdaac17dc1da947b87439cb7d8ffbd731e3 https://repo.maven.apache.org/maven2/io/netty/netty-buffer/4.1.141.Final/netty-buffer-4.1.141.Final.jar /opt/spark/jars/netty-buffer-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:a4e8bcd07e74ce3300ec18af52d1c4aa46b5a33ae25a6fe9ae281f812cb131b0 https://repo.maven.apache.org/maven2/io/netty/netty-codec/4.1.141.Final/netty-codec-4.1.141.Final.jar /opt/spark/jars/netty-codec-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:6f23a67d8a61cc889523911fbc86cc87dcd7b493bf509cea6d7ae209ce1c4ee6 https://repo.maven.apache.org/maven2/io/netty/netty-codec-dns/4.1.141.Final/netty-codec-dns-4.1.141.Final.jar /opt/spark/jars/netty-codec-dns-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:2be71653e7a0214978282d95c3b41781a4386f3119ace935c9eeb52a7260812b https://repo.maven.apache.org/maven2/io/netty/netty-codec-http/4.1.141.Final/netty-codec-http-4.1.141.Final.jar /opt/spark/jars/netty-codec-http-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:7159b84c9002402c23a04d6ba6a4592759a5e3ad0be9527e1c1185bc2fdf7b9b https://repo.maven.apache.org/maven2/io/netty/netty-codec-http2/4.1.141.Final/netty-codec-http2-4.1.141.Final.jar /opt/spark/jars/netty-codec-http2-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:8f209c1c4c9c9a103d36affbc299929b7193d0b1ad07d7e1a641ee69263edd76 https://repo.maven.apache.org/maven2/io/netty/netty-codec-socks/4.1.141.Final/netty-codec-socks-4.1.141.Final.jar /opt/spark/jars/netty-codec-socks-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:27ea9204a986e08cec79ba7bedb7e9c486efdd524323d519f6ed32f7a556e3aa https://repo.maven.apache.org/maven2/io/netty/netty-common/4.1.141.Final/netty-common-4.1.141.Final.jar /opt/spark/jars/netty-common-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:7074ebb3e72dad0ed9fecb6ebb3f85537d263429d7812dabf5bc9bfecfe38b1b https://repo.maven.apache.org/maven2/io/netty/netty-handler/4.1.141.Final/netty-handler-4.1.141.Final.jar /opt/spark/jars/netty-handler-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:4881971e3fdd3217af69e7bf7fa087bf3248e83ab6f10d27e96935f0687cb16b https://repo.maven.apache.org/maven2/io/netty/netty-handler-proxy/4.1.141.Final/netty-handler-proxy-4.1.141.Final.jar /opt/spark/jars/netty-handler-proxy-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:22b830f044f9c3431d18eae317036cab097ccc75f8f498673d9dc32e84226b86 https://repo.maven.apache.org/maven2/io/netty/netty-resolver/4.1.141.Final/netty-resolver-4.1.141.Final.jar /opt/spark/jars/netty-resolver-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:9bc2b8c188746364c627e92a434db3cb2f0a2974227430f698954e17e523b798 https://repo.maven.apache.org/maven2/io/netty/netty-resolver-dns/4.1.141.Final/netty-resolver-dns-4.1.141.Final.jar /opt/spark/jars/netty-resolver-dns-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:f25fec715e9d3a423df9086f5813b4b86aba53798031cb7ebac80d09188ea5cd https://repo.maven.apache.org/maven2/io/netty/netty-transport/4.1.141.Final/netty-transport-4.1.141.Final.jar /opt/spark/jars/netty-transport-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:4a179cb26c6bdd0b6daacea3fdfcbfb9fd4b23ef2da57b2cccbd65f7b76e3188 https://repo.maven.apache.org/maven2/io/netty/netty-transport-classes-epoll/4.1.141.Final/netty-transport-classes-epoll-4.1.141.Final.jar /opt/spark/jars/netty-transport-classes-epoll-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:12b1dbb652157a77c0059c4120cc6ed0c7bd113d6a254bf17914710767fcc67c https://repo.maven.apache.org/maven2/io/netty/netty-transport-classes-kqueue/4.1.141.Final/netty-transport-classes-kqueue-4.1.141.Final.jar /opt/spark/jars/netty-transport-classes-kqueue-4.1.141.Final.jar
ADD --chmod=0444 --checksum=sha256:cc15ad235cebbeb80bf0f318463cd1076dbca7421499e04170974da46a37093d https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-epoll/4.1.141.Final/netty-transport-native-epoll-4.1.141.Final-linux-x86_64.jar /opt/spark/jars/netty-transport-native-epoll-4.1.141.Final-linux-x86_64.jar
ADD --chmod=0444 --checksum=sha256:68d265be8f10b6c07d8ea18002810a0e3792e7076846b89e778b2e55cd3413ce https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-epoll/4.1.141.Final/netty-transport-native-epoll-4.1.141.Final-linux-aarch_64.jar /opt/spark/jars/netty-transport-native-epoll-4.1.141.Final-linux-aarch_64.jar
ADD --chmod=0444 --checksum=sha256:ee3dfdb248bafb6d3bae8920df29fa84337dfb4d6bf032fa960b46ce73d1e4ae https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-epoll/4.1.141.Final/netty-transport-native-epoll-4.1.141.Final-linux-riscv64.jar /opt/spark/jars/netty-transport-native-epoll-4.1.141.Final-linux-riscv64.jar
ADD --chmod=0444 --checksum=sha256:3d659deb5c154c82a6aeef6002ed080b6105cbaf3c4c931d3f532fab350bf799 https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-kqueue/4.1.141.Final/netty-transport-native-kqueue-4.1.141.Final-osx-x86_64.jar /opt/spark/jars/netty-transport-native-kqueue-4.1.141.Final-osx-x86_64.jar
ADD --chmod=0444 --checksum=sha256:38e5927f5d24185ae604593ea4f4090cfe0fe76733b14f9adf1afb2b6110ef41 https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-kqueue/4.1.141.Final/netty-transport-native-kqueue-4.1.141.Final-osx-aarch_64.jar /opt/spark/jars/netty-transport-native-kqueue-4.1.141.Final-osx-aarch_64.jar
ADD --chmod=0444 --checksum=sha256:eb0c6fd8134ab04d4abfe9aced91ded318473322ffcefe415b76680c4e8bee02 https://repo.maven.apache.org/maven2/io/netty/netty-transport-native-unix-common/4.1.141.Final/netty-transport-native-unix-common-4.1.141.Final.jar /opt/spark/jars/netty-transport-native-unix-common-4.1.141.Final.jar
COPY --from=broker /opt/kafka /opt/kafka
ADD --checksum=sha256:0b2ec2bb5b84dacf4501773aca754bba05c299ca2ae278985f1af260460af955 https://repo.maven.apache.org/maven2/io/debezium/debezium-connector-postgres/3.7.1.Final/debezium-connector-postgres-3.7.1.Final-plugin.tar.gz /tmp/plugin.tgz
RUN mkdir -p /kafka/connect && tar xzf /tmp/plugin.tgz -C /kafka/connect && rm /tmp/plugin.tgz
ADD --chmod=0444 --checksum=sha256:a1e76860b19fe1e6b205a4ea7a9099a2f9575d39bb71d49b3e679b299d0efb91 https://repo.maven.apache.org/maven2/io/delta/delta-spark_2.13/4.0.1/delta-spark_2.13-4.0.1.jar /opt/bronze-jars/delta-spark_2.13-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:ecc42c5aaa51c423312d9e4e48aa4a12b34740bf2c37de0e8f279277ec3d12e4 https://repo.maven.apache.org/maven2/io/delta/delta-storage/4.0.1/delta-storage-4.0.1.jar /opt/bronze-jars/delta-storage-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:33a3b8b04df4a2e43c9d5bf8ca5972936a1ac662f2714e014d00ef6f27468bf3 https://repo.maven.apache.org/maven2/org/apache/spark/spark-sql-kafka-0-10_2.13/4.0.0/spark-sql-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-sql-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:f2be3b76f9e6cbe63379d4e4e0dc14f59dbf056ae2ad16ff15ac108004c86767 https://repo.maven.apache.org/maven2/org/apache/spark/spark-token-provider-kafka-0-10_2.13/4.0.0/spark-token-provider-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-token-provider-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:014b4ef36884478a932641818b080c36a8f8e2e92dc771e800c9d2694f4f83d8 https://repo.maven.apache.org/maven2/org/apache/kafka/kafka-clients/3.9.2/kafka-clients-3.9.2.jar /opt/kafka-jars/kafka-clients-3.9.2.jar
ADD --chmod=0444 --checksum=sha256:6d3bd18df8410f3e31b031aca582cc109342358a62a2759ebd0c4cdf30d06f8b https://repo.maven.apache.org/maven2/org/apache/commons/commons-pool2/2.12.0/commons-pool2-2.12.0.jar /opt/kafka-jars/commons-pool2-2.12.0.jar
ENV JAVA_HOME=/opt/java/openjdk SPARK_HOME=/opt/spark SPARK_LOCAL_IP=127.0.0.1 PYTHONDONTWRITEBYTECODE=1
ENV PATH=/opt/java/openjdk/bin:/opt/kafka/bin:/opt/spark/bin:$PATH
ENV PYTHONPATH=/app:/opt/gx:/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip
# service.py launches processes under their service UIDs. The inherited PostgreSQL entrypoint is unused.
RUN rm /usr/local/bin/gosu && chmod 0555 /opt/bronze-jars /opt/kafka-jars && ldconfig && for u in broker connector jobs reader forecast; do useradd -M -s /usr/sbin/nologin $u; done
RUN mkdir -p /home/jovyan && ln -s /var/lib/postgresql/data/forecast /home/jovyan/work && ln -s /var/lib/postgresql/data/reader /stream && ln -s /var/lib/postgresql/data/jobs /gold && ln -s /var/lib/postgresql/data/batch /batch && ln -s /app /workspace && ln -s /app/tests/data/fixtures/m5 /fixtures
WORKDIR /app
COPY . /app
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]
