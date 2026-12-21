# Deploying on a college server

The app is one Docker image. `docker-compose.yml` runs it alongside
[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/), which signs staff in with Microsoft and only lets
`@bhasvic.ac.uk` accounts through.

## Server

- Any Linux host with Docker and Docker Compose.
- Suggested: 4 vCPU and 8 GB RAM, which converts two documents at a time comfortably.
- Disk: a few GB for the Docker volume; files are deleted after 24 hours.
- The container makes no outbound network calls while converting.

## 1. Register the app in Microsoft Entra ID

1. In the Entra admin centre, go to **App registrations → New registration**.
2. Name it "BHASVIC brand converter", single tenant.
3. Redirect URI (Web): `https://<your host>/oauth2/callback`.
4. Under **Certificates & secrets**, create a client secret.
5. Note the **Directory (tenant) ID**, **Application (client) ID** and the secret.

## 2. Configure

```bash
cp .env.example .env
```

| Variable | Value |
| --- | --- |
| `TENANT_ID` | Directory (tenant) ID |
| `CLIENT_ID` | Application (client) ID |
| `CLIENT_SECRET` | The client secret |
| `COOKIE_SECRET` | Generate with the command in `.env.example` |
| `HOSTNAME` | The host staff will use, e.g. `brand.bhasvic.ac.uk` |

Optional settings on the `converter` service: `JOB_WORKERS` (default 2), `RETENTION_HOURS` (24),
`MAX_ACTIVE_PER_USER` (20), `ALLOWED_DOMAIN` (`bhasvic.ac.uk`).

## 3. Run

```bash
docker compose up -d --build
docker compose ps        # both services should be "running"
curl localhost:4180/ping # oauth2-proxy is up
```

Put your usual HTTPS reverse proxy or load balancer in front of port 4180. Only the proxy is exposed; the
converter itself is only reachable inside the Compose network.

## Checking it

- `docker compose exec converter python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8080/healthz').read())"`
  shows whether the brand and backup fonts are installed.
- To prove no outbound calls are made, run a conversion with networking switched off:
  `docker run --rm --network none -v "$PWD/samples:/samples" bhasvic/brand-converter python -m converter convert /samples --out /tmp/out`

## Updating

```bash
git pull
docker compose up -d --build
```
