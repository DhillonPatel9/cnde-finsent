# Databricks Setup (Step 11)

## Findings

- **Workspace:** Databricks Free Edition, serverless only, AWS-hosted (metastore `metastore_aws_us_east_2`).
- **Internet / Hugging Face:** works. `ProsusAI/finbert` downloads and runs on serverless (sample headlines: positive 0.93, negative 0.95). Step 14 can score in Databricks.
- **Direct GCS access:** not available. An AWS-hosted Unity Catalog cannot use GCP service-account credentials for external locations.
- **Chosen approach: landing sync.** Landing files are copied from GCS into the Unity Catalog volume `/Volumes/cnde/finsent/landing`, keeping the same folder layout. Bronze reads the volume. Spark counts on the volume match the Step 10 profile (FNSPID 93,423; Finnhub 140,268; NVDA prices 2,017).

## Objects

| Object | Name |
|---|---|
| Catalog / schema | `cnde.finsent` |
| Landing volume | `/Volumes/cnde/finsent/landing` |
| Checkpoint volume | `/Volumes/cnde/finsent/checkpoints` (Auto Loader state) |
| Git folder | `Users/<you>/cnde-finsent` linked to the GitHub repo |

## Reproduce

1. Mirror the bucket locally: `gcloud storage cp -r gs://cnde-finsent-rs/landing ./data/`
2. Install the Databricks CLI (`winget install Databricks.DatabricksCLI` or `brew install databricks`).
3. Log in: `databricks auth login --host <workspace-url>`, profile name `DEFAULT`.
   On Windows, if login fails with "store token: The parameter is incorrect", set `DATABRICKS_AUTH_STORAGE=plaintext` first.
4. Create schema `cnde.finsent` and managed volume `landing` (Catalog Explorer → Create).
5. Upload: `databricks fs cp -r ./data/landing dbfs:/Volumes/cnde/finsent/landing --overwrite`
6. Link GitHub (Settings → Linked accounts → personal access token with `repo` + `workflow`) and create a Git folder for the repo.

## Open item

Daily Cloud Run runs write new files to GCS only. Until an automated sync exists, refresh the volume before running Bronze:
`gcloud storage rsync -r gs://cnde-finsent-rs/landing ./data/landing` then repeat step 5 (Auto Loader ignores files already loaded).
