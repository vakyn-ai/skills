# Calling VAKYN from code

VAKYN answers questions on `POST /v1/systemone` with a JSON body. The task endpoints
(`/v1/classify`, `/v1/match`, `/v1/rank`, `/v1/extract`, `/v1/compress`) take the same headers and
their own body ([task endpoints](api.md#task-endpoints)). Any language with an HTTP client calls
them; there is no VAKYN package to install. The examples below use the Python standard library,
TypeScript's built-in `fetch`, Go's `net/http`, Rust's `reqwest`, and curl. Full Go and Rust pages,
with retries and concurrency: [vakyn.com/docs/go](https://vakyn.com/docs/go),
[vakyn.com/docs/rust](https://vakyn.com/docs/rust).

## Two variables

```sh
VAKYN_API_KEY=vk_...                    # from vakyn.com/console/keys
VAKYN_BASE_URL=https://api.vakyn.com    # optional; this is the default
```

The base URL is the root without `/v1`. Leave `model` out (`vakyn-latest`, the newest version,
answers), or set it to `vakyn-2` to stay on v2 when a newer version comes out ([models](cloud.md#models)).

## One call

curl:

```sh
curl -sS "${VAKYN_BASE_URL:-https://api.vakyn.com}/v1/systemone" \
  -H "Authorization: Bearer $VAKYN_API_KEY" \
  -H "Content-Type: application/json" \
  --data '{"state": {"ticket": "I was charged twice."},
           "questions": {"refund": {"type": "noul", "instructions": "Does the ticket ask for money back?"}}}'
```

Python (standard library only):

```python
import json
import os
import urllib.request

BASE_URL = os.environ.get("VAKYN_BASE_URL", "https://api.vakyn.com")


def decide(state, questions, timeout=30):
    """POST /v1/systemone; returns the answers by question name."""
    req = urllib.request.Request(
        f"{BASE_URL}/v1/systemone",
        data=json.dumps({"state": state, "questions": questions}).encode(),
        headers={"Authorization": f"Bearer {os.environ['VAKYN_API_KEY']}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["answers"]


answers = decide(
    {"ticket": ticket_text},
    {
        "team": {"type": "choice", "instructions": "Which team should handle the ticket?",
                 "criteria": {"billing": "Charges, invoices, refunds",
                              "access": "Sign-in and permissions",
                              "other": "Anything else, such as sales or the product"}},
        "refund": {"type": "noul", "instructions": "Does the ticket ask for money back?"},
        "urgency": {"type": "score", "instructions": "How soon does the ticket need a reply?",
                    "criteria": ["Can wait", "Today", "Within the hour"]},
    },
)
```

TypeScript (built-in `fetch`, Node 18+, Bun, Deno):

```ts
const BASE_URL = process.env.VAKYN_BASE_URL ?? "https://api.vakyn.com";

async function decide(state: unknown, questions: Record<string, unknown>) {
  const response = await fetch(`${BASE_URL}/v1/systemone`, {
    method: "POST",
    headers: { Authorization: `Bearer ${process.env.VAKYN_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify({ state, questions }),
    signal: AbortSignal.timeout(30_000),
  });
  if (!response.ok) throw new Error(`VAKYN ${response.status}: ${await response.text()}`);
  return (await response.json()).answers;
}

const answers = await decide({ ticket: ticketText }, {
  team: { type: "choice", instructions: "Which team should handle the ticket?",
          criteria: { billing: "Charges, invoices, refunds", access: "Sign-in and permissions",
                      other: "Anything else, such as sales or the product" } },
  refund: { type: "noul", instructions: "Does the ticket ask for money back?" },
  urgency: { type: "score", instructions: "How soon does the ticket need a reply?",
             criteria: ["Can wait", "Today", "Within the hour"] },
});
```

Go (standard library only):

```go
var httpClient = &http.Client{Timeout: 30 * time.Second}

func decide(state any, questions map[string]any) (map[string]any, error) {
	body, err := json.Marshal(map[string]any{"state": state, "questions": questions})
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequest("POST", baseURL+"/v1/systemone", bytes.NewReader(body))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+os.Getenv("VAKYN_API_KEY"))
	req.Header.Set("Content-Type", "application/json")
	resp, err := httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("VAKYN %d: %s", resp.StatusCode, raw)
	}
	var out struct {
		Answers map[string]any `json:"answers"`
	}
	if err := json.Unmarshal(raw, &out); err != nil {
		return nil, err
	}
	return out.Answers, nil
}
```

Rust (`reqwest` with the `json` feature, `tokio`, `serde_json`):

```rust
async fn decide(client: &reqwest::Client, base: &str, state: Value, questions: Value) -> Result<Value, Box<dyn std::error::Error>> {
    let resp = client
        .post(format!("{base}/v1/systemone"))
        .bearer_auth(std::env::var("VAKYN_API_KEY")?)
        .json(&json!({ "state": state, "questions": questions }))
        .send()
        .await?;
    if !resp.status().is_success() {
        return Err(format!("VAKYN {}: {}", resp.status(), resp.text().await?).into());
    }
    Ok(resp.json::<Value>().await?["answers"].take())
}
```

Build the client once with a timeout (`reqwest::Client::builder().timeout(Duration::from_secs(30))`)
and reuse it. Runnable first calls: [first_call.go](../examples/first_call.go),
[first_call.rs](../examples/first_call.rs).

Keys stay on the server: browser code calls the person's own backend, and the backend calls VAKYN.

## Reading answers

Answers come back under `answers`, by question name:

| Type | Fields |
|---|---|
| `choice` | `answers["team"]["choice"]`, `["confidence"]`, `["probabilities"]` (every option) |
| `noul` | `answers["refund"]["noul"]`: the probability of yes; distance from 0.5 is the confidence |
| `score` | `answers["urgency"]["score"]` (probability-weighted, fractional), `["legend"]`, `["probabilities"]`, `["confidence"]` |

Score `legend` and `probabilities` have string keys (`"0"`, `"1"`, …). The response also has
`model` (the version that answered) and `usage.input_tokens` (what was billed). Log the request id
from the `x-vakyn-request-id` response header. Extract, estimate and evidence answers have their own fields: [API reference](api.md#extract).

## Errors

Any status outside 2xx is an error with a JSON body `{"detail": ...}`. Python's `urllib` raises
`urllib.error.HTTPError` (`e.code`, `e.headers`, `e.read()`); `fetch` does not throw, so check
`response.ok`. What each status means: [API errors](api.md#errors). `402` (no balance left) and
`401` (wrong key) will not get better on retry; stop and tell the person.

## Retries

Retry `429`, `5xx` and connection errors a few times. A `429` carries `retry-after` in seconds: wait that long. Otherwise back off (1 s, 2 s, 4 s).

```python
import time
import urllib.error


def decide_with_retry(state, questions, attempts=4):
    for attempt in range(attempts):
        try:
            return decide(state, questions)
        except urllib.error.HTTPError as e:
            if (e.code != 429 and e.code < 500) or attempt == attempts - 1:
                raise
            time.sleep(float(e.headers.get("retry-after") or 2 ** attempt))
        except urllib.error.URLError:
            if attempt == attempts - 1:
                raise
            time.sleep(2 ** attempt)
```

```ts
async function decideWithRetry(state: unknown, questions: Record<string, unknown>, attempts = 4) {
  const maxAttempts = Math.max(1, attempts);
  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    let response: Response;
    try {
      response = await fetch(`${BASE_URL}/v1/systemone`, {
        method: "POST",
        headers: { Authorization: `Bearer ${process.env.VAKYN_API_KEY}`, "Content-Type": "application/json" },
        body: JSON.stringify({ state, questions }),
        signal: AbortSignal.timeout(30_000),
      });
    } catch (err) {
      if (attempt === maxAttempts - 1) throw err;
      await new Promise((resolve) => setTimeout(resolve, 2 ** attempt * 1000));
      continue;
    }
    if (response.ok) return (await response.json()).answers;
    const retry = response.status === 429 || response.status >= 500;
    if (!retry || attempt === maxAttempts - 1) throw new Error(`VAKYN ${response.status}: ${await response.text()}`);
    const wait = Number(response.headers.get("retry-after")) || 2 ** attempt;
    await new Promise((resolve) => setTimeout(resolve, wait * 1000));
  }
}
```

Use a timeout of 30 seconds or more per attempt. With long documents and many
questions, raise it rather than letting retries pile up.

## Many requests at once

There is no general batch endpoint (except `/v1/classify`, which takes up to 128 texts at once): send independent requests concurrently, under a cap. VAKYN Cloud takes
60 requests per second per key, summed over every process using it. Over it, the answer is `429`,
and the retry above waits. Every answered request spends balance: estimate the cost first ([cost](cloud.md#cost)).

Python, a thread pool:

```python
from concurrent.futures import ThreadPoolExecutor

with ThreadPoolExecutor(max_workers=8) as pool:
    results = list(pool.map(lambda row: decide_with_retry({"ticket": row}, questions), tickets))
```

TypeScript, `Promise.all` over small groups:

```ts
const results = [];
for (let i = 0; i < tickets.length; i += 8) {
  const group = tickets.slice(i, i + 8);
  results.push(...(await Promise.all(group.map((t) => decideWithRetry({ ticket: t }, questions)))));
}
```
