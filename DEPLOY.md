# Deploying to Google Cloud Run

This is the single-Cloud-Run deployment: one container serves both the
React frontend and the FastAPI backend at `panel.mandyalevra.com`.

## Prerequisites

You'll do these once:

1. **Install gcloud CLI** if you don't have it:
   ```sh
   brew install --cask google-cloud-sdk
   ```
2. **Log in:**
   ```sh
   gcloud auth login
   ```
3. **Pick the project.** In Cloud Console you saw `project-cce9c98d-538f-4bbc-b59`.
   Set it as default:
   ```sh
   gcloud config set project project-cce9c98d-538f-4bbc-b59
   ```
4. **Enable the APIs we'll use** (one-time, free):
   ```sh
   gcloud services enable \
       run.googleapis.com \
       cloudbuild.googleapis.com \
       artifactregistry.googleapis.com \
       secretmanager.googleapis.com
   ```

## Step 1 — Store your API keys in Secret Manager

You'll do this once. The keys live encrypted in GCP, the container reads
them at runtime.

```sh
# Anthropic key (for demo-mode visitors who don't BYOK)
echo -n "sk-ant-api03-...your-anthropic-key..." \
  | gcloud secrets create anthropic-api-key --data-file=-

# Perplexity key (for demo-mode search)
echo -n "pplx-...your-perplexity-key..." \
  | gcloud secrets create perplexity-api-key --data-file=-
```

To rotate later: `gcloud secrets versions add anthropic-api-key --data-file=-`

To grant Cloud Run access to read them:
```sh
PROJECT_NUMBER=$(gcloud projects describe $(gcloud config get-value project) --format='value(projectNumber)')
gcloud secrets add-iam-policy-binding anthropic-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
gcloud secrets add-iam-policy-binding perplexity-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
```

## Step 2 — First deploy

From the repo root (`~/Desktop/projects/expert_panel`):

```sh
gcloud run deploy expert-panel \
  --source . \
  --region us-central1 \
  --platform managed \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 1 \
  --timeout 600 \
  --min-instances 0 \
  --max-instances 1 \
  --concurrency 4 \
  --set-secrets ANTHROPIC_API_KEY=anthropic-api-key:latest,PERPLEXITY_API_KEY=perplexity-api-key:latest \
  --set-env-vars DEMO_RUNS_PER_IP_PER_DAY=3,DEMO_RUNS_PER_DAY_TOTAL=10
```

What each flag does:

| Flag | Why |
|---|---|
| `--source .` | Cloud Build builds the Dockerfile in this directory |
| `--region us-central1` | Pick the region closest to your users; `us-central1` is fine for North America |
| `--allow-unauthenticated` | Public — no Google login required |
| `--memory 2Gi` | sentence-transformers + torch + chromadb in-memory |
| `--cpu 1` | One vCPU is plenty |
| `--timeout 600` | 10 min — long enough for SSE streams to complete |
| `--min-instances 0` | Scales to zero when idle. Costs $0 when nobody's using it. |
| `--max-instances 1` | Single instance so the in-memory rate limiter is consistent |
| `--concurrency 4` | Up to 4 concurrent requests on one instance |
| `--set-secrets` | Mount Secret Manager values as env vars |
| `--set-env-vars` | Demo cap configuration |

First deploy takes ~5-10 minutes (Cloud Build builds the multi-stage
image, pre-downloads spaCy + sentence-transformers models). Subsequent
deploys are faster (~2-4 min).

When it finishes you'll see something like:
```
Service URL: https://expert-panel-xxxxxxxxxx-uc.a.run.app
```

Open that URL in your browser. You should see the app running.

## Step 3 — Custom domain `panel.mandyalevra.com`

```sh
gcloud beta run domain-mappings create \
  --service expert-panel \
  --domain panel.mandyalevra.com \
  --region us-central1
```

The output will list **DNS records you need to add**. It looks like:

```
NAME              RECORD TYPE   CONTENTS
panel             CNAME         ghs.googlehosted.com.
```

Take that record and add it in **Squarespace → Settings → Domains →
mandyalevra.com → DNS Settings**:

| Host | Type | Data |
|---|---|---|
| `panel` | `CNAME` | `ghs.googlehosted.com.` (exact value from the gcloud output) |

(The trailing dot is part of the value — include it.)

Save in Squarespace. DNS propagation typically takes 5–30 minutes.
Cloud Run automatically provisions an HTTPS certificate once DNS resolves.

To check progress:
```sh
gcloud beta run domain-mappings describe \
  --domain panel.mandyalevra.com \
  --region us-central1
```

When `CertificateProvisioned` shows `True`, https://panel.mandyalevra.com works.

## Step 4 — Add a card on your tools page

In Squarespace's editor, on your tools page:
1. Add a section / card linking to `https://panel.mandyalevra.com`
2. (Optional) embed via Code Block with an iframe — but I'd link out instead;
   iframes inside Squarespace look cramped.

## Subsequent deploys (after code changes)

Same command:

```sh
gcloud run deploy expert-panel --source . --region us-central1
```

Flags from the first deploy are remembered; you only need them again if
you want to change something.

## Tuning knobs

If you want to change demo limits without redeploying code:

```sh
gcloud run services update expert-panel \
  --region us-central1 \
  --update-env-vars DEMO_RUNS_PER_DAY_TOTAL=20
```

Kill switch (refuse all demo, BYOK only):
```sh
gcloud run services update expert-panel \
  --region us-central1 \
  --update-env-vars DEMO_DISABLED=1
```

## Cost monitoring

Cloud Console → **Billing → Reports**. Filter by `Cloud Run`. Should be ~$0/month.

Anthropic spend is on your existing Anthropic account, NOT GCP. Track at
[console.anthropic.com → Usage](https://console.anthropic.com/settings/usage).

## Roll back

If a deploy breaks:
```sh
gcloud run revisions list --service expert-panel --region us-central1
gcloud run services update-traffic expert-panel \
  --region us-central1 \
  --to-revisions=<PREVIOUS_REVISION_NAME>=100
```

## Tearing it all down (if you ever want to)

```sh
gcloud run services delete expert-panel --region us-central1
gcloud beta run domain-mappings delete --domain panel.mandyalevra.com --region us-central1
gcloud secrets delete anthropic-api-key
gcloud secrets delete perplexity-api-key
```

Then remove the CNAME in Squarespace.
