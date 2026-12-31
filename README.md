# cloud-quote-api

A serverless quote request API designed for AWS: API Gateway HTTP API in
front of a Python Lambda function, with quote requests stored in DynamoDB
and the whole stack defined in Terraform.

Built by Keidran Willis Jr. (FSU Computer Science, AWS Certified Cloud
Practitioner).

## Status: built and tested locally, NOT deployed

Read this first, because it is the honest state of the project:

- The Lambda handler, validation, and storage layer are implemented in
  Python (standard library only) and covered by unit tests that pass
  locally.
- The Terraform in `infra/` defines the AWS resources but has **never been
  applied**. There is no live endpoint, no AWS account resources, and no
  real user traffic behind this project.
- The DynamoDB code path is tested against a fake client in the unit
  tests, not against a real table.

## Architecture

```mermaid
flowchart LR
    Client["Client<br/>(web form / curl)"] -->|"POST /quotes<br/>GET /quotes/{id}"| APIGW["API Gateway<br/>HTTP API<br/>(payload format 2.0)"]
    APIGW --> Lambda["Lambda<br/>Python 3.12<br/>src/handler.py"]
    Lambda -->|"PutItem / GetItem<br/>(least-privilege IAM role)"| DDB[("DynamoDB<br/>on-demand, PITR")]
    Lambda --> Logs["CloudWatch Logs<br/>14-day retention"]
    Logs --> Alarm["CloudWatch alarm<br/>Lambda Errors >= 1<br/>in 5 minutes"]
```

Locally, the DynamoDB repository is swapped for an in-memory one (selected
by the `REPOSITORY_BACKEND` environment variable), so the exact same
handler code runs and is tested with no AWS account and no third-party
packages.

## API

### `POST /quotes` — create a quote request

Request body (JSON):

| Field          | Type   | Rules                                                                 |
| -------------- | ------ | --------------------------------------------------------------------- |
| `name`         | string | Required, 2–100 characters                                            |
| `email`        | string | Required, valid email format, max 254 characters                      |
| `service_type` | string | Required, one of `consulting`, `web-design`, `it-support`, `other`    |
| `message`      | string | Required, 10–2000 characters                                          |
| `phone`        | string | Optional, 7–20 characters (digits, spaces, `+ ( ) - .`)               |

Success (`201 Created`):

```json
{
  "data": {
    "id": "1b0c76c3-7311-4d5f-8a8d-2ec0b296a6b1",
    "name": "Jordan Lee",
    "email": "jordan@example.com",
    "service_type": "web-design",
    "message": "I need a quote for a small business website.",
    "phone": "+1 555 010 2030",
    "status": "received",
    "created_at": "2026-12-25T06:35:47Z"
  },
  "request_id": "example-request-id"
}
```

### `GET /quotes/{id}` — fetch a quote request

Returns `200` with the same `data` shape, or `404` if the ID is unknown.

### Errors

All errors use one shape and carry the `request_id` (also returned in the
`X-Request-Id` header) so a client report can be matched to the logs:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Quote request failed validation.",
    "details": { "email": ["Email must be a valid email address."] }
  },
  "request_id": "example-request-id"
}
```

| Status | Code                 | When                                            |
| ------ | -------------------- | ----------------------------------------------- |
| `400`  | `invalid_json`       | Body is empty or not valid JSON                 |
| `404`  | `not_found`          | Unknown route or unknown quote ID               |
| `405`  | `method_not_allowed` | Wrong method on a known route (`Allow` header)  |
| `413`  | `payload_too_large`  | Body over 16 KB, rejected before JSON parsing   |
| `422`  | `validation_error`   | Fields failed validation (`details` per field)  |
| `500`  | `internal_error`     | Unexpected failure; details logged, not leaked  |

## Run and test locally

Requirements: Python 3.10+. No packages to install — the code and tests use
only the standard library (`boto3` is imported lazily and only in AWS,
where the Lambda runtime provides it).

```bash
# Unit tests (validation, handler, repositories)
python3 -m unittest discover -s tests -v

