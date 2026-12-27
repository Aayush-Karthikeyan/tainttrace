# The Python images of TaintTrace. Build one target at a time, from the repository root:
#   docker build --target api    -t tainttrace-api:local .
#   docker build --target worker -t tainttrace-worker:local .
# docs/phase-5b-review.md explains the stages. Base images are fixed by digest.

FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS python

# ---- Build stages. Nothing from here reaches a final image unless it is copied. ----

FROM python AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ONLY_BINARY=:all: PIP_REQUIRE_HASHES=1 \
    PIP_ROOT_USER_ACTION=ignore
WORKDIR /build
RUN python -m venv --without-pip /opt/tainttrace

# The packages and the application are kept apart. A change of the application then adds a small layer
# to an image, and not a new copy of every package.
FROM build AS application
COPY containers/requirements-build-linux.lock ./
RUN pip install --no-deps -r requirements-build-linux.lock
COPY pyproject.toml ./
COPY src ./src
RUN PIP_REQUIRE_HASHES=0 pip wheel --no-index --no-deps --no-build-isolation --wheel-dir /wheels . \
    && PIP_REQUIRE_HASHES=0 pip install --no-index --no-deps --target /application /wheels/*.whl \
    && rm -rf /application/bin

FROM build AS api-packages
COPY containers/requirements-api-linux.lock ./
RUN pip --python /opt/tainttrace/bin/python install --no-deps -r requirements-api-linux.lock

FROM build AS worker-packages
COPY containers/requirements-worker-linux.lock ./
RUN pip --python /opt/tainttrace/bin/python install --no-deps -r requirements-worker-linux.lock

# The final images take the application from here, so an unmet requirement stops the build.
FROM api-packages AS api-checked
COPY --from=application /application /application
RUN cp -r /application/. /opt/tainttrace/lib/python3.13/site-packages/ \
    && pip --python /opt/tainttrace/bin/python check

FROM worker-packages AS worker-checked
COPY --from=application /application /application
RUN cp -r /application/. /opt/tainttrace/lib/python3.13/site-packages/ \
    && pip --python /opt/tainttrace/bin/python check

# ---- Final images. The program files belong to root, and the programs run as user 10001. ----

FROM python AS runtime
RUN pip uninstall --yes --quiet --root-user-action=ignore pip \
    && rm -rf /usr/local/lib/python3.13/ensurepip \
    && groupadd --gid 10001 tainttrace \
    && useradd --uid 10001 --gid 10001 --home-dir /tmp --no-create-home --shell /usr/sbin/nologin tainttrace \
    && install --directory --owner=10001 --group=10001 --mode=0700 /srv/tainttrace/.local
# In a container TaintTrace uses the Compose addresses and refuses to ask a real model.
ENV PATH=/opt/tainttrace/bin:$PATH HOME=/tmp PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    TAINTTRACE_RUNTIME=container
WORKDIR /srv/tainttrace
USER 10001:10001
ENTRYPOINT ["python", "-m", "tainttrace"]

# Also prepares the database and serves the scripted model. It has no Semgrep, mcp or wcmatch.
FROM runtime AS api
COPY --from=api-packages /opt/tainttrace /opt/tainttrace
COPY --from=api-checked /application /opt/tainttrace/lib/python3.13/site-packages
CMD ["app", "serve"]

FROM runtime AS worker
COPY --from=worker-packages /opt/tainttrace /opt/tainttrace
COPY --from=worker-checked /application /opt/tainttrace/lib/python3.13/site-packages
CMD ["app", "worker"]

# ---- Linux tests only. Never deployed. Source and tests are mounted, not copied. ----

FROM postgres:17.12-trixie@sha256:00bac32e99d4924150fa2a55aa5ae7ef0cea493b04f9484af55219ca20152a57 AS postgres

FROM build AS test
COPY containers/requirements-test-linux.lock ./
RUN pip --python /opt/tainttrace/bin/python install --no-deps -r requirements-test-linux.lock \
    && echo /work/src > /opt/tainttrace/lib/python3.13/site-packages/tainttrace-source.pth \
    && useradd --uid 10001 --home-dir /tmp --no-create-home tainttrace
COPY --from=postgres /usr/lib/postgresql/17 /usr/lib/postgresql/17
COPY --from=postgres /usr/share/postgresql /usr/share/postgresql
COPY --from=postgres /usr/lib/x86_64-linux-gnu /usr/lib/x86_64-linux-gnu
# TaintTrace reads its own version from the package metadata. Only the metadata of the same wheel is
# installed here. The code still comes from the mounted source.
RUN --mount=type=bind,from=application,source=/application,target=/application \
    cp -r /application/tainttrace-*.dist-info /opt/tainttrace/lib/python3.13/site-packages/
ENV PATH=/opt/tainttrace/bin:$PATH HOME=/tmp PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /work
USER 10001:10001
CMD ["python", "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider"]
