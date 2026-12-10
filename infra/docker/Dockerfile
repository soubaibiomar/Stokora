FROM python:3.13.18-slim-trixie@sha256:e123d49d13f666b842ae2b925bf30703910481c67c89edc0a6b42e09d2b2168d AS spark-python
COPY infra/docker/spark-gx.lock /tmp/gx.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes --target=/opt/gx -r /tmp/gx.lock

FROM apache/kafka:4.3.2@sha256:852a0d49fc4e656b022e7f23785411802c9a088c78a7c5e39f33969de9c227a7 AS kafka-source
FROM spark:4.0.5-python3@sha256:95949da1491f7fcec98169c1d4039648aa73330bcd73a9628f7b2e6dc66ffab0 AS spark-bundle
# The local catalog is in-memory. Embedded Hive/Derby metastore is outside the tested local profile.
RUN rm -rf /opt/spark/examples /opt/spark/jars/connect-repl \
    /opt/spark/jars/hadoop-client-api-3.4.1.jar \
    /opt/spark/jars/hadoop-client-runtime-3.4.1.jar \
    /opt/spark/jars/derby*-10.16.1.1.jar \
    /opt/spark/jars/bcprov-jdk18on-1.80.jar \
    /opt/spark/jars/netty-*-4.1.118.Final*.jar
# SEC-01 Cycle 02 (r5): remove the embedded Hive metastore, Thrift server, ZooKeeper recovery and Scala REPL
# console stack. STOKORA uses the in-memory catalog in local mode and never starts spark-shell, a Thrift
# server or standalone-master recovery. hive-storage-api is retained because Spark's ORC source links it.
# Plain rm (no -f) fails the build if an expected upstream JAR name drifts.
RUN cd /opt/spark/jars && rm \
    hive-beeline-2.3.10.jar hive-cli-2.3.10.jar hive-common-2.3.10.jar hive-exec-2.3.10-core.jar \
    hive-jdbc-2.3.10.jar hive-metastore-2.3.10.jar hive-serde-2.3.10.jar hive-service-rpc-4.0.0.jar \
    hive-shims-0.23-2.3.10.jar hive-shims-2.3.10.jar hive-shims-common-2.3.10.jar hive-shims-scheduler-2.3.10.jar \
    spark-hive_2.13-4.0.5.jar spark-hive-thriftserver_2.13-4.0.5.jar libthrift-0.16.0.jar \
    datanucleus-api-jdo-4.2.4.jar datanucleus-core-4.1.17.jar datanucleus-rdbms-4.1.19.jar \
    zookeeper-3.9.3.jar zookeeper-jute-3.9.3.jar \
    curator-client-5.7.1.jar curator-framework-5.7.1.jar curator-recipes-5.7.1.jar \
    jline-2.14.6.jar jline-3.27.1-jdk8.jar \
    jackson-annotations-2.18.6.jar jackson-core-2.18.6.jar jackson-databind-2.18.6.jar \
    jackson-dataformat-yaml-2.18.6.jar jackson-datatype-jsr310-2.18.6.jar jackson-module-scala_2.13-2.18.6.jar \
    snappy-java-1.1.10.7.jar guava-33.4.0-jre.jar lz4-java-1.8.0.jar
# SEC-01 Cycle 04: the Spark Connect gRPC server is unused (classic local PySpark only). No class in any other
# JAR references org/apache/spark/sql/connect/ (static scan, docs/evidence .../java/refscan.txt). This removes
# its shaded Guava 33.4.0 (CVE-2026-102554 occurrence). parquet-jackson stays: Parquet core metadata needs it.
RUN rm /opt/spark/jars/spark-connect_2.13-4.0.5.jar
# Same-minor patch updates. Jackson stays a single aligned 2.18 family; snappy-java stays on the 1.1.10 line.
# r6: Guava 33.7.2-jre (CVE-2026-102554, same failureaccess 1.0.2 contract). lz4-java moves to the maintained
# fork (org.lz4 1.8.1 is a relocation POM to at.yawk.lz4), same net.jpountz API, byte-identical to the
# lz4-java-1.11.4.jar that Kafka 4.3.2 already ships in this stack (CVE-2025-12183, CVE-2025-66566, CVE-2026-106449..106453).
ADD --chmod=0444 --checksum=sha256:b530942257fb935f8b2cfaa5f8eb5bd59c555fd8e8d01b8ce98912e077ea606c https://repo.maven.apache.org/maven2/com/google/guava/guava/33.7.2-jre/guava-33.7.2-jre.jar /opt/spark/jars/guava-33.7.2-jre.jar
ADD --chmod=0444 --checksum=sha256:58c8e0b813960d2a248e050c353baea73139b48a2ffc55382d42c69707e17325 https://repo.maven.apache.org/maven2/at/yawk/lz4/lz4-java/1.11.4/lz4-java-1.11.4.jar /opt/spark/jars/lz4-java-1.11.4.jar
ADD --chmod=0444 --checksum=sha256:143b94dd8caa3d5eb4417672f7d00472cec33626cbcb0fd35f0616de0dbccabf https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-annotations/2.18.12/jackson-annotations-2.18.12.jar /opt/spark/jars/jackson-annotations-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:367afb4be3efa8a1636200b5faefb67d7d0a1b730f64ec55a971229cb673bc23 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-core/2.18.12/jackson-core-2.18.12.jar /opt/spark/jars/jackson-core-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:02b62d64819bc1dbad7f1195c805f950ab3dceef1a479d0e9c55d99b7a04c255 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-databind/2.18.12/jackson-databind-2.18.12.jar /opt/spark/jars/jackson-databind-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:a9ac98af0e0a3e3f2e9491abb8b55a1b431415397ce4e5e215622755a4506871 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/dataformat/jackson-dataformat-yaml/2.18.12/jackson-dataformat-yaml-2.18.12.jar /opt/spark/jars/jackson-dataformat-yaml-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:bfea00e5943be62b8d126fa679fb607f3ae2c0e0c6495477c866a715bb54a04e https://repo.maven.apache.org/maven2/com/fasterxml/jackson/datatype/jackson-datatype-jsr310/2.18.12/jackson-datatype-jsr310-2.18.12.jar /opt/spark/jars/jackson-datatype-jsr310-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:a3b8577602c1f547367d9efabd7077ad776b0a53568dd4b639460bb518941714 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/module/jackson-module-scala_2.13/2.18.12/jackson-module-scala_2.13-2.18.12.jar /opt/spark/jars/jackson-module-scala_2.13-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:1c03ce77b3f2e926c25a952612e372404d80bc88c6c8052bede964804fabd732 https://repo.maven.apache.org/maven2/org/xerial/snappy/snappy-java/1.1.10.12/snappy-java-1.1.10.12.jar /opt/spark/jars/snappy-java-1.1.10.12.jar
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

