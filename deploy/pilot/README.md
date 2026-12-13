# Pilot with a second church

Use a dedicated installation, preferably its own host with reserved CPU, storage and bandwidth for playout. Run this checklist first with fictional material. Never duplicate a production database, keys, worker volumes, provider logins, RTMP receiver, webhook destination, offsite prefix or mail configuration to seed a new church.

## Provisioning

1. Check that the assigned URLs, project name, ports, storage and worker pools are unique. From the repository root run the example below with the church's own values. The generator creates a new folder outside the checkout. It refuses to overwrite an existing folder. The private file contains random first-run and ingest credentials. Restrict it to the deployment operator.
2. Check the Compose configuration with `config --quiet`. Plain `config` prints secrets. Set a unique `URPOST_IMAGE` tag for this deployment when pinning a release. Always use the project name and private file together. Docker scopes the network, core volume, ingest data and all add-on keys to this project.
3. Configure a dedicated HTTPS origin that points to this project's loopback port. Keep first setup behind private access. Supply `URPOST_SETUP_CODE` securely to the first Owner. Enter the church's short name and verify timezone, appearance and team roles. Remove the setup code from the environment after provisioning. The application refuses a second initial setup.
4. The generated file sets `URPOST_PUBLISHER=false`, `URPOST_ENVIRONMENT=staging` and billing off. The background clock, automatic series processing, normal backups and alerts wait until enabled. This switch alone does not sandbox an installation. Keep external credentials out, isolate traffic, use the Test provider and rehearse privately. Do not use a church destination. Use a separate HTTPS address and distinct worker tokens if coordinating remote add-ons.
5. Connect only approved staging accounts in a controlled staging deployment. Enable background processing only when the schedule, test accounts and the deployment window have been reviewed. Review Settings → Church operations, including outside monitoring and a recovery drill. Have a second operator finish a private rehearsal. Record the people responsible for a failed login, interrupted broadcast, lost recording and rollback.
6. For public launch follow [the existing release procedure](../../docs/DEPLOY.md) and the service hold. Keep production and staging isolated. Check time and content of each pending entry before starting a clock or restoring. Use independent measurements during simultaneous playout. A private simulator cannot certify a provider or establish bandwidth headroom.

```sh
python deploy/pilot/new_church.py grace-east --folder /srv/urpost-grace-east \
  --origin https://grace-east.example.org --port 9463 --ingest 9641
docker compose --env-file /srv/urpost-grace-east/private.env -p urpost-pilot-grace-east config --quiet
# After reviewing the new project's resources and origin
docker compose --env-file /srv/urpost-grace-east/private.env -p urpost-pilot-grace-east up -d --build
```

## Limits and subscriptions

An unconfigured installation continues to work. Zero means no additional plan cap. The per-file upload limit and broadcast disk reserve still apply.

- `URPOST_PILOT_SEATS` counts active members. Invitations are checked again when accepted. The cap does not remove people when a plan changes.
- `URPOST_PILOT_LIBRARY_MB` counts library items, including NAS files, and unfinished upload reservations. It controls new uploads and generated assets. Allow separate disk space for recordings in progress, episodes, backups and temporary files. Streambox may finish a recording even above the allowance. Storage cleanup and existing publications remain available.
- `URPOST_TEAM_SEATS` and `URPOST_TEAM_LIBRARY_MB` set the optional Team allowance. Review these before enabling billing. Choose prices in Stripe. There is no built-in price or assumed currency.
- To test, set `URPOST_BILLING_MODE=test`, `URPOST_STRIPE_KEY`, `URPOST_STRIPE_PRICE` (a recurring price), and `URPOST_STRIPE_WEBHOOK_SECRET` for this installation's endpoint. Use test credentials, a unique endpoint secret, the final HTTPS `URPOST_PUBLIC_URL`, and Stripe's hosted portal. Register POST `/api/billing/stripe` for `customer.subscription.created`, `customer.subscription.updated` and `customer.subscription.deleted`. Do not transform the signed body.
- Only an Owner can initiate Checkout or access the portal. Verify successful payment, renewal, cancellation, expired checkout and past-due transitions in Stripe test mode. Access changes only on a signed event tied to the installation and a verified subscription containing the configured price. Return URLs cannot grant access. Unconfirmed subscriptions do not grant Team capacity. A provider outage or expired period can hold additional uploads or seats. Monitor failed callbacks and replay them from Stripe.
- Only configure live billing after an explicit business decision, customer terms and a successful sandbox test. It also requires `URPOST_BILLING_MODE=live`, production environment, secure cookies, live credentials, live price and separate live signing secret. Do not use a live environment for rehearsal.

## Recovery and offboarding

Run a rehearsal away from scheduled playout. This uses a new local snapshot and one local recording up to 512 MB. It does not test retrieval from offsite storage. The temporary copy is removed and the normal backup rotation is unchanged. A missing key, database fault or failed sample is actionable. Keep a small known-good recording available.

Use the normal encrypted or access-controlled backup channel. Protect the database, the separate environment key if supplied, media and the episodes directory. Backups taken by core contain a database, a key when file-based and a media manifest. The recording bytes and podcast encodes need separate storage. Restore into an empty directory using the existing recovery command, verify recordings against the manifest and keep egress and publishing off until the original installation is offline and channel identities, approvals and pending deliveries have been reconciled. Never allow two publishers to own the same schedule.

For a handover the Owner may download a private editorial export. It contains shared material, drafts and a file inventory. A full recovery additionally needs the protected backup and separately retained media. Confirm retention, revoke old worker and provider access deliberately, and retain a rollback point according to the church's policy.