# Invoke the handler with the sample API Gateway event (in-memory store).
# Creates a quote, then fetches it back in the same process.
python3 scripts/local_invoke.py
```

A sample payload-format-2.0 event lives in
[`events/sample_quote_request.json`](events/sample_quote_request.json).

Once deployed (see below), the same request over HTTP would look like:

```bash
curl -X POST "$API_ENDPOINT/quotes" \
  -H "Content-Type: application/json" \
  -d '{
        "name": "Jordan Lee",
        "email": "jordan@example.com",
        "service_type": "web-design",
        "message": "I need a quote for a small business website."
      }'

curl "$API_ENDPOINT/quotes/<id-from-the-response>"
```

## Project layout

```
cloud-quote-api/
├── src/
│   ├── handler.py       # Lambda entry point, routing, JSON responses
│   ├── validation.py    # Field validation rules
│   └── repository.py    # Storage interface + DynamoDB / in-memory impls
├── tests/               # unittest suite (stdlib only)
├── events/              # Sample API Gateway event
├── scripts/
│   └── local_invoke.py  # Run the handler locally against the sample event
└── infra/               # Terraform (not applied)
    ├── main.tf          # API, Lambda, DynamoDB, IAM, logs, alarm
    ├── variables.tf
    ├── outputs.tf
    └── versions.tf
```

## Infrastructure (Terraform, not yet deployed)

`infra/main.tf` defines:

- **API Gateway HTTP API** with `POST /quotes` and `GET /quotes/{id}`
  routes, payload format 2.0, CORS, and basic stage throttling
  (burst 20, rate 10/second).
- **Lambda** (Python 3.12, 256 MB, 10s timeout) packaged from `src/` by
  Terraform's `archive_file` data source, with `REPOSITORY_BACKEND=dynamodb`
  and `TABLE_NAME` set as environment variables.
- **DynamoDB** table with on-demand (`PAY_PER_REQUEST`) billing,
  point-in-time recovery, and server-side encryption.
- **IAM role** scoped to exactly what the code does: `dynamodb:PutItem`
  and `dynamodb:GetItem` on that one table, plus log writes to its own log
  group. No wildcard resources.
- **CloudWatch** log group with 14-day retention and a metric alarm on
  Lambda `Errors` (>= 1 in 5 minutes). The alarm has no notification
  action yet; an SNS topic would be added before real use.

### Deploy steps (not yet done)

These steps have **not** been run. They are written down so the deployment
can be done deliberately, with a cost check first:

```bash
cd infra
terraform init
terraform plan    # review every resource before applying
terraform apply   # creates real, billable AWS resources
terraform output api_endpoint
```

Before applying for real: restrict `cors_allowed_origins` to the actual
site origin (it defaults to `*` for local development), add an SNS action
to the error alarm, and decide whether `GET /quotes/{id}` should stay
public — anyone with a quote ID can read that quote, which is fine for a
demo but not for storing real customer details.

## Design decisions

- **Repository abstraction over direct boto3 calls.** The handler depends
  on a small `QuoteRepository` interface. DynamoDB is one implementation;
  an in-memory store is another, chosen by `REPOSITORY_BACKEND`. That makes
  the handler fully testable locally with zero dependencies, and it is why
  `boto3` is imported lazily — local tests never need it installed.
- **Standard library only.** Validation, routing, and JSON handling need
  nothing beyond `re`, `json`, and `uuid`. Fewer dependencies means a
  smaller Lambda package and nothing to pin or patch.
- **Validation at the edge, with per-field errors.** Bad input fails fast
  with `422` and a `details` map a form can render next to each field,
  instead of a single generic error. Malformed JSON is a separate `400`.
- **Structured logs without personal data.** Each request logs a JSON line
  with the request ID, method, and path; quote creation logs the quote ID
  and service type. Names, emails, and messages are never written to logs.
- **Least-privilege IAM that matches the code.** The policy grants only
  `PutItem`/`GetItem` on the one table because those are the only calls
  the repository makes. Terraform pre-creates the log group so the
  function does not need `logs:CreateLogGroup` and retention is enforced.
- **On-demand DynamoDB.** Quote requests are low, spiky traffic; on-demand
  billing avoids capacity planning and costs nothing when idle. PITR is on
  because quote requests are business records worth recovering.
- **Generic 500s.** Unexpected errors are logged with a traceback
  server-side and returned as a plain `internal_error`, so internal details
  never leak to clients. A test pins this behavior.