# RD2-SEC-01 (2026-12-10): Spark 4.0.5 / Hadoop 3.4.3 bundle relocated copies of Guava (32.0.1 under Hadoop's
# "33.4.8" metadata, 33.4.0, 33.4.8) and Jackson (2.12.7, 2.18.1) below the fixed versions; no Spark or Hadoop
# release ships fixed copies (Spark 4.3.0: Guava 33.6.0, Hadoop 3.5.0: Jackson 2.18.6). jarpatch.py first proves
# that the plan's relocation rules reproduce each vendor copy from its original upstream jar (class set and
# linkage signature), then swaps in Guava 33.7.2-jre / Jackson 2.18.12 under the same prefixes, and removes the
# Hadoop-relocated Jetty 9.4 and JLine that only Hadoop daemons and the YARN client use (0 classes loaded in local
# mode). Spark's own relocated Jetty 11.0.24 stays: SparkContext always builds metrics-servlet handlers with it.
# Every upstream jar is pinned below and again by SHA-256 in plan.json; any mismatch fails the build.
FROM spark-bundle AS spark-jar-remediation
USER root
ADD --chmod=0444 --checksum=sha256:a171ee4c734dd2da837e4b16be9df4661afab72a41adaf31eb84dfdaf936ca26 https://repo.maven.apache.org/maven2/com/google/guava/failureaccess/1.0.1/failureaccess-1.0.1.jar /tmp/upstream/failureaccess-1.0.1.jar
ADD --chmod=0444 --checksum=sha256:8a8f81cf9b359e3f6dfa691a1e776985c061ef2f223c9b2c80753e1b458e8064 https://repo.maven.apache.org/maven2/com/google/guava/failureaccess/1.0.2/failureaccess-1.0.2.jar /tmp/upstream/failureaccess-1.0.2.jar
ADD --chmod=0444 --checksum=sha256:cbfc3906b19b8f55dd7cfd6dfe0aa4532e834250d7f080bd8d211a3e246b59cb https://repo.maven.apache.org/maven2/com/google/guava/failureaccess/1.0.3/failureaccess-1.0.3.jar /tmp/upstream/failureaccess-1.0.3.jar
ADD --chmod=0444 --checksum=sha256:bd7fa227591fb8509677d0d1122cf95158f3b8a9f45653f58281d879f6dc48c5 https://repo.maven.apache.org/maven2/com/google/guava/guava/32.0.1-jre/guava-32.0.1-jre.jar /tmp/upstream/guava-32.0.1-jre.jar
ADD --chmod=0444 --checksum=sha256:b918c98a7e44dbe94ebd9fe3e40cddaadb5a93e6a78eb6008b42df237241e538 https://repo.maven.apache.org/maven2/com/google/guava/guava/33.4.0-jre/guava-33.4.0-jre.jar /tmp/upstream/guava-33.4.0-jre.jar
ADD --chmod=0444 --checksum=sha256:f3d7f57f67fd622f4d468dfdd692b3a5e3909246c28017ac3263405f0fe617ed https://repo.maven.apache.org/maven2/com/google/guava/guava/33.4.8-jre/guava-33.4.8-jre.jar /tmp/upstream/guava-33.4.8-jre.jar
ADD --chmod=0444 --checksum=sha256:b530942257fb935f8b2cfaa5f8eb5bd59c555fd8e8d01b8ce98912e077ea606c https://repo.maven.apache.org/maven2/com/google/guava/guava/33.7.2-jre/guava-33.7.2-jre.jar /tmp/upstream/guava-33.7.2-jre.jar
ADD --chmod=0444 --checksum=sha256:3cacef714a89f3d68b69fa11263afa55a6aa2fdef1fff93ded22caa16b54687c https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-annotations/2.12.7/jackson-annotations-2.12.7.jar /tmp/upstream/jackson-annotations-2.12.7.jar
ADD --chmod=0444 --checksum=sha256:b7f9df5dac9a85f47fdb2769455ee8ba9cf2fe9b7c4cf636e0aec83479d7882f https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-annotations/2.18.1/jackson-annotations-2.18.1.jar /tmp/upstream/jackson-annotations-2.18.1.jar
ADD --chmod=0444 --checksum=sha256:143b94dd8caa3d5eb4417672f7d00472cec33626cbcb0fd35f0616de0dbccabf https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-annotations/2.18.12/jackson-annotations-2.18.12.jar /tmp/upstream/jackson-annotations-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:3987a6a335046e226e56b81d69668fb5a91b155ea7fd96b0851adbb7d4ac1ca6 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-core/2.12.7/jackson-core-2.12.7.jar /tmp/upstream/jackson-core-2.12.7.jar
ADD --chmod=0444 --checksum=sha256:ebe19596ad19f7a0514c8bb8f7b0acf85239a4eff5ae03229e9760d268d29c22 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-core/2.18.1/jackson-core-2.18.1.jar /tmp/upstream/jackson-core-2.18.1.jar
ADD --chmod=0444 --checksum=sha256:367afb4be3efa8a1636200b5faefb67d7d0a1b730f64ec55a971229cb673bc23 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-core/2.18.12/jackson-core-2.18.12.jar /tmp/upstream/jackson-core-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:3f504cac405ce066d5665ff69541484d5322f35ac7a7ec6104cf86a01008e02d https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-databind/2.12.7.1/jackson-databind-2.12.7.1.jar /tmp/upstream/jackson-databind-2.12.7.1.jar
ADD --chmod=0444 --checksum=sha256:711bc3bf86d31d02968b9279efb07a6ad60adfc0baa0e9fe66d71a0ac2556234 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-databind/2.18.1/jackson-databind-2.18.1.jar /tmp/upstream/jackson-databind-2.18.1.jar
ADD --chmod=0444 --checksum=sha256:02b62d64819bc1dbad7f1195c805f950ab3dceef1a479d0e9c55d99b7a04c255 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/core/jackson-databind/2.18.12/jackson-databind-2.18.12.jar /tmp/upstream/jackson-databind-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:b91cdb52f41485aaf0d3518852bbdfcdb9e7033b12cc412eb7f35bd06c9f33d4 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/jaxrs/jackson-jaxrs-base/2.12.7/jackson-jaxrs-base-2.12.7.jar /tmp/upstream/jackson-jaxrs-base-2.12.7.jar
ADD --chmod=0444 --checksum=sha256:ea011434d5e9a4c6274e0e521a3a4d6d167741e5ffdaaa150098dd895f3fd6d2 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/jaxrs/jackson-jaxrs-base/2.18.12/jackson-jaxrs-base-2.18.12.jar /tmp/upstream/jackson-jaxrs-base-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:ed6a6a17f423f53af100ff3b5be56e096727e9bc86517667f59496583cba85d5 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/jaxrs/jackson-jaxrs-json-provider/2.12.7/jackson-jaxrs-json-provider-2.12.7.jar /tmp/upstream/jackson-jaxrs-json-provider-2.12.7.jar
ADD --chmod=0444 --checksum=sha256:2b649d59588c81356e5e399e04b64edf3d56557f55be3f3d0dd915e8c9a6fc17 https://repo.maven.apache.org/maven2/com/fasterxml/jackson/jaxrs/jackson-jaxrs-json-provider/2.18.12/jackson-jaxrs-json-provider-2.18.12.jar /tmp/upstream/jackson-jaxrs-json-provider-2.18.12.jar
ADD --chmod=0444 --checksum=sha256:84686ef549abf053ee3632925b024be3f330bc6f34f7e166f0537799e7f90dbd https://repo.maven.apache.org/maven2/com/fasterxml/jackson/module/jackson-module-jaxb-annotations/2.12.7/jackson-module-jaxb-annotations-2.12.7.jar /tmp/upstream/jackson-module-jaxb-annotations-2.12.7.jar
ADD --chmod=0444 --checksum=sha256:fe0e2ba932b1574a64c94204342372ee498fc85aabb0a3b3c1f68f72083695ff https://repo.maven.apache.org/maven2/com/fasterxml/jackson/module/jackson-module-jaxb-annotations/2.18.12/jackson-module-jaxb-annotations-2.18.12.jar /tmp/upstream/jackson-module-jaxb-annotations-2.18.12.jar
COPY infra/docker/jar-remediation/jarpatch.py infra/docker/jar-remediation/plan.json /tmp/jarpatch/
RUN mkdir /tmp/vendor /tmp/patched && cd /opt/spark/jars \
    && cp spark-network-common_2.13-4.0.5.jar parquet-jackson-1.15.2.jar hadoop-client-runtime-3.4.3.jar /tmp/vendor/ \
    && python3 -I /tmp/jarpatch/jarpatch.py reproduce /tmp/jarpatch/plan.json /tmp/vendor /tmp/upstream \
    && python3 -I /tmp/jarpatch/jarpatch.py apply /tmp/jarpatch/plan.json /tmp/vendor /tmp/upstream /tmp/patched \
    && install -m 0444 /tmp/patched/*.jar /opt/spark/jars/ \
    && install -m 0444 /tmp/patched/jarpatch-report.json /opt/spark/STOKORA-jar-remediation.json \
    && rm -rf /tmp/vendor /tmp/patched /tmp/upstream /tmp/jarpatch

FROM python:3.13.18-slim-trixie@sha256:e123d49d13f666b842ae2b925bf30703910481c67c89edc0a6b42e09d2b2168d AS postgres-python
COPY infra/docker/spark-gx.lock /tmp/gx.lock
RUN grep -E '^(attrs|jsonschema|jsonschema_specifications|referencing|rpds_py|typing_extensions)==' /tmp/gx.lock > /tmp/schema.lock     && python -m pip install --no-cache-dir --only-binary=:all: --require-hashes --target=/opt/stokora-schema -r /tmp/schema.lock     && rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/lib/python3.13/site-packages/pip        /usr/local/lib/python3.13/site-packages/pip-*.dist-info        /usr/local/lib/python3.13/tkinter /usr/local/lib/python3.13/idlelib /usr/local/lib/python3.13/turtledemo        /usr/local/lib/python3.13/lib-dynload/_tkinter.*.so

# SEC-01 Cycle 02 (r5): PostgreSQL 16.16 on Debian 13 Trixie, the same PostgreSQL major and minor as before.
# Debian 13 carries fixed SQLite (CVE-2025-7458), zlib without the MiniZip finding (CVE-2023-45853) and fixed
# Kerberos libraries. glibc moves 2.36 -> 2.41: fresh clusters are unaffected; an existing Bookworm cluster
# must follow docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md (amcheck, REINDEX, collation refresh) before use.
# Signed Debian updates only: PGDG is set aside so the PostgreSQL binaries stay those of the pinned image.
# GnuPG is image-build tooling (apt verifies with sqv); it is purged from the runtime.
FROM postgres:16.16-trixie@sha256:e8a7960781a4aeb21928aa4565124f0e469bd27e0bcc4321d8b9102145312f84 AS postgres-runtime
# r6: this base has no CA bundle, so the earlier HTTPS rewrite made every index fetch fail and apt-get update
# only warned, leaving the r5 image unpatched. Debian's signed InRelease (archive keyring) is the integrity
# control over HTTP; --error-on=any makes any fetch failure fail the build instead of upgrading nothing.
# Cycle 03: apt-fail-closed.sh also refuses insecure apt configuration and fails if any update is left unapplied.
RUN --mount=type=bind,source=infra/docker/apt-fail-closed.sh,target=/tmp/apt-fail-closed.sh \
    mv /etc/apt/sources.list.d/pgdg.list /tmp/pgdg.list \
    && sh /tmp/apt-fail-closed.sh \
    && apt-get purge -y --auto-remove gnupg gnupg-l10n gpg gpg-agent gpgconf gpgsm dirmngr \
    && rm -rf /var/lib/apt/lists/* && mv /tmp/pgdg.list /etc/apt/sources.list.d/pgdg.list
COPY --from=postgres-python /usr/local/bin/python3.13 /usr/local/bin/python
COPY --from=postgres-python /usr/local/lib/libpython3.13.so.1.0 /usr/local/lib/
COPY --from=postgres-python /usr/local/lib/python3.13 /usr/local/lib/python3.13
COPY --from=postgres-python /opt/stokora-schema /opt/stokora-schema
RUN rm /usr/local/bin/gosu && ldconfig && useradd -M -U -u 1000 broker \
    && useradd -M -U -u 1001 connector && useradd -M -U -u 1003 reader
ENV PYTHONPATH=/app:/opt/stokora-schema PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY infra/docker/service.py infra/docker/stokora /app/infra/docker/
COPY infra/db/migrations /app/infra/db/migrations
COPY infra/kafka/connectors/worker.properties /app/infra/kafka/connectors/
COPY pipelines/generators /app/pipelines/generators
COPY contracts/events/v1.schema.json /app/contracts/events/v1.schema.json
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]

# SEC-01 Cycle 04 candidate: PostgreSQL 16.16 (official PGDG RPMs) on Red Hat UBI 10. Not adopted.
# Debian 13 ships libxml2 2.9.14, inside the CVE-2026-6653 range (2.9.11-2.11.0), and Debian will not issue a DSA
# (<no-dsa>). RHEL 10's libxml2 2.12.5 is outside that range (Red Hat: not affected). glibc stays, so en_US.utf8
# keeps its linguistic order, but moves 2.41 -> 2.39: an existing cluster follows the collation runbook (amcheck,
# REINDEX, REFRESH COLLATION VERSION). Alpine was rejected: musl sorts the same locale name bytewise.
# UBI 10 ships Python 3.12 only; the launcher uses that supported distro interpreter rather than a foreign binary.
FROM registry.access.redhat.com/ubi10/ubi-minimal@sha256:d878ee3be25356c51a51cbd88de279a541de4ca75e4549d1e8cb22a63f7db23c AS ubi10-pgdg
# PGDG RPM signing key, fingerprint D4BF 08AE 67A0 B4C7 A1DB CCD2 40BC A2B4 08B4 0D20 (cross-checked on keys.openpgp.org).
ADD --chmod=0444 --checksum=sha256:a70c9527426017d00fa4e6f9d2941d515357a27a7be82e155248ece53bbe5453 https://download.postgresql.org/pub/repos/yum/keys/PGDG-RPM-GPG-KEY-RHEL /etc/pki/rpm-gpg/PGDG-RPM-GPG-KEY-RHEL
COPY --chmod=0444 infra/docker/pgdg16-el10.repo /etc/yum.repos.d/pgdg16.repo

FROM ubi10-pgdg AS postgres-ubi-python
COPY infra/docker/postgres-ubi-schema.lock /tmp/schema.lock
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh     sh /tmp/dnf-fail-closed.sh python3 python3-pip     && python3 -m pip install --no-cache-dir --only-binary=:all: --require-hashes --target=/opt/stokora-schema -r /tmp/schema.lock

FROM ubi10-pgdg AS postgres-ubi-runtime
# The postgres account keeps the Debian UID/GID 999 so existing volumes need no ownership change; created before
# the RPM so its scriptlet does not create UID 26.
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh     echo 'postgres:x:999:' >> /etc/group     && echo 'postgres:x:999:999:PostgreSQL:/var/lib/postgresql:/bin/bash' >> /etc/passwd     && sh /tmp/dnf-fail-closed.sh postgresql16-server postgresql16-contrib glibc-langpack-en openssl python3 shadow-utils     && useradd -M -U -u 1000 broker && useradd -M -U -u 1001 connector && useradd -M -U -u 1003 reader     && install -d -o postgres -g postgres -m 1777 /var/lib/postgresql /var/lib/postgresql/data     && ln -s /usr/bin/python3 /usr/local/bin/python
COPY --from=postgres-ubi-python /opt/stokora-schema /opt/stokora-schema
ENV PATH=/usr/pgsql-16/bin:$PATH LANG=en_US.utf8 PGDATA=/var/lib/postgresql/data     PYTHONPATH=/app:/opt/stokora-schema PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY infra/docker/service.py infra/docker/stokora /app/infra/docker/
COPY infra/db/migrations /app/infra/db/migrations
COPY infra/kafka/connectors/worker.properties /app/infra/kafka/connectors/
COPY pipelines/generators /app/pipelines/generators
COPY contracts/events/v1.schema.json /app/contracts/events/v1.schema.json
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora
STOPSIGNAL SIGINT
VOLUME /var/lib/postgresql/data
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]

# Cycle 03 (PERF-02): the broker runs on Temurin 17. An interleaved 6+6 cold/warm trial attributed ~4.2 s of the
# +6.3 s cold-start regression to JDK 21 start-up cost across provisioning CLI JVMs (docs/evidence .../perf02).
FROM eclipse-temurin:17-jre-alpine@sha256:2b4113ae80e31f103b284dd3bc3e008add670cf8555417b5b289fa1128f2f0a3 AS jre17

FROM alpine:3.24.2@sha256:d56c381f961d307a21b3ca004cf1e3910f106644aefb1f43e654c8a56c4fd395 AS jvm-role-base
# Cycle 03: HTTPS-only signed repositories; any index, signature or upgrade failure fails the build.
RUN --mount=type=bind,source=infra/docker/apk-fail-closed.sh,target=/tmp/apk-fail-closed.sh \
    sh /tmp/apk-fail-closed.sh bash ca-certificates libstdc++ python3 \
    && ln -s /usr/bin/python3 /usr/local/bin/python
ENV JAVA_HOME=/opt/java/openjdk PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1
ENV PATH=/opt/java/openjdk/bin:/opt/kafka/bin:$PATH
WORKDIR /app
COPY infra/docker/service.py infra/docker/stokora /app/infra/docker/
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]

FROM jvm-role-base AS kafka-runtime
COPY --from=jre17 /opt/java/openjdk /opt/java/openjdk
COPY --from=kafka-source /opt/kafka/bin /opt/kafka/bin
COPY --from=kafka-source /opt/kafka/libs /opt/kafka/libs
COPY --from=kafka-source /opt/kafka/config /opt/kafka/config
RUN addgroup -g 1000 broker && adduser -D -H -u 1000 -G broker broker

FROM jvm-role-base AS connect-runtime
COPY --from=kafka-source /opt/java/openjdk /opt/java/openjdk
COPY --from=kafka-source /opt/kafka/bin/connect-distributed.sh /opt/kafka/bin/kafka-run-class.sh /opt/kafka/bin/
COPY --from=kafka-source /opt/kafka/libs /opt/kafka/libs
COPY --from=kafka-source /opt/kafka/config /opt/kafka/config
COPY infra/kafka/connectors/sales.json infra/kafka/connectors/worker.properties /app/infra/kafka/connectors/
RUN addgroup -g 1001 connector && adduser -D -H -u 1001 -G connector connector \
    && rm /opt/kafka/libs/kafka_2.13-*.jar /opt/kafka/libs/kafka-server-4.3.2.jar
ADD --checksum=sha256:0b2ec2bb5b84dacf4501773aca754bba05c299ca2ae278985f1af260460af955 https://repo.maven.apache.org/maven2/io/debezium/debezium-connector-postgres/3.7.1.Final/debezium-connector-postgres-3.7.1.Final-plugin.tar.gz /tmp/plugin.tgz
RUN mkdir -p /kafka/connect && tar xzf /tmp/plugin.tgz -C /kafka/connect && rm /tmp/plugin.tgz

# SEC-01 Cycle 05 candidate (not adopted): the same Spark 4.0.5 / Delta 4.0.1 / Kafka-client payload on Red Hat UBI 10.
# Debian 13 leaves 47 HIGH occurrences in util-linux, ncurses, sqlite, systemd libs, libacl and perl-base with no fix.
# UBI 10 ships no Python 3.13 and no Java 17, so this candidate uses the supported distro CPython 3.12 and the Red Hat
# build of OpenJDK 21 (Spark 4.0 supports Java 17 and 21). Both are Red Hat RPMs, so the OS scanner also covers the
# JVM (the copied Temurin JDK of spark-runtime has no package metadata and is not vulnerability-matched).
# The GX wheels are the same versions as spark-gx.lock, re-locked for cp312 (spark-gx-py312.lock).
FROM registry.access.redhat.com/ubi10/ubi-minimal@sha256:d878ee3be25356c51a51cbd88de279a541de4ca75e4549d1e8cb22a63f7db23c AS spark-ubi-python
COPY infra/docker/spark-gx-py312.lock /tmp/gx.lock
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh     sh /tmp/dnf-fail-closed.sh python3 python3-pip     && python3 -m pip install --no-cache-dir --only-binary=:all: --require-hashes --target=/opt/gx -r /tmp/gx.lock

FROM registry.access.redhat.com/ubi10/ubi-minimal@sha256:d878ee3be25356c51a51cbd88de279a541de4ca75e4549d1e8cb22a63f7db23c AS spark-ubi-runtime
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh     sh /tmp/dnf-fail-closed.sh java-21-openjdk-headless python3 procps-ng shadow-utils     && useradd -M -U -u 1002 jobs && useradd -M -U -u 1003 reader && useradd -M -U -u 1004 forecast     && ln -s /usr/bin/python3 /usr/local/bin/python
COPY --from=spark-jar-remediation /opt/spark /opt/spark
COPY --from=spark-ubi-python /opt/gx /opt/gx
COPY --from=kafka-source /opt/kafka/libs/kafka-tools-4.3.2.jar /opt/kafka/libs/kafka-tools-api-4.3.2.jar     /opt/kafka/libs/kafka-server-common-4.3.2.jar /opt/kafka/libs/kafka-clients-4.3.2.jar     /opt/kafka/libs/jopt-simple-*.jar /opt/kafka/libs/slf4j-api-*.jar /opt/kafka/libs/argparse4j-*.jar /opt/kafka-client/
ADD --chmod=0444 --checksum=sha256:a1e76860b19fe1e6b205a4ea7a9099a2f9575d39bb71d49b3e679b299d0efb91 https://repo.maven.apache.org/maven2/io/delta/delta-spark_2.13/4.0.1/delta-spark_2.13-4.0.1.jar /opt/bronze-jars/delta-spark_2.13-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:ecc42c5aaa51c423312d9e4e48aa4a12b34740bf2c37de0e8f279277ec3d12e4 https://repo.maven.apache.org/maven2/io/delta/delta-storage/4.0.1/delta-storage-4.0.1.jar /opt/bronze-jars/delta-storage-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:33a3b8b04df4a2e43c9d5bf8ca5972936a1ac662f2714e014d00ef6f27468bf3 https://repo.maven.apache.org/maven2/org/apache/spark/spark-sql-kafka-0-10_2.13/4.0.0/spark-sql-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-sql-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:f2be3b76f9e6cbe63379d4e4e0dc14f59dbf056ae2ad16ff15ac108004c86767 https://repo.maven.apache.org/maven2/org/apache/spark/spark-token-provider-kafka-0-10_2.13/4.0.0/spark-token-provider-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-token-provider-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:014b4ef36884478a932641818b080c36a8f8e2e92dc771e800c9d2694f4f83d8 https://repo.maven.apache.org/maven2/org/apache/kafka/kafka-clients/3.9.2/kafka-clients-3.9.2.jar /opt/kafka-jars/kafka-clients-3.9.2.jar
ADD --chmod=0444 --checksum=sha256:6d3bd18df8410f3e31b031aca582cc109342358a62a2759ebd0c4cdf30d06f8b https://repo.maven.apache.org/maven2/org/apache/commons/commons-pool2/2.12.0/commons-pool2-2.12.0.jar /opt/kafka-jars/commons-pool2-2.12.0.jar
ENV JAVA_HOME=/usr/lib/jvm/jre-21-openjdk SPARK_HOME=/opt/spark SPARK_LOCAL_IP=127.0.0.1 PYTHONDONTWRITEBYTECODE=1     LANG=C.UTF-8 PYSPARK_PYTHON=/usr/bin/python3
ENV PATH=/opt/spark/bin:$PATH
ENV PYTHONPATH=/app:/opt/gx:/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip
RUN mkdir -p /home/jovyan && ln -s /var/lib/postgresql/data/forecast /home/jovyan/work     && ln -s /var/lib/postgresql/data/reader /stream && ln -s /var/lib/postgresql/data/jobs /gold     && ln -s /var/lib/postgresql/data/batch /batch && ln -s /app /workspace     && ln -s /app/tests/data/fixtures/m5 /fixtures
WORKDIR /app
COPY . /app
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora     && chmod 0555 /opt/bronze-jars /opt/kafka-jars /opt/kafka-client     && printf '%s\n' '#!/bin/sh' 'exec java -cp "/opt/kafka-client/*" org.apache.kafka.tools.GetOffsetShell "$@"' > /usr/local/bin/kafka-get-offsets.sh     && chmod 0555 /usr/local/bin/kafka-get-offsets.sh     && test -x "$JAVA_HOME/bin/java" \
    && python3 -I /app/infra/docker/jar-remediation/jarpatch.py verify /app/infra/docker/jar-remediation/plan.json /opt/spark/jars /opt/bronze-jars /opt/kafka-jars
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]

# API-01 isolated qualification candidate (not adopted on canonical stokora-local):
# Adds hash-locked pure-Python FastAPI + Uvicorn wheels into /opt/api on top of spark-ubi-runtime.
# Zero new OS packages and zero duplicate Pydantic/typing packages (shared via /opt/gx).
FROM registry.access.redhat.com/ubi10/ubi-minimal@sha256:d878ee3be25356c51a51cbd88de279a541de4ca75e4549d1e8cb22a63f7db23c AS api-ubi-python
COPY infra/docker/api-py312.lock /tmp/api.lock
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh \
    sh /tmp/dnf-fail-closed.sh python3 python3-pip \
    && python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes --target=/opt/api -r /tmp/api.lock

FROM spark-ubi-runtime AS api-ubi-runtime
COPY --from=api-ubi-python /opt/api /opt/api
ENV PYTHONPATH=/app:/opt/api:/opt/gx:/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip
ENV PATH=/opt/api/bin:/opt/spark/bin:$PATH
USER 1002:1002
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]
ENTRYPOINT ["python", "-m", "uvicorn", "services.api.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header"]

# STEP 08 isolated development candidate (not adopted on canonical stokora-local):
# Adds hash-locked mlflow-skinny==3.18.0 into /opt/mlflow on top of api-ubi-runtime.
# Zero new OS packages; local file-store MLflow tracking only (no public tracking server).
FROM registry.access.redhat.com/ubi10/ubi-minimal@sha256:d878ee3be25356c51a51cbd88de279a541de4ca75e4549d1e8cb22a63f7db23c AS ml-ubi-python
COPY infra/docker/mlflow-py312.lock /tmp/mlflow.lock
RUN --mount=type=bind,source=infra/docker/dnf-fail-closed.sh,target=/tmp/dnf-fail-closed.sh \
    sh /tmp/dnf-fail-closed.sh python3 python3-pip \
    && python3 -m pip install --no-cache-dir --no-deps --only-binary=:all: --require-hashes --target=/opt/mlflow -r /tmp/mlflow.lock

FROM api-ubi-runtime AS ml-ubi-runtime
COPY --from=ml-ubi-python /opt/mlflow /opt/mlflow
ENV PYTHONPATH=/app:/opt/mlflow:/opt/api:/opt/gx:/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip
ENV PATH=/opt/mlflow/bin:/opt/api/bin:/opt/spark/bin:$PATH
USER 1002:1002
ENTRYPOINT ["python", "-u", "/app/infra/docker/service.py"]

FROM spark-python AS spark-runtime
COPY --from=spark-bundle /opt/java/openjdk /opt/java/openjdk
COPY --from=spark-jar-remediation /opt/spark /opt/spark
# The offset probe runs the official Kafka tool with a separate client classpath.
COPY --from=kafka-source /opt/kafka/libs/kafka-tools-4.3.2.jar /opt/kafka/libs/kafka-tools-api-4.3.2.jar \
    /opt/kafka/libs/kafka-server-common-4.3.2.jar /opt/kafka/libs/kafka-clients-4.3.2.jar \
    /opt/kafka/libs/jopt-simple-*.jar /opt/kafka/libs/slf4j-api-*.jar /opt/kafka/libs/argparse4j-*.jar /opt/kafka-client/
ADD --chmod=0444 --checksum=sha256:a1e76860b19fe1e6b205a4ea7a9099a2f9575d39bb71d49b3e679b299d0efb91 https://repo.maven.apache.org/maven2/io/delta/delta-spark_2.13/4.0.1/delta-spark_2.13-4.0.1.jar /opt/bronze-jars/delta-spark_2.13-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:ecc42c5aaa51c423312d9e4e48aa4a12b34740bf2c37de0e8f279277ec3d12e4 https://repo.maven.apache.org/maven2/io/delta/delta-storage/4.0.1/delta-storage-4.0.1.jar /opt/bronze-jars/delta-storage-4.0.1.jar
ADD --chmod=0444 --checksum=sha256:33a3b8b04df4a2e43c9d5bf8ca5972936a1ac662f2714e014d00ef6f27468bf3 https://repo.maven.apache.org/maven2/org/apache/spark/spark-sql-kafka-0-10_2.13/4.0.0/spark-sql-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-sql-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:f2be3b76f9e6cbe63379d4e4e0dc14f59dbf056ae2ad16ff15ac108004c86767 https://repo.maven.apache.org/maven2/org/apache/spark/spark-token-provider-kafka-0-10_2.13/4.0.0/spark-token-provider-kafka-0-10_2.13-4.0.0.jar /opt/kafka-jars/spark-token-provider-kafka-0-10_2.13-4.0.0.jar
ADD --chmod=0444 --checksum=sha256:014b4ef36884478a932641818b080c36a8f8e2e92dc771e800c9d2694f4f83d8 https://repo.maven.apache.org/maven2/org/apache/kafka/kafka-clients/3.9.2/kafka-clients-3.9.2.jar /opt/kafka-jars/kafka-clients-3.9.2.jar
ADD --chmod=0444 --checksum=sha256:6d3bd18df8410f3e31b031aca582cc109342358a62a2759ebd0c4cdf30d06f8b https://repo.maven.apache.org/maven2/org/apache/commons/commons-pool2/2.12.0/commons-pool2-2.12.0.jar /opt/kafka-jars/commons-pool2-2.12.0.jar

ENV JAVA_HOME=/opt/java/openjdk SPARK_HOME=/opt/spark SPARK_LOCAL_IP=127.0.0.1 PYTHONDONTWRITEBYTECODE=1
ENV PATH=/opt/java/openjdk/bin:/opt/spark/bin:$PATH
ENV PYTHONPATH=/app:/opt/gx:/opt/spark/python/lib/pyspark.zip:/opt/spark/python/lib/py4j-0.10.9.9-src.zip
# Signed Debian security updates are applied at build time. pip, ensurepip and their vendored packages are
# build tooling only: dependencies are installed hash-pinned in the spark-python stage.
# Cycle 03: HTTPS transport (this base ships ca-certificates) plus signed InRelease; fail-closed as above.
RUN --mount=type=bind,source=infra/docker/apt-fail-closed.sh,target=/tmp/apt-fail-closed.sh \
    sed -i 's|http://deb.debian.org/|https://deb.debian.org/|g' /etc/apt/sources.list.d/debian.sources \
    && sh /tmp/apt-fail-closed.sh procps \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/python3.13/ensurepip /usr/local/lib/python3.13/site-packages/pip \
       /usr/local/lib/python3.13/site-packages/pip-*.dist-info /usr/local/bin/pip /usr/local/bin/pip3* \
    && useradd -M -U -u 1002 jobs && useradd -M -U -u 1003 reader && useradd -M -U -u 1004 forecast
RUN mkdir -p /home/jovyan && ln -s /var/lib/postgresql/data/forecast /home/jovyan/work \
    && ln -s /var/lib/postgresql/data/reader /stream && ln -s /var/lib/postgresql/data/jobs /gold \
    && ln -s /var/lib/postgresql/data/batch /batch && ln -s /app /workspace \
    && ln -s /app/tests/data/fixtures/m5 /fixtures
WORKDIR /app
COPY . /app
RUN ln -s /app/infra/docker/stokora /usr/local/bin/stokora && chmod 755 /app/infra/docker/stokora \
    && chmod 0555 /opt/bronze-jars /opt/kafka-jars /opt/kafka-client \
    && printf '%s\n' '#!/bin/sh' 'exec java -cp "/opt/kafka-client/*" org.apache.kafka.tools.GetOffsetShell "$@"' > /usr/local/bin/kafka-get-offsets.sh \
    && chmod 0555 /usr/local/bin/kafka-get-offsets.sh
ENTRYPOINT ["python","-u","/app/infra/docker/service.py"]
