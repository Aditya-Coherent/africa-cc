# CoherentConnect — Production Deployment Runbook

- **Source repo (CI/CD lives here)**: [github.com/Aditya-Coherent/sales-agent-draft-](https://github.com/Aditya-Coherent/sales-agent-draft-)
- **Live branch**: `6.33-pm` — every push / merge to this branch triggers an auto-deploy. All other branches are dev and do NOT deploy.
- **Target**: single EC2 (t3.medium) running three Docker containers behind Caddy, talking to an existing AWS RDS Postgres.
- **Domain DNS**: managed in **Hostinger** (A record will point to the Elastic IP).

```
internet → Caddy (80/443, auto-TLS)
              ├── / → Next.js frontend (3000)
              └── /backend-health → FastAPI backend (8000)
Caddy + frontend + backend all share one Docker network on the EC2.
Backend → existing RDS over the VPC.
```

## One-time setup

### 1. Provision AWS (from your laptop, with AWS CLI configured)

```bash
# Discover your existing RDS's VPC / subnet / security group
aws rds describe-db-instances \
  --query 'DBInstances[].[DBInstanceIdentifier,VpcSecurityGroups[0].VpcSecurityGroupId,DBSubnetGroup.VpcId,Endpoint.Address]' \
  --output table

# Pick the VPC id from above. Find a public subnet in that VPC:
aws ec2 describe-subnets \
  --filters Name=vpc-id,Values=<VPC_ID> Name=map-public-ip-on-launch,Values=true \
  --query 'Subnets[].[SubnetId,AvailabilityZone,CidrBlock]' --output table

# Create the web security group
aws ec2 create-security-group --group-name cc-web-sg \
  --description "CoherentConnect web tier" --vpc-id <VPC_ID>

# Allow inbound 80/443 from the world, 22 from anywhere
# Port 22 is intentionally open to the world because:
#   (a) GitHub Actions runners have dynamic IPs (can't /32-scope them without
#       syncing the ~2000 published CIDRs nightly)
#   (b) bootstrap.sh installs fail2ban and the AMI only accepts key auth
aws ec2 authorize-security-group-ingress --group-id <CC_WEB_SG_ID> \
  --ip-permissions '[
    {"IpProtocol":"tcp","FromPort":80,"ToPort":80,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]},
    {"IpProtocol":"tcp","FromPort":443,"ToPort":443,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]},
    {"IpProtocol":"udp","FromPort":443,"ToPort":443,"IpRanges":[{"CidrIp":"0.0.0.0/0"}]},
    {"IpProtocol":"tcp","FromPort":22,"ToPort":22,"IpRanges":[{"CidrIp":"0.0.0.0/0","Description":"SSH (fail2ban + key-only)"}]}
  ]'

# Allow the web SG to reach RDS on 5432 (update the RDS's SG, not create a new one)
aws ec2 authorize-security-group-ingress --group-id <RDS_SG_ID> \
  --protocol tcp --port 5432 --source-group <CC_WEB_SG_ID>

# Create a keypair
aws ec2 create-key-pair --key-name cc-deploy \
  --query 'KeyMaterial' --output text > ~/.ssh/cc-deploy.pem
chmod 400 ~/.ssh/cc-deploy.pem

# Launch EC2 t3.medium with Ubuntu 24.04 (replace AMI — grab latest from AWS console/docs)
aws ec2 run-instances \
  --image-id <UBUNTU_24_04_AMI_FOR_REGION> \
  --instance-type t3.medium \
  --key-name cc-deploy \
  --security-group-ids <CC_WEB_SG_ID> \
  --subnet-id <PUBLIC_SUBNET_ID> \
  --associate-public-ip-address \
  --block-device-mappings 'DeviceName=/dev/sda1,Ebs={VolumeSize=20,VolumeType=gp3}' \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=cc-web}]'

# Allocate & associate Elastic IP
aws ec2 allocate-address --domain vpc
aws ec2 associate-address --instance-id <INSTANCE_ID> --allocation-id <EIPALLOC_ID>
```

### 2. Bootstrap the instance

```bash
# Copy bootstrap script over
scp -i ~/.ssh/cc-deploy.pem deploy/bootstrap.sh ubuntu@<ELASTIC_IP>:/tmp/

# Run it (sets up Docker, systemd, clones the 6.33-pm branch)
ssh -i ~/.ssh/cc-deploy.pem ubuntu@<ELASTIC_IP> \
  "sudo REPO_URL='https://github.com/Aditya-Coherent/sales-agent-draft-.git' \
   REPO_BRANCH='6.33-pm' bash /tmp/bootstrap.sh"
```

For a **private repo**, set up a GitHub deploy key first:

```bash
# On EC2:
ssh -i ~/.ssh/cc-deploy.pem ubuntu@<EIP>
ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ''
cat ~/.ssh/github_deploy.pub
# Copy this pubkey, add as a DEPLOY KEY in GitHub repo settings (read-only OK)
cat >>~/.ssh/config <<'EOF'
Host github.com
  IdentityFile ~/.ssh/github_deploy
  IdentitiesOnly yes
EOF
chmod 600 ~/.ssh/config
# Then rerun bootstrap with REPO_URL=git@github.com:org/repo.git
```

### 3. Populate `.env`

```bash
ssh -i ~/.ssh/cc-deploy.pem ubuntu@<EIP>
cd /opt/coherentconnect/deploy
cp .env.example .env
nano .env    # fill in real values

# Set DOMAIN to the sslip.io form of your EIP (replace dots with dashes):
# If EIP = 13.234.56.78  →  DOMAIN=app.13-234-56-78.sslip.io
#                           FRONTEND_URL=https://app.13-234-56-78.sslip.io

chmod 600 .env
```

### 4. Start the stack

```bash
sudo systemctl start coherentconnect
docker compose logs -f       # watch until Caddy finishes TLS handshake
```

Open `https://app.<dashed-eip>.sslip.io` — you should land on the login page with a valid green padlock.

### 5. Post-deploy wiring
- **Auth0**: add `https://<DOMAIN>/api/auth/callback` to allowed callbacks; add `https://<DOMAIN>` to allowed origins / logout URLs.
- **Nylas**: update OAuth redirect URI to `https://<DOMAIN>/api/email/callback`.
- **Smoke test**: log in, create an ICP, run the pipeline, confirm SSE progress updates stream, confirm emails generate.

## CI/CD (GitHub Actions)

File: [.github/workflows/deploy.yml](../.github/workflows/deploy.yml)
Repo: [github.com/Aditya-Coherent/sales-agent-draft-](https://github.com/Aditya-Coherent/sales-agent-draft-)

### Git flow (simple — single live branch)

```
any branch ──push/merge──► 6.33-pm  ──auto──► EC2 redeploys
```

- **`6.33-pm`** is the live branch. Every push / merge to it triggers a deploy.
- Your colleagues pull latest from `6.33-pm`, make changes, push back to `6.33-pm` (directly or via PR). Deploy runs automatically.
- **No separate production branch for now** — simpler for a small team moving fast. Can add one later when you want a review gate.

### Setup (one-time, on the `Aditya-Coherent/sales-agent-draft-` repo)

Add these **repository secrets** (Settings → Secrets and variables → Actions → New repository secret):

| Secret | Value |
|---|---|
| `EC2_HOST` | Elastic IP (e.g., `13.234.56.78`) |
| `EC2_USER` | `ubuntu` |
| `EC2_SSH_KEY` | The full contents of `~/.ssh/cc-deploy.pem` (begin-to-end, including `-----BEGIN…-----` and `-----END…-----`) |

That's it. Any push to `6.33-pm` → EC2 redeploys in ~6–8 min (Playwright image pull dominates first build; subsequent builds are ~2 min).

### Safe to do

- **Ship a change**: commit to `6.33-pm` (or merge a PR into it). GHA runs automatically.
- **Manual deploy**: Actions tab → "Deploy to EC2" → "Run workflow" → pick `6.33-pm`.
- **Rollback**: on EC2, `cd /opt/coherentconnect && git reset --hard <last-good-sha> && cd deploy && docker compose up -d --build`. Or revert the offending commit on `6.33-pm` — GHA redeploys automatically.

### Colleague workflow (answering "do we pull from prod, edit, push?")

Yes, exactly. The flow for any teammate:
```bash
git fetch aditya
git checkout 6.33-pm
git pull aditya 6.33-pm         # always pull first
# ... edit files ...
git add -p
git commit -m "fix: something"
git push aditya 6.33-pm          # triggers the GHA deploy
```

Or safer (recommended if more than ~2 people are pushing):
```bash
git checkout -b fix/whatever aditya/6.33-pm
# ... edit, commit ...
git push aditya fix/whatever
# Open PR to 6.33-pm on GitHub → merge → auto-deploy
```

### When to upgrade

- If you start deploying many times per day: move image builds to GitHub Actions + push to **ECR**, have EC2 only `docker compose pull && up`. Cuts deploys to ~90 seconds. Adds ~$1/mo.
- If you want zero-downtime deploys: add a second EC2 + ALB, or migrate both services to ECS Fargate.

## Switching from sslip.io to your Hostinger domain (5-min job)

Your domain's DNS is managed in **Hostinger** (hPanel → Domains → DNS / Name Servers).

1. In Hostinger **DNS Zone Editor** for your domain:
   - Edit (or add) the `A` record with **Name = `@`** → **Points to = your Elastic IP** → TTL 600.
   - Add a `CNAME` record with **Name = `www`** → **Points to = your apex domain** (e.g. `coherentconnect.com`).
   - If Hostinger's name servers are pointing elsewhere (e.g. you previously used another DNS host), set them back to Hostinger's name servers or edit DNS at wherever the nameservers resolve to.
2. Wait 5–30 min. Verify from your laptop: `dig yourdomain.com +short` returns the Elastic IP. (Windows: `nslookup yourdomain.com`)
3. SSH to EC2, edit `/opt/coherentconnect/deploy/.env`:
   ```
   DOMAIN=yourdomain.com
   FRONTEND_URL=https://yourdomain.com
   NYLAS_REDIRECT_URI=https://yourdomain.com/api/email/callback
   ```
4. Restart the stack so Caddy picks up the new domain and re-issues the cert:
   ```bash
   cd /opt/coherentconnect/deploy
   docker compose up -d
   ```
5. Update Auth0 and Nylas dashboards with the new domain.
6. The sslip.io URL stops working — that's intentional.

## Common ops

```bash
# Tail logs (all services)
cd /opt/coherentconnect/deploy && docker compose logs -f --tail=100

# Restart one service
docker compose restart backend

# Check disk usage (Playwright browsers, image cache can grow)
df -h
docker system df

# Clean up old images (safe, keeps running ones)
docker image prune -f

# Shell into a running container
docker compose exec backend bash
docker compose exec frontend sh

# Pull fresh from GitHub manually (equivalent to the GHA workflow)
cd /opt/coherentconnect && git fetch origin && git reset --hard origin/production && \
  cd deploy && docker compose up -d --build
```

## Troubleshooting

**Caddy says "could not get certificate"**
- DNS isn't resolving yet. For sslip.io it should be instant. For GoDaddy, wait up to 15 min.
- Port 80 must be open (Let's Encrypt HTTP-01 challenge). Check security group.

**Backend can't reach RDS**
- RDS security group must allow inbound 5432 from `cc-web-sg`. Not the EC2's public IP — the SG.
- Confirm EC2 is in the same VPC as RDS.

**Frontend shows "Internal Server Error" on every page**
- Check `docker compose logs frontend` for missing env vars (Auth0 / BACKEND_URL).
- `AUTH0_SECRET` must be set (32-byte hex), or Auth0 SDK throws at startup.

**Playwright crawl crashes backend**
- Memory pressure. Check: `docker stats`. If backend is OOM-killed, either reduce concurrency in the crawl settings or bump EC2 to t3.large.

**"No space left on device"**
- `docker system prune -af` (careful — removes all stopped containers + unused images).
- Grow EBS: `aws ec2 modify-volume --volume-id <id> --size 40`.
