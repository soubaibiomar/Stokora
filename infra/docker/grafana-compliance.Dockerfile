FROM grafana/grafana:13.4.0-ubuntu@sha256:65d9af843625316b85b9cb89aad4c70f12db7238630a1cc7e66a20fc94205855 AS prepared
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends libc-bin=2.39-0ubuntu8.13 libc6=2.39-0ubuntu8.13 \
    && test -f /usr/share/grafana/data/plugins-bundled/tempo/plugin.json \
    && rm -rf /usr/share/grafana/data/plugins-bundled/tempo /var/lib/apt/lists/*

# Copy the prepared filesystem rather than inheriting layers that contain Tempo.
FROM scratch
COPY --from=prepared / /
ENV PATH=/usr/share/grafana/bin:/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin \
    GF_PATHS_CONFIG=/etc/grafana/grafana.ini \
    GF_PATHS_DATA=/var/lib/grafana \
    GF_PATHS_HOME=/usr/share/grafana \
    GF_PATHS_LOGS=/var/log/grafana \
    GF_PATHS_PLUGINS=/var/lib/grafana/plugins \
    GF_PATHS_PROVISIONING=/etc/grafana/provisioning
WORKDIR /usr/share/grafana
USER 472
EXPOSE 3000
ENTRYPOINT ["/run.sh"]
