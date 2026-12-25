// First call over plain HTTP, Go standard library only (nothing to install).
//
// Run: go run first_call.go
//
// Needs VAKYN_API_KEY (vk_...). VAKYN_BASE_URL is optional (default https://api.vakyn.com);
// VAKYN_MODEL is optional (left out, vakyn-latest answers). More: https://vakyn.com/docs/go
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"time"
)

// The same request as first-call.request.json.
const request = `{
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
}`

type answer struct {
	Noul       *float64 `json:"noul"`
	Choice     string   `json:"choice"`
	Confidence float64  `json:"confidence"`
	Score      *float64 `json:"score"`
	Value      any      `json:"value"` // extract and estimate
	Citation   *struct {
		Text string `json:"text"`
	} `json:"citation"`
	Low  float64 `json:"low"`
	High float64 `json:"high"`
	Unit string  `json:"unit"`
}

func main() {
	base := os.Getenv("VAKYN_BASE_URL")
	if base == "" {
		base = "https://api.vakyn.com"
	}
	var body map[string]any
	if err := json.Unmarshal([]byte(request), &body); err != nil {
		log.Fatal(err)
	}
	if m := os.Getenv("VAKYN_MODEL"); m != "" {
		body["model"] = m
	}
	payload, err := json.Marshal(body)
	if err != nil {
		log.Fatal(err)
	}

	req, err := http.NewRequest("POST", base+"/v1/systemone", bytes.NewReader(payload))
	if err != nil {
		log.Fatal(err)
	}
	req.Header.Set("Authorization", "Bearer "+os.Getenv("VAKYN_API_KEY"))
	req.Header.Set("Content-Type", "application/json")
	resp, err := (&http.Client{Timeout: 30 * time.Second}).Do(req)
	if err != nil {
		log.Fatal(err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(resp.Body)
	if err != nil {
		log.Fatal(err)
	}
	if resp.StatusCode != http.StatusOK {
		// 401: wrong or missing key. 402: empty balance. 400: the body says which field.
		log.Fatalf("%d: %s", resp.StatusCode, raw)
	}

	var out struct {
		Answers map[string]answer `json:"answers"`
	}
	if err := json.Unmarshal(raw, &out); err != nil {
		log.Fatal(err)
	}
	a := out.Answers
	if a["outage"].Noul == nil || a["urgency"].Score == nil {
		log.Fatal("response missing outage or urgency answer")
	}
	fmt.Println("outage :", *a["outage"].Noul)
	fmt.Println("team   :", a["team"].Choice, a["team"].Confidence)
	fmt.Println("urgency:", *a["urgency"].Score)
	demo := a["demo_time"] // extract: the value and the text it was read from
	cited := ""
	if demo.Citation != nil {
		cited = demo.Citation.Text
	}
	fmt.Println("demo   :", demo.Value, demo.Confidence, "cited:", cited)
	people := a["people_affected"] // estimate: the middle value and the 80% range
	fmt.Printf("people : %v (80%% range %v to %v %s)\n", people.Value, people.Low, people.High, people.Unit)
	fmt.Println("request:", resp.Header.Get("x-vakyn-request-id"))
}
