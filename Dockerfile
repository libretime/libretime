ARG LIBRETIME_VERSION
#======================================================================================#
# Python Builder                                                                       #
#======================================================================================#
FROM python:3.11-slim-bookworm AS python-builder

WORKDIR /build

# Wheels
WORKDIR /build/shared
COPY shared .
RUN pip wheel --wheel-dir . --no-deps .

WORKDIR /build/api-client
COPY api-client .
RUN pip wheel --wheel-dir . --no-deps .

#======================================================================================#
# Python base                                                                          #
#======================================================================================#
FROM python:3.11-slim-bookworm AS python-base

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Custom user
ARG USER=libretime
ARG UID=1000
ARG GID=1000

RUN set -eux \
    && adduser --disabled-password --uid=$UID --gecos '' --no-create-home ${USER} \
    && install --directory --owner=${USER} /etc/libretime /srv/libretime

ENV LIBRETIME_CONFIG_FILEPATH=/etc/libretime/config.yml

# Shared packages
COPY tools/packages.py /tmp/packages.py
COPY shared/packages.ini /tmp/packages.ini

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    $(python3 /tmp/packages.py --format=line --exclude=python bookworm /tmp/packages.ini) \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /tmp/packages.py /tmp/packages.ini

#======================================================================================#
# Python base with ffmpeg                                                              #
#======================================================================================#
FROM python-base AS python-base-ffmpeg

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

#======================================================================================#
# Analyzer                                                                             #
#======================================================================================#
FROM python-base-ffmpeg AS libretime-analyzer

COPY tools/packages.py /tmp/packages.py
COPY analyzer/packages.ini /tmp/packages.ini

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    $(python3 /tmp/packages.py --format=line --exclude=python bookworm /tmp/packages.ini) \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /tmp/packages.py /tmp/packages.ini

WORKDIR /src

COPY analyzer/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile -r requirements.txt

COPY --from=python-builder /build/shared/*.whl .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile *.whl && rm -Rf *.whl

COPY analyzer .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --editable .[sentry]

# Run
USER ${UID}:${GID}
WORKDIR /app

CMD ["/usr/local/bin/libretime-analyzer"]

ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION

#======================================================================================#
# Playout                                                                              #
#======================================================================================#
FROM python-base-ffmpeg AS libretime-playout

COPY tools/packages.py /tmp/packages.py
COPY playout/packages.ini /tmp/packages.ini

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    $(python3 /tmp/packages.py --format=line --exclude=python bookworm /tmp/packages.ini) \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /tmp/packages.py /tmp/packages.ini

WORKDIR /src

COPY playout/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile -r requirements.txt

COPY --from=python-builder /build/shared/*.whl .
COPY --from=python-builder /build/api-client/*.whl .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile *.whl && rm -Rf *.whl

COPY playout .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --editable .[sentry]

# Run
USER ${UID}:${GID}
WORKDIR /app

CMD ["/usr/local/bin/libretime-playout"]

ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION

#======================================================================================#
# API Base                                                                             #
#======================================================================================#
FROM python-base AS libretime-api-base

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    curl \
    gcc \
    libc6-dev \
    libpq-dev \
    postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /src

COPY api/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile -r requirements.txt

COPY --from=python-builder /build/shared/*.whl .
COPY --from=python-builder /build/api-client/*.whl .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-compile *.whl && rm -Rf *.whl

COPY api .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --editable .[prod,sentry]

#======================================================================================#
# API                                                                                  #
#======================================================================================#
FROM libretime-api-base AS libretime-api

# Run
USER ${UID}:${GID}
WORKDIR /app

CMD ["/usr/local/bin/gunicorn", \
    "--workers=4", \
    "--worker-class=libretime_api.gunicorn.Worker", \
    "--log-file", "-", \
    "--bind=0.0.0.0:9001", \
    "libretime_api.asgi"]

ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION

HEALTHCHECK CMD ["curl", "--fail", "http://localhost:9001/api/v2/version"]

#======================================================================================#
# Worker                                                                               #
#======================================================================================#
FROM libretime-api-base AS libretime-worker

# Run
USER ${UID}:${GID}
WORKDIR /app

CMD ["/usr/local/bin/libretime-worker"]
ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION

#======================================================================================#
# Legacy                                                                               #
#======================================================================================#
FROM debian:bookworm-slim AS libretime-legacy

ENV LIBRETIME_CONFIG_FILEPATH=/etc/libretime/config.yml
ENV LIBRETIME_LOG_FILEPATH=php://stderr

# Custom user
ARG USER=libretime
ARG UID=1000
ARG GID=1000

ENV PHP_INI_DIR=/etc/php/8.2/fpm

RUN set -eux \
    && adduser --disabled-password --uid=$UID --gecos '' --no-create-home ${USER} \
    && install --directory --owner=${USER} /etc/libretime /srv/libretime

RUN set -eux \
    && DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    composer \
    gettext \
    locales \
    make \
    php8.2-apcu \
    php8.2-bcmath \
    php8.2-curl \
    php8.2-fpm \
    php8.2-gd \
    php8.2-mbstring \
    php8.2-opcache \
    php8.2-pgsql \
    php8.2-sockets \
    php8.2-xml \
    php8.2-yaml \
    php-php-gettext \
    unzip \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /var/www/html "$PHP_INI_DIR/pool.d" \
    && mkdir -p /var/www/html

COPY legacy/locale/locale.gen /etc/locale.gen
RUN locale-gen

COPY docker/php-fpm.conf $PHP_INI_DIR/php-fpm.conf
COPY "legacy/install/php/libretime-legacy.ini" "$PHP_INI_DIR/conf.d/"

WORKDIR /var/www/html

COPY legacy/composer.* ./
RUN composer --no-cache install --no-progress --no-interaction --no-dev --no-autoloader

COPY legacy .
RUN set -eux \
    && make locale-build \
    && composer --no-cache dump-autoload --no-interaction --no-dev \
    && make build

# Run

USER ${UID}:${GID}
CMD ["/usr/sbin/php-fpm8.2", "--nodaemonize", "--fpm-config", "/etc/php/8.2/fpm/php-fpm.conf"]

ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION

#======================================================================================#
# Nginx
#======================================================================================#
FROM nginx AS libretime-nginx

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf

COPY --from=libretime-legacy /var/www/html /var/www/html

VOLUME /var/lib/nginx/cache

ARG LIBRETIME_VERSION
ENV LIBRETIME_VERSION=$LIBRETIME_VERSION
