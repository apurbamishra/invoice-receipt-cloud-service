# Ubuntu deployment checklist

The systemd and Nginx templates remain untested on EC2. Phase 11B prepared access controls only. No instance is running in the assessed Sydney environment.

## Phase 11B access controls

- The IAM role and instance profile are both named `InvoiceCloud-EC2-Role`. Only the EC2 service can assume the role. The profile contains this role alone. Select this existing profile at launch to obtain temporary credentials.
- The only attached policy is `InvoiceCloud-S3-Access-Policy`. It grants ListBucket on the project bucket and GetObject and PutObject on invoices/*, invoice-pdfs/* and receipt-pdfs/* in that bucket. Listing covers the bucket, while object access is prefix restricted. No inline policies, delete actions or administrative permissions were added.
- The dedicated `invoicecloud-web-sg` in the Sydney default VPC allows inbound TCP 22 and 443 from one administrator IPv4 /32. Verify this address before connecting, especially after changes of network or VPN. HTTP and port 8000 are closed. Default outbound access allows all IPv4 traffic for package installation and AWS access.
- Select only this security group for initial tests. The Nginx HTTP redirect and HTTP-based certificate validation require a later network decision. Keep Uvicorn on loopback. Recheck S3 access from the instance before enabling writes.

## Future host setup

1. Use Ubuntu with Python 3.12 and python3-venv. Place a read-only checkout under /opt/invoicecloud, install requirements.txt into its .venv and run pip check. Create a dedicated unprivileged invoicecloud service account.
2. Generate fresh administrator settings using the interactive tools.admin module from a private working directory outside the checkout. Install the resulting file as /etc/invoicecloud/admin.env owned by root with mode 0600. Change APP_ORIGIN to the exact public HTTPS origin without a trailing slash. Add AWS_REGION and S3_BUCKET_NAME. Do not copy local AWS credentials or set AWS_PROFILE or disable metadata. Require IMDSv2.
3. Use the prepared EC2 role with s3:ListBucket on the private project bucket and s3:GetObject and s3:PutObject only under invoices/*, invoice-pdfs/* and receipt-pdfs/*. No delete, ACL or bucket administration rights are needed. Validate missing-key behaviour before narrowing ListBucket with a prefix condition, since missing PDFs can otherwise return 403. Retain public access blocking, versioning and SSE-S3. See [S3 action mapping](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-with-s3-policy-actions.html).
4. Review invoicecloud.service and install it under /etc/systemd/system. Reload systemd and enable the service. Use one worker because sessions and the five-failure, one-minute login limit are process-local. Restarts invalidate sessions. The shared limit can temporarily lock out the administrator.
5. Replace the example hostname and certificate paths in nginx.conf.example, configure certificate renewal and test with nginx -t before enabling. Allow only HTTPS and the HTTP redirect externally. Restrict administration to trusted access. Keep Uvicorn on loopback. Use GET /health without credentials for monitoring. This checks process availability only.
6. Monitor instance status, CPU, memory, disk, service restarts, 5xx counts and latency with CloudWatch. Configure separate agent permissions if needed. Keep access logs disabled and restrict journal and proxy errors. Never forward cookies, request bodies, customer data, query strings or secrets. Set retention and alarms. Verify TLS, secure cookies, logout, origin checks and anonymous denials before release.
