ARG BUILD_FROM

# The recognizer library, built from a pinned commit of github.com/dkaraush/tinyasr.
FROM rust:1-slim-bookworm AS library
ARG TINYASR_COMMIT=82df8aaa266baacd80f54f80459028dd24e55b31
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates
WORKDIR /build
# Source only: the repository also holds over 1 GB of models.
RUN git init -q . \
 && git remote add origin https://github.com/dkaraush/tinyasr.git \
 && git sparse-checkout set --no-cone /src /include /Cargo.toml /LICENSE /README.md \
 && git fetch -q --depth 1 --filter=blob:none origin "$TINYASR_COMMIT" \
 && git checkout -q FETCH_HEAD

COPY context.patch /tmp/context.patch
RUN git apply /tmp/context.patch \
 && cargo rustc --offline --release --lib --features c-api --crate-type cdylib

FROM $BUILD_FROM

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN python3 -m venv /app/venv
ENV PATH="/app/venv/bin:$PATH"
RUN pip3 install --no-cache-dir wyoming==1.8.0 "numpy<2.3" "aiohttp>=3.11,<4"

COPY get_models.py /tmp/
RUN python3 /tmp/get_models.py && rm /tmp/get_models.py
RUN pip3 install --no-cache-dir websockets==15.0.1

COPY --from=library /build/target/release/libtinyasr.so /build/LICENSE ./
COPY src/ .
COPY rootfs/ /
RUN chmod a+x /etc/s6-overlay/s6-rc.d/*/run

ARG BUILD_VERSION
ARG BUILD_ARCH
LABEL io.hass.version=${BUILD_VERSION} io.hass.arch="${BUILD_ARCH}" io.hass.type="addon"

EXPOSE 10320 8099
ENTRYPOINT ["/init"]
