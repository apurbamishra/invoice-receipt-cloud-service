# Ubuntu deployment checklist

The systemd and Nginx templates remain untested on EC2. Phase 11B prepared access controls only. Phase 11C provisioned one Ubuntu host. Application installation is still pending.

## Phase 11B access controls

- The IAM role and instance profile are both named `InvoiceCloud-EC2-Role`. Only the EC2 service can assume the role. The profile contains this role alone. Select this existing profile at launch to obtain temporary credentials.
- The only attached policy is `InvoiceCloud-S3-Access-Policy`. It grants ListBucket on the project bucket and GetObject and PutObject on invoices/*, invoice-pdfs/* and receipt-pdfs/* in that bucket. Listing covers the bucket, while object access is prefix restricted. No inline policies, delete actions or administrative permissions were added.
- The dedicated `invoicecloud-web-sg` in the Sydney default VPC allows inbound TCP 22 and 443 from one administrator IPv4 /32. Verify this address before connecting, especially after changes of network or VPN. HTTP and port 8000 are closed. Default outbound access allows all IPv4 traffic for package installation and AWS access.
- Select only this security group for initial tests. The Nginx HTTP redirect and HTTP-based certificate validation require a later network decision. Keep Uvicorn on loopback. Recheck S3 access from the instance before enabling writes.

## Phase 11C host provisioning

On 23 December 2026 the Sydney deployment used one InvoiceCloud-Server t3.micro in a public default subnet in ap-southeast-2c. The selected official Canonical AMD64 image was Ubuntu Server 24.04 LTS, build 20261218. The host reported Ubuntu 24.04.5, two virtual CPUs, 909 MiB of OS-visible RAM and Python 3.12.3. The 10 GiB encrypted gp3 root disk includes a 9 GiB root partition and boot partitions. CPU credits use Standard mode. Basic monitoring is enabled. The public IPv4 address is automatically assigned and can change after a stop and start.

1. Check the Free Plan, credits, regional prices, subnet internet route, instance type eligibility, current administrator /32 and existing resources. Reuse the Phase 11B profile and group. Do not launch another instance to repeat verification.
2. Generate a dedicated local Ed25519 key with mode 0600. Import only its public key. Use one RunInstances request with a stable client token, both counts set to one, IMDSv2 required and the approved network and storage settings. Tag the instance and volume with Name, Project=InvoiceCloud, Environment=Development and Module=CloudComputingDevelopment.
3. The system, instance and attached EBS checks all passed. Match the ED25519 SHA256 fingerprint against the AWS system log before trusting the host. Use a dedicated known-hosts file, strict host key checking and the ubuntu user. Check cloud-init, architecture, memory, disk and Python.
4. Confirm the role via IMDSv2 and sign read-only S3 listing requests on the host. These returned three JSON records, one invoice PDF and two receipt PDFs. No application credentials, local AWS settings or private keys were transferred.

## Phase 11D checkpoints

- Transferred the committed runtime from b1e0ab1 by piping git archive over host-verified SSH. Only app/, requirements.txt, tools/admin.py and deployment/invoicecloud.service were selected. Code and the fresh Python 3.12 virtual environment under /opt/invoicecloud are root-owned. The service runs as the unprivileged invoicecloud account.
- Installed python3-venv, ca-certificates and Nginx. The default site is disabled and Nginx is masked. pip check and application imports passed. Boto3 under the service account used the instance role to list all three prefixes. Keep local AWS settings off this host.
- Installed invoicecloud.service under /etc/systemd/system and enabled it at boot. One Uvicorn worker listens on 127.0.0.1:8000. Check with `systemctl is-active invoicecloud` and `curl -fsS http://127.0.0.1:8000/health` over SSH. See /var/log/invoicecloud-checkpoints for progress.
- Root-only /etc/invoicecloud/admin.env contains the bucket, region and a freshly generated session secret. The login endpoint intentionally returns 503 until credentials and the exact HTTPS origin exist.
- Installed deployment/setup-admin as /usr/local/sbin/invoicecloud-admin (root, 0700). Run `sudo /usr/local/sbin/invoicecloud-admin` once in an interactive SSH terminal. Only the username and Argon2id hash are added, preserving the server secret. The generic local refresh message does not apply on EC2.

## Pending HTTPS phase

Configure APP_ORIGIN in the root-only environment file with the exact HTTPS origin without a trailing slash. Restart invoicecloud to reload configuration. Do not unmask Nginx until its TLS configuration is ready for validation. Keep port 8000 private.

1. Use the prepared EC2 role with s3:ListBucket on the private project bucket and s3:GetObject and s3:PutObject only under invoices/*, invoice-pdfs/* and receipt-pdfs/*. No delete, ACL or bucket administration rights are needed. Validate missing-key behaviour before narrowing ListBucket with a prefix condition, since missing PDFs can otherwise return 403. Retain public access blocking, versioning and SSE-S3. See [S3 action mapping](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html).
2. Use one worker because sessions and the five-failure, one-minute login limit are process-local. Restarts invalidate sessions. The shared limit can temporarily lock out the administrator.
3. Replace the example hostname and certificate paths in nginx.conf.example, configure certificate renewal and test with nginx -t before enabling. Allow only HTTPS and the HTTP redirect externally. Restrict administration to trusted access. Keep Uvicorn on loopback. Use GET /health without credentials for monitoring. This checks process availability only.
4. Monitor instance status, CPU, memory, disk, service restarts, 5xx counts and latency with CloudWatch. Configure separate agent permissions if needed. Keep access logs disabled and restrict journal and proxy errors. Never forward cookies, request bodies, customer data, query strings or secrets. Set retention and alarms. Verify TLS, secure cookies, logout, origin checks and anonymous denials before release.
