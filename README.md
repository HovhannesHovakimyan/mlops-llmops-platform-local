# mlops-llmops-platform-local

End-to-end MLOps → LLMOps platform running locally on k3d + Podman: DVC/SeaweedFS data
versioning, MLflow registry with champion/candidate gating, GitOps via ArgoCD, and
drift-triggered retraining. Later extended with vLLM serving and LLM eval pipelines.

> **Status:** 🚧 Work in progress. See [Roadmap](#roadmap).

## Goals

- Build a production-style ML lifecycle loop entirely on a laptop: data → train →
  gate → deploy → monitor → retrain.
- Keep the application layer (`ml/`, `serving/`, `monitoring/`) cloud-agnostic so it
  ports unchanged to the AWS version of this project (`mlops-llmops-platform-aws`).
- Extend the same platform to LLMOps: model serving, prompt/config versioning, and
  automated evaluation gates.

## Architecture

_Diagram coming with M1–M5._

| Concern             | Tool                                  |
|---------------------|---------------------------------------|
| Cluster             | k3d (k3s in Podman)                   |
| GitOps              | ArgoCD                                |
| Object storage      | SeaweedFS (S3-compatible)             |
| Database            | PostgreSQL via CloudNativePG          |
| Data versioning     | DVC                                   |
| Data validation     | Pydantic, Great Expectations          |
| Experiment tracking | MLflow (PostgreSQL + SeaweedFS)       |
| CI/CD               | GitHub Actions (hosted + self-hosted) |
| Serving             | FastAPI, Argo Rollouts                |
| Monitoring          | Prometheus, Grafana, Evidently        |
| Orchestration       | Prefect                               |

## Repository layout

```
infra/        Environment-specific infrastructure (k3d config, Helm values)
gitops/       Manifests watched by ArgoCD (platform + apps)
ml/           Pipelines (dvc.yaml), training, validation, gating code
serving/      Model-serving API and container image
monitoring/   Drift jobs, alert rules, dashboards
.github/      CI workflows
```

## Prerequisites

- macOS (Apple Silicon / arm64), Podman Desktop or Podman CLI
- Podman machine: **rootful**, ≥ 6 CPU / 10 GiB RAM / 100 GB disk

| Tool    | Tested version |
|---------|----------------|
| podman  | 6.1.4          |
| k3d     | v5.9.0         |
| k3s     | v1.36.6-k3s1 (pinned in `infra/k3d/cluster.yaml`) |
| kubectl | v1.37.2        |
| helm    | v4.3.1         |
| argocd  | v3.6.0         |
| argo-cd chart | 10.20.0  |
| uv      | 0.13.7         |
| dvc     | 3.67.1         |
| gh      | 2.103.3        |
| aws (awscli) | 2.42.5    |

### Shell environment

k3d expects a Docker API socket. Point it at Podman (add to `~/.zshrc`):

```bash
# Podman API socket on macOS (used by the k3d CLI)
export DOCKER_HOST="unix://$(podman machine inspect --format '{{.ConnectionInfo.PodmanSocket.Path}}' 2>/dev/null)"
# Socket path *inside* the rootful Podman VM (mounted by k3d into its helper containers)
export DOCKER_SOCK=/run/podman/podman.sock
```

## Quickstart

```bash
# 1. Size and start the Podman VM (first time only: init)
podman machine init --cpus 6 --memory 10240 --disk-size 100 --rootful
podman machine start

# 2. Create the local image registry (one-time; survives cluster rebuilds)
k3d registry create registry.localhost --port 0.0.0.0:5001 --default-network podman

# 3. Create the cluster
k3d cluster create --config infra/k3d/cluster.yaml

# 4. Verify
kubectl get nodes                                   # 3 nodes Ready
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8080/   # 404 from Traefik = ingress OK

# 5. Install ArgoCD (the only manual Helm install; everything else is GitOps)
helm repo add argo https://argoproj.github.io/argo-helm && helm repo update
helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace \
  --version 10.20.0 -f infra/helm-values/argocd.yaml --wait

# 6. Log in (UI: http://argocd.localhost:8080, user admin / password admin — local only)
argocd login argocd.localhost:8080 --plaintext --grpc-web --skip-test-tls --username admin

# 7. Bootstrap GitOps (repo connection + root app; everything else comes from Git)
kubectl apply -f gitops/bootstrap/repo-secret.yaml
kubectl apply -f gitops/bootstrap/root.yaml
argocd app list      # root, seaweedfs, cnpg-operator, mlflow-db, mlflow: Synced / Healthy
```

Service URLs:

| Service | URL | Client setup |
|---------|-----|--------------|
| ArgoCD UI | http://argocd.localhost:8080 | `argocd login argocd.localhost:8080 --plaintext --grpc-web --skip-test-tls` |
| MLflow UI / API | http://mlflow.localhost:8080 | `export MLFLOW_TRACKING_URI=http://mlflow.localhost:8080` (no S3 keys needed) |
| S3 (SeaweedFS) | http://s3.localhost:8080 | `export AWS_ENDPOINT_URL=http://s3.localhost:8080` + S3 keys below |

> **Note:** Credentials below are committed in plain sight purely for convenience,
> since this is a public, localhost-only learning project. Never do this in a real
> environment.
>
> | Service | Credentials | Defined in |
> |---------|-------------|------------|
> | ArgoCD admin | `admin` / `admin` (bcrypt hash) | `infra/helm-values/argocd.yaml` |
> | S3 admin (SeaweedFS) | `seaweedadmin` / `seaweedadmin-local-secret` | `gitops/values/seaweedfs.yaml`, `gitops/values/mlflow.yaml` |
> | S3 read-only (SeaweedFS) | `seaweedread` / `seaweedread-local-secret` | `gitops/values/seaweedfs.yaml` |

Registry addressing:

| From                 | Address                                |
|----------------------|----------------------------------------|
| Mac (`podman push`)  | `localhost:5001/<image>` (add `--tls-verify=false`) |
| Pods in the cluster  | `k3d-registry.localhost:5001/<image>`  |

Stop / start (keeps all data; apps recover by themselves in ~1–2 min):

```bash
k3d cluster stop mlops-llmops-platform-local
k3d cluster start mlops-llmops-platform-local
podman start k3d-registry.localhost                 # only if the registry is stopped
argocd app list                                     # all Synced / Healthy
```

Tear down / rebuild (deletes all data; then repeat Quickstart steps 5–7):

```bash
k3d cluster delete mlops-llmops-platform-local      # registry and its images are kept
k3d cluster create --config infra/k3d/cluster.yaml
```

## Data pipeline (M1)

Run from `ml/`. DVC stores data in `s3://dvc` on SeaweedFS.

```bash
cd ml
uv sync                                             # Python 3.12 env from uv.lock

# One-time per clone: local S3 endpoint (untracked .dvc/config.local)
uv run dvc remote modify --local storage endpointurl http://s3.localhost:8080

# S3 credentials for DVC (local-only keys, see credentials note above)
export AWS_ACCESS_KEY_ID=seaweedadmin AWS_SECRET_ACCESS_KEY=seaweedadmin-local-secret AWS_DEFAULT_REGION=us-east-1

uv run dvc pull            # fetch data matching dvc.lock (or skip and rebuild with repro)
uv run dvc repro           # ingest → validate (gate) → prepare; unchanged stages are skipped
uv run dvc metrics show    # validation report
uv run dvc push            # upload new data versions after a repro
uv run pytest              # data contract unit tests (also run in CI)
```

_More steps added as each milestone lands._

## Roadmap

- [x] Step 0 – Workstation, k3d cluster, local registry
- [x] Step 1 – GitOps bootstrap via ArgoCD
  - [x] 1a – ArgoCD installed via Helm, ingress, admin login
  - [x] 1b – Declarative repo connection + app-of-apps root
  - [x] 1c – Smoke-test app (sync, self-heal, prune)
- [x] Step 2 – Platform services via ArgoCD
  - [x] 2a – Object storage (SeaweedFS)
  - [x] 2b – PostgreSQL (CloudNativePG)
  - [x] 2c – MLflow tracking server
- [x] M1 – Data versioning + validation gate
- [ ] M2 – Training + MLflow registry (`@candidate`)
- [ ] M3 – CI quality gate (`@champion` promotion)
- [ ] M4 – Serving via GitOps + canary rollout
- [ ] M5 – Drift detection → automated retraining
- [ ] L3 – LLM serving + evaluation harness

## License

MIT
