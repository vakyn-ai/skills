//! First call over HTTP in Rust: reqwest on tokio, with serde_json for the body.
//!
//! Set up once, then copy this file over src/main.rs:
//!   cargo new first-call && cd first-call
//!   cargo add reqwest --features json
//!   cargo add tokio --features full
//!   cargo add serde_json
//!   cargo run
//!
//! Needs VAKYN_API_KEY (vk_...). VAKYN_BASE_URL is optional (default https://api.vakyn.com);
//! VAKYN_MODEL is optional (left out, vakyn-latest answers). More: https://vakyn.com/docs/rust

use serde_json::{json, Value};
use std::time::Duration;

/// A JSON value as text: strings without quotes, null as empty.
fn show(v: &Value) -> String {
    match v {
        Value::String(s) => s.clone(),
        Value::Null => String::new(),
        other => other.to_string(),
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let base = std::env::var("VAKYN_BASE_URL").unwrap_or_else(|_| "https://api.vakyn.com".into());
    let key = std::env::var("VAKYN_API_KEY")?;

    // The same request as first-call.request.json.
    let mut body = json!({
        "state": {
            "channel": "email",
            "customer": {"plan": "team", "seats": 12},
            "message": "Since this morning nobody on our team can sign in. We have a client demo at 3pm."
        },
        "questions": {
            "outage": {
                "type": "noul",
                "instructions": "Does the customer's message say they cannot use the product right now?"
            },
            "team": {
                "type": "choice",
                "instructions": "Which team should handle the customer's message?",
                "criteria": {
                    "billing": "Invoices, charges and refunds",
                    "access": "Sign-in, passwords and permissions",
                    "product": "Bugs and how-to questions",
                    "other": "A topic outside billing, sign-in and the product, such as sales or partnerships"
                }
            },
            "urgency": {
                "type": "score",
                "instructions": "How soon does the customer's message need a reply?",
                "criteria": ["Can wait a few days", "Today", "Within the hour"]
            },
            "demo_time": {
                "type": "span",
                "instructions": "The time of the customer's client demo"
            },
            "people_affected": {
                "type": "estimate",
                "unit": "count",
                "min": 0,
                "max": 1000,
                "instructions": "How many people on the customer's team cannot sign in?"
            }
        }
    });
    if let Ok(model) = std::env::var("VAKYN_MODEL") {
        body["model"] = json!(model);
    }

    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(30))
        .build()?;
    let resp = client
        .post(format!("{base}/v1/systemone"))
        .bearer_auth(key)
        .json(&body)
        .send()
        .await?;
    let status = resp.status();
    let request_id = resp
        .headers()
        .get("x-vakyn-request-id")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_string();
    if !status.is_success() {
        // 401: wrong or missing key. 402: empty balance. 400: the body says which field.
        return Err(format!("{status}: {}", resp.text().await?).into());
    }
    let out: Value = resp.json().await?;
    let a = &out["answers"];

    println!("outage : {}", a["outage"]["noul"]);
    println!(
        "team   : {} {}",
        show(&a["team"]["choice"]),
        a["team"]["confidence"]
    );
    println!("urgency: {}", a["urgency"]["score"]);
    let demo = &a["demo_time"]; // extract: the value and the text it was read from
    println!(
        "demo   : {} {} cited: {}",
        show(&demo["value"]),
        demo["confidence"],
        show(&demo["citation"]["text"])
    );
    let people = &a["people_affected"]; // estimate: the middle value and the 80% range
    println!(
        "people : {} (80% range {} to {} {})",
        people["value"],
        people["low"],
        people["high"],
        show(&people["unit"])
    );
    println!("request: {request_id}");
    Ok(())
}
