# Building TinyOlly images

| Goal | Command |
|---|---|
| Build core images and load them into the kind cluster | `local/build-core-kind.sh` |
| Log in to Docker Hub (once) | `dockerhub/01-login.sh` |
| Build locally, native arch, nothing pushed | `dockerhub/02-build.sh <target> [version]` |
| Build for linux/amd64 + linux/arm64 and push | `dockerhub/03-push.sh <target> [version]` |

Targets:

| Target | Images (`tinyolly/…`) |
|---|---|
| `core` | `python-base`, `otlp-receiver`, `ui`, `mcp`, `opamp-server`, `otel-supervisor` |
| `ui` | `ui` (quick iteration; a push needs `python-base:<version>` on Docker Hub already) |
| `sre` | `sre`, the AI SRE agent (`k8s/02-deploy-sre.sh`) |
| `agents` | `agents-shopbot`, `agents-website-fetcher`, for the agentgateway add-on (needs the `agentgateway-demo` repo next to this one, or `AGW_DEMO_DIR`) |
| `all` | `core` + `sre` (what a release publishes) |

How the builds behave:
- A version other than `latest` is tagged as both `<version>` and `latest`.
- `ui` and `otlp-receiver` are built `FROM tinyolly/python-base:<version>` (`BASE_IMAGE` build arg).
- Builds are cached; set `NO_CACHE=1` for a clean build.
- Local runs use the Colima daemon (`colima-tinyolly` context). Pushes create a `tinyolly-multiarch` buildx builder (docker-container driver) on it.

| Variable | Default | Meaning |
|---|---|---|
| `DOCKER_HUB_ORG` | `tinyolly` | Docker Hub organization |
| `PLATFORMS` | `linux/amd64,linux/arm64` | platforms for `03-push.sh` |
| `NO_CACHE` | unset | `1` builds without cache |

**Releases:** `../release.sh vX.Y.Z` tags and publishes a GitHub release. That triggers `.github/workflows/release.yml`, which runs `03-push.sh all <tag>`.
