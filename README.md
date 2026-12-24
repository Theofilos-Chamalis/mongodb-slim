# mongodb-slim

The leanest maintained MongoDB Community Server image on Docker Hub, built on [Chainguard Wolfi](https://github.com/wolfi-dev). It runs MongoDB's official binaries, works on both x86_64 and arm64, and behaves like the official `mongo` image, so you can drop it in without changing anything.

[![Docker pulls](https://img.shields.io/docker/pulls/theofxam/mongodb-slim)](https://hub.docker.com/r/theofxam/mongodb-slim)
[![build-and-publish](https://github.com/Theofilos-Chamalis/mongodb-slim/actions/workflows/build-and-publish.yml/badge.svg)](https://github.com/Theofilos-Chamalis/mongodb-slim/actions/workflows/build-and-publish.yml)

> Unofficial community project. It is not affiliated with or endorsed by MongoDB, Inc. or Chainguard. MongoDB is a trademark of MongoDB, Inc. All this project does is repackage MongoDB's official, unmodified binaries. See [NOTICE.md](NOTICE.md).

## Why this exists

MongoDB doesn't publish an Alpine build, because the server isn't built for musl libc. So "MongoDB on Alpine" normally means either compiling it yourself or gluing a glibc shim onto Alpine, and neither is fun to maintain.

Wolfi avoids the whole problem. It's a minimal, apk-based distro that uses glibc, so MongoDB's official glibc binaries just run. Nothing is compiled, nothing is patched, and there's no shim in the way.

## How small is it

These are compressed amd64 sizes, the number you actually download, measured on Docker Hub in December 2026:

| Image | MongoDB 9 | MongoDB 8 |
|---|---|---|
| **mongodb-slim** | **146 MB** | **116 MB** |
| chainguard/mongodb (`latest`) | 181 MB | |
| bitnami/mongodb (`latest`) | 353 MB | |
| official `mongo` | 397 MB | 306 MB |
| mongodb/mongodb-community-server (`latest`) | 414 MB | |

That makes it the smallest maintained MongoDB image we could find, and less than half the size of the official `mongo` image. It gets there by building on Wolfi, keeping only the libraries `mongod` actually links against, and shipping just `mongod` and `mongosh` (no `mongos` sharding router, which a single-container setup never uses). The layers are compressed with zstd, which needs Docker 23.0, containerd 1.5 or newer to pull. MongoDB 9 is larger in every image because the server itself grew.

To be straight about it: this is not the tiniest MongoDB image that has ever existed. There are ancient 3.x and stripped-down community builds that are smaller. But among current, maintained, multi-arch images, nothing we compared beats it, and it does that without giving up `mongosh` or official-image compatibility.

## Quick start

```bash
docker run -d --name mongo -p 27017:27017 \
  -e MONGO_INITDB_ROOT_USERNAME=root \
  -e MONGO_INITDB_ROOT_PASSWORD=change-me \
  -v mongo-data:/data/db \
  ghcr.io/theofilos-chamalis/mongodb-slim:9

docker exec -it mongo mongosh -u root -p change-me
```

With Compose:

```yaml
services:
  mongo:
    image: ghcr.io/theofilos-chamalis/mongodb-slim:9
    restart: unless-stopped
    ports: ["27017:27017"]
    environment:
      MONGO_INITDB_ROOT_USERNAME: root
      MONGO_INITDB_ROOT_PASSWORD_FILE: /run/secrets/mongo_root_pw
    secrets: [mongo_root_pw]
    volumes: ["mongo-data:/data/db"]
volumes: { mongo-data: {} }
secrets:
  mongo_root_pw: { file: ./mongo_root_pw.txt }
```

## Images and tags

<!-- current-versions:start -->
**Currently published:** MongoDB `9.0.9` and `8.0.40`, with `mongosh 2.14.4`. Last refreshed 2026-12-15.
<!-- current-versions:end -->

Every image is published to both GHCR and Docker Hub:

- `ghcr.io/theofilos-chamalis/mongodb-slim:<tag>`
- `docker.io/theofxam/mongodb-slim:<tag>`

| Tag | Example | Points to |
|---|---|---|
| `latest` | | the newest tracked release |
| major | `9` | the newest release in that major |
| minor | `9.0` | the newest patch in that minor |
| exact version | `9.0.9` | one version that never moves |

Pin at least the major (`:9` or `:8`) in anything you care about. MongoDB can't start on data files from a much older major, so `latest` can break an existing volume when a new major arrives.

The two newest MongoDB LTS majors are built. Older lines stop getting new builds, but their images stay available.

## Configuration

These match the official image, so existing setups keep working:

| Variable | What it does |
|---|---|
| `MONGO_INITDB_ROOT_USERNAME` / `_PASSWORD` | creates a root user on first start, which also turns on `--auth` |
| `MONGO_INITDB_ROOT_USERNAME_FILE` / `_PASSWORD_FILE` | reads those from a file, for Docker or Kubernetes secrets |
| `MONGO_INITDB_DATABASE` | the database that init scripts run against |

The first time the container starts with an empty `/data/db`, anything in `/docker-entrypoint-initdb.d` runs once. `.js` files run through `mongosh` and `.sh` files are sourced. Mount them read-only and make sure they're world-readable, since the server runs as uid 999. There's a working example in [`examples/`](examples/).

Anything you put after the image name is passed straight to `mongod` (and the entrypoint still adds `--bind_ip_all` for you, so this stays reachable):

```bash
docker run ghcr.io/theofilos-chamalis/mongodb-slim:9 mongod --replSet rs0
```

## Migrating from the official image

This is meant to be a straight swap. Point your `image:` at `mongodb-slim`, leave everything else alone, and it should just work. The parts people depend on behave the same:

- **Same environment variables:** `MONGO_INITDB_ROOT_USERNAME`, `MONGO_INITDB_ROOT_PASSWORD`, `MONGO_INITDB_DATABASE`, plus the `_FILE` forms of the two credentials for Docker or Kubernetes secrets.
- **Same init directory:** `/docker-entrypoint-initdb.d`, with `.js` files run through `mongosh` and `.sh` files sourced, on the first start only.
- **Same auth behavior:** creating a root user from those variables turns on `--auth`, exactly like upstream.
- **Same networking:** `--bind_ip_all` is added for you unless you set your own bind option, so `docker run -p 27017:27017` works even when you override the command (for example `mongod --replSet rs0`).
- **Same first start with a replica set:** `--replSet` and `--keyFile` work together with a root user. Run `rs.initiate()` yourself once the container is healthy.
- **Same command handling:** arguments after the image name go straight to `mongod`, and non-mongod commands like `mongosh` or `bash` run as-is.
- **Same layout:** data lives in `/data/db`, it listens on 27017, and it runs as a non-root user.

Each of these is checked on every build, on both amd64 and arm64, by [`test/smoke-test.sh`](test/smoke-test.sh), so they don't quietly regress.

Three differences worth knowing about:

- There is no `mongos` (the sharding-cluster router). A single-container deployment never runs it. If you specifically need a `mongos` node, run it from the official image.
- Bind address and dbPath are read from command-line flags, not from a YAML file passed with `--config`. If you use a config file that sets `net.bindIp` or `storage.dbPath`, pass those as flags too. `numactl` is also not used.
- There is a built-in healthcheck. It pings the server on the `--port` you set, and only passes once first-run initialization is done.

## Security

- It uses glibc directly, with no shims. The binaries are MongoDB's official ones, unmodified, and we pick an Ubuntu build that lines up with Wolfi's OpenSSL 3.
- `mongod` runs as a normal user (`mongodb`, uid 999). The entrypoint drops root with `su-exec`.
- The image only carries what `mongod` actually links against (`libcurl`, `libssl3`, `libcrypto3`, `libgcc`), plus `mongosh`, `bash`, and `tini`. Nothing else.
- Every binary is checked against a published SHA-256 during the build, so a bad download fails the build instead of shipping.
- Images are published with an SBOM and build provenance.
- `tini` is PID 1, so signals and zombie processes are handled properly.

### One harmless warning you'll see

On startup you may see `mongod: /usr/lib/libcurl.so.4: no version information available`. It's cosmetic. Wolfi's libcurl doesn't carry Ubuntu's symbol-version tags, but all the symbols resolve and everything works. Only the version label is missing.

## How it stays current

- A daily job checks MongoDB's release feed and builds any new version that isn't published yet, so a new release usually shows up within a day without anyone doing anything.
- A weekly job rebuilds everything on the latest Wolfi base, so security fixes in the base flow through even when MongoDB itself hasn't changed.
- Every few weeks a small job refreshes the "currently published" line above, which also keeps GitHub's scheduled jobs from going idle.
- The Docker Hub description is kept in sync with this README.
- After every publish, each tag is checked by fetching all of its per-platform images. The daily job repeats that check for the current versions on GHCR and rebuilds any that can't be pulled.
- Version selection lives in [`scripts/resolve-versions.py`](scripts/resolve-versions.py); the build itself is in [`build-and-publish.yml`](.github/workflows/build-and-publish.yml).

### Version policy

It tracks the two newest MongoDB LTS major lines. When a new major ships, it is adopted automatically about three weeks after its GA date, and the oldest line drops out of the builds at the same time. That is how 9.0 replaced 7.0. Images already published for a dropped line are left in place rather than deleted, so anything still pulling them keeps working. You can change how many lines are kept or the adoption delay with `KEEP_MAJORS` and `NEW_MAJOR_MIN_AGE_DAYS`, or pin an exact set with `TRACKED_MAJORS`.

## How it's tested

Nothing gets published until it passes. Every version is built for both amd64 (on `ubuntu-latest`) and arm64 (on `ubuntu-24.04-arm`), natively, and run through [`test/smoke-test.sh`](test/smoke-test.sh). It exercises a real container end to end: it starts and goes healthy, reports the right version, runs as a non-root user, has clean library linkage, uses OpenSSL 3 and WiredTiger, and keeps its data across a restart. It also covers the official-image behaviors that make migration safe: enforced auth, authenticated reads and writes, both `.js` and `.sh` init scripts, `_FILE` secrets, automatic `--bind_ip_all`, non-mongod command passthrough, and a first start with a replica set, a keyFile and a custom port.

You can run the same test yourself:

```bash
docker build -t mongodb-slim:test .
./test/smoke-test.sh mongodb-slim:test 9.0.9
```

## Building it yourself

```bash
# current default (amd64)
docker buildx build --load -t mongodb-slim:test .

# a specific version (checksums come from scripts/resolve-versions.py)
docker buildx build --load -t mongodb-slim:8 \
  --build-arg MONGO_VERSION=8.0.40 \
  --build-arg MONGO_TARGET=ubuntu2404 \
  --build-arg MONGO_SHA256_AMD64=... \
  --build-arg MONGO_SHA256_ARM64=... .
```

## Licensing

MongoDB Community Server is under the SSPL, and `mongosh` is under Apache-2.0. The packaging in this repo (Dockerfile, scripts, workflows) is MIT, see [LICENSE](LICENSE). The details on redistribution and attribution are in [NOTICE.md](NOTICE.md).
