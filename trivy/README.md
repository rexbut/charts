# Trivy

Trivy server and daily scan of the cluster images to [Dependency-Track](https://dependencytrack.org).

- **`trivy-scan` CronJob** (04:00): lists the images of all pods and CronJobs, builds the SBOM of each
  one (from the digest that really runs) and uploads it to Dependency-Track, one project per image
  (`name` = repository, `version` = tag). Projects whose image left the cluster are deactivated.
  Tags: `everhome-cluster`, and `ns:<namespace>` for each namespace using the image.
- **`trivy` server**: vulnerability database queried by Dependency-Track, OS packages included.

Dependency-Track itself is installed with its
[official chart](https://github.com/DependencyTrack/helm-charts/tree/main/charts/dependency-track).

## Installation

1. In Dependency-Track (Administration > Access Management > Teams), create a team with the permissions
   `BOM_UPLOAD`, `PROJECT_CREATION_UPLOAD`, `VIEW_PORTFOLIO`, `PORTFOLIO_MANAGEMENT_UPDATE` and an API key.
2. Create the Secret, then install the chart with `existingSecret: trivy`:

   ```bash
   kubectl create namespace trivy
   kubectl create secret generic trivy -n trivy \
     --from-literal=api-key=odt_... --from-literal=trivy-token=$(openssl rand -hex 32)
   ```

3. In Dependency-Track, enable the Trivy analyzer: URL `http://trivy.trivy.svc.cluster.local:4954`,
   token = a managed secret holding `trivy-token`, **Scan OS** checked (it is off by default).

Run a scan now:

```bash
kubectl create job -n trivy --from=cronjob/trivy-scan scan-manual
kubectl logs -n trivy -f job/scan-manual
```

The Job fails when at least one image could not be scanned; the others are still uploaded. Use
`scan.excludeImages` for images that cannot be pulled, `scan.registrySecret` for private registries.
