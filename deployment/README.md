# Ubuntu deployment runbook

The operator reported a working HTTPS deployment on 23 December 2026. These are reproduction instructions for a fresh host. Do not repeat initialisation on a running installation.

## Access controls

- The IAM role and instance profile are both named `InvoiceCloud-EC2-Role`. Only the EC2 service can assume the role. The profile contains this role alone. Select this existing profile at launch to obtain temporary credentials.
- The only attached policy is `InvoiceCloud-S3-Access-Policy`. It grants ListBucket on the project bucket and GetObject and PutObject on invoices/*, invoice-pdfs/* and receipt-pdfs/* in that bucket. Listing covers the bucket, while object access is prefix restricted. No inline policies, delete actions or administrative permissions were added.
- Keep S3 private with Block Public Access, bucket owner enforced, versioning and SSE-S3. Use the instance role without local profiles or keys.
- Verified Sydney default VPC rules for `invoicecloud-web-sg` allow TCP 22 from the authorised administrator IPv4 /32 only and TCP 443 and 80 from 0.0.0.0/0. Port 80 serves ACME validation and redirects. Port 8000 has no external ingress. Allow outbound package, certificate and AWS traffic. Check the current source address before connecting.

## Host provisioning

On 23 December 2026 the Sydney deployment used one InvoiceCloud-Server t3.micro in a public default subnet in ap-southeast-2c. The selected official Canonical AMD64 image was Ubuntu Server 24.04 LTS, build 20261218. The host reported Ubuntu 24.04.5, two virtual CPUs, 909 MiB of OS-visible RAM and Python 3.12.3. The 10 GiB encrypted gp3 root disk includes a 9 GiB root partition and boot partitions. CPU credits use Standard mode. Basic monitoring is enabled. The public IPv4 address is automatically assigned and can change after a stop and start.

1. Check the Free Plan, credits, regional prices, subnet internet route, instance type eligibility, current administrator /32 and existing resources. Reuse the existing profile and group. Do not launch another instance to repeat verification.
2. Generate a dedicated local Ed25519 key with mode 0600. Import only its public key. Use one RunInstances request with a stable client token, both counts set to one, IMDSv2 required and the approved network and storage settings. Tag the instance and volume with Name, Project=InvoiceCloud, Environment=Development and Module=CloudComputingDevelopment.
3. The system, instance and attached EBS checks all passed. Match the ED25519 SHA256 fingerprint against the AWS system log before trusting the host. Use a dedicated known-hosts file, strict host key checking and the ubuntu user. Check cloud-init, architecture, memory, disk and Python.

## First installation

Set up an SSH alias `invoicecloud` for the verified address with User ubuntu, IdentityFile pointing to the dedicated key, IdentitiesOnly yes, StrictHostKeyChecking yes and the verified UserKnownHostsFile. Connect with `ssh invoicecloud`. On a fresh Ubuntu host keep Nginx masked until the default site is removed.

```sh
sudo systemctl mask nginx.service
sudo apt-get update
sudo apt-get install -y python3-venv ca-certificates nginx snapd
sudo rm -f /etc/nginx/sites-enabled/default
sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin invoicecloud
sudo install -d -m 755 /opt/invoicecloud /var/www/letsencrypt
sudo install -d -m 700 /etc/invoicecloud
```

From the local repository use the reviewed commit on main. The archive excludes local credentials, settings, data and virtual environments.

```sh
git archive HEAD app requirements.txt tools/admin.py deployment/invoicecloud.service deployment/setup-admin deployment/nginx.conf.example |
  ssh invoicecloud 'sudo tar --no-same-owner -x -C /opt/invoicecloud'
```

Back on EC2, use root-owned code and run the service without root privileges. Set IP to the verified public IPv4 and BUCKET to the existing private bucket before continuing.

```sh
cd /opt/invoicecloud
sudo python3.12 -m venv .venv
sudo .venv/bin/python -m pip install -r requirements.txt
sudo .venv/bin/python -m pip check
sudo -u invoicecloud .venv/bin/python -B -c 'import app.main'
sudo install -m 644 deployment/invoicecloud.service /etc/systemd/system/
sudo install -m 700 deployment/setup-admin /usr/local/sbin/invoicecloud-admin
sudo python3 - "${IP:?}" "${BUCKET:?}" <<'PY'
import ipaddress, os, secrets, sys
ip = ipaddress.IPv4Address(sys.argv[1])
os.umask(0o077)
with open('/etc/invoicecloud/admin.env', 'x') as f:
    print('AWS_REGION=ap-southeast-2', 'S3_BUCKET_NAME='+sys.argv[2],
          'APP_ORIGIN=https://'+str(ip), 'SESSION_SECRET='+secrets.token_urlsafe(48),
          sep='\n', file=f)
PY
sudo /usr/local/sbin/invoicecloud-admin
sudo systemctl daemon-reload
sudo systemctl enable --now invoicecloud
curl -fsS http://127.0.0.1:8000/health
```

Stop on errors. The helper is interactive and refuses existing administrator settings. Keep the file root-only (0600). The exact origin has no trailing slash. One worker keeps sessions and login throttling consistent. Check role access separately with Boto3 ListObjectsV2 using MaxKeys=1 per prefix as invoicecloud, without printing object names.

## TLS and renewal

The original installation used Certbot 5.12.1 via Snap, initially standalone with port 80 free. Use a current [IP-capable Certbot](https://letsencrypt.org/2026/03/11/shorter-certs-certbot/). Verify the public address and HTTP reachability first. Use the actual certificate name and paths reported by Certbot if different.

```sh
sudo snap install --classic certbot
sudo /snap/bin/certbot certonly --standalone --preferred-profile shortlived --ip-address "${IP:?}"
sed "s/PUBLIC_IP/$IP/g" /opt/invoicecloud/deployment/nginx.conf.example |
  sudo tee /etc/nginx/sites-available/invoicecloud >/dev/null
sudo ln -s /etc/nginx/sites-available/invoicecloud /etc/nginx/sites-enabled/invoicecloud
sudo nginx -t && sudo systemctl unmask nginx && sudo systemctl enable --now nginx
sudo /snap/bin/certbot reconfigure --cert-name "$IP" --webroot -w /var/www/letsencrypt
printf '%s\n' '#!/bin/sh' '/usr/sbin/nginx -t && /usr/bin/systemctl reload nginx' |
  sudo tee /etc/letsencrypt/renewal-hooks/deploy/reload-nginx >/dev/null
sudo chmod 755 /etc/letsencrypt/renewal-hooks/deploy/reload-nginx
sudo /snap/bin/certbot renew --dry-run --run-deploy-hooks
systemctl list-timers --all '*certbot*'
```

The [site template](nginx.conf.example) serves HTTP challenges directly and redirects other HTTP requests with 301. TLS 1.2/1.3 terminates at Nginx. Only the loopback proxy connects to [Uvicorn](invoicecloud.service). Keep port 80 reachable for short-lived certificate renewals.

## Verification and recovery

- From an IPv4 network check `curl -i "http://$IP/health"` for 301 and `curl -fsS "https://$IP/health"` for JSON with normal certificate validation. In a private window confirm unauthenticated access to /, /docs and /api/invoices is blocked. Never sign in over HTTP.
- Use `systemctl is-active invoicecloud nginx`, `systemctl is-enabled invoicecloud nginx` and `sudo ss -ltnp`. For 502 check loopback health and inspect `sudo journalctl -u invoicecloud -n 30` privately. For 503 check administrator setup, region, role and bucket. For rejected writes check the origin. Never publish logs or environment values.
- Inspect EC2 status checks and basic CloudWatch CPU utilisation, CPU credits and network traffic. These observations do not measure load capacity. Check expiry with `sudo /snap/bin/certbot certificates` and investigate renewal failures immediately.
- Before planned shutdown finish writes and stop the service with `sudo systemctl stop invoicecloud`. Stop the instance without terminating it. Retain encrypted EBS and private S3 data. Verify the address and host key on recovery. If the IP changes, withhold login, update SSH, obtain a matching certificate via the HTTP webroot, update the site paths, redirect and APP_ORIGIN, verify renewal and retest. Use `sudo nginx -t && sudo systemctl reload nginx` and `sudo systemctl restart invoicecloud` after approved changes. Restart clears sessions.

## Verified deployment snapshot

The final checks established the following results at verification time.

- All 179 offline tests passed and `pip check` found no broken requirements. EC2 was running and healthy with the intended IAM instance role attached.
- AWS API checks confirmed public IPv4 HTTPS and private S3 with all four public access blocks enabled, SSE-S3 and versioning. Nine current objects comprised four JSON records under `invoices/`, two PDFs under `invoice-pdfs/` and three under `receipt-pdfs/`.
- Read-only reconciliation of four fictional invoices yielded NPR 59,127.25 invoiced, NPR 44,748.00 received and NPR 14,379.25 outstanding.
- InvoiceCloud and Nginx were active and enabled. Uvicorn listened only on 127.0.0.1:8000. The trusted Let's Encrypt IP certificate validated. HTTP health redirected with 301 and HTTPS health returned 200. Without authentication, the dashboard, Swagger and OpenAPI redirected to login with 303 and the invoice API returned 401.
- Certbot used webroot validation with an active automatic renewal timer and Nginx reload hook. The operator reported a successful renewal simulation. A completed live renewal was not verified.

The operator confirmed successful administrator rotation, login, record access and logout before public HTTPS was enabled. Rotation replaced the session secret and the service restart invalidated in-memory sessions. The sole account can write records. Restrict HTTPS again after assessment to reduce exposure to automated login attempts if public access is no longer needed. Keep HTTP validation available for renewal.

Independent mobile network testing, load testing and penetration testing were outside the verification scope.

## Interactive administrator rotation

For an authorised maintenance window only. In a verified interactive SSH terminal run `sudo -i`, then run the following block as root with tracing disabled. Choose a fresh username and unique password (15–128 characters). The subshell replaces only the two administrator fields and session key, preserving origin and storage settings. No invoice objects are touched.

```sh
(
  set -eu
  umask 077
  cd /etc/invoicecloud
  test -f admin.env
  work=$(mktemp -d "$PWD/rotate.XXXXXXXX")
  trap 'rm -f "$work/.env" "$work/settings"; rmdir "$work"' EXIT
  (cd "$work" && /opt/invoicecloud/.venv/bin/python -I /opt/invoicecloud/tools/admin.py)
  fields='^(ADMIN_USERNAME|ADMIN_PASSWORD_HASH|SESSION_SECRET)='
  grep -Ev "$fields" admin.env > "$work/settings"
  grep -E "$fields" "$work/.env" >> "$work/settings"
  test "$(grep -Ec "$fields" "$work/settings")" -eq 3
  mv "$work/settings" admin.env
  systemctl restart invoicecloud
  systemctl is-active invoicecloud
)
```

Exit the root shell. Verify HTTPS login, logout and rejection of the previous session. If restart fails, retain the SSH connection and diagnose privately. Never paste credential values into commands or screenshots.
